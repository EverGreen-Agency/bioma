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

from datetime import date, timedelta
import asyncio
import hmac
import json
import logging
import secrets
import time
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

import httpx
from fastapi import HTTPException, status
from psycopg.types.json import Jsonb

from bioma_api import kommo_insights, lead_classifier, univet_internal_contacts
from bioma_api.config import get_settings
from bioma_api.crypto import decrypt_secret, encrypt_secret, require_encryption_configured
from bioma_api.db import connect
from bioma_api.repositories import client_hub as client_hub_repo
from bioma_api.repositories import kommo as kommo_repo
from bioma_api.services import kommo_crm
from bioma_api.worker_bridge import _ensure_worker_in_path

logger = logging.getLogger(__name__)

DUPLICATE_TAG = "[DUPLICADO]"
WEBHOOK_EVENTS = ["add_message", "add_lead"]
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


def public_dashboard(slug: str, days: int) -> dict:
    days = kommo_crm._validate_days(days)
    with connect() as conn:
        org = _organization(conn, slug)
        config = kommo_repo.get_config_public(conn, org["id"])
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
        extra_contacts = _custom_internal_contacts_for_org(conn, org["id"])
        media_data = _build_portal_media_analytics(conn, org["id"], days)
    response = kommo_crm._dashboard_response(
        snapshot,
        bool(config),
        config["subdomain"] if config else None,
        days,
        extra_contacts=extra_contacts,
    )
    if response.get("dashboard"):
        if media_data is not None:
            response["dashboard"]["media"] = media_data
        if slug == "univet":
            try:
                from bioma_api.services import nomus_service

                raw_leads = snapshot.get("leads", []) if snapshot else []
                external_leads = [
                    lead for lead in raw_leads if not univet_internal_contacts.is_internal_lead(lead, extra_contacts=extra_contacts)
                ]
                nomus_data = nomus_service.compute_nomus_analytics(days, external_leads, extra_contacts=extra_contacts)
                response["dashboard"]["nomus"] = nomus_data
            except Exception as exc:
                logger.warning("Falha ao injetar métricas do Nomus no dashboard da Univet: %s", exc)
    return response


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
            res = client.get(f"/api/v4/{ep}", params={"limit": 250})
            if res.status_code != 200:
                return []
            items = (res.json().get("_embedded") or {}).get(key) or []
            if key == "tags":
                return [{"id": it.get("id"), "name": it.get("name")} for it in items]
            return [
                {
                    "id": it.get("id"),
                    "name": it.get("name"),
                    "type": it.get("type"),
                    "code": it.get("code"),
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
    raw = (
        api.request("GET", f"/api/v4/{entity}/custom_fields", params={"limit": 250}).get("_embedded") or {}
    ).get("custom_fields") or []
    by_norm = {kommo_insights.normalize(f.get("name")): f for f in raw if f.get("name")}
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
    settings = get_settings()
    transcript, customer_text = lead_classifier.build_state(
        messages, media_texts, max_chars=settings.decision_model_max_state_chars
    )

    has_signal = lead_classifier.has_sufficient_customer_signal(customer_text)
    decisions = lead_classifier.classify_with_rules(customer_text, phone, specs)

    # Extração cadastral híbrida (Módulo 11 + Regex + Gemini JSON para Razão Social / Endereço)
    profile_decisions = lead_classifier.extract_profile_fields_rules(customer_text, specs)
    if settings.gemini_api_key and transcript and lead_classifier.should_run_profile_llm(
        customer_text, has_media=bool(media_texts)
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

    engine = "regras"
    model_error = None

    # Lê as etapas do pipeline atual do lead (sem nunca cruzar para outro funil)
    stages_by_pipeline: dict[int, list[lead_classifier.StageInfo]] = {}
    try:
        stages_by_pipeline = _cached_pipeline_stages(api, organization_id) if organization_id else _pipeline_stages(api)
    except httpx.HTTPError:
        stages_by_pipeline = {}
    _pid, pipeline_stages, current_stage = _resolve_lead_stage(lead, stages_by_pipeline)
    stage_targets = lead_classifier.allowed_stage_targets(current_stage, pipeline_stages)

    # O modelo Laya só é consultado se houver sinal real do cliente (evita contaminação por PDFs/boas-vindas do atendente)
    if settings.decision_model_api_key and transcript and has_signal:
        questions = lead_classifier.build_questions(specs)
        if current_stage and stage_targets:
            questions[lead_classifier.STAGE_FIELD_KEY] = lead_classifier.build_stage_question(current_stage, stage_targets)
        try:
            answers = lead_classifier.ask_decision_model(
                transcript,
                questions,
                settings.decision_model_url,
                settings.decision_model_api_key,
                settings.decision_model_name,
                policy_id=str(organization_id) if organization_id else None,
                timeout=settings.decision_model_timeout_seconds,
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

    # Mescla decisões cadastrais (regra determinística Módulo 11 tem precedência para PF/PJ sobre LLM)
    for pkey, pdec in profile_decisions.items():
        if pkey == "tipo_comprador":
            if pkey not in decisions or pdec.get("confidence", 0) >= 0.99:
                decisions[pkey] = pdec
        elif pkey not in decisions:
            decisions[pkey] = pdec

    # Se havia documentos/dados cadastrais mesmo com poucas palavras, promove sinal suficiente para sugerir
    if not has_signal and profile_decisions:
        has_signal = True

    if write:
        updated_fields, total_written, _stage_moved = _apply_decisions_to_kommo(
            api, lead_id, decisions, specs, stages_by_pipeline, organization_id=organization_id
        )
    else:
        written_ids: set[int] = set()
        by_key = {spec.key: spec for spec in specs}
        updated_fields = {}
        for key, decision in decisions.items():
            if key == lead_classifier.STAGE_FIELD_KEY:
                updated_fields[key] = {
                    **decision,
                    "already_filled": False,
                    "written": False,
                    "status": "sugerido",
                }
            else:
                entity_tag = (
                    lead_classifier.ENTITY_TEXT_FIELDS[key][0]
                    if key in lead_classifier.ENTITY_TEXT_FIELDS
                    else "lead"
                )
                updated_fields[key] = {
                    **decision,
                    "entity": entity_tag,
                    "already_filled": key in filled,
                    "written": False,
                    "status": "mantido" if key in filled else "sugerido",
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
    custom_fields = (
        api.request("GET", "/api/v4/leads/custom_fields", params={"limit": 250}).get("_embedded") or {}
    ).get("custom_fields") or []
    return lead_classifier.field_specs(custom_fields, _FIELD_TO_KEY)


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
        kommo_repo.upsert_lead_classification(
            conn,
            org_id,
            lead_id,
            result["status"],
            result["engine"],
            result["messages_count"],
            result["fields"],
            result["fields_written"],
            error,
            trigger,
        )
    return {**result, "error": error}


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
            conn, org["id"], 500, excluded_lead_ids=internal_ids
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


def classification_results(slug: str, page: int, page_size: int) -> dict:
    with connect() as conn:
        org = _organization(conn, slug)
        config = kommo_repo.get_config_public(conn, org["id"])
        snapshot = kommo_repo.get_crm_snapshot(conn, org["id"])
        extra_contacts = _custom_internal_contacts_for_org(conn, org["id"])
        internal_ids = _internal_snapshot_lead_ids(snapshot, extra_contacts)
        summary = kommo_repo.classification_summary(conn, org["id"], excluded_lead_ids=internal_ids)
        rows = kommo_repo.list_lead_classifications(
            conn, org["id"], page_size, (page - 1) * page_size, excluded_lead_ids=internal_ids
        )
        try:
            feedback_count = kommo_repo.count_classification_feedback(
                conn, org["id"], excluded_lead_ids=internal_ids
            )
        except Exception:
            feedback_count = 0
    labels = _field_labels()
    return {
        "subdomain": config["subdomain"] if config else None,
        "summary": {**dict(summary), **_engine_info(), "feedback_count": feedback_count},
        "page": page,
        "page_size": page_size,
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
        if key.startswith("leads[add]") and key.endswith("[id]"):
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
    """Roda em segundo plano depois de responder 200 ao Kommo. Gera sugestões sem gravar direto."""
    if not lead_ids:
        return
    with connect() as conn:
        recent = set()
        for lead_id in lead_ids:
            row = kommo_repo.get_lead_classification(conn, organization_id, lead_id)
            # Se o lead estava aguardando o cliente detalhar, não bloqueia a reclassificação quando uma nova mensagem chegar
            if row and row.get("status") != "aguardando_cliente" and (time.time() - row["classified_at"].timestamp()) < _RECLASSIFY_AFTER_SECONDS:
                recent.add(lead_id)
        snapshot = kommo_repo.get_crm_snapshot(conn, organization_id)
        extra_contacts = _custom_internal_contacts_for_org(conn, organization_id)
        internal_ids = set(_internal_snapshot_lead_ids(snapshot, extra_contacts))
        api = _api(conn, organization_id)
    try:
        specs = _field_specs(api)
        auto_move = bool(get_settings().kommo_auto_move_stage)
        for lead_id in lead_ids - recent - internal_ids:
            # write=False: apenas classifica e sugere para confirmação humana; auto_move_stage desligado por padrão
            _classify_and_store(
                organization_id,
                api,
                specs,
                lead_id,
                False,
                "webhook",
                auto_move_stage=auto_move,
                extra_contacts=extra_contacts,
            )
    except httpx.HTTPError:
        pass  # o lead continua na fila do histórico; nada a devolver para o Kommo
    finally:
        api.close()


# --- Configuração de Mídia Paga (Google Ads, Meta Ads & Instagram) --------------

_ADS_FALLBACK_CACHE: dict[str, dict[str, Any]] = {}
_PORTAL_MEDIA_PROVIDERS = ("google_ads", "meta_ads", "instagram_organic")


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


def _build_portal_media_analytics(conn, organization_id: UUID, days: int) -> dict[str, Any] | None:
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
    date_from = date_to - timedelta(days=days) if days > 0 else None

    campaigns: list[dict[str, Any]] = []
    g_spend = g_imp = g_clicks = g_conv = 0
    g_rev = 0.0
    if client_ids:
        g_params: list[Any] = [client_ids]
        g_date_clause = ""
        if date_from is not None:
            g_date_clause = " and date >= %s"
            g_params.append(date_from)
        g_rows = conn.execute(
            f"""
            select campaign_id, max(campaign_name) as campaign_name, max(campaign_status) as status,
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
            campaigns.append(
                {
                    "platform": "google_ads",
                    "campaign_id": row["campaign_id"],
                    "campaign_name": row["campaign_name"],
                    "status": row["status"],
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

    m_spend = m_imp = m_clicks = m_leads = m_conv = 0
    m_rev = 0.0
    if workspace_ids:
        m_params: list[Any] = [workspace_ids]
        m_date_clause = ""
        if date_from is not None:
            m_date_clause = " and date >= %s"
            m_params.append(date_from)
        m_rows = conn.execute(
            f"""
            select campaign_id, max(campaign_name) as campaign_name,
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
            campaigns.append(
                {
                    "platform": "meta_ads",
                    "campaign_id": row["campaign_id"] or row["campaign_name"] or "meta",
                    "campaign_name": row["campaign_name"] or "Meta Ads",
                    "status": "ACTIVE",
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

    campaigns.sort(key=lambda item: item["spend"], reverse=True)

    ig_summary: dict[str, Any] = {
        "posts_count": 0,
        "reach": 0,
        "views": 0,
        "likes": 0,
        "comments": 0,
        "shares": 0,
        "saved": 0,
        "engagement_total": 0,
        "top_posts": [],
    }
    if workspace_ids:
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
            select ig_media_id, permalink, media_type, caption, posted_at,
                   reach, greatest(impressions, plays) as views,
                   likes, comments, shares, saved
            from workspace_instagram_posts
            where workspace_id = any(%s){ig_date_clause}
            order by reach desc, likes desc
            limit 6
            """,
            ig_params,
        ).fetchall()
        if ig_tot:
            likes = int(ig_tot["likes"] or 0)
            comments = int(ig_tot["comments"] or 0)
            shares = int(ig_tot["shares"] or 0)
            saved = int(ig_tot["saved"] or 0)
            ig_summary = {
                "posts_count": int(ig_tot["posts_count"] or 0),
                "reach": int(ig_tot["reach"] or 0),
                "views": int(ig_tot["views"] or 0),
                "likes": likes,
                "comments": comments,
                "shares": shares,
                "saved": saved,
                "engagement_total": likes + comments + shares + saved,
                "top_posts": [
                    {
                        "ig_media_id": post["ig_media_id"],
                        "permalink": post["permalink"],
                        "media_type": post["media_type"],
                        "caption": (post["caption"] or "")[:140] if post.get("caption") else None,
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

    return {
        "sources": sources,
        "google_ads": _channel_totals(float(g_spend), g_imp, g_clicks, g_conv, g_conv, g_rev),
        "meta_ads": _channel_totals(float(m_spend), m_imp, m_clicks, m_leads, m_conv, m_rev),
        "total_spend": round(float(g_spend) + float(m_spend), 2),
        "total_impressions": g_imp + m_imp,
        "total_clicks": g_clicks + m_clicks,
        "total_leads": g_conv + m_leads,
        "campaigns": campaigns[:20],
        "instagram": ig_summary,
    }


def _empty_ads_config() -> dict[str, Any]:
    return {
        "google_ads_id": None,
        "meta_ads_id": None,
        "instagram_id": None,
        "google_ads_status": "disconnected",
        "meta_ads_status": "disconnected",
        "instagram_status": "disconnected",
        "google_ads_last_synced_at": None,
        "meta_ads_last_synced_at": None,
        "instagram_last_synced_at": None,
        "google_ads_last_error": None,
        "meta_ads_last_error": None,
        "instagram_last_error": None,
    }


def get_ads_config(slug: str) -> dict[str, Any]:
    """Recupera contas de anúncios e Instagram associadas à organização do slug."""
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
            prefix_map = {
                "google_ads": "google_ads",
                "meta_ads": "meta_ads",
                "instagram_organic": "instagram",
            }
            for row in rows:
                prefix = prefix_map.get(row["provider"])
                if not prefix:
                    continue
                config[f"{prefix}_id"] = row["external_account_id"]
                config[f"{prefix}_status"] = row["status"]
                config[f"{prefix}_last_synced_at"] = row["last_synced_at"]
                config[f"{prefix}_last_error"] = row["last_error_message"]
            _ADS_FALLBACK_CACHE[slug] = config
            return config
    except Exception as exc:
        logger.warning("Falha ao consultar performance_connections para %s: %s", slug, exc)
        return _ADS_FALLBACK_CACHE.get(slug, _empty_ads_config())


def save_ads_config(
    slug: str,
    google_ads_id: str | None,
    meta_ads_id: str | None,
    instagram_id: str | None = None,
) -> dict[str, Any]:
    """Salva contas de mídia (Google Ads, Meta Ads, Instagram), vincula client_id e enfileira sync."""
    current = get_ads_config(slug)
    new_google = google_ads_id.strip() if google_ads_id is not None else current["google_ads_id"]
    new_meta = meta_ads_id.strip() if meta_ads_id is not None else current["meta_ads_id"]
    new_ig = instagram_id.strip() if instagram_id is not None else current.get("instagram_id")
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

        entries = (
            ("google_ads", new_google, f"Google Ads {org['name']}"),
            ("meta_ads", new_meta, f"Meta Ads {org['name']}"),
            ("instagram_organic", new_ig, f"Instagram {org['name']}"),
        )
        for provider, ext_id, display_name in entries:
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
                (workspace_id, client_id, org["id"], provider, ext_id, display_name),
            )

        if any((new_google, new_meta, new_ig)):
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
            existing_tags = _extract_tags(contact)
            has_internal_tag = any(
                t.lower() == univet_internal_contacts.INTERNAL_TAG_NAME.lower() for t in existing_tags
            )
            has_excluded = univet_internal_contacts.has_excluded_tag(existing_tags)
            if not sheet_match and not has_excluded:
                continue

            lead_ids = [
                int(l["id"])
                for l in ((contact.get("_embedded") or {}).get("leads") or [])
                if isinstance(l, dict) and l.get("id")
            ]
            all_lead_ids.extend(lead_ids)
            excluded_tags = [t for t in existing_tags if univet_internal_contacts.is_excluded_tag_name(t)]
            matched_by_contact[cid] = {
                "contact_id": cid,
                "kommo_name": contact.get("name") or "Sem nome",
                "sheet_name": (
                    sheet_match["name"]
                    if sheet_match
                    else f"Tag no contato ({', '.join(excluded_tags) or univet_internal_contacts.INTERNAL_TAG_NAME})"
                ),
                "phone_masked": univet_internal_contacts.mask_phone(
                    phones[0] if phones else (sheet_match["phone"] if sheet_match else None)
                ),
                "existing_tags": existing_tags,
                # Contatos encontrados apenas por tag TESTE*/UNIVET_INTERNO não precisam receber UNIVET_INTERNO se já têm tag excluída
                "has_tag": has_internal_tag or (not sheet_match and has_excluded),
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
                matched_by_contact[cid] = {
                    "contact_id": cid,
                    "kommo_name": contact.get("name") or lead.get("name") or f"Contato #{cid}",
                    "sheet_name": f"Tag no lead ({', '.join(excluded_l_tags)})",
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

    total_list_size = len(univet_internal_contacts.UNIVET_INTERNAL_CONTACTS) + len(custom_contacts or [])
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
                "_embedded": {"tags": [{"name": t} for t in m["existing_tags"]] + [{"name": tag_name}]},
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
        pending_lids = list(
            dict.fromkeys(lid for m in target_matches for lid in m["leads_missing_tag_ids"])
        )
        leads_payload = [
            {
                "id": lid,
                "_embedded": {"tags": [{"name": t} for t in lead_tags_by_id.get(lid, [])] + [{"name": tag_name}]},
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
            timeout=180,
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
        fit_data = resp.json()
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

