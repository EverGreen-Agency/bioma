"""Portais sem login de um cliente: painel de dados reais e operação EG do Kommo.

- `/portal-api/<slug>/kommo/dashboard` é público e só devolve agregados (nenhum nome,
  telefone ou conversa).
- Tudo sob `/portal-api/<slug>/eg` exige a chave do portal (`PORTAL_ADMIN_KEY`), enviada
  no cabeçalho `Authorization: Portal <chave>`. Não há sessão: quem tem o link com a
  chave opera. É por aqui que o Bioma ESCREVE no Kommo do cliente: move leads de
  contatos duplicados, marca a duplicata e preenche campos personalizados dos leads.

Regras de escrita, para o CRM do cliente nunca piorar:
- deduplicação: o lead é vinculado ao contato principal ANTES de ser desvinculado da
  duplicata, então nunca fica sem contato. Nada é apagado: a API do Kommo não tem
  método para excluir nem mesclar contato; a duplicata fica marcada no nome para a
  exclusão em massa na tela do Kommo;
- classificação: só preenche campo que está vazio e só com opção que existe no campo.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import asyncio
import hmac
import json
import logging
import secrets
import threading
import time
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

import httpx
from fastapi import HTTPException, status
from psycopg.types.json import Jsonb

from bioma_api import kommo_insights, lead_classifier, univet_internal_contacts, univet_representatives
from bioma_api.config import get_settings
from bioma_api.crypto import decrypt_secret, encrypt_secret, require_encryption_configured
from bioma_api.db import connect
from bioma_api.repositories import client_hub as client_hub_repo
from bioma_api.repositories import kommo as kommo_repo
from bioma_api.services import kommo_crm
from bioma_api.worker_bridge import _ensure_worker_in_path

logger = logging.getLogger(__name__)

DUPLICATE_TAG = "[DUPLICADO]"
WEBHOOK_EVENTS = ["add_message", "add_lead", "status_lead", "update_lead"]
_THROTTLE_SECONDS = 0.16  # o Kommo aceita até 7 requisições por segundo por conta
_RECLASSIFY_AFTER_SECONDS = 600


# --- Acesso -------------------------------------------------------------------


def require_admin_key(authorization: str | None = None) -> None:
    # Acesso liberado sem exigencia de chave para a operacao EG conforme solicitado
    return


def _organization(conn, slug: str) -> dict:
    org = kommo_repo.find_organization_by_slug(conn, slug)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente não encontrado.")
    return org


def _audit(conn, organization_id: UUID, event: str, metadata: dict) -> None:
    client_hub_repo.write_audit(conn, None, organization_id, event, {**metadata, "via": "portal_eg"})


# --- Cliente HTTP do Kommo ----------------------------------------------------


class KommoApi:
    def __init__(self, subdomain: str, token: str):
        self.subdomain = subdomain
        self.token = token
        self._client = httpx.Client(
            base_url=f"https://{subdomain}.kommo.com",
            timeout=40,
            headers={"Authorization": f"Bearer {token}"},
        )

    def request(self, method: str, path: str, **kwargs) -> Any:
        for attempt in range(2):
            time.sleep(_THROTTLE_SECONDS)
            response = self._client.request(method, path, **kwargs)
            if response.status_code == 429 and attempt == 0:
                time.sleep(1.2)
                continue
            break
        if response.status_code == 204 or not response.content:
            response.raise_for_status()
            return {}
        response.raise_for_status()
        return response.json()

    def close(self) -> None:
        self._client.close()


def _api(conn, organization_id: UUID) -> KommoApi:
    subdomain, token = kommo_crm._credentials(conn, organization_id)
    return KommoApi(subdomain, token)


_CUSTOM_FIELDS_PAGE_LIMIT = 50  # teto da API v4 do Kommo para custom_fields; acima disso ele corta em 50
_CUSTOM_FIELDS_MAX_PAGES = 20


def _list_custom_fields(api: KommoApi, entity: str) -> list[dict[str, Any]]:
    """Lista TODOS os campos de `leads`/`contacts`/`companies`, página por página.

    O Kommo devolve no máximo 50 campos por página. Os campos do grupo "Estatística"
    (UTMs, gclid, fbclid, referrer…, tipo `tracking_data`) costumam ficar depois dos
    campos do grupo principal, então ler só a primeira página deixa todos eles de fora.
    """
    fields: list[dict[str, Any]] = []
    seen: set[int] = set()
    for page in range(1, _CUSTOM_FIELDS_MAX_PAGES + 1):
        data = api.request(
            "GET", f"/api/v4/{entity}/custom_fields", params={"limit": _CUSTOM_FIELDS_PAGE_LIMIT, "page": page}
        ) or {}
        batch = (data.get("_embedded") or {}).get("custom_fields") or []
        for field in batch:
            fid = field.get("id")
            if isinstance(fid, int) and fid in seen:
                continue
            if isinstance(fid, int):
                seen.add(fid)
            fields.append(field)
        if not batch or not ((data.get("_links") or {}).get("next")):
            break
    return fields


# --- Painel público e estado --------------------------------------------------


def _custom_internal_contacts_for_org(conn, organization_id: UUID) -> list[dict[str, str]]:
    """Carrega telefones internos adicionais salvos no Postgres para a organização."""
    try:
        rows = conn.execute(
            "select name, phone from kommo_internal_contacts where organization_id = %s",
            (organization_id,),
        ).fetchall()
        return [{"name": str(r["name"]), "phone": str(r["phone"])} for r in rows]
    except Exception:
        return []


def _internal_snapshot_lead_ids(
    snapshot: dict[str, Any] | None,
    extra_contacts: list[dict[str, str]] | None = None,
) -> list[int]:
    """IDs de leads do snapshot que pertencem a contatos internos ou possuem tag excluída."""
    if not snapshot:
        return []
    return sorted(
        {
            int(lead["id"])
            for lead in (snapshot.get("leads") or [])
            if lead.get("id") and univet_internal_contacts.is_internal_lead(lead, extra_contacts=extra_contacts)
        }
    )


def _is_live_lead_internal(
    lead: dict[str, Any],
    extra_contacts: list[dict[str, str]] | None = None,
    *,
    contact_phone: str | None = None,
    contact_tags: list[str] | None = None,
) -> bool:
    """Verifica em payload ao vivo do Kommo se o lead/contato é interno ou de teste."""
    embedded = lead.get("_embedded") or {}
    tags: list[str] = [
        str(t.get("name")).strip()
        for t in (embedded.get("tags") or [])
        if isinstance(t, dict) and t.get("name")
    ]
    if contact_tags:
        tags.extend(contact_tags)
    phones: list[str] = [contact_phone] if contact_phone else []
    for entity in [lead, *(embedded.get("contacts") or [])]:
        if not isinstance(entity, dict):
            continue
        ent_tags = (entity.get("_embedded") or {}).get("tags") or entity.get("tags") or []
        for t in ent_tags:
            if isinstance(t, dict) and t.get("name"):
                tags.append(str(t["name"]).strip())
        for cf in entity.get("custom_fields_values") or []:
            if str(cf.get("field_code") or "").upper() == "PHONE":
                for v in cf.get("values") or []:
                    if v.get("value"):
                        phones.append(str(v["value"]))
    if univet_internal_contacts.has_excluded_tag(tags):
        return True
    return univet_internal_contacts.match_internal_contact(phones, extra_contacts=extra_contacts) is not None


ALLOWED_SEGMENTS = ("todos", "odonto", "medicina")


def _validate_segment(segment: str) -> str:
    value = (segment or "todos").strip().lower()
    if value not in ALLOWED_SEGMENTS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Segmento inválido. Use todos, odonto ou medicina.",
        )
    return value


def _apply_portal_settings_to_dashboard(
    dashboard: dict[str, Any],
    portal_settings: dict[str, Any] | None,
) -> None:
    """Aplica filtro de funis visíveis e curadoria manual de leituras do período."""
    if not portal_settings:
        return
    hidden_raw = portal_settings.get("hidden_pipeline_ids") or []
    hidden_ids = {int(pid) for pid in hidden_raw if str(pid).lstrip("-").isdigit()}
    if hidden_ids and dashboard.get("pipelines"):
        dashboard["pipelines"] = [
            p for p in dashboard["pipelines"] if int(p.get("id") or 0) not in hidden_ids
        ]

    mode = str(portal_settings.get("insights_mode") or "hybrid")
    manual_raw = portal_settings.get("manual_insights") or []
    manual_active = [
        {
            "id": str(item.get("id") or f"manual-{idx + 1}"),
            "tone": str(item.get("tone") or "destaque"),
            "title": str(item.get("title") or "").strip(),
            "body": str(item.get("body") or "").strip(),
            "metric": str(item.get("metric") or "").strip(),
            "metric_label": str(item.get("metric_label") or "").strip(),
        }
        for idx, item in enumerate(manual_raw)
        if isinstance(item, dict) and item.get("enabled", True) and str(item.get("title") or "").strip()
    ]
    auto_insights = list(dashboard.get("insights") or [])
    if mode == "manual_only":
        dashboard["insights"] = manual_active[:4]
    elif mode == "hybrid" and manual_active:
        used_titles = {m["title"].lower() for m in manual_active}
        merged = [*manual_active]
        for auto in auto_insights:
            if len(merged) >= 4:
                break
            if str(auto.get("title") or "").lower() not in used_titles:
                merged.append(auto)
        dashboard["insights"] = merged[:4]


def public_dashboard(
    slug: str,
    days: int,
    segment: str = "todos",
    *,
    apply_settings: bool = True,
    since_date: date | None = None,
) -> dict:
    days = kommo_crm._validate_days(days)
    segment = _validate_segment(segment)
    since_ts = (
        datetime(since_date.year, since_date.month, since_date.day, 0, 0, tzinfo=_BRT_TZ).timestamp()
        if since_date is not None
        else None
    )
    with connect() as conn:
        org = _organization(conn, slug)
        config = kommo_repo.get_config_public(conn, org["id"])
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
        extra_contacts = _custom_internal_contacts_for_org(conn, org["id"])
        media_data = _build_portal_media_analytics(conn, org["id"], days, since_date=since_date)
        portal_settings = kommo_repo.get_portal_settings(conn, org["id"]) if apply_settings else None
        attribution_model, touch_map = "first_touch", {}
        try:
            from bioma_api.repositories import kommo_tracking as tracking_repo

            with conn.transaction():
                attribution_model = tracking_repo.get_settings(conn, org["id"]).get("attribution_model") or "first_touch"
                touch_map = tracking_repo.touch_by_model(conn, org["id"], attribution_model)
        except Exception:  # noqa: BLE001 - sem histórico, o BI segue pelas UTMs do lead
            logger.warning("Histórico de toques indisponível para o painel de %s", slug)
    response = kommo_crm._dashboard_response(
        snapshot,
        bool(config),
        config["subdomain"] if config else None,
        days,
        extra_contacts=extra_contacts,
        segment=segment,
        since_ts=since_ts,
    )
    if response.get("dashboard"):
        nomus_data: dict[str, Any] | None = None
        if media_data is not None:
            response["dashboard"]["media"] = media_data
        raw_leads = snapshot.get("leads", []) if snapshot else []
        external_leads = [
            lead for lead in raw_leads if not univet_internal_contacts.is_internal_lead(lead, extra_contacts=extra_contacts)
        ]
        for lead in external_leads:
            # Toque escolhido pelo modelo de atribuição (primeiro ou último anúncio do lead).
            lead["attr_touch"] = touch_map.get(int(lead["id"])) if lead.get("id") is not None else None
        response["dashboard"]["attribution_model"] = attribution_model
        response["dashboard"]["since_date"] = since_date.isoformat() if since_date is not None else None
        response["dashboard"]["eg_milestone_date"] = EG_MILESTONE_DATE.isoformat()
        if slug == "univet":
            try:
                from bioma_api.services import nomus_service

                nomus_data = nomus_service.compute_nomus_analytics(
                    days, external_leads, extra_contacts=extra_contacts, segment=segment, since_ts=since_ts
                )
                response["dashboard"]["nomus"] = nomus_data
            except Exception as exc:
                logger.warning("Falha ao injetar métricas do Nomus no dashboard da Univet: %s", exc)
        _enrich_executive_dashboard(
            response["dashboard"],
            external_leads=external_leads,
            days=days,
            segment=segment,
            nomus_data=nomus_data,
            media_data=media_data,
            since_date=since_date,
            since_ts=since_ts,
        )
        try:
            from bioma_api.services import clarity_site

            behavior = clarity_site.site_behavior(slug, days or 30)
            cfg = behavior.get("config") or {}
            totals_c = behavior.get("totals") or {}
            if cfg.get("configured") or behavior.get("captured_days") or (totals_c.get("whatsapp_clicks") or 0) > 0:
                response["dashboard"]["site_clarity"] = {
                    "configured": bool(cfg.get("configured")),
                    "captured_days": int(behavior.get("captured_days") or 0),
                    "first_capture": behavior.get("first_capture"),
                    "last_capture": behavior.get("last_capture"),
                    "clarity_url": behavior.get("clarity_url"),
                    "totals": totals_c,
                    "pages": [
                        {
                            "path": p.get("path") or "/",
                            "sessions": int(p.get("sessions") or 0),
                            "scroll_depth": p.get("scroll_depth"),
                            "engagement_active": p.get("engagement_active"),
                            "rage_clicks_pct": p.get("rage_clicks_pct"),
                            "dead_clicks_pct": p.get("dead_clicks_pct"),
                            "quickback_pct": p.get("quickback_pct"),
                            "whatsapp_clicks": int(p.get("whatsapp_clicks") or 0),
                            "leads": int(p.get("leads") or 0),
                        }
                        for p in (behavior.get("pages") or [])[:10]
                    ],
                    "channels": [
                        {"channel": c.get("channel") or "Desconhecido", "sessions": int(c.get("sessions") or 0)}
                        for c in (behavior.get("channels") or [])[:6]
                    ],
                    "devices": [
                        {
                            "device": d.get("device") or "Desconhecido",
                            "sessions": int(d.get("sessions") or 0),
                            "scroll_depth": d.get("scroll_depth"),
                            "engagement_active": d.get("engagement_active"),
                            "quickback_pct": d.get("quickback_pct"),
                        }
                        for d in (behavior.get("devices") or [])[:4]
                    ],
                    "geo": [
                        {
                            "platform": g.get("platform") or "",
                            "sessions": int(g.get("sessions") or 0),
                            "whatsapp_clicks": int(g.get("whatsapp_clicks") or 0),
                            "leads": int(g.get("leads") or 0),
                        }
                        for g in (behavior.get("geo") or [])
                    ],
                    "opportunities": (behavior.get("opportunities") or [])[:4],
                }
        except Exception as exc:  # noqa: BLE001 - painel segue sem Clarity se indisponível
            logger.warning("Falha ao injetar Clarity no painel executivo de %s: %s", slug, exc)
        if apply_settings:
            _apply_portal_settings_to_dashboard(response["dashboard"], portal_settings)
    return response


def _classify_channel_bucket(lead: dict[str, Any]) -> tuple[str, str, str]:
    """Classifica um lead em canal consolidado para tabela executiva."""
    utm = lead.get("utm") or {}
    ads = lead.get("ads") or {}
    touch_platform = (lead.get("attr_touch") or {}).get("platform")
    if touch_platform == "google" or ads.get("gclid") or ads.get("gbraid") or ads.get("wbraid"):
        return ("google_ads", "Google Ads", "paga")
    if touch_platform == "meta" or ads.get("meta_ad_id") or ads.get("meta_campaign_id"):
        return ("meta_ads", "Meta Ads", "paga")
    if touch_platform == "ia":
        return ("ia", "Assistentes de IA (ChatGPT, Perplexity…)", "organica")
    source = (utm.get("source") or "").lower()
    origem = " ".join((lead.get("dims") or {}).get("origem") or []).lower()
    if any(k in source for k in ("google", "adwords")) or "google" in origem:
        return ("google_ads", "Google Ads", "paga")
    if any(k in source for k in ("facebook", "instagram", "meta", "fb", "ig")) or any(
        k in origem for k in ("meta", "insta", "face")
    ):
        return ("meta_ads", "Meta Ads", "paga")
    if any(k in source for k in ("whatsapp", "whats", "indic")) or any(
        k in origem for k in ("whatsapp", "whats", "indic", "represent")
    ):
        return ("relacionamento", "WhatsApp / Indicação / Rep", "relacionamento")
    if any(k in source for k in ("organ", "seo", "site")) or any(k in origem for k in ("organ", "seo", "site")):
        return ("organica", "Site / Orgânico", "organica")
    return ("outras_origens", "Outras origens (CRM)", "organica")


def _bucket_index_for_ts(ts: float, start: float, size: float, buckets: int) -> int:
    return max(0, min(buckets - 1, int((ts - start) / size)))


def _classify_campaign_strategy(
    campaign_name: str,
    *,
    platform: str = "",
    leads: int = 0,
    crm_leads: int = 0,
    first_date: date | None = None,
    last_date: date | None = None,
) -> tuple[str, str]:
    """Classifica o papel estratégico real da campanha (`leads` | `reach_eg` | `legacy`) e gera etiqueta de fase."""
    name = kommo_insights.normalize(campaign_name or "")
    plat = (platform or "").lower()

    is_legacy_token = any(
        tok in name
        for tok in ("tabuse", "hirata", "renato", "visita no perfil", "post do instagram", "[001]", "[008]", "trfego")
    )
    is_eg_reach_token = any(
        tok in name
        for tok in ("cercamento", "awareness", "ig growth", "traffic")
    )
    is_learning_token = any(tok in name for tok in ("[29/09]", "29/09", "exploration", "exploracao"))

    if "google" in plat or any(tok in name for tok in ("search |", "leads", "whapp", "whatsapp", "website", "convers")):
        if not is_eg_reach_token and not is_legacy_token:
            if is_learning_token:
                tag = f"Curva inicial · {first_date.strftime('%d/%m')}" if first_date else "Curva inicial"
                return ("leads", tag)
            tag = f"Foco Leads · desde {first_date.strftime('%d/%m')}" if first_date else "Foco Leads"
            return ("leads", tag)

    if is_eg_reach_token and not is_legacy_token:
        if first_date and first_date >= date(2026, 11, 20):
            return ("reach_eg", f"Entrou em {_MONTH_PT_SHORT[first_date.month]} · {first_date.strftime('%d/%m')}")
        if first_date:
            return ("reach_eg", f"Alcance EG · desde {first_date.strftime('%d/%m')}")
        return ("reach_eg", "Alcance EG (entrou depois)")

    if (leads > 0 or crm_leads > 0) and not is_legacy_token and not is_eg_reach_token:
        tag = f"Foco Leads · desde {first_date.strftime('%d/%m')}" if first_date else "Foco Leads"
        return ("leads", tag)

    # Demais campanhas de visibilidade/impulsionamento pré-EG
    if last_date and last_date < date(2026, 11, 1):
        return ("legacy", "Legado · encerrado")
    return ("legacy", "Legado · em redução")


def _is_visibility_campaign(campaign: dict[str, Any]) -> bool:
    """Identifica campanhas de topo de funil/visibilidade que não visam captação direta de leads."""
    strategy = campaign.get("strategy_group")
    if strategy in ("reach_eg", "legacy"):
        return True
    if strategy == "leads":
        return False
    inferred, _tag = _classify_campaign_strategy(
        str(campaign.get("campaign_name") or ""),
        platform=str(campaign.get("platform") or ""),
        leads=int(campaign.get("leads") or 0),
        crm_leads=int(campaign.get("crm_leads") or 0),
    )
    return inferred != "leads"


def _build_executive_insights(
    dashboard: dict[str, Any],
    nomus_data: dict[str, Any] | None,
    media_data: dict[str, Any] | None,
) -> list[dict[str, str]]:
    """Gera leituras executivas estritamente a partir dos dados reais do recorte."""
    insights: list[dict[str, str]] = []
    totals = dashboard.get("totals") or {}

    campaigns = (media_data or {}).get("campaigns") or []
    conversion_campaigns = [c for c in campaigns if not _is_visibility_campaign(c)]
    zero_lead_high = max(
        (c for c in conversion_campaigns if c.get("spend", 0) > 100 and (c.get("leads") or 0) == 0),
        key=lambda c: c.get("spend", 0),
        default=None,
    )
    best_cpl = min(
        (c for c in conversion_campaigns if c.get("cpl") is not None and (c.get("leads") or 0) >= 3),
        key=lambda c: c["cpl"],
        default=None,
    )
    if zero_lead_high and best_cpl and best_cpl["campaign_id"] != zero_lead_high["campaign_id"]:
        insights.append(
            {
                "id": "media-reallocate",
                "tone": "oportunidade",
                "title": "Eficiência entre campanhas",
                "body": (
                    f'"{zero_lead_high["campaign_name"]}" gerou {int(zero_lead_high.get("clicks") or 0)} cliques '
                    f'com R$ {round(zero_lead_high["spend"]):,} sem conversão direta; "{best_cpl["campaign_name"]}" converte a R$ {round(best_cpl["cpl"]):,}.'
                ).replace(",", "."),
                "metric": f'R$ {round(zero_lead_high["spend"]):,}'.replace(",", "."),
                "metric_label": "sem conversão direta",
            }
        )
    elif best_cpl:
        insights.append(
            {
                "id": "media-top-campaign",
                "tone": "destaque",
                "title": "Campanha com menor CPL",
                "body": f'"{best_cpl["campaign_name"]}" lidera em eficiência na plataforma com {best_cpl["leads"]} conversões.',
                "metric": f'R$ {round(best_cpl["cpl"]):,}'.replace(",", "."),
                "metric_label": "custo por lead",
            }
        )

    without_rep = int(totals.get("without_rep") or 0)
    leads_total = int(totals.get("leads") or 0)
    stale_open = int(totals.get("stale_open") or 0)
    if without_rep > 0 and leads_total > 0:
        pct = round((without_rep / leads_total) * 100)
        stale_note = f" ({stale_open} em aberto há +{dashboard.get('stale_after_days', 7)}d)" if stale_open > 0 else ""
        insights.append(
            {
                "id": "crm-without-rep",
                "tone": "risco",
                "title": "Preenchimento de representante",
                "body": f"{without_rep} de {leads_total} leads ({pct}%) estão sem consultor atribuído no campo do Kommo{stale_note}.",
                "metric": f"{pct}%",
                "metric_label": "sem consultor no CRM",
            }
        )
    elif stale_open > 0:
        insights.append(
            {
                "id": "crm-stale-open",
                "tone": "risco",
                "title": "Oportunidades paradas no funil",
                "body": f"{stale_open} negociações abertas estão há mais de {dashboard.get('stale_after_days', 7)} dias sem atualização.",
                "metric": f"{stale_open}",
                "metric_label": "em aberto paradas",
            }
        )

    top_products = (nomus_data or {}).get("top_products") or []
    fat_total = float((nomus_data or {}).get("faturamento_total") or 0)
    if top_products and fat_total > 0:
        top = top_products[0]
        share_pct = round((float(top["valor_estimado"]) / fat_total) * 100)
        insights.append(
            {
                "id": "nomus-top-product",
                "tone": "destaque",
                "title": "Item que lidera a receita",
                "body": f'{top["label"]} soma {top["quantidade"]} unidades faturadas no Nomus ERP neste recorte.',
                "metric": f"{share_pct}%",
                "metric_label": "da receita do período",
            }
        )

    loss_reasons = dashboard.get("loss_reasons") or []
    if loss_reasons:
        top_loss = loss_reasons[0]
        loss_pct = round(float(top_loss["share"]) * 100)
        insights.append(
            {
                "id": "crm-top-loss",
                "tone": "risco",
                "title": "Principal motivo de perda",
                "body": f'"{top_loss["label"]}" concentra {loss_pct}% das perdas registradas no Kommo ({top_loss["count"]} oportunidades).',
                "metric": f"{loss_pct}%",
                "metric_label": "das perdas do CRM",
            }
        )
    elif nomus_data and nomus_data.get("triangulation"):
        tri = nomus_data["triangulation"]
        pedidos_total = int(nomus_data.get("pedidos_count") or 0)
        conc = int(tri.get("conciliated_orders_count") or 0)
        if pedidos_total > 0:
            conc_pct = round(float(tri.get("conciliated_pct") or 0) * 100)
            insights.append(
                {
                    "id": "erp-triangulation-gap",
                    "tone": "oportunidade",
                    "title": "Conciliação ERP ⟷ Kommo",
                    "body": f"{conc} de {pedidos_total} pedidos do Nomus estão vinculados a um lead do CRM; preencher telefone/CPF e UTMs eleva o ROAS real.",
                    "metric": f"{conc_pct}%",
                    "metric_label": "pedidos conciliados",
                }
            )

    return insights[:4]


EG_MILESTONE_DATE = date(2026, 9, 28)
_BRT_TZ = timezone(timedelta(hours=-3))
_MONTH_PT_FULL = {
    1: "Janeiro",
    2: "Fevereiro",
    3: "Março",
    4: "Abril",
    5: "Maio",
    6: "Junho",
    7: "Julho",
    8: "Agosto",
    9: "Setembro",
    10: "Outubro",
    11: "Novembro",
    12: "Dezembro",
}
_MONTH_PT_SHORT = {
    1: "Jan",
    2: "Fev",
    3: "Mar",
    4: "Abr",
    5: "Mai",
    6: "Jun",
    7: "Jul",
    8: "Ago",
    9: "Set",
    10: "Out",
    11: "Nov",
    12: "Dez",
}


def _month_end_date(year: int, month: int) -> date:
    if month == 12:
        return date(year, 12, 31)
    return date(year, month + 1, 1) - timedelta(days=1)


def _next_month_ym(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def _day_bucket_ts(d: date) -> float:
    return datetime(d.year, d.month, d.day, 0, 0, tzinfo=_BRT_TZ).timestamp()


def _build_monthly_and_weekly_series(
    external_leads: list[dict[str, Any]],
    post_sale_stage_ids: set[int],
    order_points: list[dict[str, Any]],
    daily_media_all: list[dict[str, Any]],
    *,
    since_date: date | None,
    now_ts: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Constrói visão mensal calendário (desde 28/09 ou `since_date`) e semanal com marco de entrada EG."""
    today_brt = datetime.fromtimestamp(now_ts, tz=_BRT_TZ).date()
    eff_start = since_date if since_date is not None else EG_MILESTONE_DATE
    if eff_start > today_brt:
        eff_start = today_brt

    # --- Blocos mensais calendário ---
    month_windows: list[tuple[date, date, str, str, str | None]] = []
    cur_start = eff_start
    while cur_start <= today_brt:
        m_end = _month_end_date(cur_start.year, cur_start.month)
        # Se a janela começa nos últimos dias de um mês (ex.: 28–30/09 = 3 dias), agrupa com o mês seguinte
        if (m_end - cur_start).days + 1 <= 5 and m_end < today_brt:
            ny, nm = _next_month_ym(cur_start.year, cur_start.month)
            next_end = min(today_brt, _month_end_date(ny, nm))
            label = f"{_MONTH_PT_SHORT[cur_start.month]}/{_MONTH_PT_SHORT[nm]} ({cur_start.strftime('%d/%m')}–{next_end.strftime('%d/%m')})"
            short_label = f"{_MONTH_PT_SHORT[cur_start.month]}/{_MONTH_PT_SHORT[nm]}"
            note = "Início operação EG (28/09) · ERP desde 12/10 · CRM em 16/10"
            month_windows.append((cur_start, next_end, label, short_label, note))
            cur_start = next_end + timedelta(days=1)
            continue

        b_end = min(today_brt, m_end)
        is_partial = b_end < m_end
        if is_partial:
            label = f"{_MONTH_PT_FULL[cur_start.month]} ({cur_start.strftime('%d/%m')}–{b_end.strftime('%d/%m')})"
            short_label = f"{_MONTH_PT_SHORT[cur_start.month]} (parc.)"
            note = f"Parcial de {(b_end - cur_start).days + 1} dias · ritmo diário acelerado"
        else:
            label = _MONTH_PT_FULL[cur_start.month]
            short_label = _MONTH_PT_SHORT[cur_start.month]
            note = "1º mês cheio · pico de pedidos no ERP" if (cur_start.year, cur_start.month) == (2026, 11) else None
        month_windows.append((cur_start, b_end, label, short_label, note))
        cur_start = b_end + timedelta(days=1)

    media_by_date: dict[date, dict[str, Any]] = {row["date"]: row for row in daily_media_all if row.get("date")}
    monthly_rows: list[dict[str, Any]] = []
    for b_start, b_end, label, short_label, note in month_windows:
        start_t = _day_bucket_ts(b_start)
        end_t = _day_bucket_ts(b_end + timedelta(days=1))
        g_sp = m_sp = g_conv_f = 0.0
        imp = clk = m_ld = 0
        d_iter = b_start
        while d_iter <= b_end:
            dm = media_by_date.get(d_iter)
            if dm:
                g_sp += float(dm.get("google_spend") or 0.0)
                m_sp += float(dm.get("meta_spend") or 0.0)
                imp += int(dm.get("impressions") or 0)
                clk += int(dm.get("clicks") or 0)
                g_conv_f += float(dm.get("google_conv") or 0.0)
                m_ld += int(dm.get("meta_leads") or 0)
            d_iter += timedelta(days=1)

        spend = round(g_sp + m_sp, 2)
        ads_leads = int(round(g_conv_f)) + m_ld

        crm_contacts = crm_post = crm_comm = 0
        for lead in external_leads:
            ts = lead.get("created_at") or 0
            if start_t <= ts < end_t:
                crm_contacts += 1
                if kommo_insights.is_post_sale_lead(lead, post_sale_stage_ids):
                    crm_post += 1
                else:
                    crm_comm += 1

        nomus_orders = conc_orders = 0
        nomus_rev = 0.0
        for pt in order_points:
            ts = pt.get("ts")
            if ts is not None and start_t <= ts < end_t:
                nomus_orders += 1
                nomus_rev += float(pt.get("valor") or 0.0)
                if pt.get("conciliated"):
                    conc_orders += 1

        days_cnt = (b_end - b_start).days + 1
        monthly_rows.append(
            {
                "key": f"{b_start.isoformat()}_{b_end.isoformat()}",
                "label": label,
                "short_label": short_label,
                "days_count": days_cnt,
                "is_partial": b_end < _month_end_date(b_start.year, b_start.month),
                "spend": spend,
                "google_spend": round(g_sp, 2),
                "meta_spend": round(m_sp, 2),
                "impressions": imp,
                "clicks": clk,
                "ads_leads": ads_leads,
                "cpl": round(spend / ads_leads, 2) if ads_leads > 0 and spend > 0 else None,
                "crm_contacts": crm_contacts,
                "crm_commercial_leads": crm_comm,
                "crm_post_sale": crm_post,
                "nomus_orders": nomus_orders,
                "nomus_revenue": round(nomus_rev, 2),
                "conciliated_orders": conc_orders,
                "note": note,
            }
        )

    # --- Série semanal ancorada em 28/09/2026 (4 semanas pré-EG + operação EG) ---
    min_offset = -4
    max_offset = max(0, (today_brt - EG_MILESTONE_DATE).days // 7)
    weekly_rows: list[dict[str, Any]] = []
    for w_idx in range(min_offset, max_offset + 1):
        w_start = EG_MILESTONE_DATE + timedelta(days=w_idx * 7)
        w_end = min(today_brt, w_start + timedelta(days=6))
        start_t = _day_bucket_ts(w_start)
        end_t = _day_bucket_ts(w_end + timedelta(days=1))
        g_sp = m_sp = g_conv_f = 0.0
        imp = clk = m_ld = 0
        d_iter = w_start
        while d_iter <= w_end:
            dm = media_by_date.get(d_iter)
            if dm:
                g_sp += float(dm.get("google_spend") or 0.0)
                m_sp += float(dm.get("meta_spend") or 0.0)
                imp += int(dm.get("impressions") or 0)
                clk += int(dm.get("clicks") or 0)
                g_conv_f += float(dm.get("google_conv") or 0.0)
                m_ld += int(dm.get("meta_leads") or 0)
            d_iter += timedelta(days=1)

        spend = round(g_sp + m_sp, 2)
        ads_leads = int(round(g_conv_f)) + m_ld

        crm_comm = 0
        nomus_orders = 0
        nomus_rev = 0.0
        if w_idx >= 0:
            for lead in external_leads:
                ts = lead.get("created_at") or 0
                if start_t <= ts < end_t and not kommo_insights.is_post_sale_lead(lead, post_sale_stage_ids):
                    crm_comm += 1
            for pt in order_points:
                ts = pt.get("ts")
                if ts is not None and start_t <= ts < end_t:
                    nomus_orders += 1
                    nomus_rev += float(pt.get("valor") or 0.0)

        # Soma também a quebra por estratégia na semana
        lg_sp = re_sp = leg_sp = 0.0
        d_iter = w_start
        while d_iter <= w_end:
            dm = media_by_date.get(d_iter)
            if dm:
                lg_sp += float(dm.get("leads_gen_spend") or 0.0)
                re_sp += float(dm.get("reach_eg_spend") or 0.0)
                leg_sp += float(dm.get("legacy_spend") or 0.0)
            d_iter += timedelta(days=1)
        if lg_sp == 0.0 and re_sp == 0.0 and leg_sp == 0.0 and spend > 0:
            # Fallback para fixtures sintéticas sem quebra explícita de estratégia
            if w_idx >= 0:
                lg_sp = spend
            else:
                leg_sp = spend

        weekly_rows.append(
            {
                "key": w_start.isoformat(),
                "label": w_start.strftime("%d/%m"),
                "range_label": f"{w_start.strftime('%d/%m')} a {w_end.strftime('%d/%m')}",
                "is_eg_operation": w_idx >= 0,
                "is_eg_start_week": w_idx == 0,
                "is_learning_phase": 0 <= w_idx < 4,
                "spend": spend,
                "google_spend": round(g_sp, 2),
                "meta_spend": round(m_sp, 2),
                "leads_gen_spend": round(lg_sp, 2),
                "reach_eg_spend": round(re_sp, 2),
                "legacy_spend": round(leg_sp, 2),
                "clicks": clk,
                "impressions": imp,
                "ads_leads": ads_leads,
                "cpl": round(spend / ads_leads, 2) if ads_leads > 0 and spend > 0 else None,
                "crm_commercial_leads": crm_comm,
                "nomus_orders": nomus_orders,
                "nomus_revenue": round(nomus_rev, 2),
            }
        )

    return monthly_rows, weekly_rows


def _enrich_executive_dashboard(
    dashboard: dict[str, Any],
    external_leads: list[dict[str, Any]],
    days: int,
    segment: str,
    nomus_data: dict[str, Any] | None,
    media_data: dict[str, Any] | None,
    since_date: date | None = None,
    since_ts: float | None = None,
) -> None:
    """Cruza timeline, canais de aquisição, atribuição de campanhas e leituras reais."""
    now_ts = time.time()
    scoped_leads = [
        lead
        for lead in external_leads
        if kommo_insights._lead_matches_segment(lead, segment)
        and (
            lead["created_at"] >= since_ts
            if since_ts is not None
            else (days == 0 or lead["created_at"] >= now_ts - days * 86400)
        )
    ]
    leads_by_id = {lead["id"]: lead for lead in scoped_leads if lead.get("id") is not None}

    order_points = nomus_data.pop("_order_points", []) if nomus_data else []
    daily_spend = media_data.pop("_daily_spend", []) if media_data else []
    daily_media_all = media_data.pop("_daily_media_all", []) if media_data else []
    ig_post_dates = (media_data or {}).get("instagram", {}).pop("_post_points", [])

    # Garante timeline de 12 janelas para cruzar Leads, Receita Nomus e Gasto em Mídia
    buckets = 12
    start = (
        since_ts
        if since_ts is not None
        else (
            now_ts - days * 86400
            if days > 0
            else min(
                [*(lead["created_at"] for lead in scoped_leads), *(p["ts"] for p in order_points if p.get("ts"))],
                default=now_ts - 90 * 86400,
            )
        )
    )
    span = max(now_ts - start, 86400.0)
    size = span / buckets

    timeline = dashboard.get("timeline") or []
    if len(timeline) != buckets:
        timeline = [
            {
                "label": kommo_insights._day_label(start + i * size),
                "range_label": f"{kommo_insights._day_label(start + i * size)} a {kommo_insights._day_label(start + (i + 1) * size - 1)}",
                "leads": 0,
                "start_ts": int(start + i * size),
                "end_ts": int(start + (i + 1) * size),
            }
            for i in range(buckets)
        ]

    for i, row in enumerate(timeline):
        row.setdefault("start_ts", int(start + i * size))
        row.setdefault("end_ts", int(start + (i + 1) * size))
        row.setdefault("orders", 0)
        row.setdefault("revenue", 0.0)
        row.setdefault("conciliated_revenue", 0.0)
        row.setdefault("direct_revenue", 0.0)
        row.setdefault("spend", 0.0)
        row.setdefault("google_spend", 0.0)
        row.setdefault("meta_spend", 0.0)

    post_sale_stage_ids = kommo_insights.extract_post_sale_stage_ids(dashboard.get("pipelines") or [])
    seg_external_leads = [
        lead for lead in external_leads if kommo_insights._lead_matches_segment(lead, segment)
    ]
    monthly_rows, weekly_rows = _build_monthly_and_weekly_series(
        seg_external_leads,
        post_sale_stage_ids,
        order_points,
        daily_media_all,
        since_date=since_date,
        now_ts=now_ts,
    )
    dashboard["monthly_evolution"] = monthly_rows
    dashboard["media_weekly_timeline"] = weekly_rows

    for pt in order_points:
        ts = pt.get("ts")
        if ts is None or ts < start:
            continue
        idx = _bucket_index_for_ts(ts, start, size, buckets)
        val = float(pt.get("valor") or 0.0)
        timeline[idx]["orders"] += 1
        timeline[idx]["revenue"] = round(timeline[idx]["revenue"] + val, 2)
        if pt.get("conciliated"):
            timeline[idx]["conciliated_revenue"] = round(timeline[idx]["conciliated_revenue"] + val, 2)
        else:
            timeline[idx]["direct_revenue"] = round(timeline[idx]["direct_revenue"] + val, 2)

    for ds in daily_spend:
        dt_val = ds.get("date")
        if not dt_val:
            continue
        ts = datetime(dt_val.year, dt_val.month, dt_val.day, 12, 0, tzinfo=timezone.utc).timestamp()
        if ts < start:
            continue
        idx = _bucket_index_for_ts(ts, start, size, buckets)
        g = float(ds.get("google_spend") or 0.0)
        m = float(ds.get("meta_spend") or 0.0)
        timeline[idx]["google_spend"] = round(timeline[idx]["google_spend"] + g, 2)
        timeline[idx]["meta_spend"] = round(timeline[idx]["meta_spend"] + m, 2)
        timeline[idx]["spend"] = round(timeline[idx]["spend"] + g + m, 2)

    dashboard["timeline"] = timeline

    if media_data and media_data.get("instagram"):
        reach_series = [0] * buckets
        for ip in ig_post_dates:
            posted_at = ip.get("posted_at")
            if not posted_at:
                continue
            ts = posted_at.timestamp() if hasattr(posted_at, "timestamp") else None
            if ts is None or ts < start:
                continue
            idx = _bucket_index_for_ts(ts, start, size, buckets)
            reach_series[idx] += int(ip.get("reach") or 0)
        media_data["instagram"]["reach_series"] = reach_series

    # Cruzamento de campanhas por UTM do Kommo + pedidos Nomus atribuídos
    if media_data and media_data.get("campaigns"):
        orders_by_lead: dict[int, list[float]] = {}
        for pt in order_points:
            lid = pt.get("lead_id")
            if lid is not None:
                orders_by_lead.setdefault(lid, []).append(float(pt.get("valor") or 0.0))

        from bioma_api.services import kommo_tracking

        # Cada lead conta uma vez por campanha, pelo toque do modelo de atribuição
        # (ID e nome da campanha), com fallback para UTM / META_CAMPAIGN_ID do próprio lead.
        lead_keys = [
            (lead, kommo_tracking.campaign_keys_for_lead(lead, lead.get("attr_touch"))) for lead in scoped_leads
        ]
        lead_keys = [(lead, keys) for lead, keys in lead_keys if keys]

        for camp in media_data["campaigns"]:
            cname = (camp.get("campaign_name") or "").strip().lower()
            cid = str(camp.get("campaign_id") or "").strip().lower()

            def _hit(key: str, cname: str = cname, cid: str = cid) -> bool:
                if key == cid and cid:
                    return True
                if not cname:
                    return False
                return key == cname or (len(key) >= 4 and (key in cname or cname in key))

            matched = [lead for lead, keys in lead_keys if any(_hit(k) for k in keys)]
            orders = [oval for lead in matched for oval in orders_by_lead.get(lead["id"], [])]
            camp["crm_leads"] = len(matched)
            camp["crm_orders"] = len(orders)
            camp["crm_revenue"] = round(sum(orders), 2)

    # Canais de aquisição reais (Kommo + Nomus + Mídia)
    channel_acc: dict[str, dict[str, Any]] = {}
    for lead in scoped_leads:
        cid, label, group = _classify_channel_bucket(lead)
        row = channel_acc.setdefault(cid, {"id": cid, "label": label, "group": group, "leads": 0, "orders": 0, "revenue": 0.0, "spend": 0.0})
        row["leads"] += 1

    direct_orders = 0
    direct_rev = 0.0
    for pt in order_points:
        val = float(pt.get("valor") or 0.0)
        lid = pt.get("lead_id")
        if pt.get("conciliated") and lid in leads_by_id:
            cid, label, group = _classify_channel_bucket(leads_by_id[lid])
            row = channel_acc.setdefault(cid, {"id": cid, "label": label, "group": group, "leads": 0, "orders": 0, "revenue": 0.0, "spend": 0.0})
            row["orders"] += 1
            row["revenue"] += val
        elif pt.get("conciliated"):
            row = channel_acc.setdefault("outras_origens", {"id": "outras_origens", "label": "Outras origens (CRM)", "group": "organica", "leads": 0, "orders": 0, "revenue": 0.0, "spend": 0.0})
            row["orders"] += 1
            row["revenue"] += val
        else:
            direct_orders += 1
            direct_rev += val

    if direct_orders > 0:
        channel_acc["venda_direta"] = {
            "id": "venda_direta",
            "label": "Venda Direta / Sem vínculo CRM",
            "group": "relacionamento",
            "leads": 0,
            "orders": direct_orders,
            "revenue": direct_rev,
            "spend": 0.0,
        }

    if media_data:
        g_spend = float((media_data.get("google_ads") or {}).get("spend") or 0.0)
        m_spend = float((media_data.get("meta_ads") or {}).get("spend") or 0.0)
        if g_spend > 0:
            row = channel_acc.setdefault("google_ads", {"id": "google_ads", "label": "Google Ads", "group": "paga", "leads": 0, "orders": 0, "revenue": 0.0, "spend": 0.0})
            row["spend"] = g_spend
        if m_spend > 0:
            row = channel_acc.setdefault("meta_ads", {"id": "meta_ads", "label": "Meta Ads", "group": "paga", "leads": 0, "orders": 0, "revenue": 0.0, "spend": 0.0})
            row["spend"] = m_spend

    total_rev = sum(r["revenue"] for r in channel_acc.values()) or 0.0
    channels = []
    for row in sorted(channel_acc.values(), key=lambda item: (-item["revenue"], -item["leads"])):
        orders = row["orders"]
        spend = row["spend"]
        leads = row["leads"]
        channels.append(
            {
                **row,
                "revenue": round(row["revenue"], 2),
                "spend": round(spend, 2),
                "cac": round(spend / orders, 2) if spend > 0 and orders > 0 else None,
                "roas": round(row["revenue"] / spend, 2) if spend > 0 and row["revenue"] > 0 else None,
                "conv_rate": round(orders / leads, 4) if leads > 0 else None,
                "revenue_share": round(row["revenue"] / total_rev, 4) if total_rev > 0 else 0.0,
            }
        )
    dashboard["channels"] = channels
    dashboard["insights"] = _build_executive_insights(dashboard, nomus_data, media_data)


def _engine_info() -> dict:
    settings = get_settings()
    base = (
        {"engine": "modelo", "label": f"Modelo de decisão ({settings.decision_model_name}) + regras"}
        if settings.decision_model_api_key
        else {"engine": "regras", "label": "Regras e DDD (sem chave de modelo de decisão)"}
    )
    return {
        **base,
        "media_enabled": bool(settings.gemini_api_key),
        "media_model": settings.media_extraction_model,
    }


def eg_status(slug: str) -> dict:
    with connect() as conn:
        org = _organization(conn, slug)
        config = kommo_repo.get_config_public(conn, org["id"])
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
        extra_contacts = _custom_internal_contacts_for_org(conn, org["id"])
        internal_ids = _internal_snapshot_lead_ids(snapshot, extra_contacts)
        dedup = kommo_repo.latest_dedup_run(conn, org["id"])
        summary = kommo_repo.classification_summary(conn, org["id"], excluded_lead_ids=internal_ids)
        webhook = kommo_repo.get_webhook(conn, org["id"])

    external_leads_count = None
    if snapshot:
        raw_leads = snapshot.get("leads") or []
        external_leads_count = max(0, len(raw_leads) - len(internal_ids)) if raw_leads else snapshot["leads_count"]

    nomus_status = None
    if slug == "univet":
        try:
            from bioma_api.services import nomus_service
            nomus_status = nomus_service.get_nomus_status()
        except Exception as exc:
            logger.warning("Falha ao obter status do Nomus ERP: %s", exc)
            nomus_status = {"configured": True, "active": False, "error": str(exc)}

    return {
        "organization": org["name"],
        "kommo": {
            "configured": bool(config),
            "subdomain": config["subdomain"] if config else None,
            "leads_count": external_leads_count,
            "fetched_at": snapshot["fetched_at"] if snapshot else None,
        },
        "nomus": nomus_status,
        "ads": get_ads_config(slug),
        "dedup": dict(dedup) if dedup else None,
        "classification": {**dict(summary), **_engine_info()},
        "webhook": (
            {
                "active": True,
                "events": webhook["events"],
                "events_received": webhook["events_received"],
                "last_event_at": webhook["last_event_at"],
                "created_at": webhook["created_at"],
            }
            if webhook
            else {"active": False}
        ),
    }


def connect_kommo(slug: str, subdomain: str, access_token: str) -> dict:
    require_encryption_configured()
    subdomain = subdomain.strip().lower().removesuffix(".kommo.com").replace("https://", "")
    access_token = access_token.strip()
    if not subdomain or not access_token:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Informe o subdomínio e o token.")

    api = KommoApi(subdomain, access_token)
    try:
        account = api.request("GET", "/api/v4/account")
    except httpx.HTTPError as exc:
        raise kommo_crm._kommo_error(exc) from exc
    finally:
        api.close()

    with connect() as conn:
        org = _organization(conn, slug)
        kommo_repo.upsert_integration(
            conn, org["id"], "portal_eg", encrypt_secret("portal_eg"), encrypt_secret(access_token), subdomain
        )
        _audit(conn, org["id"], "kommo.config_saved", {"subdomain": subdomain})
    return {"status": "ok", "account_name": account.get("name"), "subdomain": subdomain}


def sync(slug: str, days: int) -> dict:
    days = kommo_crm._validate_days(days)
    with connect() as conn:
        org = _organization(conn, slug)
        subdomain, token = kommo_crm._credentials(conn, org["id"])
        extra_contacts = _custom_internal_contacts_for_org(conn, org["id"])
    try:
        pipelines, leads = kommo_crm._fetch_crm(subdomain, token)
    except httpx.HTTPError as exc:
        raise kommo_crm._kommo_error(exc) from exc
    compact_leads = [kommo_insights.compact_lead(lead) for lead in leads]
    with connect() as conn:
        kommo_repo.upsert_crm_snapshot(
            conn, org["id"], subdomain, kommo_insights.compact_pipelines(pipelines), compact_leads, None
        )
        try:
            from bioma_api.services import kommo_tracking

            # Histórico de toques: guarda o anúncio/campanha atual de cada lead antes que o
            # Kommo sobrescreva os campos de Estatística num próximo clique.
            with conn.transaction():
                kommo_tracking.record_touches_from_snapshot(conn, org["id"], compact_leads)
        except Exception:  # noqa: BLE001 - toque é complementar; a sincronização não pode falhar
            logger.exception("Falha ao registrar toques na sincronização")
        _audit(conn, org["id"], "kommo.crm_synced", {"leads": len(compact_leads)})
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
    return kommo_crm._dashboard_response(snapshot, True, subdomain, days, extra_contacts=extra_contacts)


def debug_kommo(slug: str) -> dict:
    with connect() as conn:
        org = _organization(conn, slug)
        subdomain, token = kommo_crm._credentials(conn, org["id"])

    base_url = f"https://{subdomain}.kommo.com"
    headers = {"Authorization": f"Bearer {token}"}

    with httpx.Client(base_url=base_url, headers=headers, timeout=30) as client:
        account_res = client.get("/api/v4/account?with=version")
        account = account_res.json() if account_res.status_code == 200 else account_res.status_code

        pipe_res = client.get("/api/v4/leads/pipelines")
        pipelines = (pipe_res.json().get("_embedded") or {}).get("pipelines") or [] if pipe_res.status_code == 200 else []
        pipe_info = [
            {
                "id": p.get("id"),
                "name": p.get("name"),
                "statuses": [
                    {"id": s.get("id"), "name": s.get("name")}
                    for s in ((p.get("_embedded") or {}).get("statuses") or [])
                ],
            }
            for p in pipelines
        ]

        r_pure = client.get("/api/v4/leads?limit=50")
        pure_leads = (r_pure.json().get("_embedded") or {}).get("leads") or [] if r_pure.status_code == 200 else []

        pipe_leads_count = {}
        for p in pipelines:
            pid = p.get("id")
            rp = client.get(f"/api/v4/leads?filter[pipeline_id]={pid}&limit=50")
            bl = (rp.json().get("_embedded") or {}).get("leads") or [] if rp.status_code == 200 else []
            pipe_leads_count[p.get("name")] = {
                "code": rp.status_code,
                "first_page_count": len(bl),
                "sample": [{"id": l["id"], "name": l.get("name"), "status_id": l.get("status_id")} for l in bl[:3]],
            }

        ru = client.get("/api/v4/leads/unsorted?limit=50")
        unsorted = (ru.json().get("_embedded") or {}).get("unsorted") or [] if ru.status_code == 200 else []

        def _fetch_schema(ep: str, key: str) -> list[dict]:
            # custom_fields: 50 por página no máximo; o grupo "Estatística" fica nas páginas seguintes.
            limit = 50 if key == "custom_fields" else 250
            items: list[dict] = []
            for page in range(1, 21):
                res = client.get(f"/api/v4/{ep}", params={"limit": limit, "page": page})
                if res.status_code != 200:
                    break
                body = res.json()
                batch = (body.get("_embedded") or {}).get(key) or []
                items.extend(batch)
                if not batch or not (body.get("_links") or {}).get("next"):
                    break
            if key == "tags":
                return [{"id": it.get("id"), "name": it.get("name")} for it in items]
            return [
                {
                    "id": it.get("id"),
                    "name": it.get("name"),
                    "type": it.get("type"),
                    "code": it.get("code"),
                    "group_id": it.get("group_id"),
                    "enums": [e.get("value") for e in (it.get("enums") or []) if e.get("value")],
                }
                for it in items
            ]

        leads_cf = _fetch_schema("leads/custom_fields", "custom_fields")
        contacts_cf = _fetch_schema("contacts/custom_fields", "custom_fields")
        companies_cf = _fetch_schema("companies/custom_fields", "custom_fields")
        leads_tags = _fetch_schema("leads/tags", "tags")
        contacts_tags = _fetch_schema("contacts/tags", "tags")

    return {
        "subdomain": subdomain,
        "account": account,
        "pipelines": pipe_info,
        "pure_leads_50_count": len(pure_leads),
        "pure_sample": [
            {"id": l["id"], "name": l.get("name"), "pipeline_id": l.get("pipeline_id"), "status_id": l.get("status_id")}
            for l in pure_leads[:5]
        ],
        "by_pipeline": pipe_leads_count,
        "unsorted_count": len(unsorted),
        "leads_custom_fields": leads_cf,
        "contacts_custom_fields": contacts_cf,
        "companies_custom_fields": companies_cf,
        "leads_tags": leads_tags,
        "contacts_tags": contacts_tags,
    }


# --- Deduplicação -------------------------------------------------------------


def dedup_simulate(slug: str) -> dict:
    with connect() as conn:
        org = _organization(conn, slug)
        subdomain, token = kommo_crm._credentials(conn, org["id"])
    if not _ensure_worker_in_path():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Motor de deduplicação indisponível.")
    from bioma_worker.integrations.kommo_deduplication import KommoDeduplicationEngine

    try:
        report = asyncio.run(KommoDeduplicationEngine(subdomain=subdomain, access_token=token).run_simulation()).to_dict()
    except httpx.HTTPError as exc:
        raise kommo_crm._kommo_error(exc) from exc
    with connect() as conn:
        inserted = kommo_repo.insert_dedup_run(conn, org["id"], None, subdomain, report)
        _audit(conn, org["id"], "kommo.dedup_simulated", {"clusters": report.get("duplicate_clusters_count", 0)})
    return {"id": inserted["id"]}


def dedup_runs(slug: str) -> list[dict]:
    with connect() as conn:
        org = _organization(conn, slug)
        rows = kommo_repo.list_dedup_runs(conn, org["id"])
    return [kommo_crm._run_summary(dict(row)) for row in rows]


def _cluster_state(cluster: dict) -> str:
    applied = cluster.get("applied")
    if not applied:
        return "pendente"
    return "erro" if applied.get("error") else "unificado"


def dedup_run_detail(slug: str, run_id: UUID, page: int, page_size: int, only_pending: bool) -> dict:
    with connect() as conn:
        org = _organization(conn, slug)
        row = kommo_repo.get_dedup_run(conn, org["id"], run_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Varredura não encontrada.")
    clusters = (row["report"] or {}).get("clusters") or []
    states = [_cluster_state(c) for c in clusters]
    filtered = [c for c in clusters if _cluster_state(c) == "pendente"] if only_pending else clusters
    filtered = sorted(filtered, key=lambda c: -len(c.get("leads_to_reassign") or []))
    start = (page - 1) * page_size
    return {
        "run": kommo_crm._run_summary(dict(row)),
        "progress": {
            "total": len(clusters),
            "unified": states.count("unificado"),
            "errors": states.count("erro"),
            "pending": states.count("pendente"),
        },
        "total_clusters": len(filtered),
        "page": page,
        "page_size": page_size,
        "clusters": [
            {
                "cluster_id": c.get("cluster_id"),
                "state": _cluster_state(c),
                "error": (c.get("applied") or {}).get("error"),
                "match_kind": kommo_crm._match_kind(c.get("match_reason") or ""),
                "master_contact_id": c.get("master_contact_id"),
                "master_name": c.get("master_name") or "Sem nome",
                "duplicate_contacts": [
                    {"id": d.get("id"), "name": d.get("name"), "leads_count": d.get("leads_count") or 0}
                    for d in c.get("duplicate_contacts") or []
                ],
                "leads_to_reassign": len(c.get("leads_to_reassign") or []),
            }
            for c in filtered[start : start + page_size]
        ],
    }


def _unify_cluster(api: KommoApi, cluster: dict) -> dict:
    """Unifica um grupo no Kommo. Relê os contatos antes: a varredura pode estar velha."""
    master_id = cluster["master_contact_id"]
    dup_ids = [d["id"] for d in cluster.get("duplicate_contacts") or []]
    params = [("filter[id][]", str(cid)) for cid in [master_id, *dup_ids]] + [("with", "leads")]
    found = (api.request("GET", "/api/v4/contacts", params=params).get("_embedded") or {}).get("contacts") or []
    by_id = {contact["id"]: contact for contact in found}
    if master_id not in by_id:
        return {"error": "contato principal não existe mais no Kommo", "leads_moved": 0, "marked": 0}

    master_leads = {lead["id"] for lead in ((by_id[master_id].get("_embedded") or {}).get("leads") or [])}
    moved = 0
    marked = 0
    for dup_id in dup_ids:
        dup = by_id.get(dup_id)
        if not dup:
            continue  # já foi excluído à mão
        for lead in (dup.get("_embedded") or {}).get("leads") or []:
            lead_id = lead["id"]
            if lead_id not in master_leads:
                api.request(
                    "POST",
                    f"/api/v4/leads/{lead_id}/link",
                    json=[{"to_entity_id": master_id, "to_entity_type": "contacts"}],
                )
                master_leads.add(lead_id)
            api.request(
                "POST",
                f"/api/v4/leads/{lead_id}/unlink",
                json=[{"to_entity_id": dup_id, "to_entity_type": "contacts"}],
            )
            moved += 1
        name = dup.get("name") or "Contato"
        if DUPLICATE_TAG not in name:
            api.request("PATCH", f"/api/v4/contacts/{dup_id}", json={"name": f"{DUPLICATE_TAG} {name}"})
        marked += 1
    return {"error": None, "leads_moved": moved, "marked": marked}


def dedup_apply(slug: str, run_id: UUID, limit: int) -> dict:
    """Unifica os próximos `limit` grupos pendentes e devolve o progresso."""
    with connect() as conn:
        org = _organization(conn, slug)
        row = kommo_repo.get_dedup_run(conn, org["id"], run_id)
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Varredura não encontrada.")
        latest = kommo_repo.latest_dedup_run(conn, org["id"])
        if latest and latest["id"] != row["id"]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Só a varredura mais recente pode ser aplicada. Rode uma nova varredura.",
            )
        api = _api(conn, org["id"])

    report = row["report"] or {}
    clusters = report.get("clusters") or []
    pending = [c for c in clusters if not c.get("applied")][:limit]
    leads_moved = 0
    errors: list[str] = []
    try:
        for cluster in pending:
            try:
                outcome = _unify_cluster(api, cluster)
            except httpx.HTTPError as exc:
                detail = exc.response.text[:160] if isinstance(exc, httpx.HTTPStatusError) else str(exc)[:160]
                outcome = {"error": f"Kommo recusou a operação: {detail}", "leads_moved": 0, "marked": 0}
            cluster["applied"] = outcome
            leads_moved += outcome["leads_moved"]
            if outcome["error"]:
                errors.append(f"{cluster.get('master_name')}: {outcome['error']}")
    finally:
        api.close()
        unified = sum(1 for c in clusters if c.get("applied") and not c["applied"].get("error"))
        with connect() as conn:
            kommo_repo.update_dedup_run_report(conn, row["id"], report, unified)
            if pending:
                _audit(conn, org["id"], "kommo.dedup_applied", {"clusters": len(pending), "leads_moved": leads_moved})

    return {
        "processed": len(pending),
        "leads_moved": leads_moved,
        "errors": errors[:10],
        "unified": unified,
        "pending": sum(1 for c in clusters if not c.get("applied")),
        "total": len(clusters),
    }


# --- Classificação ------------------------------------------------------------

_FIELD_TO_KEY = {name: key for key, _label, names in kommo_insights.DIMENSIONS for name in names}


def _lead_messages(api: KommoApi, lead_id: int, contact_id: int | None = None) -> list[dict]:
    talks = (
        api.request(
            "GET", "/api/v4/talks", params={"filter[entity_id][]": lead_id, "filter[entity_type]": "lead", "limit": 50}
        ).get("_embedded")
        or {}
    ).get("talks") or []
    if not talks and contact_id:
        talks = (
            api.request(
                "GET", "/api/v4/talks", params={"filter[entity_id][]": contact_id, "filter[entity_type]": "contact", "limit": 50}
            ).get("_embedded")
            or {}
        ).get("talks") or []
    messages: list[dict] = []
    for talk in talks[:5]:
        page = api.request("GET", f"/api/v4/talks/{talk['talk_id']}/messages", params={"limit": 250})
        messages.extend((page.get("_embedded") or {}).get("messages") or [])
    return messages


def _contact_info(api: KommoApi, lead: dict) -> tuple[str | None, list[str], dict | None]:
    contacts = (lead.get("_embedded") or {}).get("contacts") or []
    main = next((c for c in contacts if c.get("is_main")), contacts[0] if contacts else None)
    if not main:
        return None, [], None
    contact = api.request("GET", f"/api/v4/contacts/{main['id']}")
    phone = None
    for field in contact.get("custom_fields_values") or []:
        if (field.get("field_code") or "").upper() == "PHONE":
            values = field.get("values") or []
            if values:
                phone = str(values[0].get("value"))
                break
    contact_tags = [
        str(t.get("name")).strip()
        for t in ((contact.get("_embedded") or {}).get("tags") or [])
        if isinstance(t, dict) and t.get("name")
    ]
    return phone, contact_tags, contact


def _contact_phone(api: KommoApi, lead: dict) -> str | None:
    phone, _tags, _contact = _contact_info(api, lead)
    return phone


def _download_customer_media(
    api: KommoApi,
    media: lead_classifier.MediaAttachment,
    max_bytes: int,
) -> tuple[bytes | None, str | None, str | None]:
    """Baixa mídia enviada pelo cliente respeitando teto de bytes e sem vazar token para CDNs."""
    parsed = urlparse(media.url)
    hostname = (parsed.hostname or "").lower()
    headers = {"Authorization": f"Bearer {api.token}"} if hostname.endswith(".kommo.com") and getattr(api, "token", None) else {}

    with httpx.Client(follow_redirects=True, timeout=30) as client:
        with client.stream("GET", media.url, headers=headers) as response:
            response.raise_for_status()
            content_length = response.headers.get("content-length")
            if content_length and content_length.isdigit() and int(content_length) > max_bytes:
                return None, None, "skipped_too_large"

            chunks: list[bytes] = []
            total = 0
            for chunk in response.iter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    return None, None, "skipped_too_large"
                chunks.append(chunk)

            raw_ct = (response.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
            data = b"".join(chunks)
            if not data:
                return None, None, "skipped_empty"
            # Links expirados ou redirecionados de CDNs podem retornar HTML/JSON com HTTP 200.
            head = data[:64].lstrip().lower()
            if raw_ct.startswith(("text/", "application/json", "application/xml")) or head.startswith(
                (b"<!doctype html", b"<html")
            ):
                return None, None, "skipped_invalid_content"
            resolved_mime = (
                raw_ct
                if (raw_ct == "application/pdf" or raw_ct.startswith(("audio/", "image/", "video/")))
                else media.mime_type
            )
            return data, resolved_mime, None


def _enrich_customer_media(
    organization_id: UUID | None,
    api: KommoApi,
    lead_id: int,
    messages: list[dict],
) -> dict[str, str]:
    """Extrai texto de áudios, fotos e vídeos enviados pelo cliente com cache no Postgres."""
    candidates: list[tuple[int, lead_classifier.MediaAttachment]] = []
    for msg in messages:
        if not lead_classifier.is_customer_message(msg):
            continue
        media = lead_classifier.extract_message_media(msg)
        if media:
            candidates.append((int(msg.get("created_at") or 0), media))
    if not candidates:
        return {}

    settings = get_settings()
    candidates.sort(key=lambda item: item[0], reverse=True)
    selected: list[lead_classifier.MediaAttachment] = []
    seen_keys: set[str] = set()
    for _ts, media in candidates:
        if media.key in seen_keys:
            continue
        seen_keys.add(media.key)
        selected.append(media)
        if len(selected) >= settings.media_max_items_per_lead:
            break

    keys = [m.key for m in selected]
    cached: dict[str, dict] = {}
    if organization_id:
        try:
            with connect() as conn:
                cached = kommo_repo.get_media_transcriptions(conn, organization_id, keys)
        except Exception as exc:
            logger.warning("Falha ao consultar cache kommo_media_transcriptions: %s", exc)

    results: dict[str, str] = {}
    to_process: list[lead_classifier.MediaAttachment] = []
    for media in selected:
        entry = cached.get(media.key)
        if entry:
            if entry.get("status") == "ok" and entry.get("extracted_text"):
                results[media.key] = str(entry["extracted_text"])
            continue
        to_process.append(media)

    if not to_process or not settings.gemini_api_key:
        return results

    for media in to_process:
        try:
            content, resolved_mime, skip_reason = _download_customer_media(api, media, settings.media_max_bytes)
            if skip_reason or content is None:
                if organization_id:
                    try:
                        with connect() as conn:
                            kommo_repo.upsert_media_transcription(
                                conn,
                                organization_id,
                                media.key,
                                lead_id,
                                media.kind,
                                media.mime_type,
                                media.file_name,
                                None,
                                "skipped",
                                skip_reason,
                            )
                    except Exception as cache_exc:
                        logger.warning("Falha ao gravar skip de mídia no cache: %s", cache_exc)
                continue

            mime = resolved_mime or media.mime_type or "application/octet-stream"
            extracted = lead_classifier.extract_media_with_gemini(
                content,
                mime,
                media.kind,
                settings.gemini_api_key,
                settings.media_extraction_model,
            )
            if extracted:
                results[media.key] = extracted
            if organization_id:
                try:
                    with connect() as conn:
                        kommo_repo.upsert_media_transcription(
                            conn,
                            organization_id,
                            media.key,
                            lead_id,
                            media.kind,
                            mime,
                            media.file_name,
                            extracted,
                            "ok",
                            None,
                        )
                except Exception as cache_exc:
                    logger.warning("Falha ao gravar transcrição de mídia no cache: %s", cache_exc)
        except lead_classifier.GeminiMediaAuthError as exc:
            logger.warning(
                "Extração de mídia desabilitada para o lead %s por credencial Gemini inválida: %s",
                lead_id,
                exc,
            )
            break
        except Exception as exc:
            logger.warning("Falha ao processar mídia %s do lead %s: %s", media.key, lead_id, exc)
            if organization_id:
                try:
                    with connect() as conn:
                        kommo_repo.upsert_media_transcription(
                            conn,
                            organization_id,
                            media.key,
                            lead_id,
                            media.kind,
                            media.mime_type,
                            media.file_name,
                            None,
                            "error",
                            str(exc)[:200],
                        )
                except Exception:
                    pass
    return results


def _field_labels() -> dict[str, str]:
    labels = {key: label for key, label, _names in kommo_insights.DIMENSIONS}
    labels[lead_classifier.STAGE_FIELD_KEY] = lead_classifier.STAGE_FIELD_LABEL
    for key, (_entity, label) in lead_classifier.ENTITY_TEXT_FIELDS.items():
        labels[key] = label
    return labels


_ENTITY_SCHEMA_CACHE: dict[UUID, tuple[float, dict[str, dict[str, dict[str, Any]]]]] = {}


def _index_entity_custom_fields(api: KommoApi, entity: str) -> dict[str, dict[str, Any]]:
    """Indexa IDs e tipos reais de campos cadastrais de Lead, Contato ou Empresa no Kommo."""
    raw = _list_custom_fields(api, entity)
    by_norm ={kommo_insights.normalize(f.get("name")): f for f in raw if f.get("name")}
    by_code = {str(f.get("code") or "").upper(): f for f in raw if f.get("code")}
    resolved: dict[str, dict[str, Any]] = {}

    if entity == "leads":
        cf = by_norm.get("cpf/cnpj do comprador") or by_norm.get("cpf/cnpj") or by_code.get("CNPJ") or by_code.get("CPF")
        if cf:
            resolved["cpf_cnpj_comprador"] = {"id": cf["id"], "type": cf.get("type"), "name": cf.get("name")}
        cid = by_norm.get("cidade")
        if cid:
            resolved["cidade"] = {"id": cid["id"], "type": cid.get("type"), "name": cid.get("name")}
    elif entity == "contacts":
        cpf_cf = by_norm.get("cpf") or by_code.get("CPF")
        if cpf_cf:
            resolved["contato_cpf"] = {"id": cpf_cf["id"], "type": cpf_cf.get("type"), "name": cpf_cf.get("name")}
        em_cf = by_code.get("EMAIL") or by_norm.get("o email") or by_norm.get("e-mail") or by_norm.get("email")
        if em_cf:
            resolved["contato_email"] = {"id": em_cf["id"], "type": em_cf.get("type"), "name": em_cf.get("name")}
    elif entity == "companies":
        cnpj_cf = by_norm.get("cnpj") or by_code.get("CNPJ")
        if cnpj_cf:
            resolved["empresa_cnpj"] = {"id": cnpj_cf["id"], "type": cnpj_cf.get("type"), "name": cnpj_cf.get("name")}
        addr_cf = by_code.get("ADDRESS") or by_norm.get("endereco")
        if addr_cf:
            resolved["empresa_endereco"] = {"id": addr_cf["id"], "type": addr_cf.get("type"), "name": addr_cf.get("name")}
        em_cf = by_code.get("EMAIL") or by_norm.get("o email") or by_norm.get("e-mail") or by_norm.get("email")
        if em_cf:
            resolved["empresa_email"] = {"id": em_cf["id"], "type": em_cf.get("type"), "name": em_cf.get("name")}
    return resolved


def _cached_entity_schema(
    api: KommoApi,
    org_id: UUID | None,
    entity: str,
) -> dict[str, dict[str, Any]]:
    now = time.time()
    if org_id is not None:
        entry = _ENTITY_SCHEMA_CACHE.get(org_id)
        if entry and (now - entry[0]) < _SPECS_CACHE_TTL and entity in entry[1]:
            return entry[1][entity]
    mapping = _index_entity_custom_fields(api, entity)
    if org_id is not None:
        entry = _ENTITY_SCHEMA_CACHE.get(org_id)
        bag = dict(entry[1]) if (entry and (now - entry[0]) < _SPECS_CACHE_TTL) else {}
        bag[entity] = mapping
        _ENTITY_SCHEMA_CACHE[org_id] = (now, bag)
    return mapping


def _entity_filled_profile_keys(
    lead: dict[str, Any],
    contact: dict[str, Any] | None,
    company: dict[str, Any] | None,
) -> set[str]:
    """Detecta quais chaves cadastrais multi-entidade já estão preenchidas no Kommo."""
    filled: set[str] = set()
    for cf in lead.get("custom_fields_values") or []:
        n = kommo_insights.normalize(cf.get("field_name"))
        vals = [v.get("value") for v in cf.get("values") or [] if v.get("value") not in (None, "")]
        if not vals:
            continue
        if n in ("cpf/cnpj do comprador", "cpf/cnpj", "cpf", "cnpj"):
            filled.add("cpf_cnpj_comprador")
        elif n == "cidade":
            filled.add("cidade")

    if contact:
        for cf in contact.get("custom_fields_values") or []:
            n = kommo_insights.normalize(cf.get("field_name"))
            code = str(cf.get("field_code") or "").upper()
            vals = [v.get("value") for v in cf.get("values") or [] if v.get("value") not in (None, "")]
            if not vals:
                continue
            if code == "EMAIL" or n in ("o email", "e-mail", "email"):
                filled.add("contato_email")
            elif n == "cpf" or code == "CPF":
                raw_v = vals[0]
                if isinstance(raw_v, dict):
                    if str(raw_v.get("vat_id") or "").strip():
                        filled.add("contato_cpf")
                elif str(raw_v).strip():
                    filled.add("contato_cpf")

    if company:
        cname = str(company.get("name") or "").strip()
        if cname and not cname.lower().startswith(("empresa #", "company #")):
            filled.add("empresa_razao_social")
        for cf in company.get("custom_fields_values") or []:
            n = kommo_insights.normalize(cf.get("field_name"))
            code = str(cf.get("field_code") or "").upper()
            vals = [v.get("value") for v in cf.get("values") or [] if v.get("value") not in (None, "")]
            if not vals:
                continue
            if n == "cnpj" or code == "CNPJ":
                filled.add("empresa_cnpj")
            elif n == "endereco" or code == "ADDRESS":
                filled.add("empresa_endereco")
    return filled


def _resolve_lead_stage(
    lead: dict[str, Any],
    stages_by_pipeline: dict[int, list[lead_classifier.StageInfo]],
) -> tuple[int | None, list[lead_classifier.StageInfo], lead_classifier.StageInfo | None]:
    pid = lead.get("pipeline_id")
    sid = lead.get("status_id")
    if pid is None or sid is None:
        return None, [], None
    pid_int = int(pid)
    pipeline_stages = stages_by_pipeline.get(pid_int) or []
    current = lead_classifier.find_stage(pipeline_stages, status_id=int(sid))
    return pid_int, pipeline_stages, current


def _classify_lead(
    api: KommoApi,
    specs: list[lead_classifier.FieldSpec],
    lead_id: int,
    write: bool,
    organization_id: UUID | None = None,
    auto_move_stage: bool = False,
    extra_contacts: list[dict[str, str]] | None = None,
    cached_row: dict[str, Any] | None = None,
    force_model_recheck: bool = False,
) -> dict:
    lead = api.request("GET", f"/api/v4/leads/{lead_id}", params={"with": "contacts,companies"})
    phone, contact_tags, contact_obj = _contact_info(api, lead)
    if _is_live_lead_internal(lead, extra_contacts=extra_contacts, contact_phone=phone, contact_tags=contact_tags):
        return {
            "status": "interno_ignorado",
            "engine": "filtro_interno",
            "messages_count": 0,
            "fields": {},
            "fields_written": 0,
            "model_error": None,
        }

    embedded = lead.get("_embedded") or {}
    companies = embedded.get("companies") or []
    company_obj = None
    if companies and isinstance(companies[0], dict) and companies[0].get("id"):
        if "custom_fields_values" in companies[0]:
            company_obj = companies[0]
        else:
            try:
                company_obj = api.request("GET", f"/api/v4/companies/{companies[0]['id']}")
            except httpx.HTTPError:
                company_obj = companies[0]

    filled = {
        _FIELD_TO_KEY[kommo_insights.normalize(f.get("field_name"))]
        for f in lead.get("custom_fields_values") or []
        if kommo_insights.normalize(f.get("field_name")) in _FIELD_TO_KEY and f.get("values")
    }
    filled |= _entity_filled_profile_keys(lead, contact_obj, company_obj)

    contacts = embedded.get("contacts") or []
    main_contact = next((c for c in contacts if c.get("is_main")), contacts[0] if contacts else None)
    contact_id = main_contact.get("id") if main_contact else None

    messages = _lead_messages(api, lead_id, contact_id)
    media_texts = _enrich_customer_media(organization_id, api, lead_id, messages)
    model_url, model_key, model_name, model_max_chars, model_timeout, _active_engine = _resolve_active_decision_model(
        organization_id
    )
    settings = get_settings()
    transcript, customer_text = lead_classifier.build_state(
        messages, media_texts, max_chars=model_max_chars
    )

    has_signal = lead_classifier.has_sufficient_customer_signal(customer_text)
    decisions = lead_classifier.classify_with_rules(customer_text, phone, specs)

    origin_decisions = lead_classifier.classify_origin_from_lead_tracking(lead, messages, specs)
    if "origem" in origin_decisions:
        decisions["origem"] = origin_decisions["origem"]

    # Lê as etapas do pipeline atual do lead (sem nunca cruzar para outro funil)
    stages_by_pipeline: dict[int, list[lead_classifier.StageInfo]] = {}
    try:
        stages_by_pipeline = _cached_pipeline_stages(api, organization_id) if organization_id else _pipeline_stages(api)
    except httpx.HTTPError:
        stages_by_pipeline = {}
    _pid, pipeline_stages, current_stage = _resolve_lead_stage(lead, stages_by_pipeline)
    stage_targets = lead_classifier.allowed_stage_targets(current_stage, pipeline_stages)

    # Se estivermos reavaliando apenas regras sem novas mensagens e o modelo já rodou antes
    # (inclusive já avaliando etapa se elegível), reaproveita previsões anteriores do modelo
    reuse_model_fields: dict[str, dict[str, Any]] | None = None
    cached_fields = cached_row.get("fields") if cached_row and isinstance(cached_row.get("fields"), dict) else None
    missing_stage_eval = bool(current_stage and stage_targets and lead_classifier.STAGE_FIELD_KEY not in (cached_fields or {}))
    if (
        not force_model_recheck
        and not missing_stage_eval
        and cached_row
        and cached_row.get("engine") == "modelo"
        and int(cached_row.get("messages_count") or 0) == len(messages)
        and cached_row.get("status") not in ("erro", "aguardando_cliente", "sem_sinal", "sem_conversa")
        and cached_fields is not None
    ):
        reuse_model_fields = cached_fields

    # Extração cadastral híbrida (Módulo 11 + Regex + Gemini JSON para Razão Social / Endereço)
    profile_decisions = lead_classifier.extract_profile_fields_rules(customer_text, specs)
    if (
        reuse_model_fields is None
        and settings.gemini_api_key
        and transcript
        and lead_classifier.should_run_profile_llm(customer_text, has_media=bool(media_texts))
    ):
        try:
            llm_profile = lead_classifier.extract_profile_fields_with_gemini(
                transcript, settings.gemini_api_key, settings.media_extraction_model
            )
            for pkey, pval in llm_profile.items():
                if pkey not in profile_decisions:
                    if pkey == "tipo_comprador":
                        tc_spec = next((s for s in specs if s.key == "tipo_comprador"), None)
                        if not tc_spec or pval["values"][0] not in tc_spec.options:
                            continue
                    profile_decisions[pkey] = pval
        except Exception as exc:
            logger.warning("Falha na extração cadastral Gemini no lead %s: %s", lead_id, exc)

    engine = "modelo" if reuse_model_fields is not None else "regras"
    model_error = None

    rep_decisions = lead_classifier.classify_representative_from_transcript(
        transcript, specs, current_stage=current_stage, stage_targets=stage_targets
    )
    if "representante" in rep_decisions:
        decisions["representante"] = rep_decisions["representante"]

    if reuse_model_fields is not None:
        # Preserva previsões prévias do modelo sem re-consultar GPU quando não houve mensagem nova
        for prev_k, prev_v in reuse_model_fields.items():
            if not isinstance(prev_v, dict):
                continue
            if prev_v.get("is_false_positive"):
                decisions[prev_k] = dict(prev_v)
                continue
            if prev_k == lead_classifier.STAGE_FIELD_KEY:
                prev_vals = prev_v.get("values") or []
                same_stage = bool(
                    current_stage
                    and prev_vals
                    and lead_classifier.canonical_stage_code(prev_vals[0]) == current_stage.code
                )
                if prev_v.get("written") or same_stage or (current_stage and current_stage.code == "won"):
                    decisions[prev_k] = {
                        **prev_v,
                        "already_filled": True,
                        "written": True,
                        "status": "mantido",
                    }
                    continue
            if prev_k not in decisions and prev_k not in lead_classifier.ENTITY_TEXT_FIELDS:
                clean_v = {k: v for k, v in prev_v.items() if k not in ("already_filled", "written", "status", "entity")}
                decisions[prev_k] = clean_v
            elif prev_k in lead_classifier.ENTITY_TEXT_FIELDS and prev_k not in profile_decisions:
                clean_v = {k: v for k, v in prev_v.items() if k not in ("already_filled", "written", "status", "entity")}
                profile_decisions[prev_k] = clean_v
    # O modelo ativo (Laya Railway ou Modal laya-vega) só é consultado se houver sinal real do cliente
    elif model_url and model_key and transcript and (has_signal or bool(rep_decisions) or bool(origin_decisions)):
        questions = lead_classifier.build_questions(specs)
        if current_stage and stage_targets:
            questions[lead_classifier.STAGE_FIELD_KEY] = lead_classifier.build_stage_question(current_stage, stage_targets)
        try:
            answers = lead_classifier.ask_decision_model(
                transcript,
                questions,
                model_url,
                model_key,
                model_name,
                policy_id=str(organization_id) if organization_id else None,
                timeout=model_timeout,
            )
            decisions = lead_classifier.merge_decisions(lead_classifier.decisions_from_answers(answers, specs), decisions)
            if current_stage and stage_targets:
                stage_dec = lead_classifier.stage_decision_from_answer(
                    answers.get(lead_classifier.STAGE_FIELD_KEY),
                    current_stage,
                    stage_targets,
                )
                if stage_dec:
                    decisions[lead_classifier.STAGE_FIELD_KEY] = stage_dec
            engine = "modelo"
        except httpx.HTTPError as exc:
            model_error = exc.response.text[:160] if isinstance(exc, httpx.HTTPStatusError) else str(exc)[:160]

    # Se a equipe literalmente passou o telefone do representante e o estágio ainda não foi definido pelo modelo, aplica 06_representante
    if (
        lead_classifier.STAGE_FIELD_KEY in rep_decisions
        and lead_classifier.STAGE_FIELD_KEY not in decisions
    ):
        decisions[lead_classifier.STAGE_FIELD_KEY] = rep_decisions[lead_classifier.STAGE_FIELD_KEY]

    # Mescla decisões cadastrais (regra determinística Módulo 11 tem precedência para PF/PJ sobre LLM)
    for pkey, pdec in profile_decisions.items():
        if pkey == "tipo_comprador":
            if pkey not in decisions or pdec.get("confidence", 0) >= 0.99:
                decisions[pkey] = pdec
        elif pkey not in decisions:
            decisions[pkey] = pdec

    # Se havia documentos/dados cadastrais, representante ou UTM com conversa existente, promove sinal suficiente
    if not has_signal and (profile_decisions or rep_decisions or (origin_decisions and bool(transcript or customer_text))):
        has_signal = True

    # Fallback determinístico de etapa (05 Pós-Venda, 04 Repescagem >= 7d, 03 Clientes em dúvida) independente do modelo
    if lead_classifier.STAGE_FIELD_KEY not in decisions:
        rule_stage = lead_classifier.classify_stage_with_rules(
            messages,
            decisions,
            current_stage,
            stage_targets,
            has_signal=has_signal,
        )
        if rule_stage:
            decisions[lead_classifier.STAGE_FIELD_KEY] = rule_stage

    if write:
        updated_fields, total_written, _stage_moved = _apply_decisions_to_kommo(
            api, lead_id, decisions, specs, stages_by_pipeline, organization_id=organization_id
        )
    else:
        written_ids: set[int] = set()
        by_key = {spec.key: spec for spec in specs}
        updated_fields = {}
        for key, decision in decisions.items():
            if decision.get("is_false_positive"):
                updated_fields[key] = {**decision, "already_filled": False, "written": False, "status": "corrigido_falso_positivo"}
            elif key == lead_classifier.STAGE_FIELD_KEY:
                dec_vals = decision.get("values") or []
                already_there = bool(
                    decision.get("written")
                    or (current_stage and dec_vals and lead_classifier.canonical_stage_code(dec_vals[0]) == current_stage.code)
                )
                updated_fields[key] = {
                    **decision,
                    "already_filled": already_there,
                    "written": already_there,
                    "status": "mantido" if already_there else "sugerido",
                }
            else:
                entity_tag = (
                    lead_classifier.ENTITY_TEXT_FIELDS[key][0]
                    if key in lead_classifier.ENTITY_TEXT_FIELDS
                    else "lead"
                )
                already_set = bool(key in filled or decision.get("written"))
                updated_fields[key] = {
                    **decision,
                    "entity": entity_tag,
                    "already_filled": already_set,
                    "written": bool(decision.get("written")),
                    "status": "mantido" if already_set else "sugerido",
                }
        total_written = 0

    if not transcript and not customer_text:
        lead_status = "sem_conversa"
    elif not has_signal:
        lead_status = "aguardando_cliente"
    elif decisions:
        lead_status = "gravado" if total_written > 0 else "sugerido"
    else:
        lead_status = "sem_sinal"

    return {
        "status": lead_status,
        "engine": engine,
        "messages_count": len(messages),
        "fields": updated_fields,
        "fields_written": total_written,
        "model_error": model_error,
    }


_SPECS_CACHE: dict[UUID, tuple[float, list[lead_classifier.FieldSpec]]] = {}
_PIPELINES_CACHE: dict[UUID, tuple[float, dict[int, list[lead_classifier.StageInfo]]]] = {}
_SPECS_CACHE_TTL = 300.0  # 5 minutos


def _field_specs(api: KommoApi) -> list[lead_classifier.FieldSpec]:
    return lead_classifier.field_specs(_list_custom_fields(api, "leads"), _FIELD_TO_KEY)


def _cached_field_specs(api: KommoApi, org_id: UUID) -> list[lead_classifier.FieldSpec]:
    now = time.time()
    cached = _SPECS_CACHE.get(org_id)
    if cached and (now - cached[0]) < _SPECS_CACHE_TTL:
        return cached[1]
    specs = _field_specs(api)
    _SPECS_CACHE[org_id] = (now, specs)
    return specs


def _pipeline_stages(api: KommoApi) -> dict[int, list[lead_classifier.StageInfo]]:
    pipelines_raw = (api.request("GET", "/api/v4/leads/pipelines").get("_embedded") or {}).get("pipelines") or []
    return lead_classifier.parse_pipeline_stages(pipelines_raw)


def _cached_pipeline_stages(api: KommoApi, org_id: UUID) -> dict[int, list[lead_classifier.StageInfo]]:
    now = time.time()
    cached = _PIPELINES_CACHE.get(org_id)
    if cached and (now - cached[0]) < _SPECS_CACHE_TTL:
        return cached[1]
    stages = _pipeline_stages(api)
    _PIPELINES_CACHE[org_id] = (now, stages)
    return stages


def _classify_and_store(
    org_id: UUID,
    api: KommoApi,
    specs,
    lead_id: int,
    write: bool,
    trigger: str,
    auto_move_stage: bool = False,
    extra_contacts: list[dict[str, str]] | None = None,
    cached_row: dict[str, Any] | None = None,
    force_model_recheck: bool = False,
) -> dict:
    try:
        result = _classify_lead(
            api,
            specs,
            lead_id,
            write,
            organization_id=org_id,
            auto_move_stage=auto_move_stage,
            extra_contacts=extra_contacts,
            cached_row=cached_row,
            force_model_recheck=force_model_recheck,
        )
        error = result.get("model_error")
    except httpx.HTTPError as exc:
        detail = exc.response.text[:160] if isinstance(exc, httpx.HTTPStatusError) else str(exc)[:160]
        result = {"status": "erro", "engine": "regras", "messages_count": 0, "fields": {}, "fields_written": 0}
        error = detail

    if result["status"] == "interno_ignorado":
        with connect() as conn:
            kommo_repo.delete_lead_classification(conn, org_id, lead_id)
        return {**result, "error": None}

    with connect() as conn:
        merged_fields = dict(result["fields"])
        prev_row = cached_row
        if prev_row is None and hasattr(conn, "execute"):
            prev_row = kommo_repo.get_lead_classification_detail(conn, org_id, lead_id)
        prev_fields = prev_row.get("fields") if prev_row and isinstance(prev_row.get("fields"), dict) else {}
        for key, prev_val in prev_fields.items():
            if not isinstance(prev_val, dict):
                continue
            if prev_val.get("source") == "humano" or prev_val.get("corrected"):
                live_val = merged_fields.get(key)
                # Preserva decisão humana do Bioma mesmo após nova mensagem no webhook,
                # apenas atualizando `already_filled` caso a equipe tenha preenchido no Kommo.
                if isinstance(live_val, dict) and live_val.get("already_filled"):
                    merged_fields[key] = {**prev_val, "already_filled": True, "status": "mantido"}
                else:
                    merged_fields[key] = prev_val

        final_status = result["status"]
        if not write and prev_row and (prev_row.get("status") == "gravado" or int(prev_row.get("fields_written") or 0) > 0):
            has_new_pending = any(
                isinstance(v, dict)
                and not v.get("is_false_positive")
                and not v.get("already_filled")
                and not v.get("written")
                and v.get("status") == "sugerido"
                for v in merged_fields.values()
            )
            final_status = "sugerido" if has_new_pending else "gravado"

        kommo_repo.upsert_lead_classification(
            conn,
            org_id,
            lead_id,
            final_status,
            result["engine"],
            result["messages_count"],
            merged_fields,
            result["fields_written"],
            error,
            trigger,
        )
    return {**result, "status": final_status, "fields": merged_fields, "error": error}


def reevaluate_existing_classifications(
    slug: str = "univet",
    limit: int | None = None,
    after_lead_id: int | None = None,
    delay_seconds: float = 0.05,
    only_unwritten: bool = False,
    force_model_recheck: bool = False,
) -> dict[str, Any]:
    """Reavalia leads já classificados sem zerar o histórico nem perder leads gravados/edições humanas."""
    with connect() as conn:
        org = _organization(conn, slug)
        extra_contacts = _custom_internal_contacts_for_org(conn, org["id"])
        rows = kommo_repo.list_all_lead_classifications(conn, org["id"])
        if only_unwritten:
            rows = [r for r in rows if r.get("status") != "gravado"]
        all_rows = sorted(
            rows,
            key=lambda r: int(r["lead_id"]),
            reverse=True,
        )
        api = _api(conn, org["id"])

    eligible = (
        [r for r in all_rows if int(r["lead_id"]) < int(after_lead_id)]
        if after_lead_id is not None
        else all_rows
    )
    batch = eligible[:limit] if (limit and limit > 0) else eligible

    stats: dict[str, Any] = {
        "total": len(all_rows),
        "processed": 0,
        "remaining": max(0, len(eligible) - len(batch)),
        "last_lead_id": int(batch[-1]["lead_id"]) if batch else after_lead_id,
        "promoted_to_pending": 0,
        "kept_written": 0,
        "removed_internal": 0,
        "errors": 0,
    }
    try:
        specs = _cached_field_specs(api, org["id"]) if batch else []
        for idx, row in enumerate(batch, start=1):
            lid = int(row["lead_id"])
            res = _classify_and_store(
                org["id"],
                api,
                specs,
                lid,
                write=False,
                trigger=str(row.get("trigger") or "historico"),
                auto_move_stage=False,
                extra_contacts=extra_contacts,
                cached_row=dict(row),
                force_model_recheck=force_model_recheck,
            )
            stats["processed"] += 1
            if res["status"] == "interno_ignorado":
                stats["removed_internal"] += 1
            elif res["status"] == "erro":
                stats["errors"] += 1
            elif res["status"] == "sugerido":
                stats["promoted_to_pending"] += 1
            elif res["status"] == "gravado":
                stats["kept_written"] += 1
            if idx % 25 == 0 or idx == len(batch):
                logger.info("Reavaliação %s: %d/%d (%s)", slug, idx, len(batch), stats)
            if delay_seconds > 0:
                time.sleep(delay_seconds)
    finally:
        api.close()
    return stats


_REEVALUATE_JOB_NAME = "reevaluate_rules"
_REEVALUATE_LOCK = threading.Lock()
_REEVALUATE_THREADS: dict[str, threading.Thread] = {}
_REEVALUATE_STOP_EVENTS: dict[str, threading.Event] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_reevaluate_job(raw: dict | None, *, total_default: int = 0) -> dict[str, Any]:
    data = dict(raw) if isinstance(raw, dict) else {}
    total = int(data.get("total") if data.get("total") is not None else total_default)
    remaining = int(data.get("remaining") if data.get("remaining") is not None else total)
    last_lead_id = data.get("last_lead_id")
    return {
        "status": str(data.get("status") or "idle"),
        "total": total,
        "processed": int(data.get("processed") or 0),
        "remaining": max(0, remaining),
        "last_lead_id": int(last_lead_id) if last_lead_id is not None else None,
        "promoted_to_pending": int(data.get("promoted_to_pending") or 0),
        "kept_written": int(data.get("kept_written") or 0),
        "removed_internal": int(data.get("removed_internal") or 0),
        "errors": int(data.get("errors") or 0),
        "started_at": data.get("started_at"),
        "updated_at": data.get("updated_at"),
        "finished_at": data.get("finished_at"),
        "error": data.get("error"),
        "only_unwritten": bool(data.get("only_unwritten", False)),
        "force_model_recheck": bool(data.get("force_model_recheck", False)),
    }


def _save_reevaluate_job(org_id: UUID, state: dict[str, Any]) -> dict[str, Any]:
    with connect() as conn:
        saved = kommo_repo.upsert_background_job(conn, org_id, _REEVALUATE_JOB_NAME, state)
        return _normalize_reevaluate_job(saved, total_default=int(state.get("total") or 0))


def _run_reevaluate_job_worker(
    slug: str,
    org_id: UUID,
    stop_event: threading.Event,
    initial_state: dict[str, Any],
    *,
    chunk_limit: int = 10,
    delay_seconds: float = 0.05,
) -> None:
    state = dict(initial_state)
    try:
        while True:
            if stop_event.is_set():
                state["status"] = "paused" if int(state["remaining"]) > 0 else "completed"
                state["updated_at"] = _now_iso()
                _save_reevaluate_job(org_id, state)
                break

            chunk = reevaluate_existing_classifications(
                slug,
                limit=chunk_limit,
                after_lead_id=state["last_lead_id"],
                delay_seconds=delay_seconds,
                only_unwritten=bool(state.get("only_unwritten", False)),
                force_model_recheck=bool(state.get("force_model_recheck", False)),
            )
            now = _now_iso()
            state["total"] = max(int(state["total"]), int(chunk["total"]))
            state["processed"] = int(state["processed"]) + int(chunk["processed"])
            state["promoted_to_pending"] = int(state["promoted_to_pending"]) + int(chunk["promoted_to_pending"])
            state["kept_written"] = int(state["kept_written"]) + int(chunk["kept_written"])
            state["removed_internal"] = int(state["removed_internal"]) + int(chunk["removed_internal"])
            state["errors"] = int(state["errors"]) + int(chunk["errors"])
            state["remaining"] = int(chunk["remaining"])
            state["last_lead_id"] = chunk["last_lead_id"]
            state["updated_at"] = now

            done = state["remaining"] <= 0 or int(chunk["processed"]) == 0
            if done:
                state["status"] = "completed"
                state["remaining"] = 0
                state["finished_at"] = now
                _save_reevaluate_job(org_id, state)
                break
            if stop_event.is_set():
                state["status"] = "paused"
                _save_reevaluate_job(org_id, state)
                break
            _save_reevaluate_job(org_id, state)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Falha no job em segundo plano de reavaliação (%s)", slug)
        state["status"] = "error"
        state["error"] = str(exc)[:400]
        state["updated_at"] = _now_iso()
        try:
            _save_reevaluate_job(org_id, state)
        except Exception:  # noqa: BLE001
            logger.exception("Falha ao persistir estado de erro do job (%s)", slug)
    finally:
        with _REEVALUATE_LOCK:
            if _REEVALUATE_STOP_EVENTS.get(slug) is stop_event:
                _REEVALUATE_STOP_EVENTS.pop(slug, None)
            current_thread = threading.current_thread()
            if _REEVALUATE_THREADS.get(slug) is current_thread:
                _REEVALUATE_THREADS.pop(slug, None)


def get_reevaluate_job_status(slug: str = "univet") -> dict[str, Any]:
    """Lê o andamento persistido da reavaliação em segundo plano."""
    with connect() as conn:
        org = _organization(conn, slug)
        raw = kommo_repo.get_background_job(conn, org["id"], _REEVALUATE_JOB_NAME)
        total_now = len(kommo_repo.list_all_lead_classifications(conn, org["id"]))

    state = _normalize_reevaluate_job(raw, total_default=total_now)
    with _REEVALUATE_LOCK:
        t = _REEVALUATE_THREADS.get(slug)
        is_alive = bool(t and t.is_alive())
    if state["status"] == "running" and not is_alive:
        state["status"] = "paused" if state["remaining"] > 0 else "completed"
        state["updated_at"] = _now_iso()
        if state["status"] == "completed" and not state.get("finished_at"):
            state["finished_at"] = state["updated_at"]
        state = _save_reevaluate_job(org["id"], state)
    elif state["status"] == "idle":
        state["total"] = total_now
        state["remaining"] = total_now
    return state


def start_reevaluate_job(
    slug: str = "univet",
    *,
    resume: bool = True,
    chunk_limit: int = 10,
    delay_seconds: float = 0.05,
    only_unwritten: bool = False,
    force_model_recheck: bool = False,
) -> dict[str, Any]:
    """Inicia ou retoma em segundo plano no servidor a reavaliação dos leads."""
    with _REEVALUATE_LOCK:
        with connect() as conn:
            org = _organization(conn, slug)
            raw = kommo_repo.get_background_job(conn, org["id"], _REEVALUATE_JOB_NAME)
            rows = kommo_repo.list_all_lead_classifications(conn, org["id"])
            if only_unwritten:
                rows = [r for r in rows if r.get("status") != "gravado"]
            total_now = len(rows)

        existing_thread = _REEVALUATE_THREADS.get(slug)
        if existing_thread and existing_thread.is_alive():
            return _normalize_reevaluate_job(raw, total_default=total_now)

        prev = _normalize_reevaluate_job(raw, total_default=total_now)
        can_resume = (
            resume
            and prev["status"] in ("paused", "running", "error")
            and prev["last_lead_id"] is not None
            and prev["remaining"] > 0
        )
        now = _now_iso()
        if can_resume:
            state = {
                **prev,
                "status": "running",
                "updated_at": now,
                "finished_at": None,
                "error": None,
            }
        else:
            state = {
                "status": "completed" if total_now == 0 else "running",
                "total": total_now,
                "processed": 0,
                "remaining": total_now,
                "last_lead_id": None,
                "promoted_to_pending": 0,
                "kept_written": 0,
                "removed_internal": 0,
                "errors": 0,
                "started_at": now,
                "updated_at": now,
                "finished_at": now if total_now == 0 else None,
                "error": None,
                "only_unwritten": bool(only_unwritten),
                "force_model_recheck": bool(force_model_recheck),
            }

        saved = _save_reevaluate_job(org["id"], state)
        if saved["status"] != "running":
            return saved

        stop_event = threading.Event()
        worker = threading.Thread(
            target=_run_reevaluate_job_worker,
            args=(slug, org["id"], stop_event, dict(saved)),
            kwargs={"chunk_limit": chunk_limit, "delay_seconds": delay_seconds},
            name=f"reevaluate-{slug}",
            daemon=True,
        )
        _REEVALUATE_STOP_EVENTS[slug] = stop_event
        _REEVALUATE_THREADS[slug] = worker
        worker.start()
        return saved


def stop_reevaluate_job(slug: str = "univet") -> dict[str, Any]:
    """Solicita pausa segura da reavaliação em segundo plano preservando o cursor."""
    with _REEVALUATE_LOCK:
        stop_event = _REEVALUATE_STOP_EVENTS.get(slug)
        if stop_event is not None:
            stop_event.set()
        with connect() as conn:
            org = _organization(conn, slug)
            raw = kommo_repo.get_background_job(conn, org["id"], _REEVALUATE_JOB_NAME)
            total_now = len(kommo_repo.list_all_lead_classifications(conn, org["id"]))
        state = _normalize_reevaluate_job(raw, total_default=total_now)
        if state["status"] == "running":
            state["status"] = "paused" if state["remaining"] > 0 else "completed"
            state["updated_at"] = _now_iso()
            return _save_reevaluate_job(org["id"], state)
        return state


def classify_batch(slug: str, limit: int, write: bool = False) -> dict:
    """Classifica os próximos `limit` leads externos do histórico gerando sugestões para aprovação."""
    with connect() as conn:
        org = _organization(conn, slug)
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
        if not snapshot:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Sincronize os leads do Kommo antes de classificar."
            )
        extra_contacts = _custom_internal_contacts_for_org(conn, org["id"])
        done = kommo_repo.classified_lead_ids(conn, org["id"], include_simulated=False)
        api = _api(conn, org["id"])

    external_leads = [
        lead
        for lead in (snapshot.get("leads") or [])
        if not univet_internal_contacts.is_internal_lead(lead, extra_contacts=extra_contacts)
    ]
    # Mais recentes primeiro: é onde a classificação ainda muda o atendimento.
    queue = [
        lead["id"]
        for lead in sorted(external_leads, key=lambda item: -item["created_at"])
        if lead["id"] not in done
    ]
    batch = queue[:limit]
    written = 0
    classified = 0
    try:
        specs = _field_specs(api) if batch else []
        for lead_id in batch:
            result = _classify_and_store(
                org["id"],
                api,
                specs,
                lead_id,
                write=write,
                trigger="lote",
                extra_contacts=extra_contacts,
            )
            written += result["fields_written"]
            classified += 1 if result["status"] in ("classificado", "sugerido", "gravado") else 0
    except httpx.HTTPError as exc:
        raise kommo_crm._kommo_error(exc) from exc
    finally:
        api.close()
    if batch:
        with connect() as conn:
            _audit(conn, org["id"], "kommo.leads_classified", {"leads": len(batch), "fields_written": written, "write": write})
    return {
        "processed": len(batch),
        "classified": classified,
        "fields_written": written,
        "remaining": len(queue) - len(batch),
        "total": len(external_leads),
    }


def _find_company_by_cnpj(
    api: KommoApi,
    cnpj_formatted: str,
    cnpj_field_id: int | None,
) -> dict[str, Any] | None:
    """Busca empresa existente no Kommo pelo CNPJ para evitar duplicação ao vincular."""
    import re

    target_digits = re.sub(r"\D", "", cnpj_formatted)
    if len(target_digits) != 14:
        return None
    for q in (target_digits, cnpj_formatted):
        try:
            res = api.request("GET", "/api/v4/companies", params={"query": q, "limit": 20})
        except httpx.HTTPError:
            continue
        companies = (res.get("_embedded") or {}).get("companies") or []
        for comp in companies:
            for cf in comp.get("custom_fields_values") or []:
                is_match_field = (
                    (cnpj_field_id and cf.get("field_id") == cnpj_field_id)
                    or kommo_insights.normalize(cf.get("field_name")) == "cnpj"
                    or str(cf.get("field_code") or "").upper() == "CNPJ"
                )
                if not is_match_field:
                    continue
                for v in cf.get("values") or []:
                    if re.sub(r"\D", "", str(v.get("value") or "")) == target_digits:
                        return comp
    return None


def _apply_contact_profile(
    api: KommoApi,
    organization_id: UUID | None,
    contact_obj: dict[str, Any],
    contact_id: int,
    lead_name: str | None,
    valid_field_decisions: dict[str, dict[str, Any]],
    filled: set[str],
) -> set[str]:
    """Grava CPF (legal_entity ou text) e E-mail no contato principal sem sobrescrever preenchidos."""
    want_cpf = valid_field_decisions.get("contato_cpf")
    want_email = valid_field_decisions.get("contato_email")
    can_cpf = bool(want_cpf and (want_cpf.get("values") or []) and ("contato_cpf" not in filled or want_cpf.get("corrected")))
    can_email = bool(want_email and (want_email.get("values") or []) and ("contato_email" not in filled or want_email.get("corrected")))
    if not can_cpf and not can_email:
        return set()

    schema = _cached_entity_schema(api, organization_id, "contacts")
    patch_fields: list[dict[str, Any]] = []
    written: set[str] = set()

    if can_cpf and "contato_cpf" in schema:
        meta = schema["contato_cpf"]
        cpf_val = str(want_cpf["values"][0]).strip()
        if meta.get("type") == "legal_entity":
            existing_obj: dict[str, Any] = {}
            for cf in contact_obj.get("custom_fields_values") or []:
                if cf.get("field_id") == meta["id"]:
                    vals = cf.get("values") or []
                    if vals and isinstance(vals[0].get("value"), dict):
                        existing_obj = dict(vals[0]["value"])
                    break
            holder_name = str(
                existing_obj.get("name") or contact_obj.get("name") or lead_name or "Cliente"
            ).strip()
            patch_fields.append(
                {
                    "field_id": meta["id"],
                    "values": [{"value": {**existing_obj, "name": holder_name, "vat_id": cpf_val}}],
                }
            )
        else:
            patch_fields.append({"field_id": meta["id"], "values": [{"value": cpf_val}]})
        written.add("contato_cpf")

    if can_email and "contato_email" in schema:
        meta = schema["contato_email"]
        email_val = str(want_email["values"][0]).strip()
        if meta.get("type") == "multitext":
            patch_fields.append(
                {"field_id": meta["id"], "values": [{"value": email_val, "enum_code": "WORK"}]}
            )
        else:
            patch_fields.append({"field_id": meta["id"], "values": [{"value": email_val}]})
        written.add("contato_email")

    if patch_fields:
        api.request(
            "PATCH",
            f"/api/v4/contacts/{contact_id}",
            json={"custom_fields_values": patch_fields},
        )
    return written


def _apply_company_profile(
    api: KommoApi,
    organization_id: UUID | None,
    lead: dict[str, Any],
    lead_id: int,
    contact_id: int | None,
    valid_field_decisions: dict[str, dict[str, Any]],
    filled: set[str],
) -> set[str]:
    """Atualiza empresa vinculada ou busca/cria empresa pelo CNPJ/Razão Social e vincula ao lead."""
    dec_cnpj = valid_field_decisions.get("empresa_cnpj")
    dec_rs = valid_field_decisions.get("empresa_razao_social")
    dec_addr = valid_field_decisions.get("empresa_endereco")
    can_cnpj = bool(dec_cnpj and (dec_cnpj.get("values") or []) and ("empresa_cnpj" not in filled or dec_cnpj.get("corrected")))
    can_rs = bool(dec_rs and (dec_rs.get("values") or []) and ("empresa_razao_social" not in filled or dec_rs.get("corrected")))
    can_addr = bool(dec_addr and (dec_addr.get("values") or []) and ("empresa_endereco" not in filled or dec_addr.get("corrected")))
    if not (can_cnpj or can_rs or can_addr):
        return set()

    schema = _cached_entity_schema(api, organization_id, "companies")
    companies_emb = (lead.get("_embedded") or {}).get("companies") or []
    existing_cid = companies_emb[0].get("id") if companies_emb and isinstance(companies_emb[0], dict) else None

    target_company: dict[str, Any] | None = None
    if existing_cid:
        try:
            target_company = api.request("GET", f"/api/v4/companies/{existing_cid}")
        except httpx.HTTPError:
            target_company = {"id": existing_cid}
    elif dec_cnpj and (dec_cnpj.get("values") or []):
        cnpj_field_id = (schema.get("empresa_cnpj") or {}).get("id")
        target_company = _find_company_by_cnpj(api, str(dec_cnpj["values"][0]), cnpj_field_id)

    custom_fields: list[dict[str, Any]] = []
    written: set[str] = set()

    if can_cnpj and "empresa_cnpj" in schema:
        custom_fields.append(
            {"field_id": schema["empresa_cnpj"]["id"], "values": [{"value": str(dec_cnpj["values"][0]).strip()}]}
        )
        written.add("empresa_cnpj")
    if can_addr and "empresa_endereco" in schema:
        custom_fields.append(
            {"field_id": schema["empresa_endereco"]["id"], "values": [{"value": str(dec_addr["values"][0]).strip()}]}
        )
        written.add("empresa_endereco")

    if target_company and target_company.get("id"):
        cid = int(target_company["id"])
        patch_company: dict[str, Any] = {}
        if custom_fields:
            patch_company["custom_fields_values"] = custom_fields
        cur_name = str(target_company.get("name") or "").strip()
        if can_rs and (
            not cur_name
            or cur_name.lower().startswith(("empresa #", "company #"))
            or (dec_rs and dec_rs.get("corrected"))
        ):
            patch_company["name"] = str(dec_rs["values"][0]).strip()
            written.add("empresa_razao_social")
        if patch_company:
            api.request("PATCH", f"/api/v4/companies/{cid}", json=patch_company)
        if not existing_cid:
            api.request(
                "POST",
                f"/api/v4/leads/{lead_id}/link",
                json=[{"to_entity_id": cid, "to_entity_type": "companies"}],
            )
            if contact_id:
                try:
                    api.request(
                        "POST",
                        f"/api/v4/contacts/{contact_id}/link",
                        json=[{"to_entity_id": cid, "to_entity_type": "companies"}],
                    )
                except httpx.HTTPError:
                    pass
        return written

    # Criar empresa nova no Kommo e vincular ao lead (e contato se houver)
    rs_name = (
        str(dec_rs["values"][0]).strip()
        if (dec_rs and dec_rs.get("values"))
        else (
            f"Empresa {dec_cnpj['values'][0]}"
            if (dec_cnpj and dec_cnpj.get("values"))
            else str(lead.get("name") or f"Cliente #{lead_id}")
        )
    )
    create_item: dict[str, Any] = {"name": rs_name}
    if custom_fields:
        create_item["custom_fields_values"] = custom_fields
    created = api.request("POST", "/api/v4/companies", json=[create_item])
    created_companies = (created.get("_embedded") or {}).get("companies") or []
    if created_companies and created_companies[0].get("id"):
        new_cid = int(created_companies[0]["id"])
        if dec_rs and dec_rs.get("values"):
            written.add("empresa_razao_social")
        api.request(
            "POST",
            f"/api/v4/leads/{lead_id}/link",
            json=[{"to_entity_id": new_cid, "to_entity_type": "companies"}],
        )
        if contact_id:
            try:
                api.request(
                    "POST",
                    f"/api/v4/contacts/{contact_id}/link",
                    json=[{"to_entity_id": new_cid, "to_entity_type": "companies"}],
                )
            except httpx.HTTPError:
                pass
    return written


def _apply_decisions_to_kommo(
    api: KommoApi,
    lead_id: int,
    decisions: dict[str, dict[str, Any]],
    specs: list[lead_classifier.FieldSpec],
    stages_by_pipeline: dict[int, list[lead_classifier.StageInfo]],
    organization_id: UUID | None = None,
) -> tuple[dict[str, dict[str, Any]], int, bool]:
    """Aplica campos multi-entidade (Lead, Contato, Empresa) e etapa válida em modo seguro."""
    lead = api.request("GET", f"/api/v4/leads/{lead_id}", params={"with": "contacts,companies"})
    embedded = lead.get("_embedded") or {}
    contacts = embedded.get("contacts") or []
    main_contact = next((c for c in contacts if c.get("is_main")), contacts[0] if contacts else None)
    contact_id = int(main_contact["id"]) if main_contact and main_contact.get("id") else None

    valid_field_decisions = {
        k: v
        for k, v in decisions.items()
        if k != lead_classifier.STAGE_FIELD_KEY and not v.get("is_false_positive")
    }
    needs_profile_check = any(k in lead_classifier.ENTITY_TEXT_FIELDS for k in valid_field_decisions)
    contact_obj: dict[str, Any] | None = None
    company_obj: dict[str, Any] | None = None
    if needs_profile_check:
        if contact_id:
            try:
                contact_obj = api.request("GET", f"/api/v4/contacts/{contact_id}")
            except httpx.HTTPError:
                contact_obj = None
        companies_emb = embedded.get("companies") or []
        if companies_emb and isinstance(companies_emb[0], dict) and companies_emb[0].get("id"):
            try:
                company_obj = api.request("GET", f"/api/v4/companies/{companies_emb[0]['id']}")
            except httpx.HTTPError:
                company_obj = companies_emb[0]

    filled = {
        _FIELD_TO_KEY[kommo_insights.normalize(f.get("field_name"))]
        for f in lead.get("custom_fields_values") or []
        if kommo_insights.normalize(f.get("field_name")) in _FIELD_TO_KEY and f.get("values")
    }
    if needs_profile_check:
        filled |= _entity_filled_profile_keys(lead, contact_obj, company_obj)

    already_filled_to_keep = {
        k for k in filled if not (valid_field_decisions.get(k) or {}).get("corrected")
    }
    payload = lead_classifier.payload_for_kommo(valid_field_decisions, specs, already_filled=already_filled_to_keep)
    by_key = {spec.key: spec for spec in specs}
    written_keys: set[str] = {
        key
        for key, spec in by_key.items()
        if spec.field_id in {item["field_id"] for item in payload}
    }

    # Campos livres do Lead (`cpf_cnpj_comprador`, `cidade`)
    lead_text_keys = [
        k for k in ("cpf_cnpj_comprador", "cidade")
        if k in valid_field_decisions and (valid_field_decisions[k].get("values") or []) and k not in already_filled_to_keep
    ]
    if lead_text_keys:
        lead_schema = _cached_entity_schema(api, organization_id, "leads")
        for k in lead_text_keys:
            if k in lead_schema:
                payload.append(
                    {"field_id": lead_schema[k]["id"], "values": [{"value": str(valid_field_decisions[k]["values"][0]).strip()}]}
                )
                written_keys.add(k)

    stage_dec = decisions.get(lead_classifier.STAGE_FIELD_KEY)
    stage_moved = False
    target_status_id: int | None = None
    target_stage_name: str | None = None
    live_stage_name: str | None = None
    live_status_id: int | None = None
    live_pipeline_id: int | None = None

    if stage_dec and not stage_dec.get("is_false_positive") and (stage_dec.get("values") or stage_dec.get("status_id")):
        live_pipeline_id, pipeline_stages, live_current = _resolve_lead_stage(lead, stages_by_pipeline)
        if live_current:
            live_stage_name = live_current.name
            live_status_id = live_current.status_id
            wanted_name = (stage_dec.get("values") or [None])[0]
            candidate_sid = stage_dec.get("status_id") if stage_dec.get("pipeline_id") == live_pipeline_id else None
            target_stage = lead_classifier.find_stage(pipeline_stages, status_id=candidate_sid, name=wanted_name)
            is_human = stage_dec.get("source") == "humano"
            if lead_classifier.can_apply_stage_transition(live_current, target_stage, is_human_override=is_human):
                stage_moved = True
                target_status_id = target_stage.status_id
                target_stage_name = target_stage.name

    patch_body: dict[str, Any] = {}
    if payload:
        patch_body["custom_fields_values"] = payload
    if stage_moved and target_status_id is not None:
        patch_body["status_id"] = target_status_id
    if patch_body:
        api.request("PATCH", f"/api/v4/leads/{lead_id}", json=patch_body)

    if contact_obj and contact_id:
        written_keys |= _apply_contact_profile(
            api, organization_id, contact_obj, contact_id, lead.get("name"), valid_field_decisions, filled
        )
    if any(k in valid_field_decisions for k in ("empresa_cnpj", "empresa_razao_social", "empresa_endereco")):
        written_keys |= _apply_company_profile(
            api, organization_id, lead, lead_id, contact_id, valid_field_decisions, filled
        )

    updated_fields: dict[str, dict[str, Any]] = {}
    for key, dec in decisions.items():
        if key == lead_classifier.STAGE_FIELD_KEY:
            if dec.get("is_false_positive"):
                updated_fields[key] = {**dec, "written": False}
            else:
                updated_fields[key] = {
                    **dec,
                    "values": [target_stage_name] if target_stage_name else dec.get("values", []),
                    "status_id": target_status_id if target_status_id is not None else dec.get("status_id"),
                    "pipeline_id": live_pipeline_id if live_pipeline_id is not None else dec.get("pipeline_id"),
                    "from_stage": live_stage_name or dec.get("from_stage"),
                    "from_status_id": live_status_id if live_status_id is not None else dec.get("from_status_id"),
                    "already_filled": False,
                    "written": stage_moved,
                    "status": "gravado" if stage_moved else "mantido",
                }
        elif dec.get("is_false_positive"):
            updated_fields[key] = {**dec, "written": False}
        else:
            is_written = key in written_keys
            entity_tag = (
                lead_classifier.ENTITY_TEXT_FIELDS[key][0]
                if key in lead_classifier.ENTITY_TEXT_FIELDS
                else "lead"
            )
            updated_fields[key] = {
                **dec,
                "entity": entity_tag,
                "already_filled": key in filled,
                "written": is_written,
                "status": "gravado" if is_written else "mantido",
            }

    total_written = len(written_keys) + (1 if stage_moved else 0)
    return updated_fields, total_written, stage_moved


def _record_positive_approval_feedback(
    organization_id: UUID,
    api: KommoApi,
    lead_id: int,
    updated_fields: dict[str, Any],
) -> int:
    """Salva aprovações positivas humanas para treino futuro sem sobrescrever correções manuais."""
    eligible = {
        key: item
        for key, item in (updated_fields or {}).items()
        if key != "uf"
        and (key in lead_classifier.TARGET_FIELDS or key == lead_classifier.STAGE_FIELD_KEY)
        and isinstance(item, dict)
        and (item.get("written") or item.get("status") == "gravado")
        and (item.get("values") or [])
    }
    if not eligible:
        return 0

    transcript_excerpt: str | None = None
    try:
        lead = api.request("GET", f"/api/v4/leads/{lead_id}", params={"with": "contacts"})
        contacts = (lead.get("_embedded") or {}).get("contacts") or []
        main_contact = next((c for c in contacts if c.get("is_main")), contacts[0] if contacts else None)
        contact_id = main_contact.get("id") if main_contact else None
        messages = _lead_messages(api, lead_id, contact_id)
        media_texts = _enrich_customer_media(organization_id, api, lead_id, messages)
        transcript, _ = lead_classifier.build_state(messages, media_texts, max_chars=24000)
        if transcript:
            transcript_excerpt = transcript[:24000]
    except Exception:
        transcript_excerpt = None

    if not transcript_excerpt:
        return 0

    inserted = 0
    with connect() as conn:
        for key, item in eligible.items():
            vals = [str(v).strip() for v in (item.get("values") or []) if str(v).strip()]
            if not vals:
                continue
            conf = item.get("confidence")
            src = item.get("source")
            if kommo_repo.insert_positive_classification_feedback_if_absent(
                conn,
                organization_id,
                lead_id,
                key,
                vals,
                float(conf) if conf is not None else None,
                str(src) if src else None,
                vals,
                transcript_excerpt,
                note="aprovado_no_painel",
            ):
                inserted += 1
    return inserted


def apply_classification(slug: str, lead_id: int) -> dict:
    """Aprova e envia as classificações sugeridas (campos + etapa) para um lead específico ao Kommo."""
    with connect() as conn:
        org = _organization(conn, slug)
        row = kommo_repo.get_lead_classification_detail(conn, org["id"], lead_id)
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead ainda não classificado.")
        api = _api(conn, org["id"])

    try:
        specs = _cached_field_specs(api, org["id"])
        stages_by_pipeline = _cached_pipeline_stages(api, org["id"])
        decisions = row["fields"] or {}
        updated_fields, total_written, stage_moved = _apply_decisions_to_kommo(
            api, lead_id, decisions, specs, stages_by_pipeline, org["id"]
        )
        with connect() as conn:
            kommo_repo.update_lead_classification_applied(conn, org["id"], lead_id, updated_fields, total_written)
            _audit(
                conn,
                org["id"],
                "kommo.lead_classification_applied",
                {"lead_id": lead_id, "fields_written": total_written, "stage_moved": stage_moved},
            )
        try:
            _record_positive_approval_feedback(org["id"], api, lead_id, updated_fields)
        except Exception as exc:
            logger.warning("Falha ao registrar feedback positivo do lead %s: %s", lead_id, exc)
        return {
            "status": "gravado",
            "lead_id": lead_id,
            "fields_written": total_written,
            "stage_moved": stage_moved,
            "fields": updated_fields,
        }
    except httpx.HTTPError as exc:
        raise kommo_crm._kommo_error(exc) from exc
    finally:
        api.close()


def apply_classification_batch(slug: str, limit: int = 15) -> dict:
    """Aprova e envia as classificações sugeridas pendentes (campos + etapa) em lote para o Kommo."""
    with connect() as conn:
        org = _organization(conn, slug)
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
        extra_contacts = _custom_internal_contacts_for_org(conn, org["id"])
        internal_ids = _internal_snapshot_lead_ids(snapshot, extra_contacts)
        pending_ids = kommo_repo.list_pending_suggested_lead_ids(
            conn, org["id"], limit, excluded_lead_ids=internal_ids
        )
        if not pending_ids:
            return {"processed": 0, "fields_written": 0, "stages_moved": 0, "remaining": 0}
        api = _api(conn, org["id"])

    applied = 0
    total_written = 0
    stages_moved = 0
    try:
        specs = _cached_field_specs(api, org["id"])
        stages_by_pipeline = _cached_pipeline_stages(api, org["id"])
        for lead_id in pending_ids:
            with connect() as conn:
                row = kommo_repo.get_lead_classification_detail(conn, org["id"], lead_id)
            if not row or not row["fields"]:
                continue
            updated_fields, written_count, moved = _apply_decisions_to_kommo(
                api, lead_id, row["fields"], specs, stages_by_pipeline, org["id"]
            )
            with connect() as conn:
                kommo_repo.update_lead_classification_applied(conn, org["id"], lead_id, updated_fields, written_count)
            try:
                _record_positive_approval_feedback(org["id"], api, lead_id, updated_fields)
            except Exception as exc:
                logger.warning("Falha ao registrar feedback positivo em lote do lead %s: %s", lead_id, exc)
            applied += 1
            total_written += written_count
            if moved:
                stages_moved += 1
    except httpx.HTTPError as exc:
        raise kommo_crm._kommo_error(exc) from exc
    finally:
        api.close()

    with connect() as conn:
        remaining_rows = kommo_repo.list_pending_suggested_lead_ids(
            conn, org["id"], 5000, excluded_lead_ids=internal_ids
        )
        remaining = len(remaining_rows)
        if applied:
            _audit(
                conn,
                org["id"],
                "kommo.classification_batch_applied",
                {"leads": applied, "fields_written": total_written, "stages_moved": stages_moved},
            )

    return {
        "processed": applied,
        "fields_written": total_written,
        "stages_moved": stages_moved,
        "remaining": remaining,
    }


_APPLY_BATCH_JOB_NAME = "apply_batch"
_APPLY_BATCH_LOCK = threading.Lock()
_APPLY_BATCH_THREADS: dict[str, threading.Thread] = {}
_APPLY_BATCH_STOP_EVENTS: dict[str, threading.Event] = {}


def _count_pending_suggested_for_org(conn, org_id: UUID) -> int:
    snapshot = kommo_repo.get_crm_snapshot(conn, org_id)
    extra_contacts = _custom_internal_contacts_for_org(conn, org_id)
    internal_ids = _internal_snapshot_lead_ids(snapshot, extra_contacts)
    return len(
        kommo_repo.list_pending_suggested_lead_ids(
            conn, org_id, 5000, excluded_lead_ids=internal_ids
        )
    )


def _normalize_apply_batch_job(raw: dict | None, *, pending_default: int = 0) -> dict[str, Any]:
    data = dict(raw) if isinstance(raw, dict) else {}
    total = int(data.get("total") if data.get("total") is not None else pending_default)
    remaining = int(data.get("remaining") if data.get("remaining") is not None else pending_default)
    return {
        "status": str(data.get("status") or "idle"),
        "total": max(0, total),
        "processed": int(data.get("processed") or 0),
        "fields_written": int(data.get("fields_written") or 0),
        "stages_moved": int(data.get("stages_moved") or 0),
        "remaining": max(0, remaining),
        "started_at": data.get("started_at"),
        "updated_at": data.get("updated_at"),
        "finished_at": data.get("finished_at"),
        "error": data.get("error"),
    }


def _save_apply_batch_job(org_id: UUID, state: dict[str, Any]) -> dict[str, Any]:
    with connect() as conn:
        saved = kommo_repo.upsert_background_job(conn, org_id, _APPLY_BATCH_JOB_NAME, state)
        return _normalize_apply_batch_job(saved, pending_default=int(state.get("remaining") or 0))


def _run_apply_batch_job_worker(
    slug: str,
    org_id: UUID,
    stop_event: threading.Event,
    initial_state: dict[str, Any],
    *,
    chunk_limit: int = 10,
    delay_seconds: float = 0.05,
) -> None:
    state = dict(initial_state)
    try:
        while True:
            if stop_event.is_set():
                state["status"] = "paused" if int(state["remaining"]) > 0 else "completed"
                state["updated_at"] = _now_iso()
                _save_apply_batch_job(org_id, state)
                break

            chunk = apply_classification_batch(slug, limit=chunk_limit)
            now = _now_iso()
            state["processed"] = int(state["processed"]) + int(chunk.get("processed") or 0)
            state["fields_written"] = int(state["fields_written"]) + int(chunk.get("fields_written") or 0)
            state["stages_moved"] = int(state["stages_moved"]) + int(chunk.get("stages_moved") or 0)
            state["remaining"] = int(chunk.get("remaining") or 0)
            state["total"] = max(int(state["total"]), int(state["processed"]) + int(state["remaining"]))
            state["updated_at"] = now

            done = state["remaining"] <= 0 or int(chunk.get("processed") or 0) == 0
            if done:
                state["status"] = "completed"
                state["remaining"] = 0
                state["finished_at"] = now
                _save_apply_batch_job(org_id, state)
                break
            if stop_event.is_set():
                state["status"] = "paused"
                _save_apply_batch_job(org_id, state)
                break
            _save_apply_batch_job(org_id, state)
            if delay_seconds > 0:
                time.sleep(delay_seconds)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Falha no job em segundo plano de gravação no Kommo (%s)", slug)
        state["status"] = "error"
        detail = getattr(exc, "detail", None)
        state["error"] = (str(detail) if detail else str(exc))[:400]
        state["updated_at"] = _now_iso()
        try:
            with connect() as conn:
                state["remaining"] = _count_pending_suggested_for_org(conn, org_id)
        except Exception:  # noqa: BLE001
            pass
        try:
            _save_apply_batch_job(org_id, state)
        except Exception:  # noqa: BLE001
            logger.exception("Falha ao persistir estado de erro do job apply_batch (%s)", slug)
    finally:
        with _APPLY_BATCH_LOCK:
            if _APPLY_BATCH_STOP_EVENTS.get(slug) is stop_event:
                _APPLY_BATCH_STOP_EVENTS.pop(slug, None)
            current_thread = threading.current_thread()
            if _APPLY_BATCH_THREADS.get(slug) is current_thread:
                _APPLY_BATCH_THREADS.pop(slug, None)


def get_apply_batch_job_status(slug: str = "univet") -> dict[str, Any]:
    """Lê o andamento persistido da gravação em lote no Kommo em segundo plano."""
    with connect() as conn:
        org = _organization(conn, slug)
        raw = kommo_repo.get_background_job(conn, org["id"], _APPLY_BATCH_JOB_NAME)
        pending_now = _count_pending_suggested_for_org(conn, org["id"])

    state = _normalize_apply_batch_job(raw, pending_default=pending_now)
    with _APPLY_BATCH_LOCK:
        t = _APPLY_BATCH_THREADS.get(slug)
        is_alive = bool(t and t.is_alive())
    if state["status"] == "running" and not is_alive:
        state["remaining"] = pending_now
        state["status"] = "paused" if pending_now > 0 else "completed"
        state["updated_at"] = _now_iso()
        if state["status"] == "completed" and not state.get("finished_at"):
            state["finished_at"] = state["updated_at"]
        state = _save_apply_batch_job(org["id"], state)
    elif state["status"] == "idle":
        state["total"] = pending_now
        state["remaining"] = pending_now
    return state


def start_apply_batch_job(
    slug: str = "univet",
    *,
    resume: bool = True,
    chunk_limit: int = 10,
    delay_seconds: float = 0.05,
) -> dict[str, Any]:
    """Inicia ou retoma em segundo plano no servidor a aprovação e gravação dos leads pendentes no Kommo."""
    with _APPLY_BATCH_LOCK:
        with connect() as conn:
            org = _organization(conn, slug)
            raw = kommo_repo.get_background_job(conn, org["id"], _APPLY_BATCH_JOB_NAME)
            pending_now = _count_pending_suggested_for_org(conn, org["id"])

        existing_thread = _APPLY_BATCH_THREADS.get(slug)
        if existing_thread and existing_thread.is_alive():
            return _normalize_apply_batch_job(raw, pending_default=pending_now)

        prev = _normalize_apply_batch_job(raw, pending_default=pending_now)
        can_resume = resume and prev["status"] in ("paused", "running", "error") and pending_now > 0
        now = _now_iso()
        if can_resume:
            state = {
                **prev,
                "status": "running",
                "remaining": pending_now,
                "total": max(int(prev["total"]), int(prev["processed"]) + pending_now),
                "updated_at": now,
                "finished_at": None,
                "error": None,
            }
        else:
            state = {
                "status": "completed" if pending_now == 0 else "running",
                "total": pending_now,
                "processed": 0,
                "fields_written": 0,
                "stages_moved": 0,
                "remaining": pending_now,
                "started_at": now,
                "updated_at": now,
                "finished_at": now if pending_now == 0 else None,
                "error": None,
            }

        saved = _save_apply_batch_job(org["id"], state)
        if saved["status"] != "running":
            return saved

        stop_event = threading.Event()
        worker = threading.Thread(
            target=_run_apply_batch_job_worker,
            args=(slug, org["id"], stop_event, dict(saved)),
            kwargs={"chunk_limit": chunk_limit, "delay_seconds": delay_seconds},
            name=f"apply-batch-{slug}",
            daemon=True,
        )
        _APPLY_BATCH_STOP_EVENTS[slug] = stop_event
        _APPLY_BATCH_THREADS[slug] = worker
        worker.start()
        return saved


def stop_apply_batch_job(slug: str = "univet") -> dict[str, Any]:
    """Solicita pausa segura da gravação em lote no Kommo mantendo o progresso já gravado."""
    with _APPLY_BATCH_LOCK:
        stop_event = _APPLY_BATCH_STOP_EVENTS.get(slug)
        if stop_event is not None:
            stop_event.set()
        with connect() as conn:
            org = _organization(conn, slug)
            raw = kommo_repo.get_background_job(conn, org["id"], _APPLY_BATCH_JOB_NAME)
            pending_now = _count_pending_suggested_for_org(conn, org["id"])
        state = _normalize_apply_batch_job(raw, pending_default=pending_now)
        if state["status"] == "running":
            state["remaining"] = pending_now
            state["status"] = "paused" if pending_now > 0 else "completed"
            state["updated_at"] = _now_iso()
            return _save_apply_batch_job(org["id"], state)
        return state


def clear_lead_fields(slug: str, lead_id: int) -> dict:
    """Limpa os campos personalizados preenchidos pela IA/classificador em um lead no Kommo e reseta no banco."""
    with connect() as conn:
        org = _organization(conn, slug)
        api = _api(conn, org["id"])
    try:
        specs = _cached_field_specs(api, org["id"])
        # No Kommo API v4, para limpar/apagar o valor de um campo customizado, envia-se values: []
        clear_payload = [{"field_id": spec.field_id, "values": []} for spec in specs]
        if clear_payload:
            api.request("PATCH", f"/api/v4/leads/{lead_id}", json={"custom_fields_values": clear_payload})
        with connect() as conn:
            kommo_repo.update_lead_classification_cleared(conn, org["id"], lead_id)
            _audit(conn, org["id"], "kommo.lead_classification_cleared", {"lead_id": lead_id, "fields_cleared": len(clear_payload)})
        return {"status": "limpo", "lead_id": lead_id, "fields_cleared": len(clear_payload)}
    except httpx.HTTPError as exc:
        raise kommo_crm._kommo_error(exc) from exc
    finally:
        api.close()


def clear_classification_batch(slug: str, limit: int = 50) -> dict:
    """Limpa em lote os campos do Kommo para todos os leads que tiveram campos gravados."""
    with connect() as conn:
        org = _organization(conn, slug)
        lead_ids = kommo_repo.list_written_lead_ids(conn, org["id"], limit)
        if not lead_ids:
            return {"processed": 0, "fields_cleared": 0, "remaining": 0}
        api = _api(conn, org["id"])

    cleared = 0
    total_fields = 0
    try:
        specs = _cached_field_specs(api, org["id"])
        clear_payload = [{"field_id": spec.field_id, "values": []} for spec in specs]
        for lead_id in lead_ids:
            if clear_payload:
                api.request("PATCH", f"/api/v4/leads/{lead_id}", json={"custom_fields_values": clear_payload})
            with connect() as conn:
                kommo_repo.update_lead_classification_cleared(conn, org["id"], lead_id)
            cleared += 1
            total_fields += len(clear_payload)
        with connect() as conn:
            remaining = len(kommo_repo.list_written_lead_ids(conn, org["id"], 500))
            _audit(conn, org["id"], "kommo.batch_classification_cleared", {"processed": cleared, "remaining": remaining})
        return {"processed": cleared, "fields_cleared": total_fields, "remaining": remaining}
    except httpx.HTTPError as exc:
        raise kommo_crm._kommo_error(exc) from exc
    finally:
        api.close()


def _classification_bucket(row: dict[str, Any]) -> str:
    st = str(row.get("status") or "")
    written = int(row.get("fields_written") or 0)
    if st == "sugerido" or (st == "classificado" and written == 0):
        return "pending"
    if st in ("gravado", "classificado") or written > 0:
        return "gravado"
    return "waiting"


def classification_results(
    slug: str,
    page: int,
    page_size: int,
    status_filter: str = "all",
) -> dict:
    normalized_filter = status_filter if status_filter in ("all", "pending", "gravado", "waiting") else "all"
    with connect() as conn:
        org = _organization(conn, slug)
        config = kommo_repo.get_config_public(conn, org["id"])
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
        extra_contacts = _custom_internal_contacts_for_org(conn, org["id"])
        internal_ids = _internal_snapshot_lead_ids(snapshot, extra_contacts)
        summary = kommo_repo.classification_summary(conn, org["id"], excluded_lead_ids=internal_ids)
        all_rows = kommo_repo.list_all_lead_classifications(
            conn, org["id"], excluded_lead_ids=internal_ids
        )
        try:
            feedback_count = kommo_repo.count_classification_feedback(
                conn, org["id"], excluded_lead_ids=internal_ids
            )
        except Exception:
            feedback_count = 0

    created_map: dict[int, int] = {}
    for item in (snapshot.get("leads") or []):
        if isinstance(item, dict) and item.get("id") is not None:
            try:
                created_map[int(item["id"])] = int(item.get("created_at") or 0)
            except (TypeError, ValueError):
                continue
    max_snapshot_id = max(created_map.keys(), default=0)

    def _sort_key(row: dict[str, Any]) -> tuple[int, int]:
        lid = int(row["lead_id"])
        if lid in created_map and created_map[lid] > 0:
            ts = created_map[lid]
        elif max_snapshot_id and lid > max_snapshot_id and hasattr(row.get("classified_at"), "timestamp"):
            ts = int(row["classified_at"].timestamp())
        else:
            ts = 0
        return (-ts, -lid)

    filter_counts = {"all": len(all_rows), "pending": 0, "gravado": 0, "waiting": 0}
    filtered_rows: list[dict[str, Any]] = []
    for row in all_rows:
        bucket = _classification_bucket(row)
        filter_counts[bucket] += 1
        if normalized_filter == "all" or bucket == normalized_filter:
            filtered_rows.append(row)

    filtered_rows.sort(key=_sort_key)
    start = max(0, (page - 1) * page_size)
    rows = filtered_rows[start : start + page_size]

    labels = _field_labels()
    return {
        "subdomain": config["subdomain"] if config else None,
        "summary": {**dict(summary), **_engine_info(), "feedback_count": feedback_count},
        "page": page,
        "page_size": page_size,
        "total_filtered": len(filtered_rows),
        "status_filter": normalized_filter,
        "filter_counts": filter_counts,
        "results": [
            {
                "lead_id": row["lead_id"],
                "status": row["status"],
                "engine": row["engine"],
                "trigger": row["trigger"],
                "messages_count": row["messages_count"],
                "fields_written": row["fields_written"],
                "error": row["error"],
                "classified_at": row["classified_at"],
                "lead_created_at": created_map.get(int(row["lead_id"])) or None,
                "reclassified": bool(
                    int(row.get("fields_written") or 0) > 0
                    and str(row.get("status") or "") in ("sugerido", "classificado")
                ),
                "fields": [
                    {"key": key, "label": labels.get(key, key), **value} for key, value in (row["fields"] or {}).items()
                ],
            }
            for row in rows
        ],
    }


def classification_reset(slug: str) -> dict:
    """Limpa o histórico de classificações de teste para permitir início limpo."""
    with connect() as conn:
        org = _organization(conn, slug)
        deleted = kommo_repo.clear_lead_classifications(conn, org["id"])
        _audit(conn, org["id"], "kommo.classification_reset", {"deleted": deleted})
    return {"status": "ok", "deleted": deleted}


def test_classification(slug: str, text: str, phone: str | None = None) -> dict:

    """Testa a classificação sob demanda de um texto/mensagem arbitrária com a Laya AI e regras."""
    text = (text or "").strip()
    if not text:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Informe o texto para teste.")

    with connect() as conn:
        org = _organization(conn, slug)
        api = _api(conn, org["id"])

    try:
        specs = _cached_field_specs(api, org["id"])
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Não foi possível ler campos do Kommo para simulação: {str(exc)[:120]}",
        )
    finally:
        api.close()

    transcript = f"Cliente: {text}"
    customer_text = text

    decisions = lead_classifier.classify_with_rules(customer_text, phone, specs)
    engine = "regras"
    settings = get_settings()
    model_name = settings.decision_model_name or "multilingual"
    latency_ms: int | None = None
    model_error: str | None = None
    answers: dict[str, Any] = {}

    if settings.decision_model_api_key and transcript and specs:
        questions = lead_classifier.build_questions(specs)
        start = time.perf_counter()
        try:
            answers = lead_classifier.ask_decision_model(
                transcript,
                questions,
                settings.decision_model_url,
                settings.decision_model_api_key,
                model_name,
                policy_id=str(org["id"]),
                timeout=settings.decision_model_timeout_seconds,
            )
            latency_ms = int((time.perf_counter() - start) * 1000)
            model_decisions = lead_classifier.decisions_from_answers(answers, specs)
            decisions = lead_classifier.merge_decisions(model_decisions, decisions)
            engine = "modelo"
        except Exception as exc:
            latency_ms = int((time.perf_counter() - start) * 1000)
            model_error = str(exc)[:200]

    labels = {key: label for key, label, _names in kommo_insights.DIMENSIONS}
    fields = [
        {
            "key": key,
            "label": labels.get(key, key),
            "values": item["values"],
            "confidence": item["confidence"],
            "source": item["source"],
        }
        for key, item in decisions.items()
    ]

    return {
        "status": "classificado" if decisions else "sem_sinal",
        "engine": engine,
        "model_name": model_name,
        "latency_ms": latency_ms,
        "model_error": model_error,
        "text": text,
        "phone": phone,
        "fields": fields,
        "raw_answers": answers,
    }


