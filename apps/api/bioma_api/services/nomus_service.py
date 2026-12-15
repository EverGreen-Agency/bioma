"""Serviço de inteligência e sincronização de dados do Nomus ERP (Univet).

Responsável por:
1. Buscar e consolidar pedidos, faturamento e representantes do Nomus REST.
2. Triangular vendas do ERP com leads do Kommo CRM através de telefone (E.164),
   CPF/CNPJ e cruzamento temporal/territorial.
3. Alimentar o Cockpit Executivo e a Operação EG com dados reais auditados.
"""

from __future__ import annotations

import hashlib
import logging
import re
import threading
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from typing import Any

from bioma_api.univet_internal_contacts import is_internal_lead
from bioma_api.univet_representatives import canonical_nomus_vendor_for_label

from bioma_api.integrations.nomus import (
    NomusClient,
    NomusError,
    normalize_phone,
    parse_ptbr_float,
)

logger = logging.getLogger(__name__)

# Cache em memória simples para evitar bombardear a API do Nomus a cada render
_CACHE: dict[str, Any] = {
    "fetched_at": 0.0,
    "pedidos": [],
    "representantes": [],
    "vendedores": [],
    "clients_cache": {},
    "products_cache": {},
}
_CACHE_TTL_SECONDS = 300.0  # 5 minutos
_CACHE_LOCK = threading.Lock()
_REFRESH_THREAD_LOCK = threading.Lock()
_REFRESH_IN_PROGRESS = False


def _parse_nomus_timestamp(dt_str: str | None) -> float | None:
    """Converte strings como '26/10/2026 12:15:12' ou '26/10/2026 00:00:00' para timestamp Unix."""
    if not dt_str:
        return None
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
        try:
            dt = datetime.strptime(dt_str.strip(), fmt)
            return dt.replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
    return None


def _refresh_nomus_cache_sync() -> dict[str, Any]:
    """Atualiza pedidos, representantes, clientes e produtos do Nomus sob lock."""
    with _CACHE_LOCK:
        now = time.time()
        client = NomusClient()
        try:
            reps = client.get_representantes()
            vends = client.get_vendedores()
            pedidos = client.get_all_pedidos(max_pages=4)  # até 200 pedidos recentes

            # Cache de clientes em lote para enriquecimento de pedidos na triangulação
            clients_just_loaded = False
            clients_cache: dict[int, dict[str, Any]] = dict(_CACHE.get("clients_cache") or {})
            if not clients_cache:
                clients_list: list[dict[str, Any]] = []
                for p in range(1, 5):
                    try:
                        batch = client.get_clientes(p)
                    except NomusError as exc:
                        if exc.status_code == 429:
                            logger.warning(
                                "Nomus 429 ao buscar clientes pagina %d; mantendo cache parcial (%d clientes).",
                                p,
                                len(clients_list),
                            )
                            break
                        raise
                    if not batch:
                        break
                    clients_list.extend(batch)
                    if len(batch) < 50:
                        break
                clients_cache = {c["id"]: c for c in clients_list if isinstance(c, dict) and "id" in c}
                clients_just_loaded = bool(clients_cache)

            _CACHE["representantes"] = reps
            _CACHE["vendedores"] = vends
            _CACHE["pedidos"] = pedidos
            if clients_cache:
                _CACHE["clients_cache"] = clients_cache
                _CACHE["fetched_at"] = now
            else:
                # Se clients_cache falhou por 429, agenda nova tentativa rápida em 20s
                _CACHE["fetched_at"] = max(0.0, now - _CACHE_TTL_SECONDS + 20.0)

            products_cache: dict[int, str] = _CACHE.get("products_cache") or {}
            reps_map = {r.get("id"): r.get("nome") for r in reps if isinstance(r, dict) and r.get("id")}
            for v in vends:
                if isinstance(v, dict) and v.get("id") and v.get("id") not in reps_map:
                    reps_map[v["id"]] = v.get("nome")

            # Prioriza os produtos de maior quantidade e faturamento da linha Loupes (excluindo Safety e o item fiscal 287)
            # para não estourar o rate limit (429) da API do Nomus (~25-30 req/janela).
            pid_counts: Counter[int] = Counter()
            pid_revenue: Counter[int] = Counter()
            loupe_order_pids: Counter[int] = Counter()
            for p in pedidos:
                vid = p.get("idPessoaVendedor")
                if is_safety_representative(vid, reps_map.get(vid, "")):
                    continue
                itens = p.get("itensPedido") or []
                has_fiscal_service = any(int(it.get("idProduto") or 0) == FISCAL_SERVICE_PRODUCT_ID for it in itens)
                for it in itens:
                    raw_pid = it.get("idProduto")
                    if not raw_pid or (it.get("observacoes") or "").strip():
                        continue
                    pid = int(raw_pid)
                    if pid == FISCAL_SERVICE_PRODUCT_ID or pid in products_cache:
                        continue
                    qty = float(it.get("quantidade") or 1)
                    pid_counts[pid] += max(int(qty), 1)
                    pid_revenue[pid] += parse_ptbr_float(it.get("valorUnitario")) * qty
                    if has_fiscal_service:
                        loupe_order_pids[pid] += max(int(qty), 1)

            prioritized_pids: list[int] = []
            seen_pids: set[int] = set()
            for pid, _ in loupe_order_pids.most_common(14) + pid_counts.most_common(10) + pid_revenue.most_common(12):
                if pid not in seen_pids:
                    seen_pids.add(pid)
                    prioritized_pids.append(pid)

            batch_limit = 14 if clients_just_loaded else 25
            fetched_this_round = 0
            hit_rate_limit = False
            for pid in prioritized_pids[:batch_limit]:
                try:
                    prod = client.get_produto(pid)
                    label = (prod.get("descricao") or "").strip() or (prod.get("nome") or "").strip()
                    if label:
                        products_cache[pid] = label
                        fetched_this_round += 1
                except NomusError as exc:
                    if exc.status_code == 429:
                        hit_rate_limit = True
                        logger.warning("Nomus 429 ao buscar produto #%s; mantendo cache parcial (%d itens).", pid, len(products_cache))
                        break
                    continue
                except Exception:
                    continue
            _CACHE["products_cache"] = products_cache
            # Se ainda restam produtos Loupes sem nome após cold-start, antecipa o próximo refresh em segundo plano
            remaining_unresolved = len(prioritized_pids) - fetched_this_round
            if clients_cache and (remaining_unresolved > 0 or hit_rate_limit):
                _CACHE["fetched_at"] = max(0.0, now - _CACHE_TTL_SECONDS + 25.0)
        except Exception as exc:
            logger.warning("Falha ao atualizar dados do Nomus ERP: %s", exc)
            if not _CACHE["pedidos"]:
                # Se nunca houve leitura e a rede falhar, retorna vazio com segurança
                return {
                    "fetched_at": now,
                    "representantes": [],
                    "vendedores": [],
                    "pedidos": [],
                    "clients_cache": {},
                    "products_cache": {},
                }

        return _CACHE


