"""Comportamento no site (Microsoft Clarity) cruzado com leads, Search Console e IA (GEO).

O worker guarda um retrato diário da Data Export API do Clarity (`workspace_clarity_snapshots`).
Aqui esses retratos viram, por página: sessões, rolagem, tempo de engajamento, cliques de raiva
e mortos, voltas rápidas — lado a lado com os cliques no WhatsApp que o site registrou naquela
página (e quantos viraram lead) e com cliques/impressões/posição do Search Console.

GEO: visitas e leads que chegaram de assistentes de IA (ChatGPT, Perplexity, Gemini, Copilot,
Claude...), pela origem que o Clarity vê e pela marcação `ai_source` que o site grava.

A documentação do Clarity só exemplifica a métrica "Traffic"; os nomes dos campos das demais
métricas são lidos de forma tolerante (lista de candidatos) e os valores brutos ficam
disponíveis em `raw_fields` para conferência no primeiro retrato real.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

from fastapi import HTTPException, status

from bioma_api.crypto import encrypt_secret, require_encryption_configured
from bioma_api.db import connect
from bioma_api.repositories import kommo as kommo_repo

DIMENSION_KEYS = ("URL", "Channel", "Source", "Medium", "Campaign", "Device")

# Campos candidatos por métrica (o primeiro presente vence).
METRIC_FIELDS: dict[str, dict[str, tuple[str, ...]]] = {
    "Traffic": {
        "sessions": ("totalSessionCount", "sessionsCount", "sessionCount"),
        "bot_sessions": ("totalBotSessionCount",),
        "users": ("distantUserCount", "distinctUserCount", "userCount"),
        "pages_per_session": ("PagesPerSessionPercentage", "pagesPerSession"),
    },
    "ScrollDepth": {"scroll_depth": ("averageScrollDepth", "avgScrollDepth", "scrollDepth", "averageScroll")},
    "EngagementTime": {
        "engagement_active": ("activeTime", "averageActiveTime", "engagementTime"),
        "engagement_total": ("totalTime", "averageTotalTime"),
    },
    "DeadClickCount": {"dead_clicks_pct": ("sessionsWithMetricPercentage", "percentage"), "dead_clicks": ("subTotal", "sessionsCount")},
    "RageClickCount": {"rage_clicks_pct": ("sessionsWithMetricPercentage", "percentage"), "rage_clicks": ("subTotal", "sessionsCount")},
    "QuickbackClick": {"quickback_pct": ("sessionsWithMetricPercentage", "percentage"), "quickbacks": ("subTotal", "sessionsCount")},
    "ExcessiveScroll": {"excessive_scroll_pct": ("sessionsWithMetricPercentage", "percentage")},
    "ScriptErrorCount": {"script_errors_pct": ("sessionsWithMetricPercentage", "percentage")},
    "ErrorClickCount": {"error_clicks_pct": ("sessionsWithMetricPercentage", "percentage")},
}
# Métricas médias (ponderadas por sessão ao juntar dias); o resto soma.
AVERAGED = {
    "pages_per_session",
    "scroll_depth",
    "engagement_active",
    "engagement_total",
    "dead_clicks_pct",
    "rage_clicks_pct",
    "quickback_pct",
    "excessive_scroll_pct",
    "script_errors_pct",
    "error_clicks_pct",
}

AI_SOURCE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"chatgpt|chat\.openai"), "ChatGPT"),
    (re.compile(r"perplexity"), "Perplexity"),
    (re.compile(r"gemini\.google|bard\.google|^gemini"), "Gemini"),
    (re.compile(r"copilot\.microsoft|^copilot"), "Copilot"),
    (re.compile(r"claude\.ai|^claude"), "Claude"),
    (re.compile(r"deepseek"), "DeepSeek"),
    (re.compile(r"(^|\.)meta\.ai|meta_ai"), "Meta AI"),
    (re.compile(r"grok"), "Grok"),
]


# --- Funções puras ------------------------------------------------------------------------


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(str(value).replace(",", "."))
    except ValueError:
        return None


def normalize_path(url: str | None) -> str:
    """URL completa do Clarity / Search Console -> caminho sem query e sem barra final."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    path = urlparse(raw).path if "://" in raw else raw.split("?")[0].split("#")[0]
    path = "/" + path.strip("/")
    return path.lower()