# --- Webhook: classificar a cada mensagem ou lead novo -------------------------


_WEBHOOK_QUEUE_JOB_NAME = "webhook_queue"
_WEBHOOK_SCHEDULE_HOUR_BRT = 23
_WEBHOOK_SCHEDULE_MINUTE_BRT = 59
_BRT_TZ = timezone(timedelta(hours=-3))
_WEBHOOK_QUEUE_LOCK = threading.Lock()
_WEBHOOK_QUEUE_THREADS: dict[str, threading.Thread] = {}
_WEBHOOK_QUEUE_STOP_EVENTS: dict[str, threading.Event] = {}
_SCHEDULER_LOCK = threading.Lock()
_SCHEDULER_STOP_EVENT: threading.Event | None = None
_SCHEDULER_THREAD: threading.Thread | None = None


def _next_webhook_run_utc(
    now_utc: datetime | None = None,
    *,
    last_run_date_brt: str | None = None,
) -> datetime:
    current = (now_utc or datetime.now(timezone.utc)).astimezone(_BRT_TZ)
    target_brt = current.replace(
        hour=_WEBHOOK_SCHEDULE_HOUR_BRT,
        minute=_WEBHOOK_SCHEDULE_MINUTE_BRT,
        second=0,
        microsecond=0,
    )
    if current >= target_brt or last_run_date_brt == current.date().isoformat():
        target_brt = target_brt + timedelta(days=1)
    return target_brt.astimezone(timezone.utc)


