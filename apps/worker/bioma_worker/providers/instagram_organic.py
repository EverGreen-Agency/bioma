import logging
import time
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx

from bioma_worker.storage import resolve_workspace_id, upsert_rows

logger = logging.getLogger(__name__)

# Graph API v22+ substituiu `impressions` e `plays` pela métrica unificada `views`.
# `ig_reels_avg_watch_time` só é aceita em Reels; se falhar em outro vídeo,
# fazemos fallback para as métricas comuns sem zerar o post inteiro.
FEED_METRICS = ("views", "reach", "saved", "shares")
REELS_METRICS = ("views", "reach", "saved", "shares", "ig_reels_avg_watch_time")

UPSERT_COLUMNS = (
    "workspace_id", "client_id", "ig_media_id", "permalink", "media_type", "caption",
    "posted_at", "media_url", "thumbnail_url", "reach", "impressions", "likes",
    "comments", "shares", "saved", "plays", "avg_watch_time_seconds",
)


def sync(
    conn,
    client: httpx.Client,
    settings,
    client_id: UUID,
    connection: dict[str, Any],
    date_from: date,
    date_to: date,
) -> int:
    access_token = settings.instagram_access_token or settings.meta_ads_access_token
    if not access_token:
        raise RuntimeError("INSTAGRAM_ACCESS_TOKEN não configurado no worker.")

    ig_account_id = connection["external_account_id"]
    media_endpoint = f"https://graph.facebook.com/{settings.instagram_api_version}/{ig_account_id}/media"
    params = {
        "access_token": access_token,
        "fields": "id,caption,media_type,media_url,permalink,thumbnail_url,timestamp,like_count,comments_count",
        "limit": str(settings.instagram_post_sync_limit),
    }

    # O sync agendado olha só os últimos dias, mas alcance, salvos e shares de um
    # post continuam crescendo por semanas. Reler os últimos 90 dias a cada rodada
    # (limitado por instagram_post_sync_limit) mantém as métricas atualizadas e
    # evita o painel ficar em 0 quando não houve post na janela curta.
    media_since = min(date_from, date_to - timedelta(days=90))
    items = _fetch_media(client, media_endpoint, params, media_since)
    workspace_id = resolve_workspace_id(conn, client_id)

    rows = []
    for item in items:
        insights = _fetch_insights(client, settings, access_token, item)
        rows.append(_row(workspace_id, client_id, item, insights))

    count = upsert_rows(conn, "workspace_instagram_posts", UPSERT_COLUMNS, ("workspace_id", "ig_media_id"), rows)
    _sync_account_snapshot(conn, client, settings, access_token, ig_account_id, workspace_id, client_id)

    if settings.openai_api_key:
        _transcribe_pending(conn, client, settings, workspace_id)

    return count


def _sync_account_snapshot(
    conn,
    client: httpx.Client,
    settings,
    access_token: str,
    ig_account_id: str,
    workspace_id: UUID,
    client_id: UUID,
) -> None:
    """Captura seguidores e visitas recentes ao perfil sem interromper a coleta de posts."""
    profile_url = f"https://graph.facebook.com/{settings.instagram_api_version}/{ig_account_id}"
    try:
        profile_resp = client.get(
            profile_url,
            params={"access_token": access_token, "fields": "id,username,followers_count,media_count"},
        )
        profile_resp.raise_for_status()
        profile = profile_resp.json()
        if "error" in profile or "id" not in profile:
            return
    except Exception as exc:
        logger.warning("Falha ao ler perfil do Instagram %s: %s", ig_account_id, exc)
        return

    profile_views_30d: int | None = None
    website_clicks_30d: int | None = None
    until = int(time.time())
    since = until - 28 * 86400
    try:
        ins_resp = client.get(
            f"{profile_url}/insights",
            params={
                "access_token": access_token,
                "metric": "profile_views,website_clicks",
                "period": "day",
                "metric_type": "total_value",
                "since": str(since),
                "until": str(until),
            },
        )
        ins_resp.raise_for_status()
        ins_payload = ins_resp.json()
        for entry in ins_payload.get("data", []):
            name = entry.get("name")
            total_val = (entry.get("total_value") or {}).get("value")
            if total_val is None:
                continue
            if name == "profile_views":
                profile_views_30d = int(total_val)
            elif name == "website_clicks":
                website_clicks_30d = int(total_val)
    except Exception as exc:
        logger.warning("Falha ao ler insights de perfil IG %s: %s", ig_account_id, exc)

    upsert_rows(
        conn,
        "workspace_instagram_account_snapshots",
        (
            "workspace_id",
            "client_id",
            "ig_account_id",
            "username",
            "followers_count",
            "media_count",
            "profile_views_30d",
            "website_clicks_30d",
        ),
        ("workspace_id", "ig_account_id"),
        [
            {
                "workspace_id": workspace_id,
                "client_id": client_id,
                "ig_account_id": ig_account_id,
                "username": profile.get("username"),
                "followers_count": int(profile["followers_count"]) if profile.get("followers_count") is not None else None,
                "media_count": int(profile["media_count"]) if profile.get("media_count") is not None else None,
                "profile_views_30d": profile_views_30d,
                "website_clicks_30d": website_clicks_30d,
            }
        ],
    )