def _trigger_background_nomus_refresh() -> None:
    """Dispara no máximo uma thread de atualização em segundo plano (stale-while-revalidate)."""
    global _REFRESH_IN_PROGRESS
    with _REFRESH_THREAD_LOCK:
        if _REFRESH_IN_PROGRESS:
            return
        _REFRESH_IN_PROGRESS = True

    def _runner() -> None:
        global _REFRESH_IN_PROGRESS
        try:
            _refresh_nomus_cache_sync()
        finally:
            with _REFRESH_THREAD_LOCK:
                _REFRESH_IN_PROGRESS = False

    threading.Thread(target=_runner, name="nomus-cache-refresh", daemon=True).start()


def get_cached_nomus_data(force_refresh: bool = False) -> dict[str, Any]:
    """Obtém pedidos, representantes e vendedores com cache stale-while-revalidate de 5 minutos."""
    now = time.time()
    has_warm_cache = bool(_CACHE["pedidos"] and _CACHE.get("clients_cache"))
    if not force_refresh and has_warm_cache:
        if (now - _CACHE["fetched_at"]) >= _CACHE_TTL_SECONDS:
            _trigger_background_nomus_refresh()
        return _CACHE

    if not force_refresh:
        with _CACHE_LOCK:
            now = time.time()
            if _CACHE["pedidos"] and _CACHE.get("clients_cache"):
                if (now - _CACHE["fetched_at"]) >= _CACHE_TTL_SECONDS:
                    _trigger_background_nomus_refresh()
                return _CACHE
    return _refresh_nomus_cache_sync()


def get_nomus_status() -> dict[str, Any]:
    """Status da conexão do Nomus ERP para a Operação EG."""
    data = get_cached_nomus_data()
    return {
        "configured": True,
        "active": len(data["pedidos"]) > 0 or len(data["representantes"]) > 0,
        "representatives_count": len(data["representantes"]),
        "vendedores_count": len(data["vendedores"]),
        "orders_count": len(data["pedidos"]),
        "fetched_at": data["fetched_at"] if data["fetched_at"] > 0 else None,
    }


