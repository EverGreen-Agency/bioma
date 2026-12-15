"""Leitura analítica do Kommo: do lead bruto da API ao painel de dados reais.

Tudo aqui é função pura (sem banco, sem rede) para ser testável: o serviço
`kommo_crm` busca os leads, compacta com `compact_lead` e guarda; o painel é
montado por `build_dashboard` a cada leitura, para qualquer período.

`compact_lead` descarta de propósito todo dado pessoal. O snapshot guarda só o
que o painel agrega: datas, etapa, valor e campos de classificação.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from bioma_api.univet_internal_contacts import is_internal_lead

WON_STATUS_ID = 142
LOST_STATUS_ID = 143

# (chave, rótulo no painel, nomes aceitos do campo personalizado no Kommo).
# O casamento é por nome normalizado porque o id do campo muda de conta para conta.
DIMENSIONS: list[tuple[str, str, tuple[str, ...]]] = [
    ("origem", "Origem do lead", ("origem do lead", "origem")),
    ("segmento", "Segmento", ("segmento",)),
    ("produto", "Produto de interesse", ("produto de interesse", "produto")),
    ("solicitacao", "Solicitação inicial", ("solicitacao inicial",)),
    ("tipo_atendimento", "Tipo de atendimento", ("tipo de atendimento",)),
    ("tipo_comprador", "Tipo de comprador", ("tipo de comprador",)),
    ("uf", "Estado (UF)", ("uf", "estado")),
    ("representante", "Região ou representante", ("regiao/representante indicado", "representante")),
    ("status_representante", "Status do representante", ("status representante",)),
    ("motivo_perda", "Motivo de perda", ("motivo de perda",)),
]

_VISIT_FIELDS = ("data da visita/agendamento", "data da visita")
_UTM_FIELDS = {"utm_source": "source", "utm_medium": "medium", "utm_campaign": "campaign"}
# Campos do grupo "Estatística" que identificam o anúncio/clique (preenchidos pelo Kommo
# no Click-to-WhatsApp da Meta, pelo formulário do site ou pela atribuição do Bioma).
_AD_CODES = {
    "META_AD_ID": "meta_ad_id",
    "META_CAMPAIGN_ID": "meta_campaign_id",
    "META_ADSET_ID": "meta_adset_id",
    "META_CREATIVE_ID": "meta_creative_id",
    "META_SOURCE": "meta_source",
    "GCLID": "gclid",
    "GBRAID": "gbraid",
    "WBRAID": "wbraid",
    "FBCLID": "fbclid",
    "_FBC": "fbc",
}
_UTM_CODES = {
    "UTM_SOURCE": "source",
    "UTM_MEDIUM": "medium",
    "UTM_CAMPAIGN": "campaign",
    "UTM_CONTENT": "content",
    "UTM_TERM": "term",
}
_TIMELINE_BUCKETS = 12
# Lead em aberto sem nenhuma atualização há mais que isso conta como parado.
STALE_AFTER_DAYS = 7


def normalize(text: str | None) -> str:
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).strip().lower()


_FIELD_TO_DIMENSION = {name: key for key, _label, names in DIMENSIONS for name in names}


def _normalize_match_name(text: Any) -> str:
    if not text or not isinstance(text, str):
        return ""
    clean = normalize(text)
    clean = re.sub(r"\b(dr|dra|doutor|doutora|clinica|instituto|odonto|odontologia|sa|ltda|me|eireli|epp|ss)\b\.?", "", clean)
    return " ".join(clean.split())


def _hash_match_name(text: Any) -> str | None:
    norm = _normalize_match_name(text)
    if len(norm) < 3:
        return None
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def _collect_contact_fields(
    entries: list[dict[str, Any]],
    phones: list[str],
    emails: list[str],
    documents: list[str],
    match_names: list[str],
) -> None:
    for entry in entries or []:
        name = normalize(entry.get("field_name"))
        code = str(entry.get("field_code") or "").upper()
        values = [str(v.get("value")).strip() for v in entry.get("values") or [] if v.get("value") not in (None, "")]
        if not values:
            continue
        if code == "PHONE" or name in ("telefone", "whatsapp", "celular", "phone", "contato"):
            for v in values:
                digits = re.sub(r"\D", "", v)
                if len(digits) >= 8:
                    phones.append(digits)
        elif code == "EMAIL" or name in ("email", "e-mail"):
            for v in values:
                clean_email = v.strip().lower()
                if "@" in clean_email:
                    emails.append(clean_email)
        elif code in ("CPF", "CNPJ") or any(tok in name for tok in ("cpf", "cnpj", "documento")):
            for v in values:
                digits = re.sub(r"\D", "", v)
                if len(digits) in (11, 14):
                    documents.append(digits)
        elif any(tok in name for tok in ("razao social", "nome fantasia", "nome empresarial", "empresa")):
            for v in values:
                hashed = _hash_match_name(v)
                if hashed:
                    match_names.append(hashed)


def compact_lead(lead: dict[str, Any]) -> dict[str, Any]:
    """Reduz um lead da API v4 ao que o painel agrega e chaves para conciliação ERP."""
    dims: dict[str, list[str]] = {}
    utm: dict[str, str] = {}
    ads: dict[str, str] = {}
    phones: list[str] = []
    emails: list[str] = []
    documents: list[str] = []
    name_hashes: list[str] = []
    has_visit = False

    lead_name_hash = _hash_match_name(lead.get("name"))
    if lead_name_hash:
        name_hashes.append(lead_name_hash)

    for entry in lead.get("custom_fields_values") or []:
        name = normalize(entry.get("field_name"))
        code = str(entry.get("field_code") or "").upper()
        values = [str(v.get("value")).strip() for v in entry.get("values") or [] if v.get("value") not in (None, "")]
        if not values:
            continue
        if name in _FIELD_TO_DIMENSION:
            dims.setdefault(_FIELD_TO_DIMENSION[name], []).extend(values)
        elif name in _VISIT_FIELDS:
            has_visit = True
        elif code in _AD_CODES:
            ads[_AD_CODES[code]] = values[0]
        elif code in _UTM_CODES:
            utm[_UTM_CODES[code]] = values[0]
        elif name in _UTM_FIELDS:
            utm[_UTM_FIELDS[name]] = values[0]
        else:
            _collect_contact_fields([entry], phones, emails, documents, name_hashes)

    embedded = lead.get("_embedded") or {}
    tags = [
        str(t.get("name")).strip()
        for t in (embedded.get("tags") or [])
        if isinstance(t, dict) and t.get("name")
    ]

    # Extrai telefone, e-mail, documento, tags e hash de nome dos contatos e empresas embutidos.
    for entity in [*(embedded.get("contacts") or []), *(embedded.get("companies") or [])]:
        if not isinstance(entity, dict):
            continue
        ent_hash = _hash_match_name(entity.get("name"))
        if ent_hash:
            name_hashes.append(ent_hash)
        _collect_contact_fields(entity.get("custom_fields_values") or [], phones, emails, documents, name_hashes)
        ent_tags = (entity.get("_embedded") or {}).get("tags") or entity.get("tags") or []
        for t in ent_tags:
            if isinstance(t, dict) and t.get("name"):
                tags.append(str(t["name"]).strip())

    loss_reasons = embedded.get("loss_reason") or []
    return {
        "id": lead.get("id"),
        "created_at": lead.get("created_at") or 0,
        "updated_at": lead.get("updated_at") or 0,
        "closed_at": lead.get("closed_at") or None,
        "pipeline_id": lead.get("pipeline_id"),
        "status_id": lead.get("status_id"),
        "price": lead.get("price") or 0,
        "loss_reason": (loss_reasons[0].get("name") if loss_reasons else None),
        "tags": list(dict.fromkeys(tags)),
        "dims": dims,
        "has_visit": has_visit,
        "utm": utm,
        "ads": ads,
        "phones": list(dict.fromkeys(phones)),
        "emails": list(dict.fromkeys(emails)),
        "documents": list(dict.fromkeys(documents)),
        "name_hashes": list(dict.fromkeys(name_hashes)),
    }


def compact_pipelines(pipelines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for pipeline in pipelines:
        statuses = (pipeline.get("_embedded") or {}).get("statuses") or []
        result.append(
            {
                "id": pipeline.get("id"),
                "name": pipeline.get("name") or "Funil",
                "is_main": bool(pipeline.get("is_main")),
                "statuses": [
                    {"id": s.get("id"), "name": s.get("name") or "", "sort": s.get("sort") or 0}
                    for s in sorted(statuses, key=lambda item: item.get("sort") or 0)
                ],
            }
        )
    return result


_POST_SALE_TOKENS = ("pos-venda", "pos venda", "reparo", "manutencao", "garantia", "pecas", "acessorio")
_POST_SALE_STAGE_TOKENS = ("pos-venda", "pos venda", "posvenda", "manutencao", "reparo")


def extract_post_sale_stage_ids(pipelines: list[dict[str, Any]]) -> set[int]:
    """Identifica IDs de etapas que representam pós-venda/manutenção/reparo."""
    ids: set[int] = set()
    for pipeline in pipelines:
        statuses = pipeline.get("statuses") or pipeline.get("stages") or []
        for st in statuses:
            if st.get("id") is not None and any(tok in normalize(st.get("name")) for tok in _POST_SALE_STAGE_TOKENS):
                ids.add(int(st["id"]))
    return ids


def is_post_sale_lead(lead: dict[str, Any], post_sale_stage_ids: set[int]) -> bool:
    """Retorna True se o contato pertence a pós-venda, reparo ou manutenção."""
    if lead.get("status_id") in post_sale_stage_ids:
        return True
    dims = lead.get("dims") or {}
    atendimento_vals = [normalize(v) for v in (dims.get("tipo_atendimento") or [])]
    if any(any(tok in val for tok in _POST_SALE_TOKENS) for val in atendimento_vals):
        return True
    solicitacao_vals = [normalize(v) for v in (dims.get("solicitacao") or [])]
    return any(any(tok in val for tok in ("pos-venda", "pos venda", "reparo", "manutencao", "garantia")) for val in solicitacao_vals)


def _stage_kind(status_id: Any) -> str:
    if status_id == WON_STATUS_ID:
        return "won"
    if status_id == LOST_STATUS_ID:
        return "lost"
    return "open"


def _ranked(counter: Counter, total: int) -> list[dict[str, Any]]:
    return [
        {"label": label, "count": count, "share": (count / total if total else 0.0)}
        for label, count in counter.most_common()
    ]


def _day_label(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%d/%m")


def _lead_matches_segment(lead: dict[str, Any], segment: str) -> bool:
    if not segment or segment == "todos":
        return True
    vals = [normalize(v) for v in (lead.get("dims") or {}).get("segmento") or []]
    if not vals:
        return False
    is_odonto = any(
        any(tok in val for tok in ("odonto", "dent", "endo", "perio", "implanto", "bucomaxilo", "ortodon", "protese"))
        for val in vals
    )
    if segment == "odonto":
        return is_odonto
    if segment == "medicina":
        return (
            not is_odonto
            and any(
                any(tok in val for tok in ("medic", "cirurg", "oftalm", "plast", "neuro", "cardio", "veterin", "otorrino", "urolog", "dermat"))
                for val in vals
            )
        )
    return True


def build_dashboard(
    leads: list[dict[str, Any]],
    pipelines: list[dict[str, Any]],
    days: int,
    now_ts: float,
    extra_contacts: list[dict[str, str]] | None = None,
    segment: str = "todos",
    since_ts: float | None = None,
) -> dict[str, Any]:
    """Monta o painel para os leads criados nos últimos `days` dias (ou desde `since_ts`)."""
    all_external = [lead for lead in leads if not is_internal_lead(lead, extra_contacts=extra_contacts)]
    excluded_internal_count = len(leads) - len(all_external)
    external_leads = [lead for lead in all_external if _lead_matches_segment(lead, segment)]
    if since_ts is not None:
        window_start = since_ts
        previous_start = 0.0
    else:
        window_start = now_ts - days * 86400 if days > 0 else 0
        previous_start = window_start - days * 86400 if days > 0 else 0
    scoped = [lead for lead in external_leads if lead["created_at"] >= window_start]
    previous = (
        [lead for lead in external_leads if previous_start <= lead["created_at"] < window_start]
        if since_ts is None and days > 0
        else []
    )
    total = len(scoped)

    won = [lead for lead in scoped if lead["status_id"] == WON_STATUS_ID]
    lost = [lead for lead in scoped if lead["status_id"] == LOST_STATUS_ID]

    # Funis: etapa em que cada lead do recorte está AGORA (foto atual, não histórico de passagem).
    stage_counts = Counter((lead["pipeline_id"], lead["status_id"]) for lead in scoped)
    visit_stage_ids = {
        status["id"]
        for pipeline in pipelines
        for status in pipeline["statuses"]
        if "visita" in normalize(status.get("name"))
    }
    post_sale_stage_ids = extract_post_sale_stage_ids(pipelines)
    pipeline_rows = []
    for pipeline in pipelines:
        stages = [
            {
                "id": status["id"],
                "name": status["name"],
                "kind": _stage_kind(status["id"]),
                "count": stage_counts.get((pipeline["id"], status["id"]), 0),
            }
            for status in pipeline["statuses"]
        ]
        pipeline_total = sum(stage["count"] for stage in stages)
        if pipeline_total or pipeline.get("is_main"):
            pipeline_rows.append(
                {"id": pipeline["id"], "name": pipeline["name"], "leads": pipeline_total, "stages": stages}
            )
    pipeline_rows.sort(key=lambda row: -row["leads"])

    # Linha do tempo em intervalos iguais, do início do recorte até agora.
    timeline: list[dict[str, Any]] = []
    if scoped:
        start = window_start if (since_ts is not None or days > 0) else min(lead["created_at"] for lead in scoped)
        span = max(now_ts - start, 86400.0)
        size = span / _TIMELINE_BUCKETS
        counts = [0] * _TIMELINE_BUCKETS
        for lead in scoped:
            index = min(_TIMELINE_BUCKETS - 1, int((lead["created_at"] - start) / size))
            counts[index] += 1
        timeline = [
            {
                "label": _day_label(start + i * size),
                "range_label": f"{_day_label(start + i * size)} a {_day_label(start + (i + 1) * size - 1)}",
                "leads": counts[i],
                "start_ts": int(start + i * size),
                "end_ts": int(start + (i + 1) * size),
            }
            for i in range(_TIMELINE_BUCKETS)
        ]

    dimensions = []
    quality = []
    for key, label, _names in DIMENSIONS:
        counter: Counter = Counter()
        filled = 0
        for lead in scoped:
            values = lead["dims"].get(key) or []
            if values:
                filled += 1
                counter.update(values)
        dimensions.append({"key": key, "label": label, "filled": filled, "total": total, "items": _ranked(counter, filled)})
        quality.append({"key": key, "label": label, "filled": filled, "total": total})

    # Reunião 11/12: separa demanda de Venda Nova (sem distorção de reparo/pós-venda em fotóforos)
    # e classifica entrada de contatos em horário comercial vs. fora do expediente (BRT UTC-3).
    brt_tz = timezone(timedelta(hours=-3))
    new_sale_product_counter: Counter = Counter()
    new_sale_product_filled = 0
    schedule_counter: Counter = Counter()
    schedule_filled = 0
    post_sale_contacts_count = 0

    for lead in scoped:
        if is_post_sale_lead(lead, post_sale_stage_ids):
            post_sale_contacts_count += 1
        else:
            prod_vals = [
                v
                for v in (lead["dims"].get("produto") or [])
                if not any(tok in normalize(v) for tok in ("reparo", "manutencao", "garantia"))
            ]
            if prod_vals:
                new_sale_product_filled += 1
                new_sale_product_counter.update(prod_vals)

        ts = lead.get("created_at")
        if ts:
            dt_brt = datetime.fromtimestamp(float(ts), tz=brt_tz)
            schedule_filled += 1
            if dt_brt.weekday() >= 5:
                schedule_counter["Fim de semana"] += 1
            elif 8 <= dt_brt.hour < 18:
                schedule_counter["Horário comercial (Seg–Sex 8h–18h)"] += 1
            else:
                schedule_counter["Fora do expediente (Noite/Madrugada)"] += 1

    dimensions.append(
        {
            "key": "produto_venda_nova",
            "label": "Produto de interesse (Venda nova)",
            "filled": new_sale_product_filled,
            "total": max(0, total - post_sale_contacts_count),
            "items": _ranked(new_sale_product_counter, new_sale_product_filled),
        }
    )
    dimensions.append(
        {
            "key": "horario_atendimento",
            "label": "Horário de entrada do contato (BRT)",
            "filled": schedule_filled,
            "total": total,
            "items": _ranked(schedule_counter, schedule_filled),
        }
    )

    extra_quality = [
        ("valor", "Valor do negócio", sum(1 for lead in scoped if lead["price"] > 0)),
        ("utm", "UTM de origem (rastreamento)", sum(1 for lead in scoped if lead["utm"].get("source"))),
        ("visita", "Data de visita ou agendamento", sum(1 for lead in scoped if lead["has_visit"])),
    ]
    quality.extend({"key": key, "label": label, "filled": filled, "total": total} for key, label, filled in extra_quality)
    quality.sort(key=lambda row: -row["filled"])

    loss_counter = Counter(lead["loss_reason"] for lead in lost if lead["loss_reason"])
    utm_counter = Counter(lead["utm"]["campaign"] for lead in scoped if lead["utm"].get("campaign"))

    stale_cutoff = now_ts - STALE_AFTER_DAYS * 86400
    stale_ids = {
        lead["id"]
        for lead in scoped
        if _stage_kind(lead["status_id"]) == "open" and (lead["updated_at"] or lead["created_at"]) < stale_cutoff
    }

    # Representantes como aparecem no campo do Kommo, com os estados dos leads de cada um.
    # O território sai dos próprios leads; não há cadastro paralelo de representantes.
    rep_rows: dict[str, dict[str, Any]] = {}
    for lead in scoped:
        for rep in dict.fromkeys(lead["dims"].get("representante") or []):
            row = rep_rows.setdefault(
                rep, {"label": rep, "leads": 0, "open": 0, "won": 0, "lost": 0, "stale_open": 0, "won_value": 0.0, "ufs": Counter()}
            )
            kind = _stage_kind(lead["status_id"])
            row["leads"] += 1
            row[kind] += 1
            if kind == "won":
                row["won_value"] += float(lead["price"])
            if lead["id"] in stale_ids:
                row["stale_open"] += 1
            row["ufs"].update(list(dict.fromkeys(lead["dims"].get("uf") or [])))
    reps = [
        {**row, "ufs": [{"label": uf, "count": count} for uf, count in row["ufs"].most_common()]}
        for row in sorted(rep_rows.values(), key=lambda item: -item["leads"])
    ]

    cycle_days = [
        (lead["closed_at"] - lead["created_at"]) / 86400.0
        for lead in won
        if lead.get("closed_at") and lead.get("created_at") and lead["closed_at"] >= lead["created_at"]
    ]
    avg_cycle_days = round(sum(cycle_days) / len(cycle_days), 1) if cycle_days else None

    return {
        "period_days": days,
        "segment": segment,
        "totals": {
            "leads_all_time": len(external_leads),
            "leads": total,
            "leads_previous": len(previous) if (since_ts is None and days > 0) else None,
            "open": total - len(won) - len(lost),
            "won": len(won),
            "lost": len(lost),
            "won_value": float(sum(lead["price"] for lead in won)),
            "open_value": float(
                sum(lead["price"] for lead in scoped if _stage_kind(lead["status_id"]) == "open")
            ),
            "with_visit": sum(
                1
                for lead in scoped
                if lead["has_visit"]
                or lead["status_id"] in visit_stage_ids
                or any("visita" in normalize(v) for v in ((lead.get("dims") or {}).get("solicitacao") or []))
            ),
            "last_lead_at": max((lead["created_at"] for lead in external_leads), default=None),
            "last_activity_at": max((lead["updated_at"] for lead in external_leads), default=None),
            "stale_open": len(stale_ids),
            "without_rep": sum(1 for lead in scoped if not lead["dims"].get("representante")),
            "excluded_internal": excluded_internal_count,
            "avg_cycle_days": avg_cycle_days,
            "post_sale_contacts": post_sale_contacts_count,
            "commercial_leads": max(0, total - post_sale_contacts_count),
        },
        "stale_after_days": STALE_AFTER_DAYS,
        "reps": reps,
        "pipelines": pipeline_rows,
        "timeline": timeline,
        "dimensions": dimensions,
        "quality": quality,
        "loss_reasons": _ranked(loss_counter, sum(loss_counter.values())),
        "campaigns": _ranked(utm_counter, sum(utm_counter.values()))[:10],
    }