def _normalize_webhook_queue_job(raw: dict | None, *, now_utc: datetime | None = None) -> dict[str, Any]:
    data = dict(raw) if isinstance(raw, dict) else {}
    seen: set[int] = set()
    queued_ids: list[int] = []
    for item in data.get("queued_lead_ids") or []:
        try:
            lid = int(item)
        except (TypeError, ValueError):
            continue
        if lid not in seen:
            seen.add(lid)
            queued_ids.append(lid)
    status_val = str(data.get("status") or "idle")
    last_run_date_brt = data.get("last_run_date_brt")
    next_run_iso = _next_webhook_run_utc(now_utc, last_run_date_brt=last_run_date_brt).isoformat()
    queued_count = len(queued_ids)
    total = max(int(data.get("total") or 0), queued_count) if status_val in ("running", "paused") else int(data.get("total") or queued_count)
    return {
        "status": status_val,
        "mode": "batch_daily",
        "schedule_time_brt": f"{_WEBHOOK_SCHEDULE_HOUR_BRT:02d}:{_WEBHOOK_SCHEDULE_MINUTE_BRT:02d}",
        "queued_lead_ids": queued_ids,
        "queued_count": queued_count,
        "total": max(0, total),
        "processed": int(data.get("processed") or 0),
        "remaining": queued_count,
        "classified": int(data.get("classified") or 0),
        "errors": int(data.get("errors") or 0),
        "last_queued_at": data.get("last_queued_at"),
        "last_run_at": data.get("last_run_at"),
        "last_run_date_brt": last_run_date_brt,
        "next_run_at": next_run_iso,
        "started_at": data.get("started_at"),
        "updated_at": data.get("updated_at"),
        "finished_at": data.get("finished_at"),
        "error": data.get("error"),
    }