_REPRESENTANTE_TERRITORIOS: dict[str, str] = {
    "bruno": "São Paulo - SP (Univet)",
    "mayara": "São Paulo - SP (Univet)",
    "lucas portela": "São Paulo - SP (Lucas Portela)",
    "dvdent": "São Paulo - SP (DVDENT / Edicarlos)",
    "edicarlos": "São Paulo - SP (DVDENT / Edicarlos)",
    "vitor": "São Paulo - SP (DVDENT / Edicarlos)",
    "vanessa": "São Paulo - SP (DVDENT / Edicarlos)",
    "faria": "Rio de Janeiro – RJ (W de Faria)",
    "william": "Rio de Janeiro – RJ (W de Faria)",
    "roberta": "Rio de Janeiro – RJ (W de Faria)",
    "federal": "Brasília – DF / Goiânia – GO (Federal Doctor)",
    "rodor": "Brasília – DF / Goiânia – GO (Federal Doctor)",
    "master": "Cuiabá – MT (Doctor Master)",
    "milton": "Cuiabá – MT (Doctor Master)",
    "dk": "Belo Horizonte – MG (Kau - Dk)",
    "kau": "Belo Horizonte – MG (Kau - Dk)",
    "carol lamego": "Belo Horizonte – MG (Kau - Dk)",
    "somar": "Recife – PE (Somar Recife)",
    "elis": "Recife – PE (Somar Recife)",
    "vigor": "Fortaleza – CE / Mossoró – RN (Vigor Odonto)",
    "claudecio": "Fortaleza – CE / Mossoró – RN (Vigor Odonto)",
    "odontosul": "RS / SC (Odontosul)",
    "doctor sul": "RS / SC (Odontosul)",
    "sulivan": "RS / SC (Odontosul)",
    "sandro": "RS / SC (Odontosul)",
    "renata": "RS / SC (Odontosul)",
}


# Representantes da linha Univet Safety (EPIs / Óculos industriais) e OP Laser (Mayara) que não
# devem constar nas operações, territórios e relatórios da linha Loupes.
SAFETY_REPRESENTATIVE_IDS: set[int] = {140, 142}
SAFETY_REPRESENTATIVE_KEYWORDS: tuple[str, ...] = ("ariel", "victor de souza", "victor pereira", "mayara")
# Item fiscal "SERVIÇO DE PERSONALIZAÇÃO ÓPTICA" usado para dividir a NF (serviço vs. produto)
FISCAL_SERVICE_PRODUCT_ID = 287


def is_safety_representative(rep_id: int | None = None, rep_name: str | None = None) -> bool:
    """Retorna True se o representante pertencer à linha Safety (Ariel, Victor) ou OP Laser (Mayara).

    Atenção à distinção: 'victor' (Safety) é diferente de 'vitor' (Loupes / DVDENT em SP).
    """
    if rep_id is not None and rep_id in SAFETY_REPRESENTATIVE_IDS:
        return True
    if rep_name:
        norm = rep_name.lower().strip()
        if "ariel" in norm:
            return True
        # Verifica 'victor' com 'c', preservando 'vitor' (DVDENT)
        if "victor" in norm:
            return True
        # Reunião 11/12: vendas no nome da Mayara Galhardo no Nomus pertencem à vertente OP Laser/Safety
        if "mayara" in norm:
            return True
    return False


def _plain_product_text(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(ch)
    ).strip()


def _is_fiscal_service_item(pid: Any, label: str) -> bool:
    if pid is not None:
        try:
            if int(pid) == FISCAL_SERVICE_PRODUCT_ID:
                return True
        except (TypeError, ValueError):
            pass
    norm = _plain_product_text(label)
    return "personalizacao optica" in norm or "servico de personalizacao" in norm


def _is_safety_or_laser_product(label: str) -> bool:
    norm = _plain_product_text(label)
    if any(
        tok in norm
        for tok in (
            "oculos protecao laser",
            "protecao laser",
            "op laser",
            "oculos seg",
            "armacao de seg",
            "vedacao em termoplastico",
            "sala limpa",
        )
    ):
        return True
    return bool(re.search(r"\bca\s+\d{4,6}\b", norm))


