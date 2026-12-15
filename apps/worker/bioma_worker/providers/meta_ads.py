import logging
import unicodedata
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
    _sync_audience_breakdowns(conn, client, settings, access_token, account_id, workspace_id, client_id, date_to)
    return count


def _meta_creative_format(object_type: str | None, creative: dict[str, Any]) -> str:
    otype = (object_type or "").upper()
    if otype == "VIDEO":
        return "video"
    feed_spec = creative.get("asset_feed_spec") or {}
    if isinstance(feed_spec, dict) and len(feed_spec.get("images") or []) > 1:
        return "carrossel"
    return "imagem"


def _is_low_res_thumb(url: str | None) -> bool:
    return bool(url and ("_p64x64_" in url or "_p128x128_" in url or "p64x64" in url))


def _resolve_creative_thumbnail(
    client: httpx.Client,
    api_version: str,
    access_token: str,
    creative: dict[str, Any],
    ig_covers: dict[str, str],
    creative_cache: dict[str, str | None],
) -> str | None:
    """Resolve a capa na maior resolução disponível (image_url, story_spec, post IG ou creative HD)."""
    story = creative.get("object_story_spec") if isinstance(creative.get("object_story_spec"), dict) else {}
    video_img = (story.get("video_data") or {}).get("image_url") if isinstance(story.get("video_data"), dict) else None
    link_img = (story.get("link_data") or {}).get("picture") if isinstance(story.get("link_data"), dict) else None
    photo_img = (story.get("photo_data") or {}).get("url") if isinstance(story.get("photo_data"), dict) else None
    ig_media_id = str(creative.get("effective_instagram_media_id") or "").strip()
    ig_img = ig_covers.get(ig_media_id) if ig_media_id else None

    for candidate in (creative.get("image_url"), video_img, photo_img, ig_img, link_img):
        if candidate and not _is_low_res_thumb(candidate):
            return str(candidate)

    fallback = creative.get("thumbnail_url")
    creative_id = str(creative.get("id") or "").strip()
    if creative_id and (not fallback or _is_low_res_thumb(fallback)):
        if creative_id not in creative_cache:
            hd_url: str | None = None
            try:
                resp = client.get(
                    f"https://graph.facebook.com/{api_version}/{creative_id}",
                    params={
                        "access_token": access_token,
                        "fields": "image_url,thumbnail_url",
                        "thumbnail_width": "720",
                        "thumbnail_height": "720",
                    },
                )
                if resp.status_code == 200:
                    data = resp.json() or {}
                    hd_url = data.get("image_url") or data.get("thumbnail_url")
            except Exception as exc:  # noqa: BLE001
                logger.debug("Falha ao buscar miniatura HD do criativo %s: %s", creative_id, exc)
            creative_cache[creative_id] = hd_url
        if creative_cache[creative_id]:
            return creative_cache[creative_id]
    return fallback or link_img or ig_img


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
                "fields": (
                    "id,name,effective_status,campaign_id,campaign{name},"
                    "creative{id,object_type,title,body,thumbnail_url,image_url,asset_feed_spec,"
                    "effective_instagram_media_id,object_story_spec{video_data{image_url},link_data{picture},photo_data{url}}}"
                ),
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
    ig_covers: dict[str, str] = {}
    if all_ad_ids:
        ig_rows = conn.execute(
            """
            select ig_media_id, coalesce(thumbnail_url, media_url) as cover_url
            from workspace_instagram_posts
            where workspace_id = %s and coalesce(thumbnail_url, media_url) is not null
            """,
            (workspace_id,),
        ).fetchall()
        ig_covers = {str(r["ig_media_id"]): str(r["cover_url"]) for r in ig_rows if r.get("cover_url")}
    creative_cache: dict[str, str | None] = {}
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
                "thumbnail_url": _resolve_creative_thumbnail(
                    client,
                    settings.meta_ads_api_version,
                    access_token,
                    creative,
                    ig_covers,
                    creative_cache,
                ),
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