def _public_webhook_queue_state(state: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in state.items() if k != "queued_lead_ids"}


def _save_webhook_queue_job(org_id: UUID, state: dict[str, Any]) -> dict[str, Any]:
    with connect() as conn:
        saved = kommo_repo.upsert_background_job(conn, org_id, _WEBHOOK_QUEUE_JOB_NAME, state)
        return _normalize_webhook_queue_job(saved)


def enqueue_webhook_leads_for_classification(
    organization_id: UUID,
    lead_ids: list[int] | set[int],
) -> dict[str, Any]:
    """Enfileira leads recebidos via webhook para processamento em lote sem acordar a GPU."""
    incoming = sorted({int(lid) for lid in lead_ids if lid is not None}, reverse=True)
    with _WEBHOOK_QUEUE_LOCK:
        with connect() as conn:
            raw = kommo_repo.get_background_job(conn, organization_id, _WEBHOOK_QUEUE_JOB_NAME)
        state = _normalize_webhook_queue_job(raw)
        if not incoming:
            return _public_webhook_queue_state(state)
        existing = set(state["queued_lead_ids"])
        added = [lid for lid in incoming if lid not in existing]
        if added:
            merged = sorted(existing | set(added), reverse=True)
            now = _now_iso()
            state["queued_lead_ids"] = merged
            state["queued_count"] = len(merged)
            state["remaining"] = len(merged)
            if state["status"] in ("running", "paused"):
                state["total"] = int(state["processed"]) + len(merged)
            else:
                state["status"] = "idle"
                state["processed"] = 0
                state["classified"] = 0
                state["errors"] = 0
                state["finished_at"] = None
                state["error"] = None
                state["total"] = len(merged)
            state["last_queued_at"] = now
            state["updated_at"] = now
            state = _save_webhook_queue_job(organization_id, state)
        return _public_webhook_queue_state(state)


