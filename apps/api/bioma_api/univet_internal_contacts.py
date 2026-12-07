"""Lista canônica de contatos internos da Univet e regras de exclusão do BI.

Mantém os 36 telefones internos fornecidos pela operação da Univet para:
1. Filtrar leads internos ou de teste (`UNIVET_INTERNO` / `TESTE_EG`) do painel e BI.
2. Varrer contatos no Kommo CRM e aplicar a tag `UNIVET_INTERNO` em lote.
"""

from __future__ import annotations

import re
from typing import Any

INTERNAL_TAG_NAME = "UNIVET_INTERNO"
EXCLUDED_TAG_NAMES = {"univet_interno", "univet_representante", "teste_eg", "teste_maia", "teste"}
_EXCLUDED_TAG_PREFIXES = ("teste_", "teste-", "teste ")

UNIVET_INTERNAL_CONTACTS: list[dict[str, str]] = [
    {"name": "ELAINE", "phone": "11 92050-8321"},
    {"name": "RICCARDO", "phone": "11 98266-9685"},
    {"name": "BRUNO LUPAS", "phone": "11 95038-2748"},
    {"name": "BRUNO 2", "phone": "14 99616-7976"},
    {"name": "CECILIA", "phone": "11 95580-4613"},
    {"name": "DANIELE", "phone": "11 95591-3623"},
    {"name": "DOUGLAS", "phone": "11 98438-0630"},
    {"name": "ELIZABETH", "phone": "11 96356-7259"},
    {"name": "ERICA", "phone": "11 91417-6551"},
    {"name": "FATIMA", "phone": "11 99384-0241"},
    {"name": "FATIMA 2", "phone": "11 91665-6570"},
    {"name": "GABRIEL", "phone": "11 97649-6635"},
    {"name": "GIOVANA", "phone": "11 97169-5849"},
    {"name": "GUILHERME", "phone": "11 95038-1695"},
    {"name": "LABORATORIO", "phone": "11 93762-5238"},
    {"name": "JULIENE", "phone": "11 93321-7847"},
    {"name": "MAYARA", "phone": "11 91429-3601"},
    {"name": "NUMARA", "phone": "11 97610-5164"},
    {"name": "RAFAEL", "phone": "11 91337-7789"},
    {"name": "TAMIRES", "phone": "11 93099-3059"},
    {"name": "LORENA", "phone": "11 94498-2871"},
    {"name": "VITOR", "phone": "11 94395-3073"},
    {"name": "ANA", "phone": "11 92519-3941"},
    {"name": "ARIEL", "phone": "11 99606-6551"},
    {"name": "BRENDA", "phone": "11 99193-8407"},
    {"name": "BRENO", "phone": "11 99766-7432"},
    {"name": "CARLOS", "phone": "31 9672-3305"},
    {"name": "GEANE", "phone": "11 91065-9804"},
    {"name": "GUILHERME EXPEDICAO", "phone": "11 97808-0463"},
    {"name": "LEANDRO", "phone": "11 94716-0225"},
    {"name": "LEANDRO DOS ANJOS", "phone": "11 97162-5473"},
    {"name": "MARCOS", "phone": "11 97477-9544"},
    {"name": "MKT UNIVET", "phone": "11 94363-0679"},
    {"name": "NILO", "phone": "11 95550-0181"},
    {"name": "PAULO", "phone": "47 9232-0266"},
    {"name": "RENATO", "phone": "11 92670-6852"},
]


def phone_match_keys(raw_phone: str | None) -> list[str]:
    """Gera chaves equivalentes com/sem DDI 55 e com/sem 9º dígito para telefones BR."""
    if not raw_phone:
        return []
    digits = re.sub(r"\D", "", str(raw_phone)).lstrip("0")
    if not digits:
        return []

    if digits.startswith("55") and len(digits) in (12, 13):
        national = digits[2:]
    elif len(digits) in (10, 11):
        national = digits
    else:
        return [digits] if len(digits) >= 8 else []

    ddd = national[:2]
    num = national[2:]
    keys = [national, f"55{national}"]

    if len(num) == 8 and num[0] in "6789":
        keys.extend([f"{ddd}9{num}", f"55{ddd}9{num}"])
    elif len(num) == 9 and num[0] == "9":
        keys.extend([f"{ddd}{num[1:]}", f"55{ddd}{num[1:]}"])

    return list(dict.fromkeys(keys))


def _build_phone_index() -> dict[str, dict[str, str]]:
    index: dict[str, dict[str, str]] = {}
    for entry in UNIVET_INTERNAL_CONTACTS:
        for key in phone_match_keys(entry["phone"]):
            index.setdefault(key, entry)
    return index


_INTERNAL_PHONE_INDEX = _build_phone_index()


def match_internal_contact(
    phones: list[str] | None,
    extra_contacts: list[dict[str, str]] | None = None,
) -> dict[str, str] | None:
    """Retorna o registro da planilha ou cadastro customizado se qualquer telefone corresponder a um número interno."""
    for phone in phones or []:
        for key in phone_match_keys(phone):
            hit = _INTERNAL_PHONE_INDEX.get(key)
            if hit:
                return hit
            if extra_contacts:
                for entry in extra_contacts:
                    if entry.get("phone") and key in phone_match_keys(entry["phone"]):
                        return entry
    return None


def is_excluded_tag_name(tag: str | None) -> bool:
    """Verifica se uma tag individual indica contato interno ou lead de teste."""
    normalized = str(tag or "").strip().lower()
    if not normalized:
        return False
    return normalized in EXCLUDED_TAG_NAMES or normalized.startswith(_EXCLUDED_TAG_PREFIXES)


def has_excluded_tag(tags: list[str] | None) -> bool:
    """Verifica se há tag `UNIVET_INTERNO`, `TESTE_EG`, `TESTE_MAIA` ou `TESTE*` (case-insensitive)."""
    return any(is_excluded_tag_name(tag) for tag in (tags or []))


def is_internal_lead(lead: dict[str, Any], extra_contacts: list[dict[str, str]] | None = None) -> bool:
    """Identifica leads internos, de teste ou de contato direto de representante para não poluir KPIs do BI."""
    if has_excluded_tag(lead.get("tags")):
        return True
    phones = lead.get("phones")
    if match_internal_contact(phones, extra_contacts=extra_contacts) is not None:
        return True
    from bioma_api.univet_representatives import match_representative_contact

    return match_representative_contact(phones) is not None


def mask_phone(raw: str | None) -> str:
    """Mascara o telefone mantendo DDD e últimos 4 dígitos para exibição segura."""
    digits = re.sub(r"\D", "", str(raw or "")).lstrip("0")
    if digits.startswith("55") and len(digits) in (12, 13):
        digits = digits[2:]
    if len(digits) < 8:
        return "****"
    ddd = digits[:2]
    tail = digits[-4:]
    return f"({ddd}) *****-{tail}"