def _canonical_loupes_product_label(raw_label: str) -> str:
    """Agrupa variações de cor/grau das lupas físicas em famílias legíveis no relatório."""
    norm = _plain_product_text(raw_label)
    if "lupa" in norm or "headgear" in norm or "ttl" in norm:
        if "ergo" in norm:
            return "Lupa Ergonômica (Ergo)"
        if "prismat" in norm or "headgear" in norm:
            return "Lupa Prismática"
        if "galilean" in norm:
            return "Lupa Galileana"
        return "Lupa Cirúrgica (Outros modelos)"
    if "fotoforo" in norm or "lynx" in norm:
        if "adaptador" in norm:
            return "Adaptador para Fotóforo"
        if "bateria" in norm or "cabo" in norm or "fonte" in norm or "carregador" in norm:
            return "Acessórios / Peças de Fotóforo"
        return "Fotóforo Lynx / LED"
    if "adaptador" in norm:
        return "Adaptador para Fotóforo"
    if any(tok in norm for tok in ("haste", "spray", "plaqueta", "estojo", "suporte", "lente")):
        return "Acessórios & Peças de Reposição"
    return raw_label.strip()


def clean_document_digits(doc: Any) -> str | None:
    """Extrai apenas dígitos de CPF/CNPJ (11 ou 14 dígitos)."""
    if not doc:
        return None
    digits = re.sub(r"\D", "", str(doc))
    if len(digits) in (11, 14):
        return digits
    return None


def normalize_phone_match_keys(raw_phone: Any) -> list[str]:
    """Gera chaves para busca de telefone: E.164 canônico e chave de 8/9 dígitos BR."""
    if not raw_phone:
        return []
    digits = re.sub(r"\D", "", str(raw_phone)).lstrip("0")
    if not digits:
        return []

    keys: list[str] = []
    if digits.startswith("55") and len(digits) in (12, 13):
        national = digits[2:]
    elif len(digits) in (10, 11):
        national = digits
    else:
        if len(digits) >= 8:
            keys.append(digits)
        return keys

    ddd = national[:2]
    num = national[2:]
    keys.append(f"55{national}")
    keys.append(f"+55{national}")
    keys.append(national)

    # Equivalência de nono dígito móvel no Brasil
    if len(num) == 8 and num[0] in "6789":
        keys.append(f"br_{ddd}_{num}")
        keys.append(f"55{ddd}9{num}")
        keys.append(f"{ddd}9{num}")
    elif len(num) == 9 and num[0] == "9":
        keys.append(f"br_{ddd}_{num[1:]}")
        keys.append(f"55{ddd}{num[1:]}")
        keys.append(f"{ddd}{num[1:]}")
    else:
        keys.append(f"br_{ddd}_{num}")

    return list(dict.fromkeys(keys))


def normalize_email_address(raw_email: Any) -> str | None:
    """Normaliza e-mail para comparação case-insensitive."""
    if not raw_email or not isinstance(raw_email, str):
        return None
    cleaned = raw_email.strip().lower()
    if "@" in cleaned and "." in cleaned.split("@")[-1]:
        return cleaned
    return None


def normalize_client_name(name: Any) -> str:
    """Normaliza nome removendo acentos e prefixos comuns."""
    if not name or not isinstance(name, str):
        return ""
    decomposed = unicodedata.normalize("NFKD", name)
    clean = "".join(ch for ch in decomposed if not unicodedata.combining(ch)).strip().lower()
    clean = re.sub(r"\b(dr|dra|doutor|doutora|clinica|instituto|odonto|odontologia|sa|ltda|me|eireli)\b\.?", "", clean)
    return " ".join(clean.split())


def resolve_marketing_channel_from_lead(lead: dict[str, Any]) -> str:
    """Extrai canal de marketing e campanha reais a partir das UTMs e campos do Kommo."""
    utm = lead.get("utm") or {}
    source = (utm.get("source") or "").lower()
    campaign = (utm.get("campaign") or "").strip()
    medium = (utm.get("medium") or "").lower()

    dims = lead.get("dims") or {}
    origem_dims = dims.get("origem") or []
    origem_text = " ".join(origem_dims).lower()

    # Google Ads
    if "google" in source or "google" in origem_text or "adwords" in source:
        if campaign:
            return f"Google Ads ({campaign})"
        if "pmax" in origem_text or "pmax" in medium:
            return "Google Ads (Performance Max)"
        return "Google Ads (Search Loupes)"

    # Meta Ads (Instagram / Facebook)
    if any(m in source for m in ("facebook", "instagram", "meta", "fb", "ig")) or any(m in origem_text for m in ("meta", "insta", "face")):
        if "reels" in campaign.lower() or "reels" in origem_text:
            return "Meta Ads (Reels Cirurgia)"
        if campaign:
            return f"Meta Ads ({campaign})"
        return "Meta Ads (Instagram Stories)"

    # WhatsApp / Indicação
    if any(w in source for w in ("whatsapp", "whats")) or any(w in origem_text for w in ("whatsapp", "whats")):
        return "WhatsApp (Indicação Direta)"

    # Tráfego Orgânico / Site
    if any(o in source for o in ("organico", "organic", "site", "seo")) or any(o in origem_text for o in ("organico", "site")):
        return "Tráfego Orgânico / Site Univet"

    if origem_dims:
        return origem_dims[0]

    return "Campanha de Marketing"