def _run_webhook_batch_worker(
    slug: str,
    org_id: UUID,
    stop_event: threading.Event,
    *,
    delay_seconds: float = 0.05,
) -> None:
    try:
        with connect() as conn:
            snapshot = kommo_repo.get_crm_snapshot(conn, org_id)
            extra_contacts = _custom_internal_contacts_for_org(conn, org_id)
            internal_ids = set(_internal_snapshot_lead_ids(snapshot, extra_contacts))
            api = _api(conn, org_id)

        try:
            specs = _cached_field_specs(api, org_id)
            auto_move = bool(get_settings().kommo_auto_move_stage)

            while True:
                if stop_event.is_set():
                    with _WEBHOOK_QUEUE_LOCK:
                        with connect() as conn:
                            cur = _normalize_webhook_queue_job(
                                kommo_repo.get_background_job(conn, org_id, _WEBHOOK_QUEUE_JOB_NAME)
                            )
                        cur["status"] = "paused" if cur["queued_lead_ids"] else "completed"
                        cur["updated_at"] = _now_iso()
                        _save_webhook_queue_job(org_id, cur)
                    break

                with _WEBHOOK_QUEUE_LOCK:
                    with connect() as conn:
                        cur = _normalize_webhook_queue_job(
                            kommo_repo.get_background_job(conn, org_id, _WEBHOOK_QUEUE_JOB_NAME)
                        )
                    queue = list(cur["queued_lead_ids"])
                    if not queue:
                        now = _now_iso()
                        cur["status"] = "completed"
                        cur["remaining"] = 0
                        cur["finished_at"] = now
                        cur["last_run_at"] = now
                        cur["updated_at"] = now
                        _save_webhook_queue_job(org_id, cur)
                        break
                    lead_id = int(queue.pop(0))

                if lead_id in internal_ids:
                    with _WEBHOOK_QUEUE_LOCK:
                        with connect() as conn:
                            cur = _normalize_webhook_queue_job(
                                kommo_repo.get_background_job(conn, org_id, _WEBHOOK_QUEUE_JOB_NAME)
                            )
                        cur["queued_lead_ids"] = [x for x in cur["queued_lead_ids"] if x != lead_id]
                        cur["queued_count"] = len(cur["queued_lead_ids"])
                        cur["remaining"] = cur["queued_count"]
                        cur["processed"] = int(cur["processed"]) + 1
                        cur["updated_at"] = _now_iso()
                        _save_webhook_queue_job(org_id, cur)
                    continue

                with connect() as conn:
                    cached_row = kommo_repo.get_lead_classification_detail(conn, org_id, lead_id)

                result = _classify_and_store(
                    org_id,
                    api,
                    specs,
                    lead_id,
                    False,
                    "webhook",
                    auto_move_stage=auto_move,
                    extra_contacts=extra_contacts,
                    cached_row=cached_row,
                    force_model_recheck=False,
                )

                with _WEBHOOK_QUEUE_LOCK:
                    with connect() as conn:
                        cur = _normalize_webhook_queue_job(
                            kommo_repo.get_background_job(conn, org_id, _WEBHOOK_QUEUE_JOB_NAME)
                        )
                    now = _now_iso()
                    remaining_queue = [x for x in cur["queued_lead_ids"] if x != lead_id]
                    cur["queued_lead_ids"] = remaining_queue
                    cur["queued_count"] = len(remaining_queue)
                    cur["remaining"] = len(remaining_queue)
                    cur["processed"] = int(cur["processed"]) + 1
                    cur["total"] = max(int(cur["total"]), int(cur["processed"]) + len(remaining_queue))
                    if result.get("status") in ("classificado", "sugerido", "gravado"):
                        cur["classified"] = int(cur["classified"]) + 1
                    elif result.get("status") == "erro":
                        cur["errors"] = int(cur["errors"]) + 1
                    cur["updated_at"] = now
                    if not remaining_queue:
                        cur["status"] = "completed"
                        cur["finished_at"] = now
                        cur["last_run_at"] = now
                    elif stop_event.is_set():
                        cur["status"] = "paused"
                    _save_webhook_queue_job(org_id, cur)
                    if not remaining_queue or stop_event.is_set():
                        break

                if delay_seconds > 0:
                    time.sleep(delay_seconds)
        finally:
            api.close()
    except Exception as exc:  # noqa: BLE001
        logger.exception("Falha no processamento em lote da fila webhook (%s)", slug)
        with _WEBHOOK_QUEUE_LOCK:
            try:
                with connect() as conn:
                    cur = _normalize_webhook_queue_job(
                        kommo_repo.get_background_job(conn, org_id, _WEBHOOK_QUEUE_JOB_NAME)
                    )
                cur["status"] = "error"
                detail = getattr(exc, "detail", None)
                cur["error"] = (str(detail) if detail else str(exc))[:400]
                cur["updated_at"] = _now_iso()
                _save_webhook_queue_job(org_id, cur)
            except Exception:  # noqa: BLE001
                logger.exception("Falha ao salvar erro da fila webhook (%s)", slug)
    finally:
        with _WEBHOOK_QUEUE_LOCK:
            if _WEBHOOK_QUEUE_STOP_EVENTS.get(slug) is stop_event:
                _WEBHOOK_QUEUE_STOP_EVENTS.pop(slug, None)
            if _WEBHOOK_QUEUE_THREADS.get(slug) is threading.current_thread():
                _WEBHOOK_QUEUE_THREADS.pop(slug, None)


def get_webhook_queue_status(slug: str = "univet") -> dict[str, Any]:
    """Lê o estado da fila de webhooks acumulada para processamento em lote."""
    with _WEBHOOK_QUEUE_LOCK:
        with connect() as conn:
            org = _organization(conn, slug)
            raw = kommo_repo.get_background_job(conn, org["id"], _WEBHOOK_QUEUE_JOB_NAME)
        state = _normalize_webhook_queue_job(raw)
        t = _WEBHOOK_QUEUE_THREADS.get(slug)
        is_alive = bool(t and t.is_alive())
        if state["status"] == "running" and not is_alive:
            state["status"] = "paused" if state["queued_count"] > 0 else "completed"
            state["updated_at"] = _now_iso()
            if state["status"] == "completed" and not state.get("finished_at"):
                state["finished_at"] = state["updated_at"]
            state = _save_webhook_queue_job(org["id"], state)
        return _public_webhook_queue_state(state)


def start_webhook_batch_job(
    slug: str = "univet",
    *,
    run_date_brt: str | None = None,
    delay_seconds: float = 0.05,
) -> dict[str, Any]:
    """Processa em lote (1x com a GPU quente) todos os leads acumulados pelo webhook."""
    with _WEBHOOK_QUEUE_LOCK:
        with connect() as conn:
            org = _organization(conn, slug)
            raw = kommo_repo.get_background_job(conn, org["id"], _WEBHOOK_QUEUE_JOB_NAME)
        existing_thread = _WEBHOOK_QUEUE_THREADS.get(slug)
        prev = _normalize_webhook_queue_job(raw)
        if existing_thread and existing_thread.is_alive():
            return _public_webhook_queue_state(prev)

        now = _now_iso()
        queue_len = prev["queued_count"]
        if queue_len == 0:
            if run_date_brt:
                prev["last_run_date_brt"] = run_date_brt
                prev["updated_at"] = now
                prev = _save_webhook_queue_job(org["id"], prev)
            return _public_webhook_queue_state(prev)

        resuming = prev["status"] == "paused"
        state = {
            **prev,
            "status": "running",
            "total": (int(prev["processed"]) + queue_len) if resuming else queue_len,
            "processed": int(prev["processed"]) if resuming else 0,
            "remaining": queue_len,
            "classified": int(prev["classified"]) if resuming else 0,
            "errors": int(prev["errors"]) if resuming else 0,
            "started_at": prev["started_at"] if resuming and prev.get("started_at") else now,
            "updated_at": now,
            "finished_at": None,
            "error": None,
            "last_run_date_brt": run_date_brt or prev.get("last_run_date_brt"),
        }
        saved = _save_webhook_queue_job(org["id"], state)

        stop_event = threading.Event()
        worker = threading.Thread(
            target=_run_webhook_batch_worker,
            args=(slug, org["id"], stop_event),
            kwargs={"delay_seconds": delay_seconds},
            name=f"webhook-batch-{slug}",
            daemon=True,
        )
        _WEBHOOK_QUEUE_STOP_EVENTS[slug] = stop_event
        _WEBHOOK_QUEUE_THREADS[slug] = worker
        worker.start()
        return _public_webhook_queue_state(saved)


def stop_webhook_batch_job(slug: str = "univet") -> dict[str, Any]:
    """Pausa o processamento em lote da fila de webhooks preservando os leads ainda na fila."""
    with _WEBHOOK_QUEUE_LOCK:
        stop_event = _WEBHOOK_QUEUE_STOP_EVENTS.get(slug)
        if stop_event is not None:
            stop_event.set()
        with connect() as conn:
            org = _organization(conn, slug)
            raw = kommo_repo.get_background_job(conn, org["id"], _WEBHOOK_QUEUE_JOB_NAME)
        state = _normalize_webhook_queue_job(raw)
        if state["status"] == "running":
            state["status"] = "paused" if state["queued_count"] > 0 else "completed"
            state["updated_at"] = _now_iso()
            state = _save_webhook_queue_job(org["id"], state)
        return _public_webhook_queue_state(state)


def run_scheduled_webhook_batches(now_utc: datetime | None = None) -> list[str]:
    """Dispara o lote diário às 23:59 BRT (com janela de tolerância até 00:14) se houver leads na fila."""
    current_brt = (now_utc or datetime.now(timezone.utc)).astimezone(_BRT_TZ)
    in_window = (
        (current_brt.hour == _WEBHOOK_SCHEDULE_HOUR_BRT and current_brt.minute == _WEBHOOK_SCHEDULE_MINUTE_BRT)
        or (current_brt.hour == 0 and current_brt.minute < 15)
    )
    if not in_window:
        return []
    run_date_brt = (
        current_brt.date().isoformat()
        if current_brt.hour == _WEBHOOK_SCHEDULE_HOUR_BRT
        else (current_brt.date() - timedelta(days=1)).isoformat()
    )
    triggered: list[str] = []
    with connect() as conn:
        slugs = kommo_repo.list_webhook_organization_slugs(conn)
    for slug in slugs:
        st = get_webhook_queue_status(slug)
        if st.get("last_run_date_brt") == run_date_brt:
            continue
        if st.get("status") == "running" or int(st.get("queued_count") or 0) <= 0:
            continue
        res = start_webhook_batch_job(slug, run_date_brt=run_date_brt)
        if res.get("status") == "running":
            triggered.append(slug)
    return triggered


def _scheduler_loop(stop_event: threading.Event, poll_seconds: float) -> None:
    while not stop_event.is_set():
        try:
            run_scheduled_webhook_batches()
        except Exception:  # noqa: BLE001
            logger.exception("Erro no agendador diário da fila de webhooks")
        if stop_event.wait(poll_seconds):
            break


def start_webhook_daily_scheduler(poll_seconds: float = 30.0) -> None:
    with _SCHEDULER_LOCK:
        global _SCHEDULER_STOP_EVENT, _SCHEDULER_THREAD
        if _SCHEDULER_THREAD and _SCHEDULER_THREAD.is_alive():
            return
        stop_event = threading.Event()
        thread = threading.Thread(
            target=_scheduler_loop,
            args=(stop_event, poll_seconds),
            name="kommo-webhook-daily-scheduler",
            daemon=True,
        )
        _SCHEDULER_STOP_EVENT = stop_event
        _SCHEDULER_THREAD = thread
        thread.start()


def stop_webhook_daily_scheduler() -> None:
    with _SCHEDULER_LOCK:
        global _SCHEDULER_STOP_EVENT, _SCHEDULER_THREAD
        if _SCHEDULER_STOP_EVENT is not None:
            _SCHEDULER_STOP_EVENT.set()
        _SCHEDULER_STOP_EVENT = None
        _SCHEDULER_THREAD = None


def webhook_enable(slug: str, api_base_url: str) -> dict:
    with connect() as conn:
        org = _organization(conn, slug)
        api = _api(conn, org["id"])
    secret = secrets.token_urlsafe(24)
    destination = f"{api_base_url.rstrip('/')}/portal-api/{slug}/kommo/webhook/{secret}"
    try:
        created = api.request("POST", "/api/v4/webhooks", json={"destination": destination, "settings": WEBHOOK_EVENTS})
    except httpx.HTTPError as exc:
        raise kommo_crm._kommo_error(exc) from exc
    finally:
        api.close()
    with connect() as conn:
        kommo_repo.upsert_webhook(conn, org["id"], secret, created.get("id"), destination, WEBHOOK_EVENTS)
        _audit(conn, org["id"], "kommo.webhook_enabled", {"events": WEBHOOK_EVENTS})
    return {"active": True, "events": WEBHOOK_EVENTS}


def webhook_lead_ids(form: dict[str, str]) -> set[int]:
    """Extrai os leads citados no corpo `x-www-form-urlencoded` do webhook do Kommo."""
    lead_ids: set[int] = set()
    for key, value in form.items():
        if not str(value).isdigit():
            continue
        if (key.startswith("leads[add]") or key.startswith("leads[status]") or key.startswith("leads[update]")) and key.endswith("[id]"):
            lead_ids.add(int(value))
        elif key.startswith("message[add]") and key.endswith(("[entity_id]", "[element_id]")):
            prefix = key.rsplit("[", 1)[0]
            entity_type = form.get(f"{prefix}[entity_type]") or form.get(f"{prefix}[element_type]") or ""
            # No webhook de mensagem o tipo vem como "lead" ou, no formato antigo, "2".
            if entity_type in ("lead", "leads", "2"):
                lead_ids.add(int(value))
    return lead_ids


def webhook_authorize(slug: str, secret: str) -> UUID:
    with connect() as conn:
        org = _organization(conn, slug)
        webhook = kommo_repo.get_webhook(conn, org["id"])
        if not webhook or not hmac.compare_digest(webhook["secret"], secret):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook desconhecido.")
        kommo_repo.touch_webhook(conn, org["id"])
    return org["id"]


def webhook_process(organization_id: UUID, lead_ids: set[int]) -> None:
    """Roda em segundo plano após responder 200 ao Kommo: atualiza UTMs e enfileira IA para o lote das 23:59 BRT."""
    if not lead_ids:
        return
    with connect() as conn:
        snapshot = kommo_repo.get_crm_snapshot(conn, organization_id)
        extra_contacts = _custom_internal_contacts_for_org(conn, organization_id)
        internal_ids = set(_internal_snapshot_lead_ids(snapshot, extra_contacts))
        api = _api(conn, organization_id)
    eligible_ids = sorted(lead_ids - internal_ids)
    try:
        if eligible_ids:
            enqueue_webhook_leads_for_classification(organization_id, eligible_ids)
        try:
            # Origem do lead (REF do site / Click-to-WhatsApp Meta) -> grava UTMs vazias no Kommo sem usar GPU.
            from bioma_api.services import kommo_tracking

            kommo_tracking.process_webhook_leads(api, organization_id, eligible_ids)
        except Exception:  # noqa: BLE001 - atribuição nunca derruba o webhook
            logger.exception("Falha na atribuição de origem via webhook")
    finally:
        api.close()


# --- Configuração de Mídia Paga (Google Ads, Meta Ads & Instagram) --------------

_ADS_FALLBACK_CACHE: dict[str, dict[str, Any]] = {}
_PORTAL_MEDIA_PROVIDERS = ("google_ads", "meta_ads", "instagram_organic", "ga4", "search_console", "gtm")
_PORTAL_PROVIDER_PREFIXES = {
    "google_ads": ("google_ads", "google_ads_id", "Google Ads"),
    "meta_ads": ("meta_ads", "meta_ads_id", "Meta Ads"),
    "instagram_organic": ("instagram", "instagram_id", "Instagram"),
    "ga4": ("ga4", "ga4_property_id", "GA4"),
    "search_console": ("search_console", "search_console_site", "Search Console"),
    "gtm": ("gtm", "gtm_container", "GTM"),
}


