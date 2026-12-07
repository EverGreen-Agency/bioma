"""Lista canônica de representantes comerciais externos da Univet.

Separada de `univet_internal_contacts.py` (`UNIVET_INTERNO`) para permitir:
1. Taguear contatos/leads diretos dos representantes com `UNIVET_REPRESENTANTE`
   no Kommo e excluí-los dos KPIs de leads novos quando o próprio representante
   chama a Univet no WhatsApp.
2. Identificar automaticamente no Classificador Laya AI quando a equipe encaminha
   um telefone ou nome de representante dentro da conversa de um cliente final,
   preenchendo `Região/Representante` e sugerindo a etapa `06 Representante`.
3. Ligar as opções do campo no Kommo aos vendedores oficiais do Nomus ERP na
   triangulação e na tabela unificada de consultores do BI.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from bioma_api.univet_internal_contacts import (
    INTERNAL_TAG_NAME,
    is_excluded_tag_name,
    mask_phone,
    phone_match_keys,
)

REPRESENTATIVE_TAG_NAME = "UNIVET_REPRESENTANTE"

UNIVET_REPRESENTATIVES: list[dict[str, Any]] = [
    {
        "name": "Edicarlos",
        "phone": "11 94212-0622",
        "nomus_vendor": "DVDENT",
        "territory": "São Paulo - SP (DVDENT / Edicarlos)",
        "ufs": ("SP",),
        "aliases": ("edicarlos", "dvdent", "dv dent"),
    },
    {
        "name": "Vitor Guerino",
        "phone": "11 99781-8822",
        "nomus_vendor": "DVDENT",
        "territory": "São Paulo - SP (DVDENT / Edicarlos)",
        "ufs": ("SP",),
        "aliases": ("vitor guerino", "dvdent"),
    },
    {
        "name": "Vanessa Dvdent",
        "phone": "11 97632-1949",
        "nomus_vendor": "DVDENT",
        "territory": "São Paulo - SP (DVDENT / Edicarlos)",
        "ufs": ("SP",),
        "aliases": ("vanessa dvdent", "vanessa dvdente", "dvdent"),
    },
    {
        "name": "Lucas Portela",
        "phone": "11 94146-2995",
        "nomus_vendor": "LUCAS PORTELA",
        "territory": "São Paulo - SP (Lucas Portela)",
        "ufs": ("SP",),
        "aliases": ("lucas portela", "portela"),
    },
    {
        "name": "William De Faria",
        "phone": "21 97007-6644",
        "nomus_vendor": "W DE FARIA RJ",
        "territory": "Rio de Janeiro – RJ (W de Faria)",
        "ufs": ("RJ",),
        "aliases": ("william de faria", "w de faria", "w. de faria", "de faria", "faria"),
    },
    {
        "name": "Roberta Costa",
        "phone": "21 96727-9596",
        "nomus_vendor": "W DE FARIA RJ",
        "territory": "Rio de Janeiro – RJ (W de Faria)",
        "ufs": ("RJ",),
        "aliases": ("roberta costa", "w de faria", "faria"),
    },
    {
        "name": "Anderson Rodor",
        "phone": "61 9158-8381",
        "nomus_vendor": "FEDERAL DOCTOR",
        "territory": "Brasília – DF / Goiânia – GO (Federal Doctor)",
        "ufs": ("DF", "GO"),
        "aliases": ("anderson rodor", "federal doctor", "federal"),
    },
    {
        "name": "Lucas Rodor",
        "phone": "61 9972-5656",
        "nomus_vendor": "FEDERAL DOCTOR",
        "territory": "Brasília – DF / Goiânia – GO (Federal Doctor)",
        "ufs": ("DF", "GO"),
        "aliases": ("lucas rodor", "federal doctor", "federal"),
    },
    {
        "name": "Sulivan",
        "phone": "54 9646-3013",
        "nomus_vendor": "ODONTOSUL RS",
        "territory": "RS / SC (Odontosul)",
        "ufs": ("RS", "SC"),
        "aliases": ("sulivan", "odontosul"),
    },
    {
        "name": "Sandro Jorge",
        "phone": "48 9105-1400",
        "nomus_vendor": "ODONTOSUL RS",
        "territory": "RS / SC (Odontosul)",
        "ufs": ("SC", "RS"),
        "aliases": ("sandro jorge", "doctor sul", "odontosul"),
    },
    {
        "name": "Sandro Odontosul",
        "phone": "54 9114-4930",
        "nomus_vendor": "ODONTOSUL RS",
        "territory": "RS / SC (Odontosul)",
        "ufs": ("RS", "SC"),
        "aliases": ("sandro odontosul", "odontosul"),
    },
    {
        "name": "Renata Odontosul",
        "phone": "54 3223-4997",
        "nomus_vendor": "ODONTOSUL RS",
        "territory": "RS / SC (Odontosul)",
        "ufs": ("RS", "SC"),
        "aliases": ("renata odontosul", "odontosul"),
    },
    {
        "name": "Elis Maciel",
        "phone": "81 9924-3515",
        "nomus_vendor": "SOMAR RECIFE",
        "territory": "Recife – PE (Somar Recife)",
        "ufs": ("PE",),
        "aliases": ("elis maciel", "somar recife", "somar"),
    },
    {
        "name": "Claudecio",
        "phone": "84 9943-0016",
        "nomus_vendor": "VIGOR ODONTO",
        "territory": "Fortaleza – CE / Mossoró – RN (Vigor Odonto)",
        "ufs": ("CE", "RN"),
        "aliases": ("claudecio", "vigor odonto", "vigor"),
    },
    {
        "name": "Milton",
        "phone": "65 9202-5603",
        "nomus_vendor": "DOCTOR MASTER CUIABA",
        "territory": "Cuiabá – MT (Doctor Master)",
        "ufs": ("MT",),
        "aliases": ("milton", "doctor master", "master cuiaba"),
    },
    {
        "name": "Kau Cavalcanti",
        "phone": "31 9109-5280",
        "nomus_vendor": "KAU - DK REPRESENTACOES LTDA",
        "territory": "Belo Horizonte – MG (Kau - Dk)",
        "ufs": ("MG",),
        "aliases": ("kau cavalcanti", "kau", "dk representacoes"),
    },
    {
        "name": "Carol Lamego",
        "phone": "31 9432-8552",
        "nomus_vendor": "KAU - DK REPRESENTACOES LTDA",
        "territory": "Belo Horizonte – MG (Kau - Dk)",
        "ufs": ("MG",),
        "aliases": ("carol lamego", "kau", "dk representacoes"),
    },
]

# Aliases extras por vendedor oficial do Nomus (sem telefone próprio ou evento separado)
_EXTRA_VENDOR_ALIASES: dict[str, tuple[str, ...]] = {
    "DVDENT": ("dvdent", "dv dent", "edicarlos", "vitor guerino", "vanessa"),
    "ODONTOSUL RS": ("odontosul", "doctor sul", "sulivan", "sandro jorge", "sandro"),
    "KAU - DK REPRESENTACOES LTDA": ("kau", "dk", "carol lamego"),
    "FEDERAL DOCTOR": ("federal doctor", "federal", "rodor"),
    "W DE FARIA RJ": ("w de faria", "faria", "william", "roberta costa"),
    "SOMAR RECIFE": ("somar recife", "somar", "elis"),
    "VIGOR ODONTO": ("vigor odonto", "vigor", "claudecio"),
    "DOCTOR MASTER CUIABA": ("doctor master", "milton"),
    "LUCAS PORTELA": ("lucas portela", "portela"),
    "BRUNO LOUPES": ("bruno loupes", "bruno lupas"),
    "MAYARA GALHARDO": ("mayara galhardo", "mayara"),
}

_PHONE_CANDIDATE_RE = re.compile(r"(?:\+?55[\s.\-]*)?(?:\(?\d{2}\)?[\s.\-]*)?\d{4,5}[\s.\-]*\d{4}")
_FORWARDING_CONTEXT_RE = re.compile(
    r"\b(encaminh|passando|contato|whatsapp|wpp|chamar|falar com|atendimento|"
    r"representante|consultor|equipe|vendedor|atende)\b"
)


def _norm(text: str | None) -> str:
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).strip().lower()


def _build_rep_phone_index() -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for entry in UNIVET_REPRESENTATIVES:
        for key in phone_match_keys(entry["phone"]):
            index.setdefault(key, entry)
    return index


_REP_PHONE_INDEX = _build_rep_phone_index()


def is_representative_tag_name(tag: str | None) -> bool:
    return _norm(tag) == REPRESENTATIVE_TAG_NAME.lower()


def match_representative_contact(phones: list[str] | None) -> dict[str, Any] | None:
    """Retorna o representante cadastrado se algum telefone pertencer à lista oficial."""
    for phone in phones or []:
        for key in phone_match_keys(phone):
            hit = _REP_PHONE_INDEX.get(key)
            if hit:
                return hit
    return None


def canonical_nomus_vendor_for_label(label: str | None) -> str | None:
    """Normaliza rótulos de representante do Kommo ou Nomus para a chave canônica do Nomus."""
    norm = _norm(label)
    if not norm:
        return None
    # Preserva separação explícita dos Congressos In 26 (regra de negócio da Univet)
    if "congresso" in norm:
        return norm.upper()
    if "victor" in norm and "vitor" not in norm:
        return None
    best_vendor: str | None = None
    best_len = 0
    for vendor, aliases in _EXTRA_VENDOR_ALIASES.items():
        if _norm(vendor) in norm:
            return vendor
        for alias in aliases:
            if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", norm):
                if len(alias) > best_len:
                    best_vendor = vendor
                    best_len = len(alias)
    if best_vendor:
        return best_vendor
    for rep in UNIVET_REPRESENTATIVES:
        for alias in (rep["name"], *rep["aliases"]):
            a_norm = _norm(alias)
            if re.search(rf"(?<![a-z0-9]){re.escape(a_norm)}(?![a-z0-9])", norm):
                if len(a_norm) > best_len:
                    best_vendor = str(rep["nomus_vendor"])
                    best_len = len(a_norm)
    return best_vendor


def extract_representative_from_transcript(transcript: str | None) -> tuple[dict[str, Any], float, str] | None:
    """Detecta representante encaminhado na conversa por telefone (0.99) ou nome em frase de encaminhamento."""
    if not transcript:
        return None

    # 1. Match determinístico por telefone (exige DDD + 8/9 dígitos para evitar códigos numéricos avulsos)
    for m in _PHONE_CANDIDATE_RE.finditer(transcript):
        digits = re.sub(r"\D", "", m.group(0)).lstrip("0")
        if digits.startswith("55") and len(digits) in (12, 13):
            digits_len_ok = True
        elif len(digits) in (10, 11):
            digits_len_ok = True
        else:
            digits_len_ok = False
        if not digits_len_ok:
            continue
        for key in phone_match_keys(m.group(0)):
            hit = _REP_PHONE_INDEX.get(key)
            if hit:
                return hit, 0.99, f"telefone {mask_phone(m.group(0))}"

    # 2. Match contextual nas mensagens de saída da equipe (Atendente:) ou contexto explícito de encaminhamento
    attendant_lines = [
        line for line in transcript.splitlines() if _norm(line).startswith(("atendente:", "equipe:", "vendedor:"))
    ]
    search_pool = "\n".join(attendant_lines) if attendant_lines else transcript
    norm_pool = _norm(search_pool)
    if not norm_pool:
        return None

    best_hit: tuple[dict[str, Any], int, str] | None = None
    for rep in UNIVET_REPRESENTATIVES:
        for alias in (rep["name"], *rep["aliases"]):
            a_norm = _norm(alias)
            if len(a_norm) < 2:
                continue
            for m in re.finditer(rf"(?<![a-z0-9]){re.escape(a_norm)}(?![a-z0-9])", norm_pool):
                window = norm_pool[max(0, m.start() - 60) : min(len(norm_pool), m.end() + 45)]
                if _FORWARDING_CONTEXT_RE.search(window):
                    if best_hit is None or len(a_norm) > best_hit[1]:
                        best_hit = (rep, len(a_norm), a_norm)
    if best_hit:
        return best_hit[0], 0.93, f"encaminhamento ({best_hit[2]})"
    return None


def match_kommo_rep_option(rep: dict[str, Any], options: dict[str, int]) -> str | None:
    """Encontra a opção correspondente no enum do campo `Região/Representante` do Kommo."""
    if not options:
        return None
    norm_options = {_norm(opt): opt for opt in options}
    target_vendor = str(rep.get("nomus_vendor") or "")

    # 1. Casamento canônico direto entre opção do Kommo e vendedor do Nomus
    for opt in options:
        if canonical_nomus_vendor_for_label(opt) == target_vendor:
            return opt

    # 2. Substring pelos aliases / nome / território
    candidates = [rep.get("name"), target_vendor, *(rep.get("aliases") or ())]
    for cand in sorted([_norm(c) for c in candidates if c], key=len, reverse=True):
        if len(cand) < 2:
            continue
        for norm_opt, raw_opt in norm_options.items():
            if cand in norm_opt:
                return raw_opt

    # 3. Fallback por UF explícita na opção do Kommo (ex.: "MG", "RJ", "DF / GO")
    for uf in rep.get("ufs") or ():
        uf_low = _norm(uf)
        for norm_opt, raw_opt in norm_options.items():
            if re.search(rf"(?<![a-z]){re.escape(uf_low)}(?![a-z])", norm_opt):
                return raw_opt
    return None


__all__ = [
    "INTERNAL_TAG_NAME",
    "REPRESENTATIVE_TAG_NAME",
    "UNIVET_REPRESENTATIVES",
    "canonical_nomus_vendor_for_label",
    "extract_representative_from_transcript",
    "is_excluded_tag_name",
    "is_representative_tag_name",
    "match_kommo_rep_option",
    "match_representative_contact",
]
