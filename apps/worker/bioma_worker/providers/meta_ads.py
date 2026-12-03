import logging
from datetime import date, timedelta
from typing import Any
from uuid import UUID

import httpx

from bioma_worker.storage import resolve_workspace_id, upsert_rows

logger = logging.getLogger(__name__)

# Action types cujo somatório contamos como "lead" ou "conversion" — a Graph
# API não tem uma métrica universal de conversão, cada conta usa os action
# types que configurou nos próprios eventos/pixel.
LEAD_ACTION_TOKENS = ("lead",)
CONVERSION_ACTION_TOKENS = ("purchase", "offsite_conversion", "onsite_conversion")


def sync(
    conn,
    client: httpx.Client,
    settings,
    client_id: UUID,
    connection: dict[str, Any],
    date_from: date,
    date_to: date,
) -> int:
    access_token = settings.meta_ads_access_token
    if not access_token:
        raise RuntimeError("META_ADS_ACCESS_TOKEN não configurado no worker.")

    account_id = connection["external_account_id"].removeprefix("act_")
    endpoint = f"https://graph.facebook.com/{settings.meta_ads_api_version}/act_{account_id}/insights"
    params = {
        "access_token": access_token,
        "level": "campaign",
        "time_increment": "1",
        "time_range": f'{{"since":"{date_from.isoformat()}","until":"{date_to.isoformat()}"}}',
        "fields": "campaign_id,campaign_name,date_start,impressions,clicks,spend,actions,action_values",
        "limit": "500",
    }

    rows = _fetch_insights(client, endpoint, params)
    workspace_id = resolve_workspace_id(conn, client_id)
    account_name = connection.get("metadata", {}).get("account_name") or connection["external_account_id"]

    count = upsert_rows(
        conn,
        "workspace_meta_ads_daily_metrics",
        (
            "workspace_id", "client_id", "date", "account_id", "account_name",
            "campaign_id", "campaign_name", "impressions", "clicks", "spend_cents",
            "conversions", "leads", "revenue_cents",
        ),
        ("workspace_id", "campaign_id", "date"),
        [_row(workspace_id, client_id, account_id, account_name, item) for item in rows],
    )
    _sync_creatives(conn, client, settings, access_token, account_id, workspace_id, client_id, date_from, date_to)
    return count


def _meta_creative_format(object_type: str | None, creative: dict[str, Any]) -> str:
    otype = (object_type or "").upper()
    if otype == "VIDEO":
        return "video"
    feed_spec = creative.get("asset_feed_spec") or {}
    if isinstance(feed_spec, dict) and len(feed_spec.get("images") or []) > 1:
        return "carrossel"
    return "imagem"