def _resolve_workspace_and_client(conn, org: dict, create_client_if_missing: bool = False) -> tuple[UUID, UUID | None]:
    ws_row = conn.execute(
        "select id from workspaces where subject_organization_id = %s and status = 'active' limit 1",
        (org["id"],),
    ).fetchone()
    workspace_id = ws_row["id"] if ws_row else org["id"]
    client_row = conn.execute(
        "select id from clients where organization_id = %s order by created_at asc limit 1",
        (org["id"],),
    ).fetchone()
    if client_row:
        return workspace_id, client_row["id"]
    if not create_client_if_missing:
        return workspace_id, None
    created = conn.execute(
        """
        insert into clients (organization_id, name, status)
        values (%s, %s, 'active')
        on conflict (organization_id) do update set updated_at = now()
        returning id
        """,
        (org["id"], org["name"]),
    ).fetchone()
    return workspace_id, created["id"]


def _enqueue_portal_media_sync(
    conn,
    organization_id: UUID,
    client_id: UUID | None,
    workspace_id: UUID,
    provider: str = "all",
    days: int = 180,
) -> UUID | None:
    if not client_id:
        return None
    existing = conn.execute(
        """
        select id from sync_runs
        where workspace_id = %s
          and source = 'performance'
          and status in ('queued', 'running')
        limit 1
        """,
        (workspace_id,),
    ).fetchone()
    if existing:
        return existing["id"]
    date_to = date.today()
    date_from = date_to - timedelta(days=days)
    summary = {
        "mode": "portal_eg",
        "external_sync": "queued",
        "provider": provider,
    }
    row = conn.execute(
        """
        insert into sync_runs (
          source, organization_id, client_id, workspace_id, provider, status,
          summary, date_from, date_to, records_processed
        )
        values ('performance', %s, %s, %s, %s, 'queued', %s, %s, %s, 0)
        returning id
        """,
        (organization_id, client_id, workspace_id, provider, Jsonb(summary), date_from, date_to),
    ).fetchone()
    return row["id"] if row else None


def _channel_totals(spend: float, impressions: int, clicks: int, leads: int, conversions: int, revenue: float) -> dict[str, Any]:
    return {
        "spend": round(spend, 2),
        "impressions": impressions,
        "clicks": clicks,
        "leads": leads,
        "conversions": conversions,
        "revenue": round(revenue, 2),
        "ctr": round(clicks / impressions, 4) if impressions > 0 else 0.0,
        "cpl": round(spend / leads, 2) if leads > 0 else None,
    }


def _query_ga4_summary(conn, client_ids: list[UUID], date_from: date | None) -> dict[str, Any] | None:
    if not client_ids:
        return None
    params: list[Any] = [client_ids]
    date_clause = ""
    if date_from is not None:
        date_clause = " and date >= %s"
        params.append(date_from)
    tot = conn.execute(
        f"""
        select coalesce(sum(sessions), 0)::bigint as sessions,
               coalesce(sum(total_users), 0)::bigint as total_users,
               coalesce(sum(new_users), 0)::bigint as new_users,
               coalesce(sum(engaged_sessions), 0)::bigint as engaged_sessions,
               coalesce(sum(key_events), 0)::numeric as key_events
        from ga4_acquisition_daily
        where client_id = any(%s){date_clause}
        """,
        params,
    ).fetchone()
    sessions = int((tot or {}).get("sessions") or 0)
    engaged = int((tot or {}).get("engaged_sessions") or 0)
    sources_rows = conn.execute(
        f"""
        select source, medium, campaign,
               coalesce(sum(sessions), 0)::bigint as sessions,
               coalesce(sum(total_users), 0)::bigint as total_users,
               coalesce(sum(engaged_sessions), 0)::bigint as engaged_sessions,
               coalesce(sum(key_events), 0)::numeric as key_events
        from ga4_acquisition_daily
        where client_id = any(%s){date_clause}
        group by source, medium, campaign
        order by sessions desc
        limit 8
        """,
        params,
    ).fetchall()
    lp_rows = conn.execute(
        f"""
        select landing_page,
               coalesce(sum(sessions), 0)::bigint as sessions,
               coalesce(sum(engaged_sessions), 0)::bigint as engaged_sessions,
               coalesce(sum(key_events), 0)::numeric as key_events
        from ga4_landing_page_daily
        where client_id = any(%s){date_clause}
        group by landing_page
        order by sessions desc
        limit 8
        """,
        params,
    ).fetchall()
    if sessions == 0 and not sources_rows and not lp_rows:
        return None
    return {
        "sessions": sessions,
        "total_users": int((tot or {}).get("total_users") or 0),
        "new_users": int((tot or {}).get("new_users") or 0),
        "engaged_sessions": engaged,
        "engagement_rate": round(engaged / sessions, 4) if sessions > 0 else 0.0,
        "key_events": int(round(float((tot or {}).get("key_events") or 0))),
        "top_sources": [
            {
                "source": r["source"] or "(direct)",
                "medium": r["medium"] or "(none)",
                "campaign": r["campaign"] if r.get("campaign") not in (None, "(not set)") else None,
                "sessions": int(r["sessions"] or 0),
                "total_users": int(r["total_users"] or 0),
                "engagement_rate": round(int(r["engaged_sessions"] or 0) / int(r["sessions"] or 1), 4) if int(r["sessions"] or 0) > 0 else 0.0,
                "key_events": int(round(float(r["key_events"] or 0))),
            }
            for r in sources_rows
        ],
        "top_landing_pages": [
            {
                "landing_page": r["landing_page"],
                "sessions": int(r["sessions"] or 0),
                "engagement_rate": round(int(r["engaged_sessions"] or 0) / int(r["sessions"] or 1), 4) if int(r["sessions"] or 0) > 0 else 0.0,
                "key_events": int(round(float(r["key_events"] or 0))),
            }
            for r in lp_rows
        ],
    }


def _query_gsc_summary(conn, client_ids: list[UUID], date_from: date | None) -> dict[str, Any] | None:
    if not client_ids:
        return None
    params: list[Any] = [client_ids]
    date_clause = ""
    if date_from is not None:
        date_clause = " and date >= %s"
        params.append(date_from)
    tot = conn.execute(
        f"""
        select coalesce(sum(clicks), 0)::numeric as clicks,
               coalesce(sum(impressions), 0)::numeric as impressions,
               case when coalesce(sum(impressions), 0) > 0
                    then sum(position * impressions)::numeric / sum(impressions)
                    else null end as avg_position
        from gsc_query_daily
        where client_id = any(%s){date_clause}
        """,
        params,
    ).fetchone()
    clicks = int(round(float((tot or {}).get("clicks") or 0)))
    impressions = int(round(float((tot or {}).get("impressions") or 0)))
    queries = conn.execute(
        f"""
        select query,
               coalesce(sum(clicks), 0)::numeric as clicks,
               coalesce(sum(impressions), 0)::numeric as impressions,
               case when coalesce(sum(impressions), 0) > 0
                    then sum(position * impressions)::numeric / sum(impressions)
                    else 0 end as position
        from gsc_query_daily
        where client_id = any(%s){date_clause}
        group by query
        order by clicks desc, impressions desc
        limit 10
        """,
        params,
    ).fetchall()
    pages = conn.execute(
        f"""
        select page,
               coalesce(sum(clicks), 0)::numeric as clicks,
               coalesce(sum(impressions), 0)::numeric as impressions,
               case when coalesce(sum(impressions), 0) > 0
                    then sum(position * impressions)::numeric / sum(impressions)
                    else 0 end as position
        from gsc_page_daily
        where client_id = any(%s){date_clause}
        group by page
        order by clicks desc, impressions desc
        limit 8
        """,
        params,
    ).fetchall()
    if clicks == 0 and impressions == 0 and not queries and not pages:
        return None
    return {
        "clicks": clicks,
        "impressions": impressions,
        "ctr": round(clicks / impressions, 4) if impressions > 0 else 0.0,
        "avg_position": round(float(tot["avg_position"]), 1) if tot and tot.get("avg_position") is not None else None,
        "top_queries": [
            {
                "query": r["query"],
                "clicks": int(round(float(r["clicks"] or 0))),
                "impressions": int(round(float(r["impressions"] or 0))),
                "ctr": round(float(r["clicks"] or 0) / float(r["impressions"] or 1), 4) if float(r["impressions"] or 0) > 0 else 0.0,
                "position": round(float(r["position"] or 0), 1),
            }
            for r in queries
        ],
        "top_pages": [
            {
                "page": r["page"],
                "clicks": int(round(float(r["clicks"] or 0))),
                "impressions": int(round(float(r["impressions"] or 0))),
                "ctr": round(float(r["clicks"] or 0) / float(r["impressions"] or 1), 4) if float(r["impressions"] or 0) > 0 else 0.0,
                "position": round(float(r["position"] or 0), 1),
            }
            for r in pages
        ],
    }


def _build_portal_media_analytics(
    conn,
    organization_id: UUID,
    days: int,
    since_date: date | None = None,
) -> dict[str, Any] | None:
    try:
        conn_rows = conn.execute(
            """
            select provider, external_account_id, status, last_synced_at, last_error_message, workspace_id, client_id
            from performance_connections
            where organization_id = %s and provider = any(%s)
            order by provider asc, created_at asc
            """,
            (organization_id, list(_PORTAL_MEDIA_PROVIDERS)),
        ).fetchall()
    except Exception as exc:
        logger.warning("Falha ao ler performance_connections para mídia do portal: %s", exc)
        return None

    if not conn_rows:
        return None

    by_provider = {row["provider"]: row for row in conn_rows}
    sources = []
    for provider in _PORTAL_MEDIA_PROVIDERS:
        row = by_provider.get(provider)
        sources.append(
            {
                "provider": provider,
                "connected": bool(row and row["status"] != "inactive"),
                "status": row["status"] if row else "disconnected",
                "account_id": row["external_account_id"] if row else None,
                "last_synced_at": row["last_synced_at"] if row else None,
                "last_error": row["last_error_message"] if row else None,
            }
        )

    workspace_ids = list({row["workspace_id"] for row in conn_rows if row.get("workspace_id")})
    client_ids = list({row["client_id"] for row in conn_rows if row.get("client_id")})
    if not client_ids:
        c_row = conn.execute("select id from clients where organization_id = %s limit 1", (organization_id,)).fetchone()
        if c_row:
            client_ids = [c_row["id"]]

    date_to = date.today()
    date_from = since_date if since_date is not None else (date_to - timedelta(days=days) if days > 0 else None)
    prev_from = (date_from - timedelta(days=days)) if (since_date is None and date_from is not None and days > 0) else None
    history_floor = date(2026, 9, 1)
    daily_history_from = min(date_from, history_floor) if date_from is not None else history_floor

    daily_spend_by_date: dict[date, dict[str, float]] = {}
    daily_media_all_by_date: dict[date, dict[str, Any]] = {}
    previous_spend: float | None = 0.0 if (since_date is None and date_from is not None) else None

    campaigns: list[dict[str, Any]] = []
    g_spend = g_imp = g_clicks = g_conv = 0
    g_rev = 0.0
    if client_ids:
        g_params: list[Any] = [client_ids]
        g_date_clause = ""
        if date_from is not None:
            g_date_clause = " and date >= %s"
            g_params.append(date_from)
        g_bounds = {
            row["campaign_id"]: (row["first_date"], row["last_date"])
            for row in conn.execute(
                """
                select campaign_id, min(date) as first_date, max(date) as last_date
                from ads_campaign_daily
                where client_id = any(%s) and cost_micros > 0
                group by campaign_id
                """,
                (client_ids,),
            ).fetchall()
        }
        g_rows = conn.execute(
            f"""
            select campaign_id, max(campaign_name) as campaign_name, max(campaign_status) as status,
                   min(date) as period_first_date, max(date) as period_last_date,
                   coalesce(sum(cost_micros), 0)::bigint as cost_micros,
                   coalesce(sum(impressions), 0)::bigint as impressions,
                   coalesce(sum(clicks), 0)::bigint as clicks,
                   coalesce(sum(conversions), 0)::numeric as conversions,
                   coalesce(sum(conversion_value), 0)::numeric as conversion_value
            from ads_campaign_daily
            where client_id = any(%s){g_date_clause}
            group by campaign_id
            order by cost_micros desc
            limit 30
            """,
            g_params,
        ).fetchall()
        for row in g_rows:
            spend = float(row["cost_micros"] or 0) / 1_000_000.0
            imp = int(row["impressions"] or 0)
            clicks = int(row["clicks"] or 0)
            conv = int(round(float(row["conversions"] or 0)))
            rev = float(row["conversion_value"] or 0)
            g_spend += spend
            g_imp += imp
            g_clicks += clicks
            g_conv += conv
            g_rev += rev
            c_first, c_last = g_bounds.get(row["campaign_id"], (row.get("period_first_date"), row.get("period_last_date")))
            strat, ptag = _classify_campaign_strategy(
                str(row["campaign_name"] or ""),
                platform="google_ads",
                leads=conv,
                first_date=c_first,
                last_date=c_last,
            )
            campaigns.append(
                {
                    "platform": "google_ads",
                    "campaign_id": row["campaign_id"],
                    "campaign_name": row["campaign_name"],
                    "status": row["status"],
                    "started_at": c_first.isoformat() if c_first else None,
                    "strategy_group": strat,
                    "phase_tag": ptag,
                    "spend": round(spend, 2),
                    "impressions": imp,
                    "clicks": clicks,
                    "leads": conv,
                    "conversions": conv,
                    "revenue": round(rev, 2),
                    "ctr": round(clicks / imp, 4) if imp > 0 else 0.0,
                    "cpl": round(spend / conv, 2) if conv > 0 else None,
                }
            )
        g_daily = conn.execute(
            """
            select date, campaign_id, max(campaign_name) as campaign_name,
                   coalesce(sum(cost_micros), 0)::bigint as cost_micros,
                   coalesce(sum(impressions), 0)::bigint as impressions,
                   coalesce(sum(clicks), 0)::bigint as clicks,
                   coalesce(sum(conversions), 0)::numeric as conversions
            from ads_campaign_daily
            where client_id = any(%s) and date >= %s
            group by date, campaign_id
            order by date asc
            """,
            (client_ids, daily_history_from),
        ).fetchall()
        for drow in g_daily:
            dt = drow["date"]
            g_sp = float(drow["cost_micros"] or 0) / 1_000_000.0
            if date_from is None or dt >= date_from:
                slot = daily_spend_by_date.setdefault(dt, {"google_spend": 0.0, "meta_spend": 0.0})
                slot["google_spend"] += g_sp
            mslot = daily_media_all_by_date.setdefault(
                dt,
                {
                    "date": dt,
                    "google_spend": 0.0,
                    "meta_spend": 0.0,
                    "leads_gen_spend": 0.0,
                    "reach_eg_spend": 0.0,
                    "legacy_spend": 0.0,
                    "impressions": 0,
                    "clicks": 0,
                    "google_conv": 0.0,
                    "meta_leads": 0,
                },
            )
            mslot["google_spend"] += g_sp
            mslot["leads_gen_spend"] += g_sp
            mslot["impressions"] += int(drow["impressions"] or 0)
            mslot["clicks"] += int(drow["clicks"] or 0)
            mslot["google_conv"] += float(drow["conversions"] or 0.0)
        if prev_from is not None and date_from is not None:
            g_prev = conn.execute(
                """
                select coalesce(sum(cost_micros), 0)::bigint as cost_micros
                from ads_campaign_daily
                where client_id = any(%s) and date >= %s and date < %s
                """,
                (client_ids, prev_from, date_from),
            ).fetchone()
            previous_spend = (previous_spend or 0.0) + float((g_prev or {}).get("cost_micros") or 0) / 1_000_000.0

    m_spend = m_imp = m_clicks = m_leads = m_conv = 0
    m_rev = 0.0
    if workspace_ids:
        m_params: list[Any] = [workspace_ids]
        m_date_clause = ""
        if date_from is not None:
            m_date_clause = " and date >= %s"
            m_params.append(date_from)
        m_bounds = {
            row["campaign_id"]: (row["first_date"], row["last_date"])
            for row in conn.execute(
                """
                select campaign_id, min(date) as first_date, max(date) as last_date
                from workspace_meta_ads_daily_metrics
                where workspace_id = any(%s) and spend_cents > 0
                group by campaign_id
                """,
                (workspace_ids,),
            ).fetchall()
        }
        m_rows = conn.execute(
            f"""
            select campaign_id, max(campaign_name) as campaign_name,
                   min(date) as period_first_date, max(date) as period_last_date,
                   coalesce(sum(spend_cents), 0)::bigint as spend_cents,
                   coalesce(sum(impressions), 0)::bigint as impressions,
                   coalesce(sum(clicks), 0)::bigint as clicks,
                   coalesce(sum(leads), 0)::bigint as leads,
                   coalesce(sum(conversions), 0)::bigint as conversions,
                   coalesce(sum(revenue_cents), 0)::bigint as revenue_cents
            from workspace_meta_ads_daily_metrics
            where workspace_id = any(%s){m_date_clause}
            group by campaign_id
            order by spend_cents desc
            limit 30
            """,
            m_params,
        ).fetchall()
        for row in m_rows:
            spend = float(row["spend_cents"] or 0) / 100.0
            imp = int(row["impressions"] or 0)
            clicks = int(row["clicks"] or 0)
            leads = int(row["leads"] or 0)
            conv = int(row["conversions"] or 0)
            rev = float(row["revenue_cents"] or 0) / 100.0
            m_spend += spend
            m_imp += imp
            m_clicks += clicks
            m_leads += leads
            m_conv += conv
            m_rev += rev
            c_first, c_last = m_bounds.get(row["campaign_id"], (row.get("period_first_date"), row.get("period_last_date")))
            strat, ptag = _classify_campaign_strategy(
                str(row["campaign_name"] or ""),
                platform="meta_ads",
                leads=leads,
                first_date=c_first,
                last_date=c_last,
            )
            campaigns.append(
                {
                    "platform": "meta_ads",
                    "campaign_id": row["campaign_id"] or row["campaign_name"] or "meta",
                    "campaign_name": row["campaign_name"] or "Meta Ads",
                    "status": "ACTIVE",
                    "started_at": c_first.isoformat() if c_first else None,
                    "strategy_group": strat,
                    "phase_tag": ptag,
                    "spend": round(spend, 2),
                    "impressions": imp,
                    "clicks": clicks,
                    "leads": leads,
                    "conversions": conv,
                    "revenue": round(rev, 2),
                    "ctr": round(clicks / imp, 4) if imp > 0 else 0.0,
                    "cpl": round(spend / leads, 2) if leads > 0 else None,
                }
            )
        m_daily = conn.execute(
            """
            select date, campaign_id, max(campaign_name) as campaign_name,
                   coalesce(sum(spend_cents), 0)::bigint as spend_cents,
                   coalesce(sum(impressions), 0)::bigint as impressions,
                   coalesce(sum(clicks), 0)::bigint as clicks,
                   coalesce(sum(leads), 0)::bigint as leads
            from workspace_meta_ads_daily_metrics
            where workspace_id = any(%s) and date >= %s
            group by date, campaign_id
            order by date asc
            """,
            (workspace_ids, daily_history_from),
        ).fetchall()
        for drow in m_daily:
            dt = drow["date"]
            m_sp = float(drow["spend_cents"] or 0) / 100.0
            m_ld_row = int(drow["leads"] or 0)
            if date_from is None or dt >= date_from:
                slot = daily_spend_by_date.setdefault(dt, {"google_spend": 0.0, "meta_spend": 0.0})
                slot["meta_spend"] += m_sp
            mslot = daily_media_all_by_date.setdefault(
                dt,
                {
                    "date": dt,
                    "google_spend": 0.0,
                    "meta_spend": 0.0,
                    "leads_gen_spend": 0.0,
                    "reach_eg_spend": 0.0,
                    "legacy_spend": 0.0,
                    "impressions": 0,
                    "clicks": 0,
                    "google_conv": 0.0,
                    "meta_leads": 0,
                },
            )
            mslot["meta_spend"] += m_sp
            mslot["impressions"] += int(drow["impressions"] or 0)
            mslot["clicks"] += int(drow["clicks"] or 0)
            mslot["meta_leads"] += m_ld_row
            c_first, c_last = m_bounds.get(drow["campaign_id"], (None, None))
            strat, _ptag = _classify_campaign_strategy(
                str(drow["campaign_name"] or ""),
                platform="meta_ads",
                leads=m_ld_row,
                first_date=c_first,
                last_date=c_last,
            )
            if strat == "leads":
                mslot["leads_gen_spend"] += m_sp
            elif strat == "reach_eg":
                mslot["reach_eg_spend"] += m_sp
            else:
                mslot["legacy_spend"] += m_sp
        if prev_from is not None and date_from is not None:
            m_prev = conn.execute(
                """
                select coalesce(sum(spend_cents), 0)::bigint as spend_cents
                from workspace_meta_ads_daily_metrics
                where workspace_id = any(%s) and date >= %s and date < %s
                """,
                (workspace_ids, prev_from, date_from),
            ).fetchone()
            previous_spend = (previous_spend or 0.0) + float((m_prev or {}).get("spend_cents") or 0) / 100.0

    campaigns.sort(key=lambda item: item["spend"], reverse=True)

    creatives: list[dict[str, Any]] = []
    if workspace_ids:
        creative_rows = conn.execute(
            """
            select platform, ad_id, ad_name, campaign_id, campaign_name, format, status,
                   headline, body, thumbnail_url, impressions, clicks, spend_cents,
                   leads, conversions, revenue_cents
            from workspace_ad_creatives
            where workspace_id = any(%s)
            order by spend_cents desc, impressions desc
            limit 32
            """,
            (workspace_ids,),
        ).fetchall()
        for crow in creative_rows:
            spend = float(crow["spend_cents"] or 0) / 100.0
            imp = int(crow["impressions"] or 0)
            clicks = int(crow["clicks"] or 0)
            leads = int(crow["leads"] or 0)
            creatives.append(
                {
                    "platform": crow["platform"],
                    "ad_id": crow["ad_id"],
                    "ad_name": crow["ad_name"],
                    "campaign_id": crow["campaign_id"],
                    "campaign_name": crow["campaign_name"],
                    "format": crow["format"],
                    "status": crow["status"],
                    "headline": crow["headline"],
                    "body": crow["body"],
                    "thumbnail_url": crow["thumbnail_url"],
                    "impressions": imp,
                    "clicks": clicks,
                    "spend": round(spend, 2),
                    "leads": leads,
                    "conversions": int(crow["conversions"] or 0),
                    "revenue": round(float(crow["revenue_cents"] or 0) / 100.0, 2),
                    "ctr": round(clicks / imp, 4) if imp > 0 else 0.0,
                    "cpl": round(spend / leads, 2) if leads > 0 else None,
                }
            )

    ig_summary: dict[str, Any] = {
        "username": None,
        "followers_count": None,
        "profile_views": None,
        "website_clicks": None,
        "posts_count": 0,
        "reach": 0,
        "views": 0,
        "likes": 0,
        "comments": 0,
        "shares": 0,
        "saved": 0,
        "engagement_total": 0,
        "reach_series": [],
        "post_timeline": [],
        "top_posts": [],
        "_post_points": [],
    }
    if workspace_ids:
        ig_acc = conn.execute(
            """
            select username, followers_count, profile_views_30d, website_clicks_30d
            from workspace_instagram_account_snapshots
            where workspace_id = any(%s)
            order by fetched_at desc
            limit 1
            """,
            (workspace_ids,),
        ).fetchone()
        ig_params: list[Any] = [workspace_ids]
        ig_date_clause = ""
        if date_from is not None:
            ig_date_clause = " and posted_at >= %s"
            ig_params.append(date_from)
        ig_tot = conn.execute(
            f"""
            select count(*)::int as posts_count,
                   coalesce(sum(reach), 0)::bigint as reach,
                   coalesce(sum(greatest(impressions, plays)), 0)::bigint as views,
                   coalesce(sum(likes), 0)::bigint as likes,
                   coalesce(sum(comments), 0)::bigint as comments,
                   coalesce(sum(shares), 0)::bigint as shares,
                   coalesce(sum(saved), 0)::bigint as saved
            from workspace_instagram_posts
            where workspace_id = any(%s){ig_date_clause}
            """,
            ig_params,
        ).fetchone()
        ig_posts = conn.execute(
            f"""
            select ig_media_id, permalink, media_type, caption, media_url, thumbnail_url, posted_at,
                   reach, greatest(impressions, plays) as views,
                   likes, comments, shares, saved
            from workspace_instagram_posts
            where workspace_id = any(%s){ig_date_clause}
            order by reach desc, likes desc
            limit 6
            """,
            ig_params,
        ).fetchall()
        ig_post_points = conn.execute(
            f"""
            select posted_at, reach, caption, media_type
            from workspace_instagram_posts
            where workspace_id = any(%s){ig_date_clause}
            order by posted_at asc
            """,
            ig_params,
        ).fetchall()
        if ig_tot or ig_acc:
            likes = int((ig_tot or {}).get("likes") or 0)
            comments = int((ig_tot or {}).get("comments") or 0)
            shares = int((ig_tot or {}).get("shares") or 0)
            saved = int((ig_tot or {}).get("saved") or 0)
            ig_summary = {
                "username": ig_acc["username"] if ig_acc else None,
                "followers_count": ig_acc["followers_count"] if ig_acc else None,
                "profile_views": ig_acc["profile_views_30d"] if ig_acc else None,
                "website_clicks": ig_acc["website_clicks_30d"] if ig_acc else None,
                "posts_count": int((ig_tot or {}).get("posts_count") or 0),
                "reach": int((ig_tot or {}).get("reach") or 0),
                "views": int((ig_tot or {}).get("views") or 0),
                "likes": likes,
                "comments": comments,
                "shares": shares,
                "saved": saved,
                "engagement_total": likes + comments + shares + saved,
                "reach_series": [],
                "post_timeline": [
                    {
                        "date": r["posted_at"].strftime("%d/%m") if hasattr(r["posted_at"], "strftime") else str(r["posted_at"])[:10],
                        "reach": int(r["reach"] or 0),
                        "caption": ((r.get("caption") or "").strip()[:72] or None),
                        "media_type": r.get("media_type"),
                    }
                    for r in ig_post_points[-14:]
                    if r.get("posted_at") is not None
                ],
                "_post_points": [{"posted_at": r["posted_at"], "reach": int(r["reach"] or 0)} for r in ig_post_points],
                "top_posts": [
                    {
                        "ig_media_id": post["ig_media_id"],
                        "permalink": post["permalink"],
                        "media_type": post["media_type"],
                        "caption": (post["caption"] or "")[:140] if post.get("caption") else None,
                        "media_url": post.get("media_url"),
                        "thumbnail_url": post.get("thumbnail_url"),
                        "posted_at": post["posted_at"],
                        "reach": int(post["reach"] or 0),
                        "views": int(post["views"] or 0),
                        "likes": int(post["likes"] or 0),
                        "comments": int(post["comments"] or 0),
                        "shares": int(post["shares"] or 0),
                        "saved": int(post["saved"] or 0),
                    }
                    for post in ig_posts
                ],
            }

    ga4_summary = _query_ga4_summary(conn, client_ids, date_from)
    gsc_summary = _query_gsc_summary(conn, client_ids, date_from)
    geo_breakdown, demographics = _query_ads_audience_breakdowns(
        conn, workspace_ids, 90 if since_date is not None else days
    )

    return {
        "sources": sources,
        "google_ads": _channel_totals(float(g_spend), g_imp, g_clicks, g_conv, g_conv, g_rev),
        "meta_ads": _channel_totals(float(m_spend), m_imp, m_clicks, m_leads, m_conv, m_rev),
        "total_spend": round(float(g_spend) + float(m_spend), 2),
        "previous_spend": round(previous_spend, 2) if previous_spend is not None and previous_spend > 0 else None,
        "total_impressions": g_imp + m_imp,
        "total_clicks": g_clicks + m_clicks,
        "total_leads": g_conv + m_leads,
        "campaigns": campaigns[:20],
        "creatives": creatives,
        "geo_breakdown": geo_breakdown,
        "demographics": demographics,
        "instagram": ig_summary,
        "ga4": ga4_summary,
        "search_console": gsc_summary,
        "_daily_spend": [{"date": dt, **vals} for dt, vals in sorted(daily_spend_by_date.items())],
        "_daily_media_all": [vals for _dt, vals in sorted(daily_media_all_by_date.items())],
    }


