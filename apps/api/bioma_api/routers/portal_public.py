"""Portais sem login por cliente: painel de dados reais (público) e operação EG.

O painel devolve só agregados. As rotas `/eg` exigem a chave do portal no cabeçalho
`Authorization: Portal <chave>` (o CORS da API já libera `Authorization`).
"""

from datetime import date
import json
import time
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from bioma_api.schemas.kommo import (
    CustomInternalContactIn,
    InternalContactsScanIn,
    InternalTagsApplyIn,
    KommoDashboardResponse,
    PortalBiAiAnalysisIn,
    PortalBiSettingsIn,
)
from bioma_api.services import ad_conversions, clarity_site, kommo_portal, kommo_tracking

router = APIRouter(prefix="/portal-api/{slug}", tags=["portal"])


def admin_key(authorization: str | None = Header(default=None)) -> None:
    kommo_portal.require_admin_key(authorization)


class PortalKommoConnectInput(BaseModel):
    subdomain: str
    access_token: str


class PortalBatchInput(BaseModel):
    limit: int = Field(default=10, ge=1, le=40)


class PortalClassifyInput(PortalBatchInput):
    write: bool = True


class PortalReevaluateInput(BaseModel):
    limit: int = Field(default=10, ge=1, le=50)
    after_lead_id: int | None = None


class PortalReevaluateStartInput(BaseModel):
    resume: bool = True
    only_unwritten: bool = True
    force_model_recheck: bool = True


class PortalApplyBatchStartInput(BaseModel):
    resume: bool = True