def _sync_creatives(
    conn,
    client: httpx.Client,
    settings,
    access_token: str,
    account_id: str,
    workspace_id: UUID,
    client_id: UUID,
    date_from: date,
    date_to: date,
) -> None:
    """Sincroniza anúncios do Meta Ads com título, texto, miniatura e métricas agregadas."""
    creative_since = min(date_from, date_to - timedelta(days=90))
    base = f"https://graph.facebook.com/{settings.meta_ads_api_version}/act_{account_id}"
    try:
        ad_items = _fetch_insights(
            client,
            f"{base}/ads",
            {
                "access_token": access_token,
                "fields": "id,name,effective_status,campaign_id,campaign{name},creative{object_type,title,body,thumbnail_url,image_url,asset_feed_spec}",
                "limit": "100",
            },
        )
        insight_items = _fetch_insights(
            client,
            f"{base}/insights",
            {
                "access_token": access_token,
                "level": "ad",
                "time_range": f'{{"since":"{creative_since.isoformat()}","until":"{date_to.isoformat()}"}}',
                "fields": "ad_id,ad_name,campaign_id,campaign_name,impressions,clicks,spend,actions,action_values",
                "limit": "500",
            },
        )
    except Exception as exc:
        logger.warning("Falha ao sincronizar criativos Meta Ads act_%s: %s", account_id, exc)
        return

    ads_meta = {str(a["id"]): a for a in ad_items if a.get("id")}
    ins_by_ad = {str(i["ad_id"]): i for i in insight_items if i.get("ad_id")}
    all_ad_ids = list(dict.fromkeys([*ins_by_ad.keys(), *ads_meta.keys()]))
    rows: list[dict[str, Any]] = []

    for ad_id in all_ad_ids:
        meta = ads_meta.get(ad_id) or {}
        ins = ins_by_ad.get(ad_id) or {}
        impressions = int(_number(ins.get("impressions")))
        clicks = int(_number(ins.get("clicks")))
        spend_cents = round(_number(ins.get("spend")) * 100)
        status = meta.get("effective_status")
        if impressions == 0 and spend_cents == 0 and status != "ACTIVE":
            continue

        creative = meta.get("creative") or {}
        actions = ins.get("actions") or []
        action_values = ins.get("action_values") or []
        leads = sum(_number(a.get("value")) for a in actions if _matches(a.get("action_type"), LEAD_ACTION_TOKENS))
        conversions = sum(_number(a.get("value")) for a in actions if _matches(a.get("action_type"), CONVERSION_ACTION_TOKENS))
        revenue = sum(_number(a.get("value")) for a in action_values if _matches(a.get("action_type"), CONVERSION_ACTION_TOKENS))
        campaign_obj = meta.get("campaign") if isinstance(meta.get("campaign"), dict) else {}

        ad_name = ins.get("ad_name") or meta.get("name") or ad_id
        rows.append(
            {
                "workspace_id": workspace_id,
                "client_id": client_id,
                "platform": "meta_ads",
                "ad_id": ad_id,
                "ad_name": ad_name,
                "campaign_id": ins.get("campaign_id") or meta.get("campaign_id"),
                "campaign_name": ins.get("campaign_name") or campaign_obj.get("name"),
                "format": _meta_creative_format(creative.get("object_type"), creative),
                "status": status,
                "headline": (creative.get("title") or ad_name)[:200],
                "body": (creative.get("body") or "")[:500] or None,
                "thumbnail_url": creative.get("image_url") or creative.get("thumbnail_url"),
                "impressions": impressions,
                "clicks": clicks,
                "spend_cents": spend_cents,
                "conversions": int(conversions),
                "leads": int(leads),
                "revenue_cents": round(revenue * 100),
                "date_from": creative_since,
                "date_to": date_to,
            }
        )

    upsert_rows(
        conn,
        "workspace_ad_creatives",
        (
            "workspace_id", "client_id", "platform", "ad_id", "ad_name", "campaign_id",
            "campaign_name", "format", "status", "headline", "body", "thumbnail_url",
            "impressions", "clicks", "spend_cents", "conversions", "leads", "revenue_cents",
            "date_from", "date_to",
        ),
        ("workspace_id", "platform", "ad_id"),
        rows,
    )


def _fetch_insights(client: httpx.Client, endpoint: str, params: dict[str, str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    url: str | None = endpoint
    request_params: dict[str, str] | None = params
    while url:
        response = client.get(url, params=request_params)
        response.raise_for_status()
        payload = response.json()
        if "error" in payload:
            raise RuntimeError(f"Meta Graph API: {payload['error'].get('message', payload['error'])}")
        rows.extend(payload.get("data", []))
        next_url = payload.get("paging", {}).get("next")
        url = next_url
        request_params = None  # next já vem com todos os query params embutidos
    return rows


def _row(workspace_id: UUID, client_id: UUID, account_id: str, account_name: str, item: dict[str, Any]) -> dict[str, Any]:
    actions = item.get("actions") or []
    action_values = item.get("action_values") or []
    leads = sum(_number(a.get("value")) for a in actions if _matches(a.get("action_type"), LEAD_ACTION_TOKENS))
    conversions = sum(_number(a.get("value")) for a in actions if _matches(a.get("action_type"), CONVERSION_ACTION_TOKENS))
    revenue = sum(_number(a.get("value")) for a in action_values if _matches(a.get("action_type"), CONVERSION_ACTION_TOKENS))
    return {
        "workspace_id": workspace_id,
        "client_id": client_id,
        "date": item.get("date_start"),
        "account_id": account_id,
        "account_name": account_name,
        "campaign_id": item.get("campaign_id"),
        "campaign_name": item.get("campaign_name"),
        "impressions": int(_number(item.get("impressions"))),
        "clicks": int(_number(item.get("clicks"))),
        "spend_cents": round(_number(item.get("spend")) * 100),
        "conversions": int(conversions),
        "leads": int(leads),
        "revenue_cents": round(revenue * 100),
    }


def _matches(action_type: str | None, tokens: tuple[str, ...]) -> bool:
    value = (action_type or "").lower()
    return any(token in value for token in tokens)


def _number(value: Any) -> float:
    if value is None or value == "":
        return 0.0
    return float(value)