def ai_platform(value: str | None) -> str | None:
    text = str(value or "").strip().lower()
    if not text:
        return None
    for pattern, name in AI_SOURCE_PATTERNS:
        if pattern.search(text):
            return name
    return None


def parse_snapshot(payload: Any, dimensions: tuple[str, ...]) -> dict[tuple[str, ...], dict[str, Any]]:
    """Resposta da Data Export API -> {valores das dimensões: {métrica normalizada: valor, raw_fields}}."""
    rows: dict[tuple[str, ...], dict[str, Any]] = {}
    for metric in payload if isinstance(payload, list) else []:
        name = str((metric or {}).get("metricName") or "").replace(" ", "")
        candidates = METRIC_FIELDS.get(name, {})
        for info in (metric or {}).get("information") or []:
            if not isinstance(info, dict):
                continue
            key = tuple(str(info.get(dim) or "") for dim in dimensions)
            row = rows.setdefault(key, {"raw_fields": {}})
            for field, value in info.items():
                if field in DIMENSION_KEYS:
                    continue
                parsed = _num(value)
                if parsed is not None:
                    row["raw_fields"][f"{name}.{field}"] = parsed
            for out_key, fields in candidates.items():
                for field in fields:
                    parsed = _num(info.get(field))
                    if parsed is not None:
                        row[out_key] = parsed
                        break
    return rows