class PortalClassifyTestInput(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    phone: str | None = None


@router.get("/kommo/dashboard", response_model=KommoDashboardResponse)
def portal_dashboard(
    slug: str,
    days: int = Query(default=0),
    segment: str = Query(default="todos"),
    since: date | None = Query(default=None),
) -> KommoDashboardResponse:
    """Painel de dados reais: agregados da última sincronização, sem dado pessoal."""
    return KommoDashboardResponse(**kommo_portal.public_dashboard(slug, days, segment=segment, since_date=since))


@router.post("/kommo/webhook/{secret}")
async def portal_kommo_webhook(slug: str, secret: str, request: Request, background: BackgroundTasks) -> dict:
    """Destino do webhook do Kommo. Responde na hora e classifica em segundo plano."""
    organization_id = kommo_portal.webhook_authorize(slug, secret)
    form = {key: str(value) for key, value in (await request.form()).items()}
    background.add_task(kommo_portal.webhook_process, organization_id, kommo_portal.webhook_lead_ids(form))
    return {"status": "ok"}


_TRACKING_WINDOW_SECONDS = 60
_TRACKING_MAX_PER_WINDOW = 600
_tracking_hits: dict[str, list[float]] = {}


@router.post("/tracking/session", status_code=201)
async def portal_tracking_session(slug: str, request: Request) -> dict:
    """Recebe do site o clique no WhatsApp: código REF + UTMs / click IDs da visita.

    Aceita `application/json` ou `text/plain` (navigator.sendBeacon) para não exigir preflight.
    Só guarda chaves conhecidas, com tamanho limitado; um REF já gravado nunca é sobrescrito.
    """
    now = time.monotonic()
    hits = [t for t in _tracking_hits.get(slug, []) if now - t < _TRACKING_WINDOW_SECONDS]
    if len(hits) >= _TRACKING_MAX_PER_WINDOW:
        raise HTTPException(status_code=429, detail="Muitas sessões em pouco tempo.")
    hits.append(now)
    _tracking_hits[slug] = hits

    body = await request.body()
    if len(body) > 4096:
        raise HTTPException(status_code=413, detail="Corpo grande demais.")
    try:
        payload = json.loads(body or b"{}")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="JSON inválido.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="JSON inválido.")
    return kommo_tracking.record_session(slug, payload)


class PortalTrackingReprocessInput(BaseModel):
    limit: int = Field(default=30, ge=1, le=150)


@router.get("/eg/tracking", dependencies=[Depends(admin_key)])
def portal_eg_tracking_overview(slug: str) -> dict:
    """Campos de tracking achados no Kommo (incl. grupo Estatística), sessões REF e atribuições."""
    return kommo_tracking.overview(slug)


@router.post("/eg/tracking/reprocess", dependencies=[Depends(admin_key)])
def portal_eg_tracking_reprocess(slug: str, payload: PortalTrackingReprocessInput) -> dict:
    """Roda a leitura de origem nos leads mais recentes e grava as UTMs vazias no Kommo."""
    return kommo_tracking.reprocess(slug, payload.limit)


class PortalTrackingGoogleConversions(BaseModel):
    enabled: bool = False
    customer_id: str = ""
    login_customer_id: str = ""
    qualified_action_id: str = ""
    purchase_action_id: str = ""
    qualified_name: str = ""
    purchase_name: str = ""


class PortalTrackingMetaConversions(BaseModel):
    enabled: bool = False
    pixel_id: str = ""
    test_event_code: str = ""
    access_token: str | None = None
    clear_token: bool = False


class PortalTrackingSettingsInput(BaseModel):
    attribution_model: str = "first_touch"
    qualified_status_ids: list[int] = Field(default_factory=list)
    google_conversions: PortalTrackingGoogleConversions = Field(default_factory=PortalTrackingGoogleConversions)
    meta_conversions: PortalTrackingMetaConversions = Field(default_factory=PortalTrackingMetaConversions)


class PortalTrackingBackfillInput(BaseModel):
    days: int = Field(default=30, ge=1, le=90)


@router.put("/eg/tracking/settings", dependencies=[Depends(admin_key)])
def portal_eg_tracking_settings(slug: str, payload: PortalTrackingSettingsInput) -> dict:
    """Modelo de atribuição do BI, etapas de lead qualificado e destinos de conversão."""
    return kommo_tracking.save_settings(slug, payload.model_dump())


@router.post("/eg/tracking/conversions/backfill", dependencies=[Depends(admin_key)])
def portal_eg_tracking_conversions_backfill(slug: str, payload: PortalTrackingBackfillInput) -> dict:
    """Põe na fila as conversões dos leads ganhos/qualificados no período (sem duplicar)."""
    return ad_conversions.backfill(slug, payload.days)


@router.get("/eg/tracking/conversions/google.csv", dependencies=[Depends(admin_key)])
def portal_eg_tracking_google_csv(slug: str) -> PlainTextResponse:
    """CSV de importação manual de conversões off-line no Google Ads."""
    return PlainTextResponse(
        ad_conversions.export_google_csv(slug),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="conversoes-google-{slug}.csv"'},
    )


class PortalClarityConfigInput(BaseModel):
    project_id: str = Field(..., min_length=3, max_length=40)
    api_token: str | None = Field(default=None, max_length=4000)


@router.get("/eg/clarity", dependencies=[Depends(admin_key)])
def portal_eg_clarity_behavior(slug: str, days: int = Query(default=30, ge=1, le=365)) -> dict:
    """Comportamento no site (Clarity) por página, cruzado com WhatsApp/leads, Search Console e IA."""
    return clarity_site.site_behavior(slug, days)


@router.put("/eg/clarity/config", dependencies=[Depends(admin_key)])
def portal_eg_clarity_config(slug: str, payload: PortalClarityConfigInput) -> dict:
    """Projeto e token da Data Export API do Clarity (token fica cifrado) e primeira coleta."""
    return clarity_site.save_config(slug, payload.project_id, payload.api_token)


@router.get("/eg/status", dependencies=[Depends(admin_key)])
def portal_eg_status(slug: str) -> dict:
    return kommo_portal.eg_status(slug)


@router.post("/eg/kommo/connect", dependencies=[Depends(admin_key)])
def portal_eg_connect(slug: str, payload: PortalKommoConnectInput) -> dict:
    return kommo_portal.connect_kommo(slug, payload.subdomain, payload.access_token)


@router.post("/eg/kommo/sync", response_model=KommoDashboardResponse, dependencies=[Depends(admin_key)])
def portal_eg_sync(slug: str, days: int = Query(default=0)) -> KommoDashboardResponse:
    return KommoDashboardResponse(**kommo_portal.sync(slug, days))


@router.get("/eg/kommo/debug", dependencies=[Depends(admin_key)])
def portal_eg_kommo_debug(slug: str) -> dict:
    return kommo_portal.debug_kommo(slug)


@router.get("/eg/dedup/runs", dependencies=[Depends(admin_key)])
def portal_eg_dedup_runs(slug: str) -> list[dict]:
    return kommo_portal.dedup_runs(slug)


@router.post("/eg/dedup/runs", dependencies=[Depends(admin_key)])
def portal_eg_dedup_simulate(slug: str) -> dict:
    return kommo_portal.dedup_simulate(slug)


@router.get("/eg/dedup/runs/{run_id}", dependencies=[Depends(admin_key)])
def portal_eg_dedup_run(
    slug: str,
    run_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    only_pending: bool = Query(default=False),
) -> dict:
    return kommo_portal.dedup_run_detail(slug, run_id, page, page_size, only_pending)


@router.post("/eg/dedup/runs/{run_id}/apply", dependencies=[Depends(admin_key)])
def portal_eg_dedup_apply(slug: str, run_id: UUID, payload: PortalBatchInput) -> dict:
    """Unifica o próximo lote de grupos no Kommo: move os leads e marca a duplicata."""
    return kommo_portal.dedup_apply(slug, run_id, payload.limit)


@router.post("/eg/classification/batch", dependencies=[Depends(admin_key)])
def portal_eg_classify_batch(slug: str, payload: PortalClassifyInput) -> dict:
    """Classifica o próximo lote de leads pela conversa e grava os campos vazios no Kommo."""
    return kommo_portal.classify_batch(slug, payload.limit, payload.write)


@router.post("/eg/classification/reevaluate", dependencies=[Depends(admin_key)])
def portal_eg_classify_reevaluate(slug: str, payload: PortalReevaluateInput) -> dict:
    """Reavalia regras novas em lotes sem apagar o histórico nem sobrescrever gravações."""
    return kommo_portal.reevaluate_existing_classifications(
        slug, limit=payload.limit, after_lead_id=payload.after_lead_id
    )


@router.get("/eg/classification/reevaluate/status", dependencies=[Depends(admin_key)])
def portal_eg_classify_reevaluate_status(slug: str) -> dict:
    """Retorna o andamento persistido do job de reavaliação em segundo plano."""
    return kommo_portal.get_reevaluate_job_status(slug)


@router.post("/eg/classification/reevaluate/start", dependencies=[Depends(admin_key)])
def portal_eg_classify_reevaluate_start(slug: str, payload: PortalReevaluateStartInput | None = None) -> dict:
    """Inicia ou retoma em segundo plano no servidor a reavaliação de regras."""
    return kommo_portal.start_reevaluate_job(
        slug,
        resume=(payload.resume if payload else True),
        only_unwritten=(payload.only_unwritten if payload else True),
        force_model_recheck=(payload.force_model_recheck if payload else True),
    )


@router.post("/eg/classification/reevaluate/stop", dependencies=[Depends(admin_key)])
def portal_eg_classify_reevaluate_stop(slug: str) -> dict:
    """Pausa a reavaliação em segundo plano preservando o cursor no banco."""
    return kommo_portal.stop_reevaluate_job(slug)


@router.get("/eg/classification/webhook-queue/status", dependencies=[Depends(admin_key)])
def portal_eg_webhook_queue_status(slug: str) -> dict:
    """Retorna a fila acumulada de webhooks e horário do próximo lote diário (23:59 BRT)."""
    return kommo_portal.get_webhook_queue_status(slug)


@router.post("/eg/classification/webhook-queue/start", dependencies=[Depends(admin_key)])
def portal_eg_webhook_queue_start(slug: str) -> dict:
    """Processa imediatamente em lote (1x com GPU quente) os leads acumulados na fila de webhook."""
    return kommo_portal.start_webhook_batch_job(slug)


@router.post("/eg/classification/webhook-queue/stop", dependencies=[Depends(admin_key)])
def portal_eg_webhook_queue_stop(slug: str) -> dict:
    """Pausa o processamento da fila de webhook preservando os leads pendentes."""
    return kommo_portal.stop_webhook_batch_job(slug)


@router.get("/eg/classification/results", dependencies=[Depends(admin_key)])
def portal_eg_classification_results(
    slug: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: Literal["all", "pending", "gravado", "waiting"] = Query(default="all"),
) -> dict:
    return kommo_portal.classification_results(slug, page, page_size, status_filter=status_filter)


@router.post("/eg/classification/test", dependencies=[Depends(admin_key)])
def portal_eg_classify_test(slug: str, payload: PortalClassifyTestInput) -> dict:
    """Testa a classificação de uma mensagem sob demanda com Laya AI e regras sem alterar o CRM."""
    return kommo_portal.test_classification(slug, payload.text, payload.phone)


@router.post("/eg/webhook", dependencies=[Depends(admin_key)])
def portal_eg_webhook_enable(slug: str, request: Request) -> dict:
    """Registra no Kommo o webhook de mensagem e lead novos apontando para esta API."""
    forwarded_proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("x-forwarded-host", request.headers.get("host", request.url.netloc))
    return kommo_portal.webhook_enable(slug, f"{forwarded_proto}://{host}")


@router.post("/eg/classification/reset", dependencies=[Depends(admin_key)])
def portal_eg_classification_reset(slug: str) -> dict:
    """Limpa o histórico de classificações de teste para permitir início limpo."""
    return kommo_portal.classification_reset(slug)


@router.post("/eg/classification/leads/{lead_id}/apply", dependencies=[Depends(admin_key)])
def portal_eg_classification_apply_lead(slug: str, lead_id: int) -> dict:
    """Aprova e envia as decisões de um lead sugerido diretamente ao Kommo."""
    return kommo_portal.apply_classification(slug, lead_id)


@router.post("/eg/classification/apply-batch", dependencies=[Depends(admin_key)])
def portal_eg_classification_apply_batch(slug: str, payload: PortalBatchInput) -> dict:
    """Aprova e envia as decisões de leads sugeridos em lote para o Kommo."""
    return kommo_portal.apply_classification_batch(slug, payload.limit)


@router.get("/eg/classification/apply-batch/status", dependencies=[Depends(admin_key)])
def portal_eg_classification_apply_batch_status(slug: str) -> dict:
    """Retorna o andamento persistido da gravação em lote no Kommo em segundo plano."""
    return kommo_portal.get_apply_batch_job_status(slug)


@router.post("/eg/classification/apply-batch/start", dependencies=[Depends(admin_key)])
def portal_eg_classification_apply_batch_start(
    slug: str, payload: PortalApplyBatchStartInput | None = None
) -> dict:
    """Inicia ou retoma em segundo plano no servidor a gravação dos leads pendentes no Kommo."""
    return kommo_portal.start_apply_batch_job(
        slug,
        resume=(payload.resume if payload else True),
    )


@router.post("/eg/classification/apply-batch/stop", dependencies=[Depends(admin_key)])
def portal_eg_classification_apply_batch_stop(slug: str) -> dict:
    """Pausa com segurança a gravação em lote no Kommo mantendo o progresso já salvo."""
    return kommo_portal.stop_apply_batch_job(slug)


@router.post("/eg/classification/leads/{lead_id}/clear", dependencies=[Depends(admin_key)])
def portal_eg_classification_clear_lead(slug: str, lead_id: int) -> dict:
    """Limpa os campos personalizados gerenciados em um lead no Kommo CRM e reseta seu registro local."""
    return kommo_portal.clear_lead_fields(slug, lead_id)


@router.post("/eg/classification/clear-batch", dependencies=[Depends(admin_key)])
def portal_eg_classification_clear_batch(slug: str, payload: PortalBatchInput) -> dict:
    """Limpa em lote os campos do Kommo de todos os leads que tiveram campos gravados."""
    return kommo_portal.clear_classification_batch(slug, payload.limit)


class PortalAdsConfigInput(BaseModel):
    google_ads_id: str | None = None
    meta_ads_id: str | None = None
    instagram_id: str | None = None
    ga4_property_id: str | None = None
    search_console_site: str | None = None
    gtm_container: str | None = None


@router.get("/eg/ads-config", dependencies=[Depends(admin_key)])
def portal_eg_get_ads_config(slug: str) -> dict:
    """Obtém as contas cadastradas de Google Ads, Meta Ads, Instagram, GA4, Search Console e GTM."""
    return kommo_portal.get_ads_config(slug)


@router.post("/eg/ads-config", dependencies=[Depends(admin_key)])
def portal_eg_save_ads_config(slug: str, payload: PortalAdsConfigInput) -> dict:
    """Cadastra ou atualiza IDs de mídia paga, Instagram, GA4, Search Console e GTM."""
    return kommo_portal.save_ads_config(
        slug,
        payload.google_ads_id,
        payload.meta_ads_id,
        payload.instagram_id,
        ga4_property_id=payload.ga4_property_id,
        search_console_site=payload.search_console_site,
        gtm_container=payload.gtm_container,
    )


@router.post("/eg/ads-sync", dependencies=[Depends(admin_key)])
def portal_eg_sync_ads(slug: str) -> dict:
    """Enfileira a sincronização imediata das contas de mídia conectadas ao portal."""
    return kommo_portal.sync_ads(slug)


@router.get("/eg/bi-settings", dependencies=[Depends(admin_key)])
def portal_eg_get_bi_settings(slug: str) -> dict:
    """Retorna funis disponíveis, funis ocultos, leituras manuais e última análise de IA."""
    return kommo_portal.get_bi_settings(slug)


@router.put("/eg/bi-settings", dependencies=[Depends(admin_key)])
def portal_eg_save_bi_settings(slug: str, payload: PortalBiSettingsIn) -> dict:
    """Salva configurações de exibição (funis ocultos e leituras do período curadas)."""
    return kommo_portal.save_bi_settings(
        slug,
        hidden_pipeline_ids=payload.hidden_pipeline_ids,
        insights_mode=payload.insights_mode,
        manual_insights=[m.model_dump() for m in payload.manual_insights],
    )


@router.post("/eg/bi-ai-analysis", dependencies=[Depends(admin_key)])
def portal_eg_generate_bi_ai_analysis(slug: str, payload: PortalBiAiAnalysisIn) -> dict:
    """Analisa todos os conjuntos de dados reais do painel com IA e gera relatório + leituras sugeridas."""
    return kommo_portal.generate_bi_ai_analysis(slug, days=payload.days, segment=payload.segment)


class PortalClassificationFeedbackInput(BaseModel):
    field_key: str
    corrected_values: list[str] = Field(default_factory=list)
    is_false_positive: bool = False
    note: str | None = None


@router.get("/eg/classification/field-options", dependencies=[Depends(admin_key)])
def portal_eg_classification_field_options(slug: str) -> dict:
    """Lista os campos e opções reais do Kommo para correção e treino da Laya AI."""
    return kommo_portal.classification_field_options(slug)


@router.post("/eg/classification/leads/{lead_id}/feedback", dependencies=[Depends(admin_key)])
def portal_eg_classification_feedback(
    slug: str,
    lead_id: int,
    payload: PortalClassificationFeedbackInput,
) -> dict:
    """Salva correção humana sobre classificação da Laya AI para dataset de fine-tuning RLCD."""
    return kommo_portal.submit_classification_feedback(
        slug,
        lead_id,
        payload.field_key,
        payload.corrected_values,
        payload.is_false_positive,
        payload.note,
    )


@router.get("/eg/classification/feedback/export", dependencies=[Depends(admin_key)])
def portal_eg_export_feedback(slug: str) -> PlainTextResponse:
    """Exporta o dataset de correções humanas em JSONL pronto para treino da Laya AI."""
    jsonl = kommo_portal.export_classification_feedback_jsonl(slug)
    return PlainTextResponse(
        content=jsonl,
        media_type="application/x-ndjson; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="laya-feedback-{slug}.jsonl"'},
    )


class PortalBenchmarkInput(BaseModel):
    limit: int = Field(default=15, ge=1, le=30)


class PortalVegaEngineInput(BaseModel):
    engine: Literal["primary", "vega"]


@router.get("/eg/classification/vega/status", dependencies=[Depends(admin_key)])
def portal_eg_vega_status(slug: str, ping: bool = Query(default=False)) -> dict:
    """Status do motor Laya-Vega, progresso de feedbacks por campo e política S3 ativa.

    Por padrão (`ping=False`), não acorda a GPU do Modal — apenas lê configuração local
    e feedbacks no Postgres. Passe `ping=true` para testar/acordar a GPU sob demanda.
    """
    return kommo_portal.get_vega_calibration_status(slug, ping=ping)


@router.post("/eg/classification/vega/engine", dependencies=[Depends(admin_key)])
def portal_eg_vega_set_engine(slug: str, payload: PortalVegaEngineInput) -> dict:
    """Alterna o motor ativo entre Laya Atual ('primary') e Modal GPU ('vega')."""
    return kommo_portal.set_decision_engine_mode(slug, payload.engine)


@router.post("/eg/classification/vega/calibrate", dependencies=[Depends(admin_key)])
def portal_eg_vega_calibrate(slug: str) -> dict:
    """Dispara treino das heads e calibração conformal (POST /v1/fit) no laya-vega."""
    return kommo_portal.trigger_vega_calibration(slug)


@router.post("/eg/classification/vega/benchmark", dependencies=[Depends(admin_key)])
def portal_eg_vega_benchmark(slug: str, payload: PortalBenchmarkInput) -> dict:
    """Executa benchmark shadow A/B (Laya Atual vs laya-vega Candidato) sem alterar o CRM."""
    return kommo_portal.benchmark_vega_shadow(slug, payload.limit)


class PortalTriangulationWonItem(BaseModel):
    lead_id: int
    codigo_pedido: str | None = None
    valor: float = Field(..., ge=0)


class PortalTriangulationWonInput(BaseModel):
    items: list[PortalTriangulationWonItem] = Field(..., min_length=1, max_length=50)


@router.post("/eg/triangulation/apply-won", dependencies=[Depends(admin_key)])
def portal_eg_triangulation_apply_won(slug: str, payload: PortalTriangulationWonInput) -> dict:
    """Confirma pedidos Nomus conciliados movendo os leads no Kommo para Venda Ganha (142) com valor real."""
    return kommo_portal.apply_triangulation_won(slug, [item.model_dump() for item in payload.items])


@router.get("/eg/internal-contacts", dependencies=[Depends(admin_key)])
def portal_eg_list_custom_internal_contacts(slug: str) -> list[dict]:
    """Lista contatos internos cadastrados manualmente para a organização."""
    return kommo_portal.list_custom_internal_contacts(slug)


@router.post("/eg/internal-contacts", dependencies=[Depends(admin_key)])
def portal_eg_add_custom_internal_contact(slug: str, body: CustomInternalContactIn) -> dict:
    """Cadastra um novo contato interno para exclusão e tagueamento."""
    return kommo_portal.add_custom_internal_contact(slug, body.name, body.phone)


@router.delete("/eg/internal-contacts/{contact_id}", dependencies=[Depends(admin_key)])
def portal_eg_delete_custom_internal_contact(slug: str, contact_id: str) -> dict:
    """Remove um contato interno customizado."""
    kommo_portal.delete_custom_internal_contact(slug, contact_id)
    return {"deleted": True}


@router.post("/eg/internal-contacts/scan", dependencies=[Depends(admin_key)])
def portal_eg_scan_internal_contacts(slug: str, body: InternalContactsScanIn | None = None) -> dict:
    """Varre contatos e leads no Kommo cruzando com os números internos da Univet e extras."""
    extras = [c.dict() for c in body.extra_contacts] if body and body.extra_contacts else None
    return kommo_portal.scan_internal_contacts(slug, extra_contacts=extras)


@router.post("/eg/internal-contacts/apply-tags", dependencies=[Depends(admin_key)])
def portal_eg_apply_internal_tags(slug: str, body: InternalTagsApplyIn | None = None) -> dict:
    """Aplica a tag UNIVET_INTERNO nos contatos e leads internos encontrados no Kommo."""
    cids = body.contact_ids if body else None
    extras = [c.dict() for c in body.extra_contacts] if body and body.extra_contacts else None
    return kommo_portal.apply_internal_tags(slug, contact_ids=cids, extra_contacts=extras)



