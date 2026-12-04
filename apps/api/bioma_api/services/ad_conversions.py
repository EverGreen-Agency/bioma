"""Fila de conversões para devolver ao Google Ads e à Meta o que aconteceu no Kommo.

Quando um lead chega na etapa configurada como "qualificado" ou é ganho (venda), o Bioma
coloca na fila um evento por plataforma — só se aquele lead tiver o identificador de clique
da plataforma:

- **Google Ads**: `gclid` / `gbraid` / `wbraid` (site). O worker envia pela Data Manager API
  (conta de serviço do Bioma) e o painel exporta CSV de importação manual como alternativa.
- **Meta**: `fbc` / `fbclid` / `fbp` (lead que veio pelo site). Vai pela Conversions API como
  evento `website`. Lead de anúncio Click-to-WhatsApp NÃO entra: esse a CAPI nativa do Kommo
  já envia, e mandar pelos dois lados duplicaria a conversão.

O telefone vai só criptografado (SHA-256), no formato que cada plataforma exige.
Cada lead gera no máximo um evento por plataforma e tipo (`transaction_id` estável), então
reprocessar nunca duplica.
"""

from __future__ import annotations

import csv
import hashlib
import io
import logging
import time
from datetime import timezone
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from bioma_api import univet_internal_contacts
from bioma_api.db import connect
from bioma_api.repositories import kommo as kommo_repo
from bioma_api.repositories import kommo_tracking as tracking_repo

logger = logging.getLogger(__name__)

WON_STATUS_ID = 142  # etapa "Venda ganha" do Kommo (fixa em todos os funis)
EVENT_QUALIFIED = "qualified_lead"
EVENT_PURCHASE = "purchase"
META_EVENT_NAMES = {EVENT_QUALIFIED: "QualifiedLead", EVENT_PURCHASE: "Purchase"}
META_MAX_AGE_SECONDS = 7 * 24 * 3600  # a CAPI recusa evento com mais de 7 dias
GOOGLE_MAX_AGE_SECONDS = 90 * 24 * 3600  # janela de clique aceita pelo Google
SITE_URL = "https://www.univetloupes.com.br"


# --- Funções puras ------------------------------------------------------------------------


def normalize_phone_br(raw: str | None) -> str | None:
    """Telefone em dígitos com DDI 55 (sem +). None se não parecer telefone."""
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit()).lstrip("0")
    if len(digits) in (10, 11) and not digits.startswith("55"):
        digits = f"55{digits}"
    return digits if 12 <= len(digits) <= 13 else None


def hashed_user_data(phone: str | None) -> dict[str, str]:
    """Hashes no formato de cada plataforma: Google usa E.164 com '+', Meta só dígitos."""
    digits = normalize_phone_br(phone)
    if not digits:
        return {}
    return {
        "google_phone_sha256": hashlib.sha256(f"+{digits}".encode()).hexdigest(),
        "meta_ph_sha256": hashlib.sha256(digits.encode()).hexdigest(),
    }


def event_name_for_status(status_id: Any, qualified_status_ids: list[int]) -> str | None:
    try:
        sid = int(status_id)
    except (TypeError, ValueError):
        return None
    if sid == WON_STATUS_ID:
        return EVENT_PURCHASE
    if sid in {int(x) for x in qualified_status_ids or []}:
        return EVENT_QUALIFIED
    return None


def collect_click_ids(compact: dict[str, Any], touches: list[dict[str, Any]]) -> dict[str, str]:
    """Junta os identificadores de clique do lead (campos do Kommo) e do histórico de toques."""
    clicks: dict[str, str] = {}
    for touch in touches:  # do mais antigo para o mais recente: o último vence
        for key, value in (touch.get("click_ids") or {}).items():
            if value:
                clicks[key] = str(value)
    for key in ("gclid", "gbraid", "wbraid", "fbclid", "fbc"):
        value = (compact.get("ads") or {}).get(key)
        if value:
            clicks[key] = str(value)
    return clicks


def _fbc_from(clicks: dict[str, str], touches: list[dict[str, Any]]) -> str | None:
    if clicks.get("fbc"):
        return clicks["fbc"]
    if clicks.get("fbclid"):
        first_meta = next((t for t in touches if (t.get("click_ids") or {}).get("fbclid")), None)
        observed = (first_meta or {}).get("observed_at")
        ms = int(observed.timestamp() * 1000) if hasattr(observed, "timestamp") else int(time.time() * 1000)
        return f"fb.1.{ms}.{clicks['fbclid']}"
    return None