_BR_STATE_BY_NAME: dict[str, tuple[str, str]] = {
    "acre": ("AC", "Acre"),
    "alagoas": ("AL", "Alagoas"),
    "amapa": ("AP", "Amapá"),
    "amazonas": ("AM", "Amazonas"),
    "bahia": ("BA", "Bahia"),
    "ceara": ("CE", "Ceará"),
    "distrito federal": ("DF", "Distrito Federal"),
    "federal district": ("DF", "Distrito Federal"),
    "espirito santo": ("ES", "Espírito Santo"),
    "goias": ("GO", "Goiás"),
    "maranhao": ("MA", "Maranhão"),
    "mato grosso": ("MT", "Mato Grosso"),
    "mato grosso do sul": ("MS", "Mato Grosso do Sul"),
    "minas gerais": ("MG", "Minas Gerais"),
    "para": ("PA", "Pará"),
    "paraiba": ("PB", "Paraíba"),
    "parana": ("PR", "Paraná"),
    "pernambuco": ("PE", "Pernambuco"),
    "piaui": ("PI", "Piauí"),
    "rio de janeiro": ("RJ", "Rio de Janeiro"),
    "rio grande do norte": ("RN", "Rio Grande do Norte"),
    "rio grande do sul": ("RS", "Rio Grande do Sul"),
    "rondonia": ("RO", "Rondônia"),
    "roraima": ("RR", "Roraima"),
    "santa catarina": ("SC", "Santa Catarina"),
    "sao paulo": ("SP", "São Paulo"),
    "sergipe": ("SE", "Sergipe"),
    "tocantins": ("TO", "Tocantins"),
}

_GENDER_LABEL = {
    "female": ("female", "Feminino"),
    "male": ("male", "Masculino"),
    "unknown": ("unknown", "Não informado"),
}


def _plain_meta_text(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(ch)
    ).strip()


def _normalize_br_region(raw: str | None) -> tuple[str, str] | None:
    if not raw:
        return None
    norm = _plain_meta_text(raw)
    if norm.startswith("state of "):
        norm = norm[9:].strip()
    if norm in _BR_STATE_BY_NAME:
        return _BR_STATE_BY_NAME[norm]
    for name, pair in _BR_STATE_BY_NAME.items():
        if norm == pair[0].lower() or norm.startswith(f"{name},") or f" {name}" in norm:
            return pair
    return None