def merge_rows(day_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Junta o mesmo recorte de vários dias: soma contagens, média ponderada por sessão."""
    out: dict[str, Any] = {"days": len(day_rows)}
    total_sessions = sum(r.get("sessions") or 0 for r in day_rows)
    out["sessions"] = total_sessions
    keys = {k for r in day_rows for k in r if k not in ("raw_fields", "sessions", "days") and not k.startswith("_")}
    for key in keys:
        values = [
            (r.get(key), r.get("sessions") or 0)
            for r in day_rows
            if isinstance(r.get(key), (int, float)) and not isinstance(r.get(key), bool)
        ]
        if not values:
            continue
        if key in AVERAGED:
            weight = sum(w for _v, w in values)
            out[key] = round(sum(v * w for v, w in values) / weight, 2) if weight else round(sum(v for v, _ in values) / len(values), 2)
        else:
            out[key] = round(sum(v for v, _ in values), 2)
    return out


def page_opportunities(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Leituras determinísticas por página para SEO/CRO (sem IA)."""
    notes: list[dict[str, Any]] = []
    for page in pages:
        gsc = page.get("search") or {}
        impressions = gsc.get("impressions") or 0
        ctr = (gsc.get("clicks") or 0) / impressions if impressions else None
        if impressions >= 100 and ctr is not None and ctr < 0.01:
            notes.append(
                {
                    "path": page["path"],
                    "kind": "seo",
                    "text": f"{int(impressions)} impressões no Google e CTR de {ctr * 100:.1f}%: revisar título e descrição.",
                }
            )
        if (page.get("sessions") or 0) >= 20 and (page.get("quickback_pct") or 0) >= 15:
            notes.append(
                {
                    "path": page["path"],
                    "kind": "conteudo",
                    "text": f"{page['quickback_pct']:.0f}% das sessões voltam rápido: a página não entrega o que a busca/anúncio prometeu.",
                }
            )
        if (page.get("sessions") or 0) >= 20 and (page.get("rage_clicks_pct") or 0) >= 5:
            notes.append(
                {
                    "path": page["path"],
                    "kind": "usabilidade",
                    "text": f"Cliques de raiva em {page['rage_clicks_pct']:.0f}% das sessões: ver mapa de calor desta página.",
                }
            )
        if (page.get("sessions") or 0) >= 50 and not page.get("whatsapp_clicks"):
            notes.append(
                {
                    "path": page["path"],
                    "kind": "conversao",
                    "text": f"{int(page['sessions'])} sessões e nenhum clique no WhatsApp: reforçar chamada para contato.",
                }
            )
    return notes[:12]


# --- Configuração -------------------------------------------------------------------------


def _org(conn, slug: str) -> dict:
    org = kommo_repo.find_organization_by_slug(conn, slug)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente não encontrado.")
    return org


def _connection(conn, organization_id: UUID) -> dict | None:
    return conn.execute(
        """
        select id, workspace_id, client_id, external_account_id, status, metadata, last_synced_at,
               last_error_message
        from performance_connections
        where organization_id = %s and provider = 'clarity' and status in ('active', 'error')
        order by updated_at desc limit 1
        """,
        (organization_id,),
    ).fetchone()


def get_config(slug: str) -> dict[str, Any]:
    with connect() as conn:
        org = _org(conn, slug)
        row = _connection(conn, org["id"])
    if not row:
        return {"configured": False, "project_id": None, "has_token": False, "status": None, "last_synced_at": None, "last_error": None}
    return {
        "configured": True,
        "project_id": row["external_account_id"],
        "has_token": bool((row.get("metadata") or {}).get("api_token")),
        "status": row["status"],
        "last_synced_at": row["last_synced_at"].isoformat() if row.get("last_synced_at") else None,
        "last_error": row.get("last_error_message"),
    }


def save_config(slug: str, project_id: str, api_token: str | None) -> dict[str, Any]:
    """Grava projeto + token (cifrado) e enfileira a primeira coleta."""
    from bioma_api.services import kommo_portal

    project = re.sub(r"[^a-zA-Z0-9]", "", project_id or "")[:40]
    if not project:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Informe o ID do projeto do Clarity.")
    token = (api_token or "").strip()
    with connect() as conn:
        org = _org(conn, slug)
        workspace_id, client_id = kommo_portal._resolve_workspace_and_client(conn, org, create_client_if_missing=True)
        current = _connection(conn, org["id"])
        metadata = dict((current or {}).get("metadata") or {})
        if token:
            require_encryption_configured()
            metadata["api_token"] = encrypt_secret(token)
        if not metadata.get("api_token"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Informe o token da API (Clarity → Configurações → Exportação de dados).",
            )
        from psycopg.types.json import Jsonb

        conn.execute(
            """
            update performance_connections set status = 'inactive', updated_at = now()
            where workspace_id = %s and provider = 'clarity' and external_account_id <> %s
            """,
            (workspace_id, project),
        )
        conn.execute(
            """
            insert into performance_connections
              (workspace_id, client_id, organization_id, provider, external_account_id, display_name, status, metadata)
            values (%s, %s, %s, 'clarity', %s, %s, 'active', %s)
            on conflict (workspace_id, provider, external_account_id) do update set
              client_id = coalesce(performance_connections.client_id, excluded.client_id),
              status = 'active',
              metadata = excluded.metadata,
              last_error_message = null,
              updated_at = now()
            """,
            (workspace_id, client_id, org["id"], project, f"Clarity {org['name']}", Jsonb(metadata)),
        )
        sync_run = kommo_portal._enqueue_portal_media_sync(conn, org["id"], client_id, workspace_id)
    return {**get_config(slug), "sync_run_id": str(sync_run) if sync_run else None}


# --- Leitura ------------------------------------------------------------------------------


def _snapshots(conn, workspace_id: UUID, since: date) -> list[dict[str, Any]]:
    return conn.execute(
        """
        select captured_on, dimension_set, payload
        from workspace_clarity_snapshots
        where workspace_id = %s and captured_on >= %s
        order by captured_on
        """,
        (workspace_id, since),
    ).fetchall()


_SET_DIMENSIONS = {
    "url": ("URL",),
    "channel_source": ("Channel", "Source"),
    "campaign": ("Source", "Medium", "Campaign"),
    "device": ("Device",),
}


def _group(snaps: list[dict[str, Any]], dimension_set: str, key_fn) -> dict[Any, list[dict[str, Any]]]:
    grouped: dict[Any, list[dict[str, Any]]] = {}
    for snap in snaps:
        if snap["dimension_set"] != dimension_set:
            continue
        for dims, row in parse_snapshot(snap["payload"], _SET_DIMENSIONS[dimension_set]).items():
            key = key_fn(dims)
            if key is None:
                continue
            grouped.setdefault(key, []).append({**row, "_day": snap["captured_on"]})
    return grouped


def _merge_by_day(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Várias URLs com o mesmo caminho no mesmo dia (query diferente) somam antes de juntar dias."""
    by_day: dict[Any, list[dict[str, Any]]] = {}
    for row in rows:
        by_day.setdefault(row["_day"], []).append(row)
    day_rows = [merge_rows(items) for items in by_day.values()]
    merged = merge_rows(day_rows)
    merged["days"] = len(by_day)
    merged["raw_fields"] = rows[-1].get("raw_fields") if rows else {}
    return merged


def site_behavior(slug: str, days: int = 30) -> dict[str, Any]:
    """Painel completo: config, KPIs, páginas (Clarity + WhatsApp + Search Console), canais, IA e leituras."""
    from bioma_api.services import kommo_portal

    days = max(1, min(int(days or 30), 365))
    since = datetime.now(timezone.utc).date() - timedelta(days=days)
    config = get_config(slug)
    with connect() as conn:
        org = _org(conn, slug)
        workspace_id, client_id = kommo_portal._resolve_workspace_and_client(conn, org)
        snaps = _snapshots(conn, workspace_id, since)
        wa_rows = conn.execute(
            """
            select landing_page, attribution, matched_lead_id
            from kommo_tracking_sessions
            where organization_id = %s and created_at >= %s
            """,
            (org["id"], since),
        ).fetchall()
        gsc_rows = (
            conn.execute(
                """
                select page, sum(clicks) as clicks, sum(impressions) as impressions,
                       sum(position * impressions) / nullif(sum(impressions), 0) as position
                from gsc_page_daily
                where client_id = %s and date >= %s
                group by page
                """,
                (client_id, since),
            ).fetchall()
            if client_id
            else []
        )

    # Páginas: Clarity por caminho
    pages_raw = _group(snaps, "url", lambda dims: normalize_path(dims[0]) or None)
    pages: dict[str, dict[str, Any]] = {path: _merge_by_day(rows) for path, rows in pages_raw.items()}

    # WhatsApp e leads por página (onde o clique aconteceu)
    wa_by_page: dict[str, dict[str, int]] = {}
    ai_leads: dict[str, dict[str, int]] = {}
    for row in wa_rows:
        path = normalize_path(row.get("landing_page"))
        bucket = wa_by_page.setdefault(path, {"clicks": 0, "leads": 0})
        bucket["clicks"] += 1
        bucket["leads"] += 1 if row.get("matched_lead_id") else 0
        ai = ai_platform((row.get("attribution") or {}).get("ai_source"))
        if ai:
            ai_bucket = ai_leads.setdefault(ai, {"whatsapp_clicks": 0, "leads": 0})
            ai_bucket["whatsapp_clicks"] += 1
            ai_bucket["leads"] += 1 if row.get("matched_lead_id") else 0

    # Search Console por caminho
    gsc_by_page: dict[str, dict[str, float]] = {}
    for row in gsc_rows:
        path = normalize_path(row["page"])
        entry = gsc_by_page.setdefault(path, {"clicks": 0.0, "impressions": 0.0, "position_weighted": 0.0})
        imps = float(row["impressions"] or 0)
        entry["clicks"] += float(row["clicks"] or 0)
        entry["impressions"] += imps
        entry["position_weighted"] += float(row["position"] or 0) * imps

    all_paths = set(pages) | set(wa_by_page) | set(gsc_by_page)
    page_list: list[dict[str, Any]] = []
    for path in all_paths:
        if not path:
            continue
        item = {"path": path, **pages.get(path, {"sessions": 0})}
        wa = wa_by_page.get(path) or {}
        item["whatsapp_clicks"] = wa.get("clicks", 0)
        item["leads"] = wa.get("leads", 0)
        gsc = gsc_by_page.get(path)
        if gsc:
            item["search"] = {
                "clicks": int(gsc["clicks"]),
                "impressions": int(gsc["impressions"]),
                "position": round(gsc["position_weighted"] / gsc["impressions"], 1) if gsc["impressions"] else None,
            }
        item.pop("raw_fields", None)
        page_list.append(item)
    page_list.sort(key=lambda p: (-(p.get("sessions") or 0), -(p.get("whatsapp_clicks") or 0)))

    # Canais e origens (inclui IA)
    channels_raw = _group(snaps, "channel_source", lambda dims: (dims[0] or "Desconhecido", dims[1] or ""))
    channels: dict[str, dict[str, Any]] = {}
    ai_sessions: dict[str, float] = {}
    for (channel, source), rows in channels_raw.items():
        merged = _merge_by_day(rows)
        sessions = merged.get("sessions") or 0
        ch = channels.setdefault(channel, {"channel": channel, "sessions": 0, "top_sources": []})
        ch["sessions"] += sessions
        if source:
            ch["top_sources"].append({"source": source, "sessions": sessions})
        ai = ai_platform(source) or ai_platform(channel)
        if ai:
            ai_sessions[ai] = ai_sessions.get(ai, 0) + sessions
    for ch in channels.values():
        ch["top_sources"] = sorted(ch["top_sources"], key=lambda s: -s["sessions"])[:5]
    channel_list = sorted(channels.values(), key=lambda c: -c["sessions"])

    devices = [
        {"device": key or "Desconhecido", **_merge_by_day(rows)}
        for key, rows in _group(snaps, "device", lambda dims: dims[0]).items()
    ]
    for d in devices:
        d.pop("raw_fields", None)
    devices.sort(key=lambda d: -(d.get("sessions") or 0))

    total_sessions = sum(p.get("sessions") or 0 for p in pages.values())

    def weighted(key: str) -> float | None:
        vals = [(p.get(key), p.get("sessions") or 0) for p in pages.values() if p.get(key) is not None]
        weight = sum(w for _v, w in vals)
        return round(sum(v * w for v, w in vals) / weight, 2) if weight else None

    geo = sorted(
        (
            {
                "platform": name,
                "sessions": int(ai_sessions.get(name, 0)),
                "whatsapp_clicks": (ai_leads.get(name) or {}).get("whatsapp_clicks", 0),
                "leads": (ai_leads.get(name) or {}).get("leads", 0),
            }
            for name in set(ai_sessions) | set(ai_leads)
        ),
        key=lambda g: -(g["sessions"] + g["whatsapp_clicks"]),
    )
    captured_days = sorted({s["captured_on"] for s in snaps})
    sample = next((p for p in pages.values() if p.get("raw_fields")), None)
    return {
        "config": config,
        "period_days": days,
        "captured_days": len(captured_days),
        "first_capture": captured_days[0].isoformat() if captured_days else None,
        "last_capture": captured_days[-1].isoformat() if captured_days else None,
        "totals": {
            "sessions": int(total_sessions),
            "scroll_depth": weighted("scroll_depth"),
            "engagement_active": weighted("engagement_active"),
            "rage_clicks_pct": weighted("rage_clicks_pct"),
            "dead_clicks_pct": weighted("dead_clicks_pct"),
            "quickback_pct": weighted("quickback_pct"),
            "whatsapp_clicks": sum(v["clicks"] for v in wa_by_page.values()),
            "leads": sum(v["leads"] for v in wa_by_page.values()),
        },
        "pages": page_list[:60],
        "channels": channel_list,
        "devices": devices,
        "geo": geo,
        "opportunities": page_opportunities(page_list),
        "raw_fields_sample": (sample or {}).get("raw_fields") or {},
        "clarity_url": f"https://clarity.microsoft.com/projects/view/{config['project_id']}/dashboard"
        if config.get("project_id")
        else None,
    }


def ai_summary(slug: str, days: int) -> dict[str, Any] | None:
    """Recorte enxuto para o relatório executivo com IA."""
    try:
        data = site_behavior(slug, days or 30)
    except Exception:  # noqa: BLE001 - relatório segue sem o Clarity
        return None
    if not data.get("captured_days"):
        return None
    return {
        "dias_com_dados": data["captured_days"],
        "totais": data["totals"],
        "paginas": [
            {k: p.get(k) for k in ("path", "sessions", "scroll_depth", "engagement_active", "quickback_pct", "rage_clicks_pct", "whatsapp_clicks", "leads", "search")}
            for p in data["pages"][:12]
        ],
        "canais": [{"canal": c["channel"], "sessoes": c["sessions"]} for c in data["channels"][:8]],
        "ia_geo": data["geo"],
        "leituras_automaticas": data["opportunities"],
    }
