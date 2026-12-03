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
) -> bool:
    """Grava a sessão do clique. Primeiro toque vence: um REF já gravado nunca é sobrescrito."""
    row = conn.execute(
        """
        insert into kommo_tracking_sessions (organization_id, ref_code, attribution, landing_page, button, prefill_text)
        values (%s, %s, %s, %s, %s, %s)
        on conflict (organization_id, ref_code) do nothing
        returning ref_code
        """,
        (organization_id, ref_code, Jsonb(attribution), landing_page, button, prefill),
    ).fetchone()
    return row is not None


def get_session(conn, organization_id: UUID, ref_code: str) -> dict[str, Any] | None:
    return conn.execute(
        """
        select ref_code, attribution, landing_page, button, prefill_text, created_at, matched_lead_id, matched_at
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
        select ref_code, attribution, landing_page, button, prefill_text, created_at, matched_lead_id, matched_at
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