def _sync_audience_breakdowns(
    conn,
    client: httpx.Client,
    settings,
    access_token: str,
    account_id: str,
    workspace_id: UUID,
    client_id: UUID,
    date_to: date,
) -> None:
    """Sincroniza desempenho por estado (UF) e demografia (idade/gênero) no Meta Ads para 30d e 90d."""
    endpoint = f"https://graph.facebook.com/{settings.meta_ads_api_version}/act_{account_id}/insights"
    rows_to_upsert: list[dict[str, Any]] = []

    for window_days in (30, 90):
        since = date_to - timedelta(days=window_days)
        time_range = f'{{"since":"{since.isoformat()}","until":"{date_to.isoformat()}"}}'

        # 1. Breakdown por região (estados brasileiros)
        try:
            region_items = _fetch_insights(
                client,
                endpoint,
                {
                    "access_token": access_token,
                    "level": "account",
                    "breakdowns": "region",
                    "time_range": time_range,
                    "fields": "impressions,clicks,spend,actions",
                    "limit": "500",
                },
            )
            by_uf: dict[str, dict[str, Any]] = {}
            for item in region_items:
                resolved = _normalize_br_region(item.get("region"))
                if not resolved:
                    continue
                uf, label = resolved
                actions = item.get("actions") or []
                leads = int(sum(_number(a.get("value")) for a in actions if _matches(a.get("action_type"), LEAD_ACTION_TOKENS)))
                conversions = int(sum(_number(a.get("value")) for a in actions if _matches(a.get("action_type"), CONVERSION_ACTION_TOKENS)))
                bucket = by_uf.setdefault(
                    uf,
                    {
                        "workspace_id": workspace_id,
                        "client_id": client_id,
                        "platform": "meta_ads",
                        "window_days": window_days,
                        "breakdown_type": "region",
                        "dimension_key": uf,
                        "dimension_label": label,
                        "impressions": 0,
                        "clicks": 0,
                        "spend_cents": 0,
                        "conversions": 0,
                        "leads": 0,
                        "date_from": since,
                        "date_to": date_to,
                    },
                )
                bucket["impressions"] += int(_number(item.get("impressions")))
                bucket["clicks"] += int(_number(item.get("clicks")))
                bucket["spend_cents"] += round(_number(item.get("spend")) * 100)
                bucket["conversions"] += conversions
                bucket["leads"] += leads
            rows_to_upsert.extend(by_uf.values())
        except Exception as exc:  # noqa: BLE001
            logger.warning("Falha ao sincronizar breakdown regional Meta Ads (%dd): %s", window_days, exc)

        # 2. Breakdown por idade e gênero
        try:
            demo_items = _fetch_insights(
                client,
                endpoint,
                {
                    "access_token": access_token,
                    "level": "account",
                    "breakdowns": "age,gender",
                    "time_range": time_range,
                    "fields": "impressions,clicks,spend,actions",
                    "limit": "500",
                },
            )
            by_age: dict[str, dict[str, Any]] = {}
            by_gender: dict[str, dict[str, Any]] = {}
            for item in demo_items:
                impr = int(_number(item.get("impressions")))
                clicks = int(_number(item.get("clicks")))
                spend_cents = round(_number(item.get("spend")) * 100)
                actions = item.get("actions") or []
                leads = int(sum(_number(a.get("value")) for a in actions if _matches(a.get("action_type"), LEAD_ACTION_TOKENS)))
                conversions = int(sum(_number(a.get("value")) for a in actions if _matches(a.get("action_type"), CONVERSION_ACTION_TOKENS)))

                age_key = str(item.get("age") or "unknown").strip() or "unknown"
                age_label = "Não informado" if age_key.lower() == "unknown" else f"{age_key} anos"
                ab = by_age.setdefault(
                    age_key,
                    {
                        "workspace_id": workspace_id,
                        "client_id": client_id,
                        "platform": "meta_ads",
                        "window_days": window_days,
                        "breakdown_type": "age",
                        "dimension_key": age_key,
                        "dimension_label": age_label,
                        "impressions": 0,
                        "clicks": 0,
                        "spend_cents": 0,
                        "conversions": 0,
                        "leads": 0,
                        "date_from": since,
                        "date_to": date_to,
                    },
                )
                ab["impressions"] += impr
                ab["clicks"] += clicks
                ab["spend_cents"] += spend_cents
                ab["conversions"] += conversions
                ab["leads"] += leads

                raw_gender = str(item.get("gender") or "unknown").strip().lower()
                g_key, g_label = _GENDER_LABEL.get(raw_gender, ("unknown", "Não informado"))
                gb = by_gender.setdefault(
                    g_key,
                    {
                        "workspace_id": workspace_id,
                        "client_id": client_id,
                        "platform": "meta_ads",
                        "window_days": window_days,
                        "breakdown_type": "gender",
                        "dimension_key": g_key,
                        "dimension_label": g_label,
                        "impressions": 0,
                        "clicks": 0,
                        "spend_cents": 0,
                        "conversions": 0,
                        "leads": 0,
                        "date_from": since,
                        "date_to": date_to,
                    },
                )
                gb["impressions"] += impr
                gb["clicks"] += clicks
                gb["spend_cents"] += spend_cents
                gb["conversions"] += conversions
                gb["leads"] += leads

            rows_to_upsert.extend(by_age.values())
            rows_to_upsert.extend(by_gender.values())
        except Exception as exc:  # noqa: BLE001
            logger.warning("Falha ao sincronizar breakdown demográfico Meta Ads (%dd): %s", window_days, exc)

    if rows_to_upsert:
        upsert_rows(
            conn,
            "workspace_ads_audience_breakdowns",
            (
                "workspace_id", "client_id", "platform", "window_days", "breakdown_type",
                "dimension_key", "dimension_label", "impressions", "clicks", "spend_cents",
                "conversions", "leads", "date_from", "date_to",
            ),
            ("workspace_id", "platform", "window_days", "breakdown_type", "dimension_key"),
            rows_to_upsert,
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