def _hash_match_name(norm_name: str) -> str | None:
    if len(norm_name) < 3:
        return None
    return hashlib.sha256(norm_name.encode("utf-8")).hexdigest()[:16]


def index_kommo_leads(
    leads: list[dict[str, Any]],
    extra_contacts: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Cria índices em memória para busca O(1) de leads por documento, telefone, e-mail e Nome + UF."""
    by_doc: dict[str, dict[str, Any]] = {}
    by_phone: dict[str, dict[str, Any]] = {}
    by_email: dict[str, dict[str, Any]] = {}
    by_name_uf: dict[tuple[str, str], list[dict[str, Any]]] = {}

    for l in leads:
        lid = l.get("id")
        if not lid or is_internal_lead(l, extra_contacts=extra_contacts):
            continue

        for doc in l.get("documents") or []:
            clean = clean_document_digits(doc)
            if clean and clean not in by_doc:
                by_doc[clean] = l

        for phone in l.get("phones") or []:
            for key in normalize_phone_match_keys(phone):
                if key not in by_phone:
                    by_phone[key] = l

        for email in l.get("emails") or []:
            norm_em = normalize_email_address(email)
            if norm_em and norm_em not in by_email:
                by_email[norm_em] = l

        dims = l.get("dims") or {}
        ufs = dims.get("uf") or []
        for uf in ufs:
            uf_upper = uf.strip().upper()

            lead_name = normalize_client_name(l.get("name") or l.get("client_name"))
            if lead_name:
                by_name_uf.setdefault((lead_name, uf_upper), []).append(l)
            for nh in l.get("name_hashes") or []:
                by_name_uf.setdefault((nh, uf_upper), []).append(l)

    return {
        "by_doc": by_doc,
        "by_phone": by_phone,
        "by_email": by_email,
        "by_name_uf": by_name_uf,
    }


def reconcile_order_with_kommo(
    client: dict[str, Any],
    indices: dict[str, Any],
    order_ts: float | None,
    assigned_lead_ids: set[int] | None = None,
    order_val: float = 0.0,
    vendedor_nome: str = "",
) -> tuple[str, int | None, str, str]:
    """Executa a cascata de conciliação determinística entre o cliente do ERP e os leads do Kommo.

    Tiers:
    1. Documento exato (CPF ou CNPJ)
    2. Telefone / Celular / WhatsApp normalizado (E.164 e equivalência 8/9 dígitos)
    3. E-mail exato
    4. Nome + UF (mesmo cliente em estado coincidente)
    Fallback: Venda Direta ERP
    """
    by_doc = indices["by_doc"]
    by_phone = indices["by_phone"]
    by_email = indices["by_email"]
    by_name_uf = indices["by_name_uf"]
    assigned = assigned_lead_ids or set()

    cli_cpf = clean_document_digits(client.get("cpf"))
    cli_cnpj = clean_document_digits(client.get("cnpj"))
    cli_tel = client.get("telefone")
    cli_email = normalize_email_address(client.get("email"))
    cli_nome = normalize_client_name(client.get("nome") or client.get("razaoSocial"))
    cli_uf = (client.get("uf") or "").strip().upper()
    order_vendor_key = canonical_nomus_vendor_for_label(vendedor_nome)

    def _lead_matches_order_vendor(lead: dict[str, Any]) -> bool:
        if not order_vendor_key:
            return False
        rep_vals = (lead.get("dims") or {}).get("representante") or []
        return any(canonical_nomus_vendor_for_label(rv) == order_vendor_key for rv in rep_vals)

    # Tier 1: Match por Documento
    if cli_cpf and cli_cpf in by_doc:
        matched = by_doc[cli_cpf]
        return "conciliado", matched["id"], resolve_marketing_channel_from_lead(matched), "cpf_cnpj"
    if cli_cnpj and cli_cnpj in by_doc:
        matched = by_doc[cli_cnpj]
        return "conciliado", matched["id"], resolve_marketing_channel_from_lead(matched), "cpf_cnpj"

    # Tier 2: Match por Telefone
    if cli_tel:
        for k in normalize_phone_match_keys(cli_tel):
            if k in by_phone:
                matched = by_phone[k]
                return "conciliado", matched["id"], resolve_marketing_channel_from_lead(matched), "telefone"

    # Tier 3: Match por E-mail
    if cli_email and cli_email in by_email:
        matched = by_email[cli_email]
        return "conciliado", matched["id"], resolve_marketing_channel_from_lead(matched), "email"

    # Tier 4: Match por Nome / Razão Social e UF (suporta nome em claro ou hash SHA-256)
    if cli_uf:
        name_candidates = list(dict.fromkeys([
            normalize_client_name(client.get("nome")),
            normalize_client_name(client.get("razaoSocial")),
        ]))
        for cname in [c for c in name_candidates if c]:
            lookup_keys = [cname]
            chash = _hash_match_name(cname)
            if chash:
                lookup_keys.append(chash)
            for lkey in lookup_keys:
                if (lkey, cli_uf) in by_name_uf:
                    candidates = [l for l in by_name_uf[(lkey, cli_uf)] if l.get("id") not in assigned]
                    if candidates:
                        matched = next((c for c in candidates if _lead_matches_order_vendor(c)), candidates[0])
                        return "conciliado", matched["id"], resolve_marketing_channel_from_lead(matched), "nome_territorio"

    # Venda Direta / Balcão ERP sem cruzamento com o CRM
    return "direto_erp", None, "Venda Direta / Representante", "direto_erp"


def _infer_territory(name: str) -> str:
    norm = name.lower()
    for key, territory in _REPRESENTANTE_TERRITORIOS.items():
        if key in norm:
            return territory
    return "Território Nacional / Matriz"


def compute_nomus_analytics(
    days: int = 0,
    leads: list[dict[str, Any]] | None = None,
    exclude_safety: bool = True,
    extra_contacts: list[dict[str, str]] | None = None,
    segment: str = "todos",
    since_ts: float | None = None,
) -> dict[str, Any]:
    """Calcula faturamento, pedidos e triangulação com o Kommo CRM.

    Por padrão (exclude_safety=True), exclui representantes e pedidos da linha
    Safety (Victor e Ariel), isolando a performance de Loupes.
    """
    from bioma_api.kommo_insights import _lead_matches_segment

    data = get_cached_nomus_data()
    pedidos = data["pedidos"]
    reps_map = {r.get("id"): r.get("nome") for r in data["representantes"] if r.get("id")}
    for v in data["vendedores"]:
        if v.get("id") and v.get("id") not in reps_map:
            reps_map[v["id"]] = v.get("nome")

    now = time.time()
    cutoff_ts = since_ts if since_ts is not None else ((now - days * 86400) if days > 0 else 0.0)
    previous_cutoff = (cutoff_ts - days * 86400) if (since_ts is None and days > 0) else 0.0

    filtered_pedidos = []
    previous_faturamento_total: float | None = 0.0 if (since_ts is None and days > 0) else None
    previous_pedidos_count: int | None = 0 if (since_ts is None and days > 0) else None

    for p in pedidos:
        if exclude_safety:
            vid = p.get("idPessoaVendedor")
            vendedor_nome = reps_map.get(vid, "")
            if is_safety_representative(vid, vendedor_nome):
                continue

        # Usa data de emissão ou data de criação
        emissao_ts = _parse_nomus_timestamp(p.get("dataEmissao")) or _parse_nomus_timestamp(p.get("dataCriacao"))
        if emissao_ts is not None and emissao_ts < cutoff_ts:
            if since_ts is None and days > 0 and emissao_ts >= previous_cutoff and segment == "todos":
                previous_faturamento_total = (previous_faturamento_total or 0.0) + parse_ptbr_float(p.get("valorTotal"))
                previous_pedidos_count = (previous_pedidos_count or 0) + 1
            continue

        filtered_pedidos.append(p)

    clients_cache = data.get("clients_cache") or {}
    indices = index_kommo_leads(leads or [], extra_contacts=extra_contacts)
    leads_by_id = {lead.get("id"): lead for lead in (leads or []) if lead.get("id") is not None}
    assigned_lead_ids: set[int] = set()

    reconciled_records = []
    for p in filtered_pedidos:
        valor = parse_ptbr_float(p.get("valorTotal"))
        cid = p.get("idPessoaCliente")
        cli = clients_cache.get(cid) or {}
        cli_nome = cli.get("nome") or (f"Clínica / Dr. #{cid}" if cid else "Cliente Avulso")
        cli_uf = (cli.get("uf") or "").strip().upper() or "SP"
        vid = p.get("idPessoaVendedor")
        vendedor_nome = reps_map.get(vid, f"Consultor {vid}" if vid else "Venda Direta / Matriz")
        territorio = _infer_territory(vendedor_nome)
        emissao_ts = _parse_nomus_timestamp(p.get("dataEmissao")) or _parse_nomus_timestamp(p.get("dataCriacao"))

        status_tri, matched_lead_id, origem, match_method = reconcile_order_with_kommo(
            client=cli,
            indices=indices,
            order_ts=emissao_ts,
            assigned_lead_ids=assigned_lead_ids,
            order_val=valor,
            vendedor_nome=vendedor_nome,
        )
        if status_tri == "conciliado" and matched_lead_id:
            assigned_lead_ids.add(matched_lead_id)

        if segment in ("odonto", "medicina"):
            matched_lead = leads_by_id.get(matched_lead_id) if matched_lead_id is not None else None
            if not matched_lead or not _lead_matches_segment(matched_lead, segment):
                continue

        reconciled_records.append(
            (p, emissao_ts, valor, cli_nome, cli_uf, vendedor_nome, territorio, status_tri, matched_lead_id, origem, match_method)
        )

    faturamento_total = 0.0
    rep_faturamento: Counter[str] = Counter()
    rep_pedidos: Counter[str] = Counter()
    rep_conciliated_pedidos: Counter[str] = Counter()
    rep_conciliated_faturamento: Counter[str] = Counter()
    rep_direct_pedidos: Counter[str] = Counter()
    product_counts: Counter[str] = Counter()
    product_values: Counter[str] = Counter()
    orders_by_uf: dict[str, dict[str, float | int]] = {}
    orders_by_vendor: dict[str, dict[str, float | int]] = {}

    audited_orders = []
    conciliated_orders_count = 0
    conciliated_revenue = 0.0
    direct_orders_count = 0
    direct_revenue = 0.0
    marketing_revenue = 0.0
    order_points: list[dict[str, Any]] = []

    products_cache = data.get("products_cache") or {}

    def _item_label(it: dict[str, Any]) -> str:
        obs = (it.get("observacoes") or "").strip()
        if obs:
            return obs
        pid = it.get("idProduto")
        if pid is not None:
            cached_name = products_cache.get(int(pid)) or products_cache.get(pid)
            if cached_name:
                return cached_name
        return f"Produto #{it.get('idProduto', it.get('item', 'Item'))}"

    for idx, rec in enumerate(reconciled_records):
        p, emissao_ts, valor, cli_nome, cli_uf, vendedor_nome, territorio, status_tri, matched_lead_id, origem, match_method = rec
        faturamento_total += valor

        rep_display = vendedor_nome
        rep_faturamento[rep_display] += valor
        rep_pedidos[rep_display] += 1

        uf_entry = orders_by_uf.setdefault(cli_uf, {"orders": 0, "revenue": 0.0})
        uf_entry["orders"] += 1
        uf_entry["revenue"] += valor

        vend_entry = orders_by_vendor.setdefault(rep_display, {"orders": 0, "revenue": 0.0})
        vend_entry["orders"] += 1
        vend_entry["revenue"] += valor

        # Separa itens físicos Loupes do item fiscal 287 (Serviço de Personalização Óptica)
        # e expurga itens de Safety/OP Laser. O valor fiscal do serviço é rateado sobre os itens físicos
        # do mesmo pedido para que as lupas reais apareçam com receita fiel no ranking.
        physical_items: list[tuple[str, int, float]] = []
        fiscal_service_total = 0.0
        fiscal_service_qty = 0
        for it in p.get("itensPedido") or []:
            raw_label = _item_label(it)
            qty = max(int(float(it.get("quantidade") or 1)), 1)
            line_val = parse_ptbr_float(it.get("valorUnitario")) * float(it.get("quantidade") or 1)
            if _is_fiscal_service_item(it.get("idProduto"), raw_label):
                fiscal_service_total += line_val
                fiscal_service_qty += qty
                continue
            if exclude_safety and _is_safety_or_laser_product(raw_label):
                continue
            canonical = _canonical_loupes_product_label(raw_label)
            physical_items.append((canonical, qty, line_val))

        if physical_items:
            # Preferência de rateio fiscal para lupas; se houver item ainda sem descrição no pedido com 287,
            # trata como Lupa Cirúrgica Personalizada para não exibir "Produto #XXXX" no ranking executivo.
            if fiscal_service_total > 0:
                physical_items = [
                    ("Lupa Cirúrgica (Outros modelos)" if lbl.startswith("Produto #") else lbl, q, v)
                    for lbl, q, v in physical_items
                ]
            loupe_indices = [i for i, (lbl, _q, _v) in enumerate(physical_items) if lbl.startswith("Lupa")]
            target_indices = loupe_indices if loupe_indices else list(range(len(physical_items)))
            target_weight_sum = sum(physical_items[i][2] for i in target_indices)
            target_qty_sum = sum(physical_items[i][1] for i in target_indices) or 1
            for i, (canonical, qty, line_val) in enumerate(physical_items):
                allocated = 0.0
                if fiscal_service_total > 0 and i in target_indices:
                    share = (line_val / target_weight_sum) if target_weight_sum > 0 else (qty / target_qty_sum)
                    allocated = fiscal_service_total * share
                product_counts[canonical] += qty
                product_values[canonical] += line_val + allocated
        elif fiscal_service_total > 0:
            product_counts["Lupa Cirúrgica Personalizada"] += max(fiscal_service_qty, 1)
            product_values["Lupa Cirúrgica Personalizada"] += fiscal_service_total

        if status_tri == "conciliado":
            conciliated_orders_count += 1
            conciliated_revenue += valor
            rep_conciliated_pedidos[rep_display] += 1
            rep_conciliated_faturamento[rep_display] += valor
            if "Ads" in origem:
                marketing_revenue += valor
        else:
            direct_orders_count += 1
            direct_revenue += valor
            rep_direct_pedidos[rep_display] += 1

        order_points.append({"ts": emissao_ts, "valor": valor, "conciliated": status_tri == "conciliado", "lead_id": matched_lead_id, "origem": origem})

        produtos_list = [lbl for lbl, _q, _v in physical_items]
        if not produtos_list:
            produtos_list = ["Lupa Cirúrgica Personalizada"]

        emissao_str = p.get("dataEmissao") or p.get("dataCriacao") or ""
        if " " in emissao_str:
            emissao_str = emissao_str.split(" ")[0]

        matched_lead = leads_by_id.get(matched_lead_id) if matched_lead_id is not None else None
        audited_orders.append({
            "codigo_pedido": p.get("codigoPedido") or f"PD {p.get('id')}",
            "data_emissao": emissao_str,
            "valor": valor,
            "cliente_nome": cli_nome,
            "cliente_uf": cli_uf,
            "vendedor_nome": vendedor_nome,
            "territorio": territorio,
            "lead_id": matched_lead_id,
            "lead_status_id": matched_lead.get("status_id") if matched_lead else None,
            "lead_price": float(matched_lead.get("price")) if matched_lead and matched_lead.get("price") is not None else None,
            "origem_canal": origem,
            "status_triangulacao": status_tri,
            "produtos": produtos_list[:3],
            "match_method": match_method,
        })

    pedidos_count = len(reconciled_records)
    ticket_medio = (faturamento_total / pedidos_count) if pedidos_count > 0 else 0.0

    reps_summary = [
        {
            "label": rep_name,
            "territorio": _infer_territory(rep_name),
            "faturamento": rep_faturamento[rep_name],
            "pedidos": rep_pedidos[rep_name],
            "share": (rep_faturamento[rep_name] / faturamento_total) if faturamento_total > 0 else 0.0,
            "conciliated_pedidos": rep_conciliated_pedidos[rep_name],
            "conciliated_faturamento": rep_conciliated_faturamento[rep_name],
            "direct_pedidos": rep_direct_pedidos[rep_name],
        }
        for rep_name, _ in rep_faturamento.most_common()
    ]

    top_products = [
        {
            "label": prod_name,
            "quantidade": product_counts[prod_name],
            "valor_estimado": product_values[prod_name],
        }
        for prod_name, _ in product_counts.most_common(8)
    ]

    conciliated_pct = (conciliated_orders_count / pedidos_count) if pedidos_count > 0 else 0.0

    triangulation_stats = {
        "conciliated_orders_count": conciliated_orders_count,
        "conciliated_revenue": conciliated_revenue,
        "direct_orders_count": direct_orders_count,
        "direct_revenue": direct_revenue,
        "marketing_attributed_revenue": marketing_revenue,
        "conciliated_pct": conciliated_pct,
    }

    return {
        "configured": True,
        "faturamento_total": faturamento_total,
        "pedidos_count": pedidos_count,
        "ticket_medio": ticket_medio,
        "previous_faturamento_total": round(previous_faturamento_total, 2) if previous_faturamento_total is not None else None,
        "previous_pedidos_count": previous_pedidos_count,
        "representantes_count": len(reps_summary),
        "reps": reps_summary,
        "top_products": top_products,
        "orders_by_uf": orders_by_uf,
        "orders_by_vendor": orders_by_vendor,
        "triangulation": triangulation_stats,
        "audited_orders": audited_orders,
        "_order_points": order_points,
    }