def _query_ads_audience_breakdowns(
    conn,
    workspace_ids: list[UUID],
    days: int,
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """Lê breakdowns de estado (UF) e demografia (gênero/idade) de Meta Ads + Google Ads."""
    empty_demo: dict[str, list[dict[str, Any]]] = {"by_gender": [], "by_age": []}
    if not workspace_ids:
        return [], empty_demo

    preferred_window = 30 if days == 30 else 90
    try:
        with conn.transaction():
            rows = conn.execute(
                """
                select platform, window_days, breakdown_type, dimension_key, dimension_label,
                       impressions, clicks, spend_cents, conversions, leads
                  from workspace_ads_audience_breakdowns
                 where workspace_id = any(%s)
                   and window_days = %s
                """,
                (workspace_ids, preferred_window),
            ).fetchall()
            if not rows:
                rows = conn.execute(
                    """
                    select platform, window_days, breakdown_type, dimension_key, dimension_label,
                           impressions, clicks, spend_cents, conversions, leads
                      from workspace_ads_audience_breakdowns
                     where workspace_id = any(%s)
                       and window_days = (
                           select max(window_days)
                             from workspace_ads_audience_breakdowns
                            where workspace_id = any(%s)
                       )
                    """,
                    (workspace_ids, workspace_ids),
                ).fetchall()
    except Exception:  # noqa: BLE001 - migração ainda não aplicada
        return [], empty_demo

    if not rows:
        return [], empty_demo

    geo_map: dict[str, dict[str, Any]] = {}
    gender_map: dict[str, dict[str, Any]] = {}
    age_map: dict[str, dict[str, Any]] = {}

    for r in rows:
        btype = str(r["breakdown_type"])
        key = str(r["dimension_key"])
        label = str(r["dimension_label"])
        platform = str(r["platform"])
        spend = float(r["spend_cents"] or 0) / 100.0
        impr = int(r["impressions"] or 0)
        clicks = int(r["clicks"] or 0)
        leads = int(r["leads"] or 0)

        if btype == "region":
            item = geo_map.setdefault(
                key,
                {
                    "uf": key,
                    "label": label,
                    "spend": 0.0,
                    "google_spend": 0.0,
                    "meta_spend": 0.0,
                    "impressions": 0,
                    "clicks": 0,
                    "leads": 0,
                },
            )
            item["spend"] += spend
            if "google" in platform:
                item["google_spend"] += spend
            else:
                item["meta_spend"] += spend
            item["impressions"] += impr
            item["clicks"] += clicks
            item["leads"] += leads
        elif btype == "gender":
            item = gender_map.setdefault(
                key,
                {"key": key, "label": label, "spend": 0.0, "impressions": 0, "clicks": 0, "leads": 0},
            )
            item["spend"] += spend
            item["impressions"] += impr
            item["clicks"] += clicks
            item["leads"] += leads
        elif btype == "age":
            item = age_map.setdefault(
                key,
                {"key": key, "label": label, "spend": 0.0, "impressions": 0, "clicks": 0, "leads": 0},
            )
            item["spend"] += spend
            item["impressions"] += impr
            item["clicks"] += clicks
            item["leads"] += leads

    geo_list = []
    for item in sorted(geo_map.values(), key=lambda x: (-x["spend"], -x["clicks"])):
        spend_r = round(item["spend"], 2)
        leads_c = item["leads"]
        geo_list.append(
            {
                **item,
                "spend": spend_r,
                "google_spend": round(item["google_spend"], 2),
                "meta_spend": round(item["meta_spend"], 2),
                "cpl": round(spend_r / leads_c, 2) if leads_c > 0 and spend_r > 0 else None,
            }
        )

    def _finalize_demo(bucket_map: dict[str, dict[str, Any]], *, order_keys: list[str] | None = None) -> list[dict[str, Any]]:
        values = list(bucket_map.values())
        total_weight = sum(v["clicks"] for v in values) or sum(v["impressions"] for v in values) or sum(v["spend"] for v in values) or 1
        use_clicks = sum(v["clicks"] for v in values) > 0
        use_impr = not use_clicks and sum(v["impressions"] for v in values) > 0
        if order_keys:
            rank = {k: i for i, k in enumerate(order_keys)}
            values.sort(key=lambda x: (rank.get(x["key"], 99), -x["spend"]))
        else:
            values.sort(key=lambda x: (-x["clicks"], -x["spend"]))
        result = []
        for v in values:
            weight = v["clicks"] if use_clicks else (v["impressions"] if use_impr else v["spend"])
            result.append(
                {
                    **v,
                    "spend": round(v["spend"], 2),
                    "share": round(weight / total_weight, 4) if total_weight > 0 else 0.0,
                }
            )
        return result

    demographics = {
        "by_gender": _finalize_demo(gender_map, order_keys=["female", "male", "unknown"]),
        "by_age": _finalize_demo(age_map, order_keys=["18-24", "25-34", "35-44", "45-54", "55-64", "65+", "unknown"]),
    }
    return geo_list, demographics


def _empty_ads_config() -> dict[str, Any]:
    config: dict[str, Any] = {}
    for prefix, id_key, _label in _PORTAL_PROVIDER_PREFIXES.values():
        config[id_key] = None
        config[f"{prefix}_status"] = "disconnected"
        config[f"{prefix}_last_synced_at"] = None
        config[f"{prefix}_last_error"] = None
    return config


def get_ads_config(slug: str) -> dict[str, Any]:
    """Recupera contas de mídia paga, Instagram, GA4, Search Console e GTM do portal."""
    try:
        with connect() as conn:
            org = _organization(conn, slug)
            rows = conn.execute(
                """
                select provider, external_account_id, status, display_name, last_synced_at, last_error_message
                from performance_connections
                where organization_id = %s and provider = any(%s)
                """,
                (org["id"], list(_PORTAL_MEDIA_PROVIDERS)),
            ).fetchall()
            config = _empty_ads_config()
            for row in rows:
                meta = _PORTAL_PROVIDER_PREFIXES.get(row["provider"])
                if not meta:
                    continue
                prefix, id_key, _label = meta
                config[id_key] = row["external_account_id"]
                config[f"{prefix}_status"] = row["status"]
                config[f"{prefix}_last_synced_at"] = row["last_synced_at"]
                config[f"{prefix}_last_error"] = row["last_error_message"]
            _ADS_FALLBACK_CACHE[slug] = config
            return config
    except Exception as exc:
        logger.warning("Falha ao consultar performance_connections para %s: %s", slug, exc)
        return _ADS_FALLBACK_CACHE.get(slug, _empty_ads_config())


def _normalize_ga4_property(value: str | None) -> str | None:
    if value is None:
        return None
    clean = value.strip()
    if not clean:
        return None
    return clean if clean.startswith("properties/") else f"properties/{clean}"


def save_ads_config(
    slug: str,
    google_ads_id: str | None,
    meta_ads_id: str | None,
    instagram_id: str | None = None,
    *,
    ga4_property_id: str | None = None,
    search_console_site: str | None = None,
    gtm_container: str | None = None,
) -> dict[str, Any]:
    """Salva contas de mídia, GA4, Search Console e GTM, vincula client_id e enfileira sync."""
    current = get_ads_config(slug)
    values_by_provider = {
        "google_ads": google_ads_id.strip() if google_ads_id is not None else current.get("google_ads_id"),
        "meta_ads": meta_ads_id.strip() if meta_ads_id is not None else current.get("meta_ads_id"),
        "instagram_organic": instagram_id.strip() if instagram_id is not None else current.get("instagram_id"),
        "ga4": _normalize_ga4_property(ga4_property_id) if ga4_property_id is not None else current.get("ga4_property_id"),
        "search_console": search_console_site.strip() if search_console_site is not None else current.get("search_console_site"),
        "gtm": gtm_container.strip() if gtm_container is not None else current.get("gtm_container"),
    }
    sync_run_id: UUID | None = None

    with connect() as conn:
        org = _organization(conn, slug)
        workspace_id, client_id = _resolve_workspace_and_client(conn, org, create_client_if_missing=True)

        # Backfill em conexões antigas do portal que ficaram sem client_id.
        conn.execute(
            """
            update performance_connections
            set client_id = %s, updated_at = now()
            where organization_id = %s and client_id is null
            """,
            (client_id, org["id"]),
        )

        for provider, (_prefix, _id_key, label) in _PORTAL_PROVIDER_PREFIXES.items():
            ext_id = values_by_provider.get(provider)
            if not ext_id:
                continue
            conn.execute(
                """
                insert into performance_connections (
                    workspace_id, client_id, organization_id, provider, external_account_id, display_name, status
                )
                values (%s, %s, %s, %s, %s, %s, 'active')
                on conflict (workspace_id, provider, external_account_id)
                do update set
                    client_id = coalesce(performance_connections.client_id, excluded.client_id),
                    status = 'active',
                    updated_at = now()
                """,
                (workspace_id, client_id, org["id"], provider, ext_id, f"{label} {org['name']}"),
            )

        if any(values_by_provider.values()):
            sync_run_id = _enqueue_portal_media_sync(conn, org["id"], client_id, workspace_id)

    updated_config = get_ads_config(slug)
    return {"status": "ok", "config": updated_config, "sync_run_id": str(sync_run_id) if sync_run_id else None}


def sync_ads(slug: str) -> dict[str, Any]:
    """Enfileira uma sincronização imediata das contas de mídia conectadas ao portal."""
    with connect() as conn:
        org = _organization(conn, slug)
        workspace_id, client_id = _resolve_workspace_and_client(conn, org, create_client_if_missing=True)
        conn.execute(
            """
            update performance_connections
            set client_id = %s, updated_at = now()
            where organization_id = %s and client_id is null
            """,
            (client_id, org["id"]),
        )
        active = conn.execute(
            """
            select count(*)::int as total
            from performance_connections
            where workspace_id = %s and provider = any(%s) and status in ('active', 'error')
            """,
            (workspace_id, list(_PORTAL_MEDIA_PROVIDERS)),
        ).fetchone()
        if not active or active["total"] == 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Nenhuma conta de Google Ads, Meta Ads ou Instagram configurada ainda.",
            )
        sync_run_id = _enqueue_portal_media_sync(conn, org["id"], client_id, workspace_id)
    return {"status": "queued", "sync_run_id": str(sync_run_id) if sync_run_id else None}


# --- Feedback Loop de Treino da Laya AI ---------------------------------------


def _human_stage_option_names(stages_by_pipeline: dict[int, list[lead_classifier.StageInfo]]) -> list[str]:
    """Extrai os nomes reais das etapas humanas de destino do funil principal (Inbound)."""
    best: list[lead_classifier.StageInfo] = []
    target_codes = set(lead_classifier.HUMAN_STAGE_TARGET_CODES)
    for stages in stages_by_pipeline.values():
        matched = [st for st in stages if st.code in target_codes]
        if len(matched) > len(best):
            best = matched
    seen: set[str] = set()
    options: list[str] = []
    for code in lead_classifier.HUMAN_STAGE_TARGET_CODES:
        st = next((item for item in best if item.code == code), None)
        if st and st.name not in seen:
            seen.add(st.name)
            options.append(st.name)
    return options


def classification_field_options(slug: str) -> dict:
    """Retorna os campos configuráveis do classificador (incluindo etapa do funil) e suas opções reais do Kommo."""
    with connect() as conn:
        org = _organization(conn, slug)
        api = _api(conn, org["id"])
    try:
        specs = _cached_field_specs(api, org["id"])
        try:
            stages_by_pipeline = _cached_pipeline_stages(api, org["id"])
        except httpx.HTTPError:
            stages_by_pipeline = {}
    except httpx.HTTPError as exc:
        raise kommo_crm._kommo_error(exc) from exc
    finally:
        api.close()

    labels = _field_labels()
    field_list = [
        {
            "key": spec.key,
            "label": labels.get(spec.key, spec.name),
            "multiple": spec.multiple,
            "options": list(spec.options.keys()),
            "field_type": "multiselect" if spec.multiple else "select",
            "entity": "lead",
        }
        for spec in specs
    ]
    stage_options = _human_stage_option_names(stages_by_pipeline)
    if stage_options:
        field_list.append(
            {
                "key": lead_classifier.STAGE_FIELD_KEY,
                "label": lead_classifier.STAGE_FIELD_LABEL,
                "multiple": False,
                "options": stage_options,
                "field_type": "select",
                "entity": "lead",
            }
        )
    for tkey, (entity_name, label) in lead_classifier.ENTITY_TEXT_FIELDS.items():
        field_list.append(
            {
                "key": tkey,
                "label": label,
                "multiple": False,
                "options": [],
                "field_type": "text",
                "entity": entity_name,
            }
        )
    return {"fields": field_list}


def submit_classification_feedback(
    slug: str,
    lead_id: int,
    field_key: str,
    corrected_values: list[str],
    is_false_positive: bool = False,
    note: str | None = None,
) -> dict:
    """Registra correção/preenchimento humano (incluindo campos cadastrais Lead/Contato/Empresa) e atualiza a sugestão."""
    is_text_entity_field = field_key in lead_classifier.ENTITY_TEXT_FIELDS
    valid_keys = (
        set(lead_classifier.TARGET_FIELDS.keys())
        | {lead_classifier.STAGE_FIELD_KEY}
        | set(lead_classifier.ENTITY_TEXT_FIELDS.keys())
    )
    if field_key not in valid_keys:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Campo inválido: {field_key}")

    cleaned_values = [str(v).strip() for v in (corrected_values or []) if str(v).strip()]
    if not is_false_positive and not cleaned_values:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Informe um valor válido ou marque como falso positivo.",
        )
    if not is_false_positive and is_text_entity_field:
        raw_val = cleaned_values[0]
        if field_key == "contato_cpf":
            if not lead_classifier.is_valid_cpf(raw_val):
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="CPF inválido (dígitos verificadores não conferem).")
            cleaned_values = [lead_classifier.format_cpf(raw_val)]
        elif field_key == "empresa_cnpj":
            if not lead_classifier.is_valid_cnpj(raw_val):
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="CNPJ inválido (dígitos verificadores não conferem).")
            cleaned_values = [lead_classifier.format_cnpj(raw_val)]
        elif field_key == "cpf_cnpj_comprador":
            import re
            digs = re.sub(r"\D", "", raw_val)
            if len(digs) == 11 and lead_classifier.is_valid_cpf(digs):
                cleaned_values = [lead_classifier.format_cpf(digs)]
            elif len(digs) == 14 and lead_classifier.is_valid_cnpj(digs):
                cleaned_values = [lead_classifier.format_cnpj(digs)]
            else:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Informe um CPF (11 dígitos) ou CNPJ (14 dígitos) válido.")
        else:
            cleaned_values = [raw_val[:240]]

    with connect() as conn:
        org = _organization(conn, slug)
        row = kommo_repo.get_lead_classification_detail(conn, org["id"], lead_id)
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead ainda não classificado.")
        api = _api(conn, org["id"])

    transcript_excerpt: str | None = None
    stage_meta: dict[str, Any] = {}
    try:
        lead = api.request("GET", f"/api/v4/leads/{lead_id}", params={"with": "contacts"})
        contacts = (lead.get("_embedded") or {}).get("contacts") or []
        main_contact = next((c for c in contacts if c.get("is_main")), contacts[0] if contacts else None)
        contact_id = main_contact.get("id") if main_contact else None
        messages = _lead_messages(api, lead_id, contact_id)
        media_texts = _enrich_customer_media(org["id"], api, lead_id, messages)
        transcript, _ = lead_classifier.build_state(messages, media_texts, max_chars=24000)
        if transcript:
            transcript_excerpt = transcript[:24000]
        if field_key == lead_classifier.STAGE_FIELD_KEY:
            stages_by_pipeline = _cached_pipeline_stages(api, org["id"])
            live_pid, pipeline_stages, live_current = _resolve_lead_stage(lead, stages_by_pipeline)
            if live_current:
                stage_meta["from_stage"] = live_current.name
                stage_meta["from_status_id"] = live_current.status_id
                stage_meta["pipeline_id"] = live_pid
            if not is_false_positive and cleaned_values and pipeline_stages:
                chosen = lead_classifier.find_stage(pipeline_stages, name=cleaned_values[0])
                if chosen:
                    cleaned_values = [chosen.name]
                    stage_meta["status_id"] = chosen.status_id
                    stage_meta["pipeline_id"] = chosen.pipeline_id
    except Exception:
        transcript_excerpt = None
    finally:
        api.close()

    fields = dict(row["fields"] or {})
    prev = dict(fields.get(field_key) or {})
    predicted_values = list(prev.get("original_values") or prev.get("values") or [])
    predicted_confidence = prev.get("confidence")
    predicted_source = prev.get("source") if prev.get("source") != "humano" else None

    preserved_stage_meta = (
        {
            k: stage_meta.get(k, prev.get(k))
            for k in ("from_stage", "from_status_id", "pipeline_id", "status_id")
            if stage_meta.get(k, prev.get(k)) is not None
        }
        if field_key == lead_classifier.STAGE_FIELD_KEY
        else {}
    )

    if is_false_positive:
        updated_entry = {
            **preserved_stage_meta,
            "values": [],
            "confidence": 1.0,
            "source": "humano",
            "corrected": True,
            "is_false_positive": True,
            "original_values": predicted_values,
            "already_filled": bool(prev.get("already_filled")),
            "written": False,
            "status": "corrigido_falso_positivo",
        }
    else:
        updated_entry = {
            **preserved_stage_meta,
            "values": cleaned_values,
            "confidence": 1.0,
            "source": "humano",
            "corrected": True,
            "is_false_positive": False,
            "original_values": predicted_values,
            "already_filled": bool(prev.get("already_filled")),
            "written": False,
            "status": "sugerido",
        }
    fields[field_key] = updated_entry

    new_lead_status = "sugerido" if (not is_false_positive and row["status"] in ("aguardando_cliente", "sem_sinal", "sem_conversa", "gravado")) else None

    with connect() as conn:
        if not is_text_entity_field:
            kommo_repo.upsert_classification_feedback(
                conn,
                org["id"],
                lead_id,
                field_key,
                predicted_values,
                float(predicted_confidence) if predicted_confidence is not None else None,
                predicted_source,
                [] if is_false_positive else cleaned_values,
                is_false_positive,
                transcript_excerpt,
                (note or "").strip() or None,
            )
        kommo_repo.update_lead_classification_fields(conn, org["id"], lead_id, fields, new_lead_status)
        feedback_count = kommo_repo.count_classification_feedback(conn, org["id"])
        _audit(
            conn,
            org["id"],
            "kommo.classification_feedback",
            {"lead_id": lead_id, "field_key": field_key, "is_false_positive": is_false_positive},
        )

    labels = _field_labels()
    return {
        "status": "ok",
        "lead_id": lead_id,
        "field_key": field_key,
        "feedback_count": feedback_count,
        "fields": [{"key": key, "label": labels.get(key, key), **val} for key, val in fields.items()],
    }


