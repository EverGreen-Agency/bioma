"""Contratos do painel de dados reais e da deduplicação do Kommo."""

from datetime import datetime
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


class NomusAnalyticsSummary(BaseModel):
    configured: bool = True
    faturamento_total: float = 0.0
    pedidos_count: int = 0
    ticket_medio: float = 0.0
    representantes_count: int = 0
    reps: list[NomusRepSales] = []
    top_products: list[NomusTopProduct] = []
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
    spend: float = 0.0
    impressions: int = 0
    clicks: int = 0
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
    posted_at: datetime | None = None
    reach: int = 0
    views: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    saved: int = 0


class InstagramOrganicSummary(BaseModel):
    posts_count: int = 0
    reach: int = 0
    views: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    saved: int = 0
    engagement_total: int = 0
    top_posts: list[InstagramPostItem] = []


class MediaAnalyticsSummary(BaseModel):
    sources: list[MediaSourceStatus] = []
    google_ads: MediaChannelTotals = Field(default_factory=MediaChannelTotals)
    meta_ads: MediaChannelTotals = Field(default_factory=MediaChannelTotals)
    total_spend: float = 0.0
    total_impressions: int = 0
    total_clicks: int = 0
    total_leads: int = 0
    campaigns: list[MediaCampaignItem] = []
    instagram: InstagramOrganicSummary = Field(default_factory=InstagramOrganicSummary)


class KommoDashboard(BaseModel):
    period_days: int
    totals: KommoDashboardTotals
    pipelines: list[KommoPipelineSummary]
    timeline: list[KommoTimelineBucket]
    dimensions: list[KommoDimension]
    quality: list[KommoFieldQuality]
    loss_reasons: list[KommoRankedItem]
    campaigns: list[KommoRankedItem]
    stale_after_days: int = 7
    reps: list[KommoRepSummary] = []
    nomus: NomusAnalyticsSummary | None = None
    media: MediaAnalyticsSummary | None = None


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