def build_events(
    compact: dict[str, Any],
    settings: dict[str, Any],
    touches: list[dict[str, Any]],
    session: dict[str, Any] | None,
    phone: str | None,
    event_time: float,
    now: float | None = None,
) -> list[dict[str, Any]]:
    """Eventos a enfileirar para um lead (vazio se não houver etapa ou identificador)."""
    now = now or time.time()
    event_name = event_name_for_status(compact.get("status_id"), settings.get("qualified_status_ids") or [])
    lead_id = compact.get("id")
    if not event_name or not lead_id:
        return []
    clicks = collect_click_ids(compact, touches)
    user_data = hashed_user_data(phone)
    value = float(compact.get("price") or 0) if event_name == EVENT_PURCHASE else None
    google_cfg = settings.get("google_conversions") or {}
    meta_cfg = settings.get("meta_conversions") or {}
    events: list[dict[str, Any]] = []

    google_ids = {k: clicks[k] for k in ("gclid", "gbraid", "wbraid") if clicks.get(k)}
    if google_cfg.get("enabled") and google_ids:
        age = now - event_time
        events.append(
            {
                "lead_id": int(lead_id),
                "platform": "google_ads",
                "event_name": event_name,
                "transaction_id": f"kommo-{lead_id}-{event_name}",
                "event_time": event_time,
                "value": value,
                "currency": "BRL",
                "click_ids": google_ids,
                "user_data": {k: v for k, v in user_data.items() if k.startswith("google_")},
                "context": {},
                "status": "pendente" if age <= GOOGLE_MAX_AGE_SECONDS else "expirado",
            }
        )

    is_ctwa = bool((compact.get("ads") or {}).get("meta_ad_id"))
    fbc = _fbc_from(clicks, touches)
    if meta_cfg.get("enabled") and not is_ctwa and (fbc or clicks.get("fbp")):
        age = now - event_time
        landing = (session or {}).get("landing_page") or "/"
        events.append(
            {
                "lead_id": int(lead_id),
                "platform": "meta_ads",
                "event_name": event_name,
                "transaction_id": f"kommo-{lead_id}-{event_name}",
                "event_time": event_time,
                "value": value,
                "currency": "BRL",
                "click_ids": {k: v for k, v in (("fbc", fbc), ("fbp", clicks.get("fbp"))) if v},
                "user_data": {k: v for k, v in user_data.items() if k.startswith("meta_")},
                "context": {
                    "event_source_url": f"{SITE_URL}{landing if landing.startswith('/') else '/' + landing}",
                    "client_user_agent": (session or {}).get("client_user_agent"),
                },
                "status": "pendente" if age <= META_MAX_AGE_SECONDS else "expirado",
            }
        )
    return events