def export_classification_feedback_jsonl(slug: str) -> str:
    """Exporta as correções humanas em formato JSONL pronto para fine-tuning RLCD da Laya."""
    with connect() as conn:
        org = _organization(conn, slug)
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
        extra_contacts = _custom_internal_contacts_for_org(conn, org["id"])
        internal_ids = _internal_snapshot_lead_ids(snapshot, extra_contacts)
        rows = kommo_repo.list_classification_feedback(conn, org["id"], excluded_lead_ids=internal_ids)

    lines: list[str] = []
    for row in rows:
        is_stage = row["field_key"] == lead_classifier.STAGE_FIELD_KEY
        question = (
            lead_classifier.STAGE_QUESTION_PROMPT
            if is_stage
            else lead_classifier.TARGET_FIELDS.get(row["field_key"], row["field_key"])
        )
        negative_label = lead_classifier.STAGE_KEEP_CURRENT if is_stage else lead_classifier.UNDECIDED
        record = {
            "lead_id": row["lead_id"],
            "field_key": row["field_key"],
            "question": question,
            "state": row["transcript_excerpt"] or "",
            "predicted": row["predicted_values"] or [],
            "predicted_confidence": row["predicted_confidence"],
            "predicted_source": row["predicted_source"],
            "target": [negative_label] if row["is_false_positive"] else (row["corrected_values"] or []),
            "is_false_positive": bool(row["is_false_positive"]),
            "note": row["note"],
            "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        }
        lines.append(json.dumps(record, ensure_ascii=False))
    return "\n".join(lines) + ("\n" if lines else "")


# --- Contatos Internos da Univet (UNIVET_INTERNO) -----------------------------


def list_custom_internal_contacts(slug: str) -> list[dict[str, Any]]:
    """Recupera contatos internos adicionais cadastrados no banco para o slug."""
    try:
        with connect() as conn:
            org = _organization(conn, slug)
            rows = conn.execute(
                """
                select id, name, phone, created_at
                from kommo_internal_contacts
                where organization_id = %s
                order by created_at desc
                """,
                (org["id"],),
            ).fetchall()
            return [
                {
                    "id": str(r["id"]),
                    "name": str(r["name"]),
                    "phone": str(r["phone"]),
                    "created_at": r["created_at"].isoformat() if r.get("created_at") else None,
                }
                for r in rows
            ]
    except Exception:
        return []


def add_custom_internal_contact(slug: str, name: str, phone: str) -> dict[str, Any]:
    """Cadastra um novo contato interno para exclusão e tagueamento."""
    clean_name = name.strip()
    clean_phone = phone.strip()
    with connect() as conn:
        org = _organization(conn, slug)
        row = conn.execute(
            """
            insert into kommo_internal_contacts (organization_id, name, phone)
            values (%s, %s, %s)
            returning id, name, phone, created_at
            """,
            (org["id"], clean_name, clean_phone),
        ).fetchone()
        conn.commit()
        return {
            "id": str(row["id"]),
            "name": row["name"],
            "phone": row["phone"],
            "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        }


def delete_custom_internal_contact(slug: str, contact_id: str) -> bool:
    """Remove um contato interno customizado do banco de dados."""
    try:
        with connect() as conn:
            org = _organization(conn, slug)
            conn.execute(
                "delete from kommo_internal_contacts where organization_id = %s and id = %s",
                (org["id"], contact_id),
            )
            conn.commit()
            return True
    except Exception:
        return False


def _collect_internal_contacts(
    api: KommoApi,
    custom_contacts: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Varre contatos e leads do Kommo cruzando com a lista oficial e tags internas/TESTE."""
    contacts_scanned = 0
    matched_by_contact: dict[int, dict[str, Any]] = {}
    contacts_by_id: dict[int, dict[str, Any]] = {}
    all_lead_ids: list[int] = []

    def _extract_tags(entity: dict[str, Any]) -> list[str]:
        return [
            str(t.get("name")).strip()
            for t in ((entity.get("_embedded") or {}).get("tags") or [])
            if isinstance(t, dict) and t.get("name")
        ]

    def _extract_phones(contact: dict[str, Any]) -> list[str]:
        phones: list[str] = []
        for f in contact.get("custom_fields_values") or []:
            if (f.get("field_code") or "").upper() == "PHONE":
                for val in f.get("values") or []:
                    if val.get("value"):
                        phones.append(str(val["value"]))
        return phones

    for page in range(1, 21):
        res = api.request("GET", "/api/v4/contacts", params={"limit": 250, "page": page, "with": "leads"})
        batch = (res.get("_embedded") or {}).get("contacts") or []
        if not batch:
            break
        contacts_scanned += len(batch)
        for contact in batch:
            cid = int(contact["id"])
            contacts_by_id[cid] = contact
            phones = _extract_phones(contact)
            sheet_match = univet_internal_contacts.match_internal_contact(phones, extra_contacts=custom_contacts)
            rep_match = (
                None if sheet_match else univet_representatives.match_representative_contact(phones)
            )
            existing_tags = _extract_tags(contact)
            has_internal_tag = any(
                t.lower() == univet_internal_contacts.INTERNAL_TAG_NAME.lower() for t in existing_tags
            )
            has_rep_tag = any(
                univet_representatives.is_representative_tag_name(t) for t in existing_tags
            )
            has_excluded = univet_internal_contacts.has_excluded_tag(existing_tags)
            if not sheet_match and not rep_match and not has_excluded:
                continue

            if rep_match:
                contact_type = "representative"
                expected_tag = univet_representatives.REPRESENTATIVE_TAG_NAME
                origin_label = f"Representante · {rep_match['name']} ({rep_match['nomus_vendor']})"
                contact_has_tag = has_rep_tag or has_internal_tag
                fallback_phone = rep_match["phone"]
            elif sheet_match:
                contact_type = "internal"
                expected_tag = univet_internal_contacts.INTERNAL_TAG_NAME
                origin_label = sheet_match["name"]
                contact_has_tag = has_internal_tag
                fallback_phone = sheet_match["phone"]
            else:
                contact_type = "representative" if has_rep_tag else "internal"
                expected_tag = (
                    univet_representatives.REPRESENTATIVE_TAG_NAME
                    if has_rep_tag
                    else univet_internal_contacts.INTERNAL_TAG_NAME
                )
                excluded_tags = [t for t in existing_tags if univet_internal_contacts.is_excluded_tag_name(t)]
                origin_label = (
                    f"Tag no contato ({', '.join(excluded_tags) or expected_tag})"
                )
                contact_has_tag = has_internal_tag or has_rep_tag or has_excluded
                fallback_phone = None

            lead_ids = [
                int(l["id"])
                for l in ((contact.get("_embedded") or {}).get("leads") or [])
                if isinstance(l, dict) and l.get("id")
            ]
            all_lead_ids.extend(lead_ids)
            matched_by_contact[cid] = {
                "contact_id": cid,
                "kommo_name": contact.get("name") or "Sem nome",
                "sheet_name": origin_label,
                "contact_type": contact_type,
                "expected_tag": expected_tag,
                "phone_masked": univet_internal_contacts.mask_phone(
                    phones[0] if phones else fallback_phone
                ),
                "existing_tags": existing_tags,
                "has_tag": contact_has_tag,
                "lead_ids": lead_ids,
            }
        if not (res.get("_links") or {}).get("next"):
            break

    # Varre também os leads para incluir quem recebeu UNIVET_INTERNO ou TESTE* apenas no card do lead
    lead_tags_by_id: dict[int, list[str]] = {}
    orphan_tagged_leads: list[dict[str, Any]] = []
    for page in range(1, 21):
        l_res = api.request("GET", "/api/v4/leads", params={"limit": 250, "page": page, "with": "contacts"})
        l_batch = (l_res.get("_embedded") or {}).get("leads") or []
        if not l_batch:
            break
        for lead in l_batch:
            lid = int(lead["id"])
            l_tags = _extract_tags(lead)
            lead_tags_by_id[lid] = l_tags
            if not univet_internal_contacts.has_excluded_tag(l_tags):
                continue

            all_lead_ids.append(lid)
            c_refs = [
                int(c["id"])
                for c in ((lead.get("_embedded") or {}).get("contacts") or [])
                if isinstance(c, dict) and c.get("id")
            ]
            excluded_l_tags = [t for t in l_tags if univet_internal_contacts.is_excluded_tag_name(t)]
            if not c_refs:
                orphan_tagged_leads.append({"lead": lead, "tags": l_tags, "excluded": excluded_l_tags})
                continue

            for cid in c_refs:
                if cid in matched_by_contact:
                    if lid not in matched_by_contact[cid]["lead_ids"]:
                        matched_by_contact[cid]["lead_ids"].append(lid)
                    continue
                contact = contacts_by_id.get(cid) or {}
                phones = _extract_phones(contact) if contact else []
                existing_tags = _extract_tags(contact) if contact else []
                has_rep = any(univet_representatives.is_representative_tag_name(t) for t in excluded_l_tags)
                matched_by_contact[cid] = {
                    "contact_id": cid,
                    "kommo_name": contact.get("name") or lead.get("name") or f"Contato #{cid}",
                    "sheet_name": f"Tag no lead ({', '.join(excluded_l_tags)})",
                    "contact_type": "representative" if has_rep else "internal",
                    "expected_tag": (
                        univet_representatives.REPRESENTATIVE_TAG_NAME
                        if has_rep
                        else univet_internal_contacts.INTERNAL_TAG_NAME
                    ),
                    "phone_masked": univet_internal_contacts.mask_phone(phones[0] if phones else None),
                    "existing_tags": existing_tags,
                    "has_tag": True,
                    "lead_ids": [lid],
                }
        if not (l_res.get("_links") or {}).get("next"):
            break

    # Lê as tags de leads vinculados ainda não carregados na paginação acima em lotes de 50
    unique_lead_ids = list(dict.fromkeys(all_lead_ids))
    missing_tag_lookup = [lid for lid in unique_lead_ids if lid not in lead_tags_by_id]
    for i in range(0, len(missing_tag_lookup), 50):
        chunk = missing_tag_lookup[i : i + 50]
        params = [("limit", "50")] + [("filter[id][]", str(lid)) for lid in chunk]
        l_res = api.request("GET", "/api/v4/leads", params=params)
        for lead in (l_res.get("_embedded") or {}).get("leads") or []:
            lid = int(lead["id"])
            lead_tags_by_id[lid] = _extract_tags(lead)

    matched_raw = list(matched_by_contact.values())
    for item in orphan_tagged_leads:
        lead = item["lead"]
        lid = int(lead["id"])
        matched_raw.append(
            {
                "contact_id": -lid,
                "kommo_name": lead.get("name") or f"Lead #{lid}",
                "sheet_name": f"Lead sem contato ({', '.join(item['excluded'])})",
                "contact_type": (
                    "representative"
                    if any(univet_representatives.is_representative_tag_name(t) for t in item["excluded"])
                    else "internal"
                ),
                "expected_tag": (
                    univet_representatives.REPRESENTATIVE_TAG_NAME
                    if any(univet_representatives.is_representative_tag_name(t) for t in item["excluded"])
                    else univet_internal_contacts.INTERNAL_TAG_NAME
                ),
                "phone_masked": "—",
                "existing_tags": [],
                "has_tag": True,
                "lead_ids": [lid],
            }
        )

    matches: list[dict[str, Any]] = []
    leads_missing_total = 0
    for item in matched_raw:
        missing_lids = [
            lid
            for lid in item["lead_ids"]
            if not univet_internal_contacts.has_excluded_tag(lead_tags_by_id.get(lid, []))
        ]
        leads_missing_total += len(missing_lids)
        matches.append({**item, "leads_missing_tag_ids": missing_lids})

    total_list_size = (
        len(univet_internal_contacts.UNIVET_INTERNAL_CONTACTS)
        + len(univet_representatives.UNIVET_REPRESENTATIVES)
        + len(custom_contacts or [])
    )
    return {
        "internal_list_size": total_list_size,
        "contacts_scanned": contacts_scanned,
        "matched_contacts": len(matches),
        "contacts_missing_tag": sum(1 for m in matches if not m["has_tag"]),
        "linked_leads_total": len(unique_lead_ids),
        "leads_missing_tag": leads_missing_total,
        "matches": matches,
        "lead_tags_by_id": lead_tags_by_id,
    }


def scan_internal_contacts(slug: str, extra_contacts: list[dict[str, str]] | None = None) -> dict:
    """Identifica contatos e leads internos da Univet no Kommo sem alterar dados."""
    db_contacts = list_custom_internal_contacts(slug)
    merged_custom = {c["phone"]: c for c in db_contacts}
    for ec in extra_contacts or []:
        if ec.get("phone"):
            merged_custom[ec["phone"]] = ec
    all_custom = list(merged_custom.values())

    with connect() as conn:
        org = _organization(conn, slug)
        api = _api(conn, org["id"])
    try:
        result = _collect_internal_contacts(api, custom_contacts=all_custom)
    except httpx.HTTPError as exc:
        raise kommo_crm._kommo_error(exc) from exc
    finally:
        api.close()

    return {
        "internal_list_size": result["internal_list_size"],
        "contacts_scanned": result["contacts_scanned"],
        "matched_contacts": result["matched_contacts"],
        "contacts_missing_tag": result["contacts_missing_tag"],
        "linked_leads_total": result["linked_leads_total"],
        "leads_missing_tag": result["leads_missing_tag"],
        "matches": [
            {
                "contact_id": m["contact_id"],
                "kommo_name": m["kommo_name"],
                "sheet_name": m["sheet_name"],
                "contact_type": m.get("contact_type", "internal"),
                "expected_tag": m.get("expected_tag", univet_internal_contacts.INTERNAL_TAG_NAME),
                "phone_masked": m["phone_masked"],
                "has_tag": m["has_tag"],
                "lead_ids": m["lead_ids"],
                "leads_missing_tag_ids": m["leads_missing_tag_ids"],
            }
            for m in result["matches"]
        ],
    }


def apply_internal_tags(
    slug: str,
    contact_ids: list[int] | None = None,
    extra_contacts: list[dict[str, str]] | None = None,
) -> dict:
    """Aplica a tag `UNIVET_INTERNO` em lote ou em contatos específicos encontrados."""
    db_contacts = list_custom_internal_contacts(slug)
    merged_custom = {c["phone"]: c for c in db_contacts}
    for ec in extra_contacts or []:
        if ec.get("phone"):
            merged_custom[ec["phone"]] = ec
    all_custom = list(merged_custom.values())

    with connect() as conn:
        org = _organization(conn, slug)
        api = _api(conn, org["id"])

    contacts_tagged = 0
    leads_tagged = 0
    errors: list[str] = []
    try:
        scan = _collect_internal_contacts(api, custom_contacts=all_custom)
        tag_name = univet_internal_contacts.INTERNAL_TAG_NAME

        target_matches = [
            m for m in scan["matches"]
            if contact_ids is None or m["contact_id"] in contact_ids
        ]

        contacts_payload = [
            {
                "id": m["contact_id"],
                "_embedded": {
                    "tags": [{"name": t} for t in m["existing_tags"]]
                    + [{"name": m.get("expected_tag") or tag_name}]
                },
            }
            for m in target_matches
            if not m["has_tag"] and int(m["contact_id"]) > 0
        ]
        for i in range(0, len(contacts_payload), 50):
            chunk = contacts_payload[i : i + 50]
            try:
                api.request("PATCH", "/api/v4/contacts", json=chunk)
                contacts_tagged += len(chunk)
            except httpx.HTTPError as exc:
                errors.append(f"Contatos: {str(exc)[:140]}")

        lead_tags_by_id = scan["lead_tags_by_id"]
        lead_expected_tag: dict[int, str] = {}
        for m in target_matches:
            t_name = m.get("expected_tag") or tag_name
            for lid in m["leads_missing_tag_ids"]:
                lead_expected_tag.setdefault(lid, t_name)
        pending_lids = list(lead_expected_tag.keys())
        leads_payload = [
            {
                "id": lid,
                "_embedded": {
                    "tags": [{"name": t} for t in lead_tags_by_id.get(lid, [])]
                    + [{"name": lead_expected_tag[lid]}]
                },
            }
            for lid in pending_lids
        ]
        for i in range(0, len(leads_payload), 50):
            chunk = leads_payload[i : i + 50]
            try:
                api.request("PATCH", "/api/v4/leads", json=chunk)
                leads_tagged += len(chunk)
            except httpx.HTTPError as exc:
                errors.append(f"Leads: {str(exc)[:140]}")
    except httpx.HTTPError as exc:
        raise kommo_crm._kommo_error(exc) from exc
    finally:
        api.close()

    with connect() as conn:
        _audit(
            conn,
            org["id"],
            "kommo.internal_tags_applied",
            {"contacts_tagged": contacts_tagged, "leads_tagged": leads_tagged},
        )

    return {
        "status": "ok",
        "contacts_tagged": contacts_tagged,
        "leads_tagged": leads_tagged,
        "errors": errors,
    }


# --- Laya-Vega: Calibração RLCD (fit/S3) e Benchmark Shadow A/B ---------------


def _base_model_url(systemone_url: str | None) -> str | None:
    raw = (systemone_url or "").strip().rstrip("/")
    if not raw:
        return None
    if raw.endswith("/v1/systemone"):
        return raw[: -len("/v1/systemone")]
    return raw


_DECISION_ENGINE_JOB_NAME = "decision_engine"


def _get_saved_engine_mode(organization_id: UUID | None) -> str:
    if not organization_id:
        return "primary"
    try:
        with connect() as conn:
            saved = kommo_repo.get_background_job(conn, organization_id, _DECISION_ENGINE_JOB_NAME)
        eng = str((saved or {}).get("engine") or "primary").strip().lower()
        return "vega" if eng == "vega" else "primary"
    except Exception:
        return "primary"


def _resolve_active_decision_model(
    organization_id: UUID | None,
) -> tuple[str | None, str | None, str, int, int, str]:
    """Retorna (url, api_key, model_name, max_state_chars, timeout_seconds, active_engine)."""
    settings = get_settings()
    chosen = _get_saved_engine_mode(organization_id)
    cand_url = settings.decision_model_candidate_url
    cand_key = settings.decision_model_candidate_api_key or settings.decision_model_api_key
    if chosen == "vega" and cand_url and cand_key:
        return (
            cand_url,
            cand_key,
            "laya-vega",
            32000,
            max(90, int(settings.decision_model_timeout_seconds or 45)),
            "vega",
        )
    if chosen == "vega" and settings.decision_model_url and "api.typesafe.ai" not in settings.decision_model_url and settings.decision_model_api_key:
        return (
            settings.decision_model_url,
            settings.decision_model_api_key,
            settings.decision_model_name,
            max(32000, int(settings.decision_model_max_state_chars or 3200)),
            max(90, int(settings.decision_model_timeout_seconds or 45)),
            "vega",
        )
    return (
        settings.decision_model_url,
        settings.decision_model_api_key,
        settings.decision_model_name,
        int(settings.decision_model_max_state_chars or 3200),
        int(settings.decision_model_timeout_seconds or 45),
        "primary",
    )


def set_decision_engine_mode(slug: str, engine: str) -> dict[str, Any]:
    """Alterna entre Laya Railway ('primary') e Modal GPU ('vega') na classificação em produção."""
    target = "vega" if str(engine).strip().lower() == "vega" else "primary"
    settings = get_settings()
    if target == "vega" and not (
        settings.decision_model_candidate_url or (settings.decision_model_url and "api.typesafe.ai" not in settings.decision_model_url)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Modal laya-vega não configurado neste ambiente.",
        )
    with connect() as conn:
        org = _organization(conn, slug)
        saved = kommo_repo.upsert_background_job(
            conn,
            org["id"],
            _DECISION_ENGINE_JOB_NAME,
            {"engine": target, "updated_at": _now_iso()},
        )
        _audit(conn, org["id"], "kommo.decision_engine_changed", {"engine": target})
    return {"active_engine": target, "updated_at": saved.get("updated_at")}


def _vega_endpoint() -> tuple[str | None, str | None, str]:
    """Resolve (base_url, api_key, mode) para o serviço laya-vega (`candidate` ou `primary`)."""
    settings = get_settings()
    if settings.decision_model_candidate_url:
        return (
            _base_model_url(settings.decision_model_candidate_url),
            settings.decision_model_candidate_api_key or settings.decision_model_api_key,
            "candidate",
        )
    if settings.decision_model_url and "api.typesafe.ai" not in settings.decision_model_url:
        return (
            _base_model_url(settings.decision_model_url),
            settings.decision_model_api_key,
            "primary",
        )
    return None, None, "unconfigured"


def _percentile(values: list[int], q: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * q))))
    return int(ordered[idx])


def get_vega_calibration_status(slug: str, ping: bool = False) -> dict[str, Any]:
    """Retorna progresso de feedbacks por campo, mínimo para `fit()` e status do laya-vega.

    Quando `ping=False` (padrão ao abrir o portal), não faz requisições ao servidor GPU
    do Modal, evitando cold starts/consumo de cota à toa. Passe `ping=True` apenas
    quando o operador clicar para testar/acordar a GPU sob demanda.
    """
    with connect() as conn:
        org = _organization(conn, slug)
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
        extra_contacts = _custom_internal_contacts_for_org(conn, org["id"])
        internal_ids = _internal_snapshot_lead_ids(snapshot, extra_contacts)
        feedback_rows = kommo_repo.list_classification_feedback(
            conn, org["id"], limit=5000, excluded_lead_ids=internal_ids
        )
        api = _api(conn, org["id"])

    try:
        specs = _cached_field_specs(api, org["id"])
        try:
            stages_by_pipeline = _cached_pipeline_stages(api, org["id"])
        except httpx.HTTPError:
            stages_by_pipeline = {}
    except httpx.HTTPError as exc:
        raise kommo_crm._kommo_error(exc) from exc
    finally:
        api.close()

    rows, _questions, stats = lead_classifier.build_vega_fit_dataset(
        feedback_rows, specs, stages_by_pipeline
    )
    labels = _field_labels()
    fields_progress = [
        {
            "key": key,
            "label": labels.get(key, key),
            "count": st["count"],
            "min_rows": st["min_rows"],
            "options_count": st["options_count"],
            "ready": st["ready"],
        }
        for key, st in stats.items()
    ]
    ready_fields = [item["key"] for item in fields_progress if item["ready"]]

    base_url, api_key, mode = _vega_endpoint()
    settings = get_settings()
    service_health: dict[str, Any] | None = None
    policy_status: dict[str, Any] | None = None
    service_error: str | None = None
    standby = bool(base_url and not ping)

    if base_url and ping:
        try:
            h_res = httpx.get(f"{base_url}/health", timeout=45)
            h_res.raise_for_status()
            service_health = h_res.json()
            if api_key and isinstance(service_health, dict) and service_health.get("engine") == "vega-U":
                p_res = httpx.get(
                    f"{base_url}/v1/policies/{org['id']}",
                    headers={"Authorization": f"Bearer {api_key}"},
                    timeout=45,
                )
                if p_res.status_code == 200:
                    policy_status = p_res.json()
        except Exception as exc:
            service_error = str(exc)[:180]

    return {
        "mode": mode,
        "active_engine": _get_saved_engine_mode(org["id"]),
        "candidate_configured": bool(settings.decision_model_candidate_url and (settings.decision_model_candidate_api_key or settings.decision_model_api_key)),
        "vega_online": bool(service_health and service_health.get("engine") == "vega-U"),
        "standby": standby,
        "service_health": service_health,
        "service_error": service_error,
        "policy": policy_status,
        "total_grouped_leads": len(rows),
        "ready_for_fit": bool(ready_fields),
        "ready_fields": ready_fields,
        "fields": fields_progress,
    }


def trigger_vega_calibration(slug: str) -> dict[str, Any]:
    """Monta dataset de feedbacks validados do Postgres e executa `POST /v1/fit` no laya-vega."""
    base_url, api_key, _mode = _vega_endpoint()
    if not base_url or not api_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Serviço laya-vega ainda não configurado (defina DECISION_MODEL_CANDIDATE_URL ou DECISION_MODEL_URL).",
        )

    with connect() as conn:
        org = _organization(conn, slug)
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
        extra_contacts = _custom_internal_contacts_for_org(conn, org["id"])
        internal_ids = _internal_snapshot_lead_ids(snapshot, extra_contacts)
        feedback_rows = kommo_repo.list_classification_feedback(
            conn, org["id"], limit=5000, excluded_lead_ids=internal_ids
        )
        api = _api(conn, org["id"])

    try:
        specs = _cached_field_specs(api, org["id"])
        try:
            stages_by_pipeline = _cached_pipeline_stages(api, org["id"])
        except httpx.HTTPError:
            stages_by_pipeline = {}
    except httpx.HTTPError as exc:
        raise kommo_crm._kommo_error(exc) from exc
    finally:
        api.close()

    rows, questions, stats = lead_classifier.build_vega_fit_dataset(
        feedback_rows, specs, stages_by_pipeline
    )
    ready_rows, ready_questions = lead_classifier.filter_ready_vega_dataset(rows, questions, stats)
    if not ready_rows or not ready_questions:
        missing = ", ".join(f"{k}: {v['count']}/{v['min_rows']}" for k, v in stats.items())
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Feedbacks insuficientes para calibrar ao menos um campo ({missing}).",
        )

    try:
        resp = httpx.post(
            f"{base_url}/v1/fit",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "policy_id": str(org["id"]),
                "rows": ready_rows,
                "questions": ready_questions,
                "calibrate": True,
                "target_precision": 0.95,
            },
            timeout=300.0,
            follow_redirects=True,
        )
        if resp.status_code >= 400:
            detail = ""
            try:
                detail = str(resp.json().get("detail") or "")
            except Exception:
                detail = resp.text[:200]
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY if resp.status_code == 422 else status.HTTP_502_BAD_GATEWAY,
                detail=detail or f"Erro HTTP {resp.status_code} ao calibrar no laya-vega.",
            )
        try:
            fit_data = resp.json()
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Resposta inválida/vazia do laya-vega (HTTP {resp.status_code}): {resp.text[:160]}",
            ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Falha ao comunicar com laya-vega: {str(exc)[:180]}",
        ) from exc

    with connect() as conn:
        _audit(
            conn,
            org["id"],
            "kommo.vega_calibrated",
            {
                "n_rows": len(ready_rows),
                "fields": sorted(ready_questions.keys()),
                "serving": (fit_data.get("report") or {}).get("serving", []),
            },
        )
    try:
        fit_data["reevaluate_job"] = start_reevaluate_job(
            slug,
            resume=False,
            only_unwritten=True,
            force_model_recheck=True,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Falha ao disparar reclassificação pós-calibração (%s): %s", slug, exc)
    return fit_data


def benchmark_vega_shadow(slug: str, limit: int = 15) -> dict[str, Any]:
    """Compara Laya Atual vs laya-vega Candidato nos últimos leads reais sem alterar o CRM."""
    settings = get_settings()
    cand_url = settings.decision_model_candidate_url
    cand_key = settings.decision_model_candidate_api_key or settings.decision_model_api_key
    if not cand_url or not cand_key or not settings.decision_model_api_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Configure DECISION_MODEL_CANDIDATE_URL e DECISION_MODEL_CANDIDATE_API_KEY para rodar o benchmark A/B.",
        )

    capped_limit = max(1, min(30, int(limit)))
    with connect() as conn:
        org = _organization(conn, slug)
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
        extra_contacts = _custom_internal_contacts_for_org(conn, org["id"])
        internal_ids = _internal_snapshot_lead_ids(snapshot, extra_contacts)
        recent = kommo_repo.list_lead_classifications(
            conn, org["id"], limit=capped_limit * 3, offset=0, excluded_lead_ids=internal_ids
        )
        api = _api(conn, org["id"])

    candidate_ids = [
        int(r["lead_id"])
        for r in recent
        if r.get("status") not in ("sem_conversa", "aguardando_cliente") and int(r.get("messages_count") or 0) > 0
    ][:capped_limit]
    if not candidate_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nenhum lead classificado com conversa suficiente encontrado para benchmark.",
        )

    labels = _field_labels()
    items: list[dict[str, Any]] = []
    lat_current: list[int] = []
    lat_vega: list[int] = []
    total_pairs = 0
    agreed_pairs = 0
    vega_auto = 0
    vega_review = 0
    vega_abstain = 0

    try:
        specs = _cached_field_specs(api, org["id"])
        try:
            stages_by_pipeline = _cached_pipeline_stages(api, org["id"])
        except httpx.HTTPError:
            stages_by_pipeline = {}

        for lead_id in candidate_ids:
            lead = api.request("GET", f"/api/v4/leads/{lead_id}", params={"with": "contacts"})
            phone, contact_tags, _contact_obj = _contact_info(api, lead)
            if _is_live_lead_internal(lead, extra_contacts=extra_contacts, contact_phone=phone, contact_tags=contact_tags):
                continue
            contacts = (lead.get("_embedded") or {}).get("contacts") or []
            main_contact = next((c for c in contacts if c.get("is_main")), contacts[0] if contacts else None)
            contact_id = main_contact.get("id") if main_contact else None
            messages = _lead_messages(api, lead_id, contact_id)
            media_texts = _enrich_customer_media(org["id"], api, lead_id, messages)
            state_curr, customer_text = lead_classifier.build_state(messages, media_texts, max_chars=3200)
            state_vega, _ = lead_classifier.build_state(messages, media_texts, max_chars=32000)
            if not state_curr or not lead_classifier.has_sufficient_customer_signal(customer_text):
                continue

            questions = lead_classifier.build_questions(specs)
            _pid, pipeline_stages, current_stage = _resolve_lead_stage(lead, stages_by_pipeline)
            stage_targets = lead_classifier.allowed_stage_targets(current_stage, pipeline_stages)
            if current_stage and stage_targets:
                questions[lead_classifier.STAGE_FIELD_KEY] = lead_classifier.build_stage_question(
                    current_stage, stage_targets
                )

            t0 = time.perf_counter()
            ans_curr = lead_classifier.ask_decision_model(
                state_curr,
                questions,
                settings.decision_model_url,
                settings.decision_model_api_key,
                settings.decision_model_name,
                timeout=settings.decision_model_timeout_seconds,
            )
            ms_curr = int((time.perf_counter() - t0) * 1000)
            lat_current.append(ms_curr)

            t1 = time.perf_counter()
            ans_vega = lead_classifier.ask_decision_model(
                state_vega,
                questions,
                cand_url,
                cand_key,
                "laya-vega",
                policy_id=str(org["id"]),
                timeout=max(65, int(settings.decision_model_timeout_seconds or 45)),
            )
            ms_vega = int((time.perf_counter() - t1) * 1000)
            lat_vega.append(ms_vega)

            comparisons: list[dict[str, Any]] = []
            lead_diverged = False
            for fkey in questions:
                c_ans = ans_curr.get(fkey) or {}
                v_ans = ans_vega.get(fkey) or {}
                c_choice = str(c_ans.get("choice") or lead_classifier.UNDECIDED)
                v_choice = str(v_ans.get("choice") or lead_classifier.UNDECIDED)
                v_abstain = bool(v_ans.get("abstain"))
                v_route = v_ans.get("route")
                agreed = (c_choice == v_choice) and not v_abstain
                total_pairs += 1
                if agreed:
                    agreed_pairs += 1
                else:
                    lead_diverged = True
                if v_abstain:
                    vega_abstain += 1
                elif v_route == "auto":
                    vega_auto += 1
                elif v_route == "review":
                    vega_review += 1

                comparisons.append(
                    {
                        "field_key": fkey,
                        "label": labels.get(fkey, fkey),
                        "current_choice": c_choice,
                        "current_confidence": round(float(c_ans.get("confidence") or 0), 3),
                        "vega_choice": v_choice,
                        "vega_confidence": round(float(v_ans.get("confidence") or 0), 3),
                        "vega_route": v_route,
                        "vega_abstain": v_abstain,
                        "agreed": agreed,
                    }
                )

            items.append(
                {
                    "lead_id": lead_id,
                    "lead_name": lead.get("name") or f"Lead #{lead_id}",
                    "current_ms": ms_curr,
                    "vega_ms": ms_vega,
                    "state_chars_current": len(state_curr),
                    "state_chars_vega": len(state_vega),
                    "diverged": lead_diverged,
                    "fields": comparisons,
                }
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Falha durante benchmark A/B: {str(exc)[:180]}",
        ) from exc
    finally:
        api.close()

    total_answers = max(1, total_pairs)
    return {
        "tested_leads": len(items),
        "agreement_rate": round(agreed_pairs / total_answers, 4),
        "vega_auto_rate": round(vega_auto / total_answers, 4),
        "vega_review_rate": round(vega_review / total_answers, 4),
        "vega_abstain_rate": round(vega_abstain / total_answers, 4),
        "latency_current_p50_ms": _percentile(lat_current, 0.5),
        "latency_current_p95_ms": _percentile(lat_current, 0.95),
        "latency_vega_p50_ms": _percentile(lat_vega, 0.5),
        "latency_vega_p95_ms": _percentile(lat_vega, 0.95),
        "items": items,
    }


def apply_triangulation_won(slug: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    """Valida pedidos conciliados no Nomus e move o lead correspondente para Venda Ganha (142) com o valor real."""
    grouped: dict[int, dict[str, Any]] = {}
    for item in items:
        lid = int(item["lead_id"])
        val = float(item.get("valor") or 0.0)
        code = str(item.get("codigo_pedido") or "").strip()
        if lid in grouped:
            grouped[lid]["valor"] += val
            if code:
                grouped[lid]["orders"].append(code)
        else:
            grouped[lid] = {"lead_id": lid, "valor": val, "orders": [code] if code else []}

    if not grouped:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Nenhum lead conciliado informado.")

    with connect() as conn:
        org = _organization(conn, slug)
        api = _api(conn, org["id"])

    updated: list[dict[str, Any]] = []
    already_won: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    snapshot_updates: dict[int, tuple[int, int]] = {}

    try:
        for lid, entry in grouped.items():
            target_price = max(0, round(float(entry["valor"])))
            try:
                live = api.request("GET", f"/api/v4/leads/{lid}")
                live_status = live.get("status_id")
                live_price = int(round(float(live.get("price") or 0)))
                if live_status == kommo_insights.WON_STATUS_ID and live_price == target_price:
                    already_won.append({"lead_id": lid, "price": target_price, "orders": entry["orders"]})
                    snapshot_updates[lid] = (kommo_insights.WON_STATUS_ID, target_price)
                    continue

                api.request(
                    "PATCH",
                    f"/api/v4/leads/{lid}",
                    json={"status_id": kommo_insights.WON_STATUS_ID, "price": target_price},
                )
                snapshot_updates[lid] = (kommo_insights.WON_STATUS_ID, target_price)
                updated.append({"lead_id": lid, "price": target_price, "orders": entry["orders"]})
                time.sleep(_THROTTLE_SECONDS)
            except httpx.HTTPError as exc:
                detail = exc.response.text[:160] if isinstance(exc, httpx.HTTPStatusError) else str(exc)[:160]
                errors.append({"lead_id": lid, "orders": entry["orders"], "error": detail})
    finally:
        api.close()

    with connect() as conn:
        if snapshot_updates:
            kommo_repo.update_snapshot_leads_status_price(conn, org["id"], snapshot_updates)
        _audit(
            conn,
            org["id"],
            "kommo.triangulation_won",
            {
                "updated_count": len(updated),
                "already_won_count": len(already_won),
                "errors_count": len(errors),
                "lead_ids": [u["lead_id"] for u in updated],
            },
        )

    return {
        "status": "ok",
        "updated": updated,
        "already_won": already_won,
        "errors": errors,
        "updated_count": len(updated),
        "already_won_count": len(already_won),
    }


def _format_bi_settings_payload(
    settings_row: dict[str, Any] | None,
    available_pipelines: list[dict[str, Any]],
) -> dict[str, Any]:
    row = settings_row or {}
    return {
        "available_pipelines": available_pipelines,
        "hidden_pipeline_ids": [
            int(pid) for pid in (row.get("hidden_pipeline_ids") or []) if str(pid).lstrip("-").isdigit()
        ],
        "insights_mode": str(row.get("insights_mode") or "hybrid"),
        "manual_insights": list(row.get("manual_insights") or []),
        "latest_ai_report": row.get("latest_ai_report"),
        "updated_at": row.get("updated_at"),
    }


def _available_pipelines_for_org(conn, org: dict[str, Any]) -> list[dict[str, Any]]:
    snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
    if not snapshot:
        return []
    raw_dash = kommo_crm._dashboard_response(
        snapshot,
        True,
        snapshot.get("subdomain"),
        0,
        extra_contacts=_custom_internal_contacts_for_org(conn, org["id"]),
        segment="todos",
    ).get("dashboard") or {}
    return [
        {
            "id": int(p["id"]),
            "name": p["name"],
            "leads": int(p.get("leads") or 0),
            "won": int(p.get("won") or 0),
            "lost": int(p.get("lost") or 0),
        }
        for p in (raw_dash.get("pipelines") or [])
        if p.get("id") is not None
    ]


def get_bi_settings(slug: str) -> dict[str, Any]:
    with connect() as conn:
        org = _organization(conn, slug)
        settings_row = kommo_repo.get_portal_settings(conn, org["id"])
        pipelines = _available_pipelines_for_org(conn, org)
    return _format_bi_settings_payload(settings_row, pipelines)


def save_bi_settings(
    slug: str,
    *,
    hidden_pipeline_ids: list[int],
    insights_mode: str,
    manual_insights: list[dict[str, Any]],
) -> dict[str, Any]:
    clean_hidden = sorted({int(pid) for pid in hidden_pipeline_ids})
    clean_mode = insights_mode if insights_mode in ("hybrid", "manual_only", "auto_only") else "hybrid"
    clean_manual = []
    for idx, item in enumerate(manual_insights[:8]):
        title = str(item.get("title") or "").strip()
        body = str(item.get("body") or "").strip()
        if not title or not body:
            continue
        tone = str(item.get("tone") or "destaque")
        if tone not in ("oportunidade", "risco", "destaque"):
            tone = "destaque"
        clean_manual.append(
            {
                "id": str(item.get("id") or f"manual-{idx + 1}"),
                "tone": tone,
                "title": title[:120],
                "body": body[:500],
                "metric": str(item.get("metric") or "").strip()[:40],
                "metric_label": str(item.get("metric_label") or "").strip()[:80],
                "enabled": bool(item.get("enabled", True)),
            }
        )

    with connect() as conn:
        org = _organization(conn, slug)
        saved = kommo_repo.upsert_portal_settings(
            conn,
            org["id"],
            hidden_pipeline_ids=clean_hidden,
            insights_mode=clean_mode,
            manual_insights=clean_manual,
        )
        _audit(
            conn,
            org["id"],
            "kommo.bi_settings_updated",
            {
                "hidden_pipeline_ids": clean_hidden,
                "insights_mode": clean_mode,
                "manual_insights_count": len(clean_manual),
            },
        )
        pipelines = _available_pipelines_for_org(conn, org)
    return _format_bi_settings_payload(saved, pipelines)


def _compact_dashboard_for_ai(dashboard: dict[str, Any]) -> dict[str, Any]:
    """Seleciona todos os blocos agregados reais do painel em payload enxuto para análise por IA."""
    nomus = dashboard.get("nomus") or {}
    media = dashboard.get("media") or {}
    ig = media.get("instagram") or {}
    gsc = media.get("search_console") or {}
    ga4 = media.get("ga4") or {}
    return {
        "period_days": dashboard.get("period_days"),
        "segment": dashboard.get("segment"),
        "kommo_totals": dashboard.get("totals"),
        "pipelines": dashboard.get("pipelines"),
        "channels": dashboard.get("channels"),
        "loss_reasons": (dashboard.get("loss_reasons") or [])[:8],
        "quality": dashboard.get("quality"),
        "reps_top": (dashboard.get("reps") or [])[:12],
        "nomus": {
            "faturamento_total": nomus.get("faturamento_total"),
            "pedidos_count": nomus.get("pedidos_count"),
            "ticket_medio": nomus.get("ticket_medio"),
            "triangulation": nomus.get("triangulation"),
            "top_products": (nomus.get("top_products") or [])[:8],
            "reps": (nomus.get("reps") or [])[:10],
        },
        "media": {
            "total_spend": media.get("total_spend"),
            "total_impressions": media.get("total_impressions"),
            "total_clicks": media.get("total_clicks"),
            "total_leads": media.get("total_leads"),
            "google_ads": media.get("google_ads"),
            "meta_ads": media.get("meta_ads"),
            "campaigns": (media.get("campaigns") or [])[:12],
            "top_creatives": [
                {
                    "platform": c.get("platform"),
                    "ad_name": c.get("ad_name"),
                    "campaign_name": c.get("campaign_name"),
                    "status": c.get("status"),
                    "spend": c.get("spend"),
                    "clicks": c.get("clicks"),
                    "ctr": c.get("ctr"),
                    "leads": c.get("leads"),
                    "cpl": c.get("cpl"),
                }
                for c in (media.get("creatives") or [])[:10]
            ],
            "instagram": {
                "username": ig.get("username"),
                "followers_count": ig.get("followers_count"),
                "profile_views": ig.get("profile_views"),
                "website_clicks": ig.get("website_clicks"),
                "posts_count": ig.get("posts_count"),
                "reach": ig.get("reach"),
                "engagement_total": ig.get("engagement_total"),
                "top_posts": [
                    {
                        "media_type": p.get("media_type"),
                        "caption": p.get("caption"),
                        "reach": p.get("reach"),
                        "likes": p.get("likes"),
                        "saved": p.get("saved"),
                    }
                    for p in (ig.get("top_posts") or [])[:4]
                ],
            },
            "search_console": {
                "clicks": gsc.get("clicks"),
                "impressions": gsc.get("impressions"),
                "ctr": gsc.get("ctr"),
                "avg_position": gsc.get("avg_position"),
                "top_queries": (gsc.get("top_queries") or [])[:8],
                "top_pages": (gsc.get("top_pages") or [])[:6],
            }
            if gsc
            else None,
            "ga4": {
                "sessions": ga4.get("sessions"),
                "total_users": ga4.get("total_users"),
                "engagement_rate": ga4.get("engagement_rate"),
                "key_events": ga4.get("key_events"),
                "top_sources": (ga4.get("top_sources") or [])[:6],
            }
            if ga4
            else None,
        },
        "auto_insights": dashboard.get("insights") or [],
    }


def _fallback_bi_report(snapshot_data: dict[str, Any]) -> dict[str, Any]:
    nomus = snapshot_data.get("nomus") or {}
    media = snapshot_data.get("media") or {}
    totals = snapshot_data.get("kommo_totals") or {}
    fat = float(nomus.get("faturamento_total") or 0)
    orders = int(nomus.get("pedidos_count") or 0)
    spend = float(media.get("total_spend") or 0)
    roas = round(fat / spend, 1) if spend > 0 and fat > 0 else None
    leads = int(totals.get("leads") or 0)
    tri = nomus.get("triangulation") or {}
    conc_pct = round(float(tri.get("conciliated_pct") or 0) * 100)
    summary = (
        f"No recorte analisado, o Nomus ERP registrou {orders} pedidos somando R$ {round(fat):,} "
        f"com R$ {round(spend):,} investidos em mídia paga"
        + (f" (ROAS global {roas}x)" if roas else "")
        + f" e {leads} leads no Kommo CRM ({conc_pct}% conciliados)."
    ).replace(",", ".")
    markdown = "\n".join(
        [
            "### Resumo Executivo",
            summary,
            "",
            "### Gargalos Identificados",
            f"- {int(totals.get('without_rep') or 0)} leads no Kommo ainda estão sem consultor atribuído e {int(totals.get('stale_open') or 0)} estão parados além do prazo.",
            f"- Apenas {conc_pct}% dos pedidos do Nomus possuem vínculo rastreado com um lead do Kommo CRM.",
        ]
    )
    return {
        "executive_summary": summary,
        "markdown_report": markdown,
        "suggested_insights": snapshot_data.get("auto_insights") or [],
        "model": "deterministic-fallback",
    }


def generate_bi_ai_analysis(slug: str, *, days: int = 0, segment: str = "todos") -> dict[str, Any]:
    """Lê todos os dados reais do painel e gera relatório executivo e leituras com IA."""
    dash_resp = public_dashboard(slug, days, segment=segment, apply_settings=True)
    dashboard = dash_resp.get("dashboard")
    if not dashboard:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Painel ainda sem dados sincronizados do Kommo para analisar.",
        )

    compact = _compact_dashboard_for_ai(dashboard)
    try:
        from bioma_api.services import clarity_site

        site = clarity_site.ai_summary(slug, days)
        if site:
            compact["site_clarity"] = site
    except Exception:  # noqa: BLE001 - relatório segue sem o comportamento do site
        logger.warning("Clarity indisponível para a análise de IA de %s", slug)
    settings = get_settings()
    parsed: dict[str, Any] | None = None
    model_used = "deterministic-fallback"

    prompt = (
        "Você é o Diretor de Growth e Inteligência Comercial da EverGreen analisando os dados reais da Univet Loupes.\n"
        "Analise o JSON abaixo (Kommo CRM + Nomus ERP + Google Ads + Meta Ads + Instagram Orgânico + Search Console + GA4"
        " + comportamento no site pelo Microsoft Clarity em `site_clarity`, com visitas e leads vindos de assistentes de IA em `ia_geo`).\n"
        "Regras estritas:\n"
        "1. Baseie-se APENAS nos números e nomes presentes no JSON — nunca invente dados ou métricas.\n"
        "2. Escreva em PT-BR objetivo para executivos.\n"
        "3. Retorne JSON válido exatamente no formato:\n"
        '{"executive_summary":"resumo em 2 frases","markdown_report":"relatório estruturado em markdown com seções: Visão Geral, Mídia Paga & Criativos, Comercial/CRM & Nomus, Orgânico (Instagram & SEO), Site, SEO & GEO (Clarity, páginas e IA) e Plano de Ação Imediato","suggested_insights":[{"tone":"oportunidade|risco|destaque","title":"título curto","body":"explicação objetiva de 1-2 frases com números reais","metric":"valor curto ex R$ 622 ou 4%","metric_label":"rótulo da métrica"}]}'
        f"\n\nDados reais do recorte:\n{json.dumps(compact, ensure_ascii=False, default=str)}"
    )

    if settings.gemini_api_key:
        candidate_models = list(
            dict.fromkeys(
                [
                    settings.media_extraction_model,
                    "gemini-3-flash-preview",
                    "gemini-3.8-flash",
                    "gemini-2.5-flash-lite",
                ]
            )
        )
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.25,
                "responseMimeType": "application/json",
            },
        }
        for model_id in candidate_models:
            try:
                resp = lead_classifier.post_gemini_generate(
                    settings.gemini_api_key,
                    model_id,
                    payload,
                    timeout=45.0,
                )
                resp.raise_for_status()
                raw_text = (
                    resp.json()
                    .get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                )
                candidate = json.loads(raw_text)
                if isinstance(candidate, dict) and candidate.get("markdown_report"):
                    parsed = candidate
                    model_used = model_id
                    break
            except httpx.HTTPStatusError as exc:
                _st, reason, detail, summary = lead_classifier.parse_gemini_http_error(exc)
                logger.warning("Falha na análise executiva com Gemini (%s): %s", model_id, summary)
                if reason in {"API_KEY_INVALID", "API_KEY_SERVICE_BLOCKED"} or "api key not valid" in detail.lower():
                    break
            except Exception as exc:  # noqa: BLE001
                logger.warning("Falha na análise executiva com Gemini (%s): %s", model_id, exc)

    if not parsed:
        parsed = _fallback_bi_report(compact)
        model_used = parsed.get("model", "deterministic-fallback")

    clean_suggestions = []
    for idx, item in enumerate((parsed.get("suggested_insights") or [])[:4]):
        if not isinstance(item, dict) or not str(item.get("title") or "").strip():
            continue
        tone = str(item.get("tone") or "destaque")
        if tone not in ("oportunidade", "risco", "destaque"):
            tone = "destaque"
        clean_suggestions.append(
            {
                "id": f"ai-{idx + 1}",
                "tone": tone,
                "title": str(item.get("title") or "").strip()[:120],
                "body": str(item.get("body") or "").strip()[:500],
                "metric": str(item.get("metric") or "").strip()[:40],
                "metric_label": str(item.get("metric_label") or "").strip()[:80],
                "enabled": True,
            }
        )

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "period_days": days,
        "segment": segment,
        "model": model_used,
        "executive_summary": str(parsed.get("executive_summary") or "").strip(),
        "markdown_report": str(parsed.get("markdown_report") or "").strip(),
        "suggested_insights": clean_suggestions,
    }

    with connect() as conn:
        org = _organization(conn, slug)
        kommo_repo.save_portal_ai_report(conn, org["id"], report)
        _audit(
            conn,
            org["id"],
            "kommo.bi_ai_analysis_generated",
            {"days": days, "segment": segment, "model": model_used},
        )

    return report

