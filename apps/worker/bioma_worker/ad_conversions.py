"""Envia ao Google Ads e à Meta as conversões que o Bioma enfileirou a partir do Kommo.

A fila (`ad_conversion_events`) é montada pela API: lead qualificado / venda, com os
identificadores de clique do lead e telefone já criptografado (SHA-256). Aqui só sai.

- Google Ads: Data Manager API (`events:ingest`), autenticada com a mesma conta de serviço
  que o worker usa para ler o Google Ads, no escopo `datamanager`. Destino = ação de
  conversão do tipo "importação de cliques". `transactionId` estável evita duplicar.
- Meta: Conversions API (`/{pixel}/events`) como evento `website`, com `event_id` = id da
  transação para deduplicar. A CAPI recusa evento com mais de 7 dias: esses viram `expirado`.

Falha de um lote marca os eventos com `erro` e o texto da plataforma; tenta de novo até 5 vezes.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import timezone
from typing import Any

import httpx

from bioma_worker.config import get_settings
from bioma_worker.crypto import decrypt_secret
from bioma_worker.db import connect
from bioma_worker.google_client import GoogleApiClient

DATAMANAGER_URL = "https://datamanager.googleapis.com/v1/events:ingest"
DATAMANAGER_SCOPE = ("https://www.googleapis.com/auth/datamanager",)
META_EVENT_NAMES = {"qualified_lead": "QualifiedLead", "purchase": "Purchase"}
META_MAX_AGE_SECONDS = 7 * 24 * 3600
MAX_ATTEMPTS = 5


def _rfc3339(dt) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def google_request_body(cfg: dict[str, Any], action_id: str, events: list[dict[str, Any]]) -> dict[str, Any]:
    customer = cfg["customer_id"]
    body_events = []
    for ev in events:
        item: dict[str, Any] = {
            "adIdentifiers": {k: v for k, v in (ev.get("click_ids") or {}).items() if k in ("gclid", "gbraid", "wbraid")},
            "eventTimestamp": _rfc3339(ev["event_time"]),
            "transactionId": ev["transaction_id"],
            "eventSource": "WEB",
            "currency": ev.get("currency") or "BRL",
        }
        if ev.get("value") is not None:
            item["conversionValue"] = float(ev["value"])
        phone_hash = (ev.get("user_data") or {}).get("google_phone_sha256")
        if phone_hash:
            item["userData"] = {"userIdentifiers": [{"phoneNumber": phone_hash}]}
        body_events.append(item)
    return {
        "destinations": [
            {
                "operatingAccount": {"accountType": "GOOGLE_ADS", "accountId": customer},
                "loginAccount": {"accountType": "GOOGLE_ADS", "accountId": cfg.get("login_customer_id") or customer},
                "productDestinationId": action_id,
            }
        ],
        "encoding": "HEX",
        "events": body_events,
    }


def meta_request_body(cfg: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
    data = []
    for ev in events:
        ctx = ev.get("context") or {}
        user_data: dict[str, Any] = {k: v for k, v in (ev.get("click_ids") or {}).items() if k in ("fbc", "fbp")}
        if (ev.get("user_data") or {}).get("meta_ph_sha256"):
            user_data["ph"] = [ev["user_data"]["meta_ph_sha256"]]
        if ctx.get("client_user_agent"):
            user_data["client_user_agent"] = ctx["client_user_agent"]
        item: dict[str, Any] = {
            "event_name": META_EVENT_NAMES.get(ev["event_name"], ev["event_name"]),
            "event_time": int(ev["event_time"].timestamp()),
            "event_id": ev["transaction_id"],
            # Sem navegador do clique a Meta não aceita "website"; vira evento do sistema (CRM).
            "action_source": "website" if ctx.get("client_user_agent") else "system_generated",
            "user_data": user_data,
            "custom_data": {"currency": ev.get("currency") or "BRL", "lead_event_source": "Kommo", "event_source": "crm"},
        }
        if item["action_source"] == "website" and ctx.get("event_source_url"):
            item["event_source_url"] = ctx["event_source_url"]
        if ev.get("value") is not None:
            item["custom_data"]["value"] = float(ev["value"])
        data.append(item)
    body: dict[str, Any] = {"data": data}
    if cfg.get("test_event_code"):
        body["test_event_code"] = cfg["test_event_code"]
    return body


def _mark(conn, ids: list[Any], status: str, error: str | None = None, response: dict | None = None, attempt: bool = True) -> None:
    conn.execute(
        """
        update ad_conversion_events
        set status = %s,
            last_error = %s,
            response = coalesce(%s::jsonb, response),
            attempts = attempts + %s,
            sent_at = case when %s = 'enviado' then now() else sent_at end,
            updated_at = now()
        where id = any(%s)
        """,
        (status, error, json.dumps(response) if response is not None else None, 1 if attempt else 0, status, ids),
    )


def _pending(conn, limit: int) -> list[dict[str, Any]]:
    return conn.execute(
        """
        select e.id, e.organization_id, e.lead_id, e.platform, e.event_name, e.transaction_id, e.event_time,
               e.value, e.currency, e.click_ids, e.user_data, e.context, e.attempts,
               s.google_conversions, s.meta_conversions, s.meta_capi_token_encrypted
        from ad_conversion_events e
        join kommo_tracking_settings s on s.organization_id = e.organization_id
        where e.status in ('pendente', 'erro') and e.attempts < %s
        order by e.created_at
        limit %s
        """,
        (MAX_ATTEMPTS, limit),
    ).fetchall()


def resolve_meta_token(encrypted_token: str | None, settings) -> tuple[str | None, str | None]:
    """Usa primeiro o token CAPI criptografado do cliente; cai para o da agência só se vazio."""
    if encrypted_token:
        if not settings.secret_encryption_key:
            return None, "SECRET_ENCRYPTION_KEY não configurada no worker para decifrar token CAPI do cliente."
        try:
            plain = decrypt_secret(encrypted_token, settings.secret_encryption_key)
            cleaned = (plain or "").strip()
            if cleaned:
                return cleaned, None
        except Exception as exc:  # noqa: BLE001 - falha explícita na fila
            return None, str(exc)[:300]
    fallback = (settings.meta_capi_access_token or settings.meta_ads_access_token or "").strip()
    return (fallback or None), None


def send_pending(limit: int = 300) -> dict[str, int]:
    settings = get_settings()
    stats = {"enviado": 0, "erro": 0, "expirado": 0, "aguardando_config": 0}
    with connect() as conn:
        rows = _pending(conn, limit)
    if not rows:
        return stats

    groups: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[(row["organization_id"], row["platform"], row["event_name"])].append(row)

    google_client = None
    for (_org, platform, event_name), events in groups.items():
        ids = [ev["id"] for ev in events]
        if platform == "google_ads":
            cfg = events[0].get("google_conversions") or {}
            action_id = cfg.get("qualified_action_id" if event_name == "qualified_lead" else "purchase_action_id")
            if not (cfg.get("enabled") and cfg.get("customer_id") and action_id):
                with connect() as conn:
                    _mark(conn, ids, "pendente", "Configure conta e ação de conversão do Google Ads no Bioma.", attempt=False)
                stats["aguardando_config"] += len(ids)
                continue
            try:
                google_client = google_client or GoogleApiClient(settings)
                result = google_client.request_json(
                    "POST", DATAMANAGER_URL, DATAMANAGER_SCOPE, json_body=google_request_body(cfg, action_id, events)
                )
                with connect() as conn:
                    _mark(conn, ids, "enviado", None, result)
                stats["enviado"] += len(ids)
            except Exception as exc:  # noqa: BLE001 - o motivo vai para o painel
                with connect() as conn:
                    _mark(conn, ids, "erro", str(exc)[:500])
                stats["erro"] += len(ids)
        elif platform == "meta_ads":
            cfg = events[0].get("meta_conversions") or {}
            token, token_error = resolve_meta_token(events[0].get("meta_capi_token_encrypted"), settings)
            if token_error:
                with connect() as conn:
                    _mark(conn, ids, "erro", token_error)
                stats["erro"] += len(ids)
                continue
            if not (cfg.get("enabled") and cfg.get("pixel_id") and token):
                with connect() as conn:
                    _mark(conn, ids, "pendente", "Configure pixel e token da Conversions API.", attempt=False)
                stats["aguardando_config"] += len(ids)
                continue
            fresh = [ev for ev in events if time.time() - ev["event_time"].timestamp() <= META_MAX_AGE_SECONDS]
            stale = [ev["id"] for ev in events if ev not in fresh]
            if stale:
                with connect() as conn:
                    _mark(conn, stale, "expirado", "A Meta só aceita eventos de até 7 dias.", attempt=False)
                stats["expirado"] += len(stale)
            if not fresh:
                continue
            fresh_ids = [ev["id"] for ev in fresh]
            url = f"https://graph.facebook.com/{settings.meta_ads_api_version}/{cfg['pixel_id']}/events"
            try:
                with httpx.Client(timeout=30) as client:
                    response = client.post(url, params={"access_token": token}, json=meta_request_body(cfg, fresh))
                if response.is_error:
                    raise RuntimeError(f"Meta CAPI {response.status_code}: {response.text[:400]}")
                with connect() as conn:
                    _mark(conn, fresh_ids, "enviado", None, response.json())
                stats["enviado"] += len(fresh_ids)
            except Exception as exc:  # noqa: BLE001 - o motivo vai para o painel
                with connect() as conn:
                    _mark(conn, fresh_ids, "erro", str(exc)[:500])
                stats["erro"] += len(fresh_ids)
    return stats