def google_csv(rows: list[dict[str, Any]], conversion_names: dict[str, str]) -> str:
    """CSV de importação manual de conversões off-line (modelo "Google Click ID")."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    buffer.write("Parameters:TimeZone=America/Sao_Paulo\n")
    writer.writerow(
        ["Google Click ID", "Conversion Name", "Conversion Time", "Conversion Value", "Conversion Currency", "Order ID"]
    )
    for row in rows:
        gclid = (row.get("click_ids") or {}).get("gclid")
        name = conversion_names.get(row["event_name"])
        if not gclid or not name:
            continue
        event_time = row["event_time"]
        local = event_time.astimezone(_SAO_PAULO) if hasattr(event_time, "astimezone") else event_time
        writer.writerow(
            [
                gclid,
                name,
                local.strftime("%Y-%m-%d %H:%M:%S"),
                f"{float(row['value']):.2f}" if row.get("value") is not None else "",
                row.get("currency") or "BRL",
                row["transaction_id"],
            ]
        )
    return buffer.getvalue()


try:  # zoneinfo existe no Python 3.9+; tzdata vem no ambiente da API
    from zoneinfo import ZoneInfo

    _SAO_PAULO = ZoneInfo("America/Sao_Paulo")
except Exception:  # noqa: BLE001 - sem base de fusos, usa UTC-3 fixo (Brasil sem horário de verão)
    from datetime import timedelta

    _SAO_PAULO = timezone(timedelta(hours=-3))


# --- Banco / Kommo -----------------------------------------------------------------------


def _matched_session(conn, organization_id: UUID, lead_id: int) -> dict[str, Any] | None:
    return conn.execute(
        """
        select landing_page, client_user_agent, attribution, created_at
        from kommo_tracking_sessions
        where organization_id = %s and matched_lead_id = %s
        order by created_at desc limit 1
        """,
        (organization_id, lead_id),
    ).fetchone()


def _enqueue(conn, organization_id: UUID, events: list[dict[str, Any]]) -> int:
    return sum(1 for event in events if tracking_repo.enqueue_conversion(conn, organization_id, event))


def enqueue_for_live_lead(api, organization_id: UUID, lead: dict[str, Any], compact: dict[str, Any], settings: dict[str, Any]) -> int:
    """Webhook: o lead acabou de mudar; se está numa etapa de conversão, entra na fila."""
    if not event_name_for_status(compact.get("status_id"), settings.get("qualified_status_ids") or []):
        return 0
    google_on = (settings.get("google_conversions") or {}).get("enabled")
    meta_on = (settings.get("meta_conversions") or {}).get("enabled")
    if not (google_on or meta_on):
        return 0
    from bioma_api.services import kommo_portal

    phone, _tags, _contact = kommo_portal._contact_info(api, lead)
    lead_id = int(compact["id"])
    with connect() as conn:
        touches = tracking_repo.lead_touches(conn, organization_id, [lead_id]).get(lead_id, [])
        session = _matched_session(conn, organization_id, lead_id)
        events = build_events(compact, settings, touches, session, phone, time.time())
        return _enqueue(conn, organization_id, events)


def backfill(slug: str, days: int) -> dict[str, Any]:
    """Gera a fila a partir do histórico sincronizado (leads ganhos/qualificados no período)."""
    from bioma_api.services import kommo_portal

    since = time.time() - max(1, min(days, 90)) * 86400
    with connect() as conn:
        org = kommo_repo.find_organization_by_slug(conn, slug)
        if not org:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente não encontrado.")
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
        if not snapshot:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Sincronize os leads do Kommo antes.")
        settings = tracking_repo.get_settings(conn, org["id"])
        extra = kommo_portal._custom_internal_contacts_for_org(conn, org["id"])
        candidates = []
        for lead in snapshot.get("leads") or []:
            if univet_internal_contacts.is_internal_lead(lead, extra_contacts=extra):
                continue
            if not event_name_for_status(lead.get("status_id"), settings.get("qualified_status_ids") or []):
                continue
            when = float(lead.get("closed_at") or lead.get("updated_at") or 0)
            if when >= since:
                candidates.append((lead, when))
        touches = tracking_repo.lead_touches(conn, org["id"], [int(lead["id"]) for lead, _ in candidates])
        created = 0
        considered = 0
        for lead, when in candidates:
            lead_id = int(lead["id"])
            phone = (lead.get("phones") or [None])[0]
            events = build_events(
                lead, settings, touches.get(lead_id, []), _matched_session(conn, org["id"], lead_id), phone, when
            )
            considered += 1 if events else 0
            created += _enqueue(conn, org["id"], events)
    return {"candidates": len(candidates), "with_click_id": considered, "enqueued": created}


def export_google_csv(slug: str) -> str:
    with connect() as conn:
        org = kommo_repo.find_organization_by_slug(conn, slug)
        if not org:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente não encontrado.")
        settings = tracking_repo.get_settings(conn, org["id"])
        rows = tracking_repo.google_events_for_export(conn, org["id"])
    cfg = settings.get("google_conversions") or {}
    names = {
        EVENT_QUALIFIED: (cfg.get("qualified_name") or "").strip(),
        EVENT_PURCHASE: (cfg.get("purchase_name") or "").strip(),
    }
    if not any(names.values()):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Informe o nome exato das ações de conversão do Google Ads antes de exportar.",
        )
    return google_csv(rows, names)


def summary(conn, organization_id: UUID) -> dict[str, Any]:
    counters: dict[str, dict[str, int]] = {}
    for row in tracking_repo.conversion_counters(conn, organization_id):
        bucket = counters.setdefault(f"{row['platform']}:{row['event_name']}", {})
        bucket[row["status"]] = int(row["total"])
    recent = []
    for row in tracking_repo.recent_conversions(conn, organization_id, 60):
        item = dict(row)
        item["id"] = str(item["id"])
        item["value"] = float(item["value"]) if item.get("value") is not None else None
        for key in ("event_time", "sent_at", "created_at"):
            if item.get(key) is not None:
                item[key] = item[key].isoformat()
        item.pop("context", None)
        recent.append(item)
    return {"counters": counters, "recent": recent}