def _fetch_media(client: httpx.Client, endpoint: str, params: dict[str, str], date_from: date) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    url: str | None = endpoint
    request_params: dict[str, str] | None = params
    while url:
        response = client.get(url, params=request_params)
        response.raise_for_status()
        payload = response.json()
        if "error" in payload:
            raise RuntimeError(f"Instagram Graph API: {payload['error'].get('message', payload['error'])}")
        for item in payload.get("data", []):
            posted_at = _parse_timestamp(item.get("timestamp"))
            if posted_at and posted_at.date() < date_from:
                return items
            items.append(item)
        next_url = payload.get("paging", {}).get("next")
        url = next_url
        request_params = None
    return items


def _fetch_insights(client: httpx.Client, settings, access_token: str, item: dict[str, Any]) -> dict[str, float]:
    media_type = (item.get("media_type") or "").upper()
    candidates = (REELS_METRICS, FEED_METRICS) if media_type in ("VIDEO", "REELS") else (FEED_METRICS,)
    endpoint = f"https://graph.facebook.com/{settings.instagram_api_version}/{item['id']}/insights"
    for metrics in candidates:
        try:
            response = client.get(endpoint, params={"access_token": access_token, "metric": ",".join(metrics)})
            response.raise_for_status()
            payload = response.json()
            if "error" in payload:
                continue
            return {
                entry["name"]: (entry.get("values") or [{}])[0].get("value", 0)
                for entry in payload.get("data", [])
            }
        except httpx.HTTPError:
            continue
    return {}


def _row(workspace_id: UUID, client_id: UUID, item: dict[str, Any], insights: dict[str, float]) -> dict[str, Any]:
    media_type = (item.get("media_type") or "IMAGE").upper()
    views = int(insights.get("views") or insights.get("impressions") or 0)
    plays = int(insights.get("plays") or (views if media_type in ("VIDEO", "REELS") else 0))
    watch_time_ms = insights.get("ig_reels_avg_watch_time") or insights.get("avg_watch_time")
    return {
        "workspace_id": workspace_id,
        "client_id": client_id,
        "ig_media_id": item["id"],
        "permalink": item.get("permalink"),
        "media_type": item.get("media_type") or "IMAGE",
        "caption": item.get("caption"),
        "posted_at": _parse_timestamp(item.get("timestamp")),
        "media_url": item.get("media_url"),
        "thumbnail_url": item.get("thumbnail_url"),
        "reach": int(insights.get("reach") or 0),
        "impressions": views,
        "likes": int(item.get("like_count") or 0),
        "comments": int(item.get("comments_count") or 0),
        "shares": int(insights.get("shares") or 0),
        "saved": int(insights.get("saved") or 0),
        "plays": plays,
        "avg_watch_time_seconds": round(watch_time_ms / 1000, 2) if watch_time_ms else None,
    }


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _transcribe_pending(conn, client: httpx.Client, settings, workspace_id: UUID) -> None:
    pending = conn.execute(
        """
        select id, media_url from workspace_instagram_posts
        where workspace_id = %s and media_type in ('VIDEO', 'REELS')
          and transcript is null and media_url is not null
        order by posted_at desc
        limit 20
        """,
        (workspace_id,),
    ).fetchall()

    for post in pending:
        try:
            transcript = _transcribe_video(client, settings, post["media_url"])
        except httpx.HTTPError as exc:
            # Vídeo pode já ter expirado na CDN da Meta (media_url tem TTL curto);
            # não é erro fatal do sync, só fica sem transcrição desta vez.
            transcript = None
            _ = exc
        if transcript:
            conn.execute(
                "update workspace_instagram_posts set transcript = %s, transcript_generated_at = now() where id = %s",
                (transcript, post["id"]),
            )


def _transcribe_video(client: httpx.Client, settings, media_url: str) -> str | None:
    video_response = client.get(media_url, timeout=60)
    video_response.raise_for_status()

    files = {"file": ("post.mp4", video_response.content, "video/mp4")}
    data = {"model": settings.openai_transcription_model}
    headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
    response = httpx.post(
        "https://api.openai.com/v1/audio/transcriptions",
        headers=headers,
        data=data,
        files=files,
        timeout=settings.openai_request_timeout_seconds,
    )
    response.raise_for_status()
    payload = response.json()
    return payload.get("text")
