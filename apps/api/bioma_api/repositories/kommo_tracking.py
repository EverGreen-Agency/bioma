"""Persistência da ponte de origem dos leads (sessões REF do site e atribuições no Kommo)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb


def insert_session(
    conn,
    organization_id: UUID,
    ref_code: str,
    attribution: dict[str, str],
    landing_page: str | None,
    button: str | None,
    prefill: str | None = None,
    client_user_agent: str | None = None,
) -> bool:
    """Grava a sessão do clique. Primeiro toque vence: um REF já gravado nunca é sobrescrito."""
    row = conn.execute(
        """
        insert into kommo_tracking_sessions
          (organization_id, ref_code, attribution, landing_page, button, prefill_text, client_user_agent)
        values (%s, %s, %s, %s, %s, %s, %s)
        on conflict (organization_id, ref_code) do nothing
        returning ref_code
        """,
        (organization_id, ref_code, Jsonb(attribution), landing_page, button, prefill, client_user_agent),
    ).fetchone()
    return row is not None


def get_session(conn, organization_id: UUID, ref_code: str) -> dict[str, Any] | None:
    return conn.execute(
        """
        select ref_code, attribution, landing_page, button, prefill_text, client_user_agent, created_at, matched_lead_id, matched_at
        from kommo_tracking_sessions
        where organization_id = %s and ref_code = %s
        """,
        (organization_id, ref_code),
    ).fetchone()


def sessions_in_window(conn, organization_id: UUID, start_ts: float, end_ts: float) -> list[dict[str, Any]]:
    """Cliques do site ainda sem lead entre dois instantes (epoch em segundos)."""
    return conn.execute(
        """
        select ref_code, attribution, landing_page, button, prefill_text, created_at, matched_lead_id
        from kommo_tracking_sessions
        where organization_id = %s and matched_lead_id is null
          and created_at between to_timestamp(%s) and to_timestamp(%s)
        order by created_at
        limit 50
        """,
        (organization_id, start_ts, end_ts),
    ).fetchall()


def mark_session_matched(conn, organization_id: UUID, ref_code: str, lead_id: int) -> None:
    conn.execute(
        """
        update kommo_tracking_sessions
        set matched_lead_id = %s, matched_at = now()
        where organization_id = %s and ref_code = %s and matched_lead_id is null
        """,
        (lead_id, organization_id, ref_code),
    )


def get_attribution(conn, organization_id: UUID, lead_id: int) -> dict[str, Any] | None:
    return conn.execute(
        """
        select lead_id, method, ref_code, attribution, fields_written, signals, attempts, error, attributed_at
        from kommo_lead_attributions
        where organization_id = %s and lead_id = %s
        """,
        (organization_id, lead_id),
    ).fetchone()


def upsert_attribution(
    conn,
    organization_id: UUID,
    lead_id: int,
    method: str,
    ref_code: str | None,
    attribution: dict[str, Any],
    fields_written: list[str],
    signals: list[str],
    error: str | None,
) -> None:
    conn.execute(
        """
        insert into kommo_lead_attributions
          (organization_id, lead_id, method, ref_code, attribution, fields_written, signals, error)
        values (%s, %s, %s, %s, %s, %s, %s, %s)
        on conflict (organization_id, lead_id) do update set
          method = excluded.method,
          ref_code = excluded.ref_code,
          attribution = excluded.attribution,
          fields_written = excluded.fields_written,
          signals = excluded.signals,
          error = excluded.error,
          attempts = kommo_lead_attributions.attempts + 1,
          attributed_at = now()
        """,
        (
            organization_id,
            lead_id,
            method,
            ref_code,
            Jsonb(attribution),
            Jsonb(fields_written),
            Jsonb(signals),
            error,
        ),
    )


def recent_attributions(conn, organization_id: UUID, limit: int = 50) -> list[dict[str, Any]]:
    return conn.execute(
        """
        select lead_id, method, ref_code, attribution, fields_written, signals, attempts, error, attributed_at
        from kommo_lead_attributions
        where organization_id = %s
        order by attributed_at desc
        limit %s
        """,
        (organization_id, limit),
    ).fetchall()


def recent_sessions(conn, organization_id: UUID, limit: int = 30) -> list[dict[str, Any]]:
    return conn.execute(
        """
        select ref_code, attribution, landing_page, button, prefill_text, client_user_agent, created_at, matched_lead_id, matched_at
        from kommo_tracking_sessions
        where organization_id = %s
        order by created_at desc
        limit %s
        """,
        (organization_id, limit),
    ).fetchall()


def counters(conn, organization_id: UUID) -> dict[str, int]:
    sessions = conn.execute(
        """
        select count(*) as total,
               count(*) filter (where matched_lead_id is not null) as matched,
               count(*) filter (where created_at > now() - interval '30 days') as last_30d
        from kommo_tracking_sessions where organization_id = %s
        """,
        (organization_id,),
    ).fetchone() or {}
    by_method = conn.execute(
        """
        select method, count(*) as total
        from kommo_lead_attributions where organization_id = %s
        group by method
        """,
        (organization_id,),
    ).fetchall()
    out = {
        "sessions_total": int(sessions.get("total") or 0),
        "sessions_matched": int(sessions.get("matched") or 0),
        "sessions_last_30d": int(sessions.get("last_30d") or 0),
    }
    for row in by_method:
        out[f"leads_{row['method']}"] = int(row["total"] or 0)
    return out


# --- Histórico de toques ---------------------------------------------------------------


def leads_with_touches(conn, organization_id: UUID) -> set[int]:
    rows = conn.execute(
        "select distinct lead_id from kommo_lead_touchpoints where organization_id = %s", (organization_id,)
    ).fetchall()
    return {int(r["lead_id"]) for r in rows}


def upsert_touch(conn, organization_id: UUID, lead_id: int, touch: dict[str, Any], observed_at=None) -> bool:
    """Grava um toque novo (devolve True) ou só marca que ele continua no lead."""
    row = conn.execute(
        """
        insert into kommo_lead_touchpoints
          (organization_id, lead_id, touch_key, platform, source, campaign_id, campaign_name,
           adset_id, ad_id, utm, click_ids, observed_at)
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, coalesce(%s, now()))
        on conflict (organization_id, lead_id, touch_key) do update set
          last_seen_at = now(),
          click_ids = kommo_lead_touchpoints.click_ids || excluded.click_ids
        returning (xmax = 0) as inserted
        """,
        (
            organization_id,
            lead_id,
            touch["key"],
            touch["platform"],
            touch["source"],
            touch.get("campaign_id"),
            touch.get("campaign_name"),
            touch.get("adset_id"),
            touch.get("ad_id"),
            Jsonb(touch.get("utm") or {}),
            Jsonb(touch.get("click_ids") or {}),
            observed_at,
        ),
    ).fetchone()
    return bool(row and row["inserted"])


def lead_touches(conn, organization_id: UUID, lead_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    if not lead_ids:
        return {}
    rows = conn.execute(
        """
        select lead_id, platform, source, campaign_id, campaign_name, adset_id, ad_id, utm, click_ids,
               observed_at, last_seen_at
        from kommo_lead_touchpoints
        where organization_id = %s and lead_id = any(%s)
        order by lead_id, observed_at
        """,
        (organization_id, lead_ids),
    ).fetchall()
    out: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        out.setdefault(int(row["lead_id"]), []).append(dict(row))
    return out


def touch_by_model(conn, organization_id: UUID, model: str) -> dict[int, dict[str, Any]]:
    """Um toque por lead: o mais antigo (first_touch) ou o mais recente (last_touch)."""
    order = "desc" if model == "last_touch" else "asc"
    rows = conn.execute(
        f"""
        select distinct on (lead_id) lead_id, platform, campaign_id, campaign_name, ad_id, utm
        from kommo_lead_touchpoints
        where organization_id = %s
        order by lead_id, observed_at {order}, last_seen_at {order}
        """,
        (organization_id,),
    ).fetchall()
    return {int(r["lead_id"]): dict(r) for r in rows}


# --- Configuração -------------------------------------------------------------------------


def get_settings(conn, organization_id: UUID) -> dict[str, Any]:
    row = conn.execute(
        """
        select attribution_model, qualified_status_ids, google_conversions, meta_conversions,
               meta_capi_token_encrypted, updated_at
        from kommo_tracking_settings where organization_id = %s
        """,
        (organization_id,),
    ).fetchone()
    if row:
        return dict(row)
    return {
        "attribution_model": "first_touch",
        "qualified_status_ids": [],
        "google_conversions": {},
        "meta_conversions": {},
        "meta_capi_token_encrypted": None,
        "updated_at": None,
    }


def save_settings(
    conn,
    organization_id: UUID,
    attribution_model: str,
    qualified_status_ids: list[int],
    google_conversions: dict[str, Any],
    meta_conversions: dict[str, Any],
    *,
    meta_capi_token_encrypted: str | None = None,
    clear_meta_capi_token: bool = False,
) -> dict[str, Any]:
    token_update = (
        "null"
        if clear_meta_capi_token
        else "coalesce(excluded.meta_capi_token_encrypted, kommo_tracking_settings.meta_capi_token_encrypted)"
    )
    return dict(
        conn.execute(
            f"""
            insert into kommo_tracking_settings
              (organization_id, attribution_model, qualified_status_ids, google_conversions,
               meta_conversions, meta_capi_token_encrypted)
            values (%s, %s, %s, %s, %s, %s)
            on conflict (organization_id) do update set
              attribution_model = excluded.attribution_model,
              qualified_status_ids = excluded.qualified_status_ids,
              google_conversions = excluded.google_conversions,
              meta_conversions = excluded.meta_conversions,
              meta_capi_token_encrypted = {token_update},
              updated_at = now()
            returning attribution_model, qualified_status_ids, google_conversions, meta_conversions,
                      meta_capi_token_encrypted, updated_at
            """,
            (
                organization_id,
                attribution_model,
                Jsonb(qualified_status_ids),
                Jsonb(google_conversions),
                Jsonb(meta_conversions),
                None if clear_meta_capi_token else meta_capi_token_encrypted,
            ),
        ).fetchone()
    )


# --- Fila de conversões -------------------------------------------------------------------


def enqueue_conversion(conn, organization_id: UUID, event: dict[str, Any]) -> bool:
    """Coloca a conversão na fila. Uma por lead/plataforma/evento: repetir não duplica."""
    row = conn.execute(
        """
        insert into ad_conversion_events
          (organization_id, lead_id, platform, event_name, transaction_id, event_time, value, currency,
           click_ids, user_data, context, status)
        values (%s, %s, %s, %s, %s, to_timestamp(%s), %s, %s, %s, %s, %s, %s)
        on conflict (organization_id, platform, event_name, lead_id) do nothing
        returning id
        """,
        (
            organization_id,
            event["lead_id"],
            event["platform"],
            event["event_name"],
            event["transaction_id"],
            event["event_time"],
            event.get("value"),
            event.get("currency") or "BRL",
            Jsonb(event.get("click_ids") or {}),
            Jsonb(event.get("user_data") or {}),
            Jsonb(event.get("context") or {}),
            event.get("status") or "pendente",
        ),
    ).fetchone()
    return row is not None


def recent_conversions(conn, organization_id: UUID, limit: int = 60) -> list[dict[str, Any]]:
    return conn.execute(
        """
        select id, lead_id, platform, event_name, transaction_id, event_time, value, currency, click_ids,
               context, status, attempts, last_error, sent_at, created_at
        from ad_conversion_events
        where organization_id = %s
        order by created_at desc
        limit %s
        """,
        (organization_id, limit),
    ).fetchall()


def conversion_counters(conn, organization_id: UUID) -> list[dict[str, Any]]:
    return conn.execute(
        """
        select platform, event_name, status, count(*) as total
        from ad_conversion_events where organization_id = %s
        group by platform, event_name, status
        """,
        (organization_id,),
    ).fetchall()


def google_events_for_export(conn, organization_id: UUID) -> list[dict[str, Any]]:
    return conn.execute(
        """
        select lead_id, event_name, transaction_id, event_time, value, currency, click_ids, status
        from ad_conversion_events
        where organization_id = %s and platform = 'google_ads' and status <> 'ignorado'
          and click_ids ? 'gclid'
        order by event_time
        """,
        (organization_id,),
    ).fetchall()
