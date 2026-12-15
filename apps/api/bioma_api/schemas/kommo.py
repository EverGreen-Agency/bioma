"""Contratos do painel de dados reais e da deduplicação do Kommo."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class KommoRankedItem(BaseModel):
    label: str
    count: int
    share: float


class KommoDashboardTotals(BaseModel):
    leads_all_time: int
    leads: int
    leads_previous: int | None
    open: int
    won: int
    lost: int
    won_value: float
    open_value: float
    with_visit: int
    last_lead_at: int | None
    last_activity_at: int | None
    stale_open: int = 0
    without_rep: int = 0
    excluded_internal: int = 0
    avg_cycle_days: float | None = None
    post_sale_contacts: int = 0
    commercial_leads: int = 0


class KommoUfCount(BaseModel):
    label: str
    count: int


class KommoRepSummary(BaseModel):
    label: str
    leads: int
    open: int
    won: int
    lost: int
    stale_open: int
    won_value: float
    ufs: list[KommoUfCount]


class KommoPipelineStage(BaseModel):
    id: int
    name: str
    kind: str
    count: int


class KommoPipelineSummary(BaseModel):
    id: int
    name: str
    leads: int
    stages: list[KommoPipelineStage]


class KommoTimelineBucket(BaseModel):
    label: str
    range_label: str
    leads: int
    start_ts: int | None = None
    end_ts: int | None = None
    orders: int = 0
    revenue: float = 0.0
    conciliated_revenue: float = 0.0
    direct_revenue: float = 0.0
    spend: float = 0.0
    google_spend: float = 0.0
    meta_spend: float = 0.0


class MonthlyEvolutionBucket(BaseModel):
    key: str
    label: str
    short_label: str
    days_count: int = 0
    is_partial: bool = False
    spend: float = 0.0
    google_spend: float = 0.0
    meta_spend: float = 0.0
    impressions: int = 0
    clicks: int = 0
    ads_leads: int = 0
    cpl: float | None = None
    crm_contacts: int = 0
    crm_commercial_leads: int = 0
    crm_post_sale: int = 0
    nomus_orders: int = 0
    nomus_revenue: float = 0.0
    conciliated_orders: int = 0
    note: str | None = None


class WeeklyMediaTimelineBucket(BaseModel):
    key: str
    label: str
    range_label: str
    is_eg_operation: bool = True
    is_eg_start_week: bool = False
    is_learning_phase: bool = False
    spend: float = 0.0
    google_spend: float = 0.0
    meta_spend: float = 0.0
    leads_gen_spend: float = 0.0
    reach_eg_spend: float = 0.0
    legacy_spend: float = 0.0
    clicks: int = 0
    impressions: int = 0
    ads_leads: int = 0
    cpl: float | None = None
    crm_commercial_leads: int = 0
    nomus_orders: int = 0
    nomus_revenue: float = 0.0


class KommoDimension(BaseModel):
    key: str
    label: str
    filled: int
    total: int
    items: list[KommoRankedItem]


class KommoFieldQuality(BaseModel):
    key: str
    label: str
    filled: int
    total: int


class NomusRepSales(BaseModel):
    label: str
    territorio: str | None = None
    faturamento: float
    pedidos: int
    share: float
    conciliated_pedidos: int = 0
    conciliated_faturamento: float = 0.0
    direct_pedidos: int = 0


class NomusTopProduct(BaseModel):
    label: str
    quantidade: int
    valor_estimado: float


class NomusAuditedOrder(BaseModel):
    codigo_pedido: str
    data_emissao: str
    valor: float
    cliente_nome: str
    cliente_uf: str
    vendedor_nome: str
    territorio: str
    lead_id: int | None = None
    lead_status_id: int | None = None
    lead_price: float | None = None
    origem_canal: str = "Venda Direta / Representante"
    status_triangulacao: str = "conciliado"  # "conciliado" | "direto_erp"
    produtos: list[str] = []
    match_method: str | None = None


class NomusTriangulationStats(BaseModel):
    conciliated_orders_count: int = 0
    conciliated_revenue: float = 0.0
    direct_orders_count: int = 0
    direct_revenue: float = 0.0
    conciliated_pct: float = 0.0
    marketing_attributed_revenue: float = 0.0


class NomusStateSales(BaseModel):
    orders: int = 0
    revenue: float = 0.0


class NomusVendorSales(BaseModel):
    orders: int = 0
    revenue: float = 0.0


class NomusAnalyticsSummary(BaseModel):
    configured: bool = True
    faturamento_total: float = 0.0
    pedidos_count: int = 0
    ticket_medio: float = 0.0
    previous_faturamento_total: float | None = None
    previous_pedidos_count: int | None = None
    representantes_count: int = 0
    reps: list[NomusRepSales] = []
    top_products: list[NomusTopProduct] = []
    orders_by_uf: dict[str, NomusStateSales] = {}
    orders_by_vendor: dict[str, NomusVendorSales] = {}
    triangulation: NomusTriangulationStats | None = None
    audited_orders: list[NomusAuditedOrder] = []


class MediaSourceStatus(BaseModel):
    provider: str
    connected: bool = False
    status: str = "disconnected"
    account_id: str | None = None
    last_synced_at: datetime | None = None
    last_error: str | None = None


class MediaChannelTotals(BaseModel):
    spend: float = 0.0
    impressions: int = 0
    clicks: int = 0
    leads: int = 0
    conversions: int = 0
    revenue: float = 0.0
    ctr: float = 0.0
    cpl: float | None = None


class MediaCampaignItem(BaseModel):
    platform: str
    campaign_id: str
    campaign_name: str
    status: str | None = None
    started_at: str | None = None
    strategy_group: str = "leads"
    phase_tag: str | None = None
    spend: float = 0.0
    impressions: int = 0
    clicks: int = 0
    leads: int = 0
    conversions: int = 0
    revenue: float = 0.0
    ctr: float = 0.0
    cpl: float | None = None
    crm_leads: int = 0
    crm_orders: int = 0
    crm_revenue: float = 0.0


class MediaCreativeItem(BaseModel):
    platform: str
    ad_id: str
    ad_name: str
    campaign_id: str | None = None
    campaign_name: str | None = None
    format: str = "imagem"
    status: str | None = None
    headline: str | None = None
    body: str | None = None
    thumbnail_url: str | None = None
    impressions: int = 0
    clicks: int = 0
    spend: float = 0.0
    leads: int = 0
    conversions: int = 0
    revenue: float = 0.0
    ctr: float = 0.0
    cpl: float | None = None


class InstagramPostItem(BaseModel):
    ig_media_id: str
    permalink: str | None = None
    media_type: str
    caption: str | None = None
    media_url: str | None = None
    thumbnail_url: str | None = None
    posted_at: datetime | None = None
    reach: int = 0
    views: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    saved: int = 0


class InstagramReachPoint(BaseModel):
    date: str
    reach: int = 0
    caption: str | None = None
    media_type: str | None = None


class InstagramOrganicSummary(BaseModel):
    username: str | None = None
    followers_count: int | None = None
    profile_views: int | None = None
    website_clicks: int | None = None
    posts_count: int = 0
    reach: int = 0
    views: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    saved: int = 0
    engagement_total: int = 0
    reach_series: list[int] = []
    post_timeline: list[InstagramReachPoint] = []
    top_posts: list[InstagramPostItem] = []


class Ga4SourceItem(BaseModel):
    source: str
    medium: str
    campaign: str | None = None
    sessions: int = 0
    total_users: int = 0
    engagement_rate: float = 0.0
    key_events: int = 0


class Ga4LandingPageItem(BaseModel):
    landing_page: str
    sessions: int = 0
    engagement_rate: float = 0.0
    key_events: int = 0


class Ga4Summary(BaseModel):
    sessions: int = 0
    total_users: int = 0
    new_users: int = 0
    engaged_sessions: int = 0
    engagement_rate: float = 0.0
    key_events: int = 0
    top_sources: list[Ga4SourceItem] = []
    top_landing_pages: list[Ga4LandingPageItem] = []


class GscQueryItem(BaseModel):
    query: str
    clicks: int = 0
    impressions: int = 0
    ctr: float = 0.0
    position: float = 0.0


class GscPageItem(BaseModel):
    page: str
    clicks: int = 0
    impressions: int = 0
    ctr: float = 0.0
    position: float = 0.0


class SearchConsoleSummary(BaseModel):
    clicks: int = 0
    impressions: int = 0
    ctr: float = 0.0
    avg_position: float | None = None
    top_queries: list[GscQueryItem] = []
    top_pages: list[GscPageItem] = []


class AdsGeoBreakdownItem(BaseModel):
    uf: str
    label: str
    spend: float = 0.0
    google_spend: float = 0.0
    meta_spend: float = 0.0
    impressions: int = 0
    clicks: int = 0
    leads: int = 0
    cpl: float | None = None


class AdsDemographicBucket(BaseModel):
    key: str
    label: str
    spend: float = 0.0
    impressions: int = 0
    clicks: int = 0
    leads: int = 0
    share: float = 0.0


class AdsDemographicsSummary(BaseModel):
    by_gender: list[AdsDemographicBucket] = []
    by_age: list[AdsDemographicBucket] = []


class MediaAnalyticsSummary(BaseModel):
    sources: list[MediaSourceStatus] = []
    google_ads: MediaChannelTotals = Field(default_factory=MediaChannelTotals)
    meta_ads: MediaChannelTotals = Field(default_factory=MediaChannelTotals)
    total_spend: float = 0.0
    previous_spend: float | None = None
    total_impressions: int = 0
    total_clicks: int = 0
    total_leads: int = 0
    campaigns: list[MediaCampaignItem] = []
    creatives: list[MediaCreativeItem] = []
    geo_breakdown: list[AdsGeoBreakdownItem] = []
    demographics: AdsDemographicsSummary = Field(default_factory=AdsDemographicsSummary)
    instagram: InstagramOrganicSummary = Field(default_factory=InstagramOrganicSummary)
    ga4: Ga4Summary | None = None
    search_console: SearchConsoleSummary | None = None


class AcquisitionChannelItem(BaseModel):
    id: str
    label: str
    group: str
    leads: int = 0
    orders: int = 0
    revenue: float = 0.0
    spend: float = 0.0
    cac: float | None = None
    roas: float | None = None
    conv_rate: float | None = None
    revenue_share: float = 0.0


class DashboardInsightItem(BaseModel):
    id: str
    tone: str
    title: str
    body: str
    metric: str
    metric_label: str


class SiteClarityTotals(BaseModel):
    sessions: int = 0
    scroll_depth: float | None = None
    engagement_active: float | None = None
    rage_clicks_pct: float | None = None
    dead_clicks_pct: float | None = None
    quickback_pct: float | None = None
    whatsapp_clicks: int = 0
    leads: int = 0


class SiteClarityPageItem(BaseModel):
    path: str
    sessions: int = 0
    scroll_depth: float | None = None
    engagement_active: float | None = None
    rage_clicks_pct: float | None = None
    dead_clicks_pct: float | None = None
    quickback_pct: float | None = None
    whatsapp_clicks: int = 0
    leads: int = 0


class SiteClarityChannelItem(BaseModel):
    channel: str
    sessions: int = 0


class SiteClarityDeviceItem(BaseModel):
    device: str
    sessions: int = 0
    scroll_depth: float | None = None
    engagement_active: float | None = None
    quickback_pct: float | None = None


class SiteClarityGeoItem(BaseModel):
    platform: str
    sessions: int = 0
    whatsapp_clicks: int = 0
    leads: int = 0


class SiteClarityOpportunityItem(BaseModel):
    path: str = "/"
    kind: str = ""
    text: str = ""


class SiteClaritySummary(BaseModel):
    configured: bool = False
    captured_days: int = 0
    first_capture: str | None = None
    last_capture: str | None = None
    clarity_url: str | None = None
    totals: SiteClarityTotals = Field(default_factory=SiteClarityTotals)
    pages: list[SiteClarityPageItem] = []
    channels: list[SiteClarityChannelItem] = []
    devices: list[SiteClarityDeviceItem] = []
    geo: list[SiteClarityGeoItem] = []
    opportunities: list[SiteClarityOpportunityItem] = []


class KommoDashboard(BaseModel):
    period_days: int
    since_date: str | None = None
    eg_milestone_date: str = "2026-09-28"
    segment: str = "todos"
    totals: KommoDashboardTotals
    pipelines: list[KommoPipelineSummary]
    timeline: list[KommoTimelineBucket]
    monthly_evolution: list[MonthlyEvolutionBucket] = []
    media_weekly_timeline: list[WeeklyMediaTimelineBucket] = []
    dimensions: list[KommoDimension]
    quality: list[KommoFieldQuality]
    loss_reasons: list[KommoRankedItem]
    campaigns: list[KommoRankedItem]
    stale_after_days: int = 7
    reps: list[KommoRepSummary] = []
    nomus: NomusAnalyticsSummary | None = None
    media: MediaAnalyticsSummary | None = None
    site_clarity: SiteClaritySummary | None = None
    channels: list[AcquisitionChannelItem] = []
    insights: list[DashboardInsightItem] = []
    # Toque usado para ligar lead -> campanha: "first_touch" (quem trouxe) ou "last_touch".
    attribution_model: str = "first_touch"


class KommoDashboardResponse(BaseModel):
    """`dashboard` é nulo enquanto a conta nunca foi sincronizada (ou não está conectada)."""

    configured: bool
    subdomain: str | None
    fetched_at: datetime | None
    dashboard: KommoDashboard | None


class KommoDedupRunSummary(BaseModel):
    id: UUID
    subdomain: str
    contacts_scanned: int
    clusters_count: int
    duplicates_count: int
    leads_to_reassign: int
    created_at: datetime
    requested_by_name: str | None = None


class KommoDedupContact(BaseModel):
    id: int
    name: str | None
    created_at: int | None
    leads_count: int


class KommoDedupCluster(BaseModel):
    cluster_id: str
    match_kind: str
    match_reason: str
    master_contact_id: int
    master_name: str
    duplicate_contacts: list[KommoDedupContact]
    leads_to_reassign: int


class KommoDedupRunDetail(BaseModel):
    run: KommoDedupRunSummary
    match_breakdown: list[KommoRankedItem]
    total_clusters: int
    page: int
    page_size: int
    clusters: list[KommoDedupCluster]


class CustomInternalContactIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    phone: str = Field(..., min_length=6, max_length=40)


class CustomInternalContactOut(BaseModel):
    id: str
    name: str
    phone: str
    created_at: str | None = None


class InternalContactsScanIn(BaseModel):
    extra_contacts: list[CustomInternalContactIn] | None = None


class InternalTagsApplyIn(BaseModel):
    contact_ids: list[int] | None = None
    extra_contacts: list[CustomInternalContactIn] | None = None


class ManualInsightItem(BaseModel):
    id: str | None = None
    tone: Literal["oportunidade", "risco", "destaque"] = "destaque"
    title: str = Field(..., min_length=1, max_length=120)
    body: str = Field(..., min_length=1, max_length=500)
    metric: str = Field(default="", max_length=40)
    metric_label: str = Field(default="", max_length=80)
    enabled: bool = True


class PortalBiSettingsIn(BaseModel):
    hidden_pipeline_ids: list[int] = Field(default_factory=list)
    insights_mode: Literal["hybrid", "manual_only", "auto_only"] = "hybrid"
    manual_insights: list[ManualInsightItem] = Field(default_factory=list)


class PortalBiAiAnalysisIn(BaseModel):
    days: int = 0
    segment: str = "todos"

