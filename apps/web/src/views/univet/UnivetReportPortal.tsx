import { useCallback, useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowUpRight,
  Bot,
  Calendar,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Cpu,
  Download,
  Eye,
  Globe,
  Instagram,
  Layers,
  LayoutList,
  MapPin,
  Presentation,
  Radar,
  Search,
  ShieldCheck,
  Sparkles,
  Target,
  TrendingUp,
} from "lucide-react";
import type { KommoDashboard, MediaCampaignItem } from "../../lib/api";
import { isBiomaUser, isEgAuthorized, portalApi } from "../../lib/portalApi";
import { useCurrentUser } from "../../hooks/api/auth";
import { PeriodSegmented, formatDateTime } from "../../components/KommoRealDashboard";
import { UnivetPortalChrome } from "./UnivetRealPortal";
import { BrazilMap } from "./UnivetCharts";
import "./univet-portal.css";

const SLUG = "univet";

type ViewMode = "slides" | "continuous";

interface SlideMeta {
  id: string;
  number: number;
  shortTitle: string;
  kicker: string;
  title: string;
  subtitle: string;
}

const REPORT_SLIDES: SlideMeta[] = [
  {
    id: "resumo",
    number: 1,
    shortTitle: "Resumo",
    kicker: "01 · Visão Executiva",
    title: "Resultados Consolidados",
    subtitle: "Faturamento real do Nomus ERP, volume comercial no Kommo CRM e retorno sobre a mídia paga.",
  },
  {
    id: "midia",
    number: 2,
    shortTitle: "Mídia Paga",
    kicker: "02 · Aquisição & Marca",
    title: "Onde o Investimento Gera Demanda",
    subtitle: "Separação clara entre campanhas de geração de leads (conversão) e campanhas de presença, marca e seguidores.",
  },
  {
    id: "digital",
    number: 3,
    shortTitle: "Site & Instagram",
    kicker: "03 · Presença Digital",
    title: "Site que Converte, Instagram & SEO/GEO",
    subtitle: "Cliques de WhatsApp rastreados por página, alcance orgânico no Instagram e base inicial de indexação no Google.",
  },
  {
    id: "crm",
    number: 4,
    shortTitle: "CRM & IA",
    kicker: "04 · Inteligência Comercial",
    title: "Funil Pós-Limpeza & Perfil de Demanda",
    subtitle: "Leitura real do que o mercado procura e o potencial mapeado na base de repescagem para o pré-CIOSP.",
  },
  {
    id: "nomus",
    number: 5,
    shortTitle: "Faturamento",
    kicker: "05 · Receita & Território",
    title: "Mapa do Brasil, Produtos & Canais",
    subtitle: "Distribuição geográfica e mix de receita direto do Nomus ERP — a fonte da verdade de faturamento.",
  },
  {
    id: "bastidores",
    number: 6,
    shortTitle: "Bastidores",
    kicker: "06 · O Trabalho Invisível",
    title: "A Máquina Construída nos Bastidores",
    subtitle: "Infraestrutura de dados, automação comercial com IA e SEO que sustentam o crescimento da Univet.",
  },
  {
    id: "proximos-passos",
    number: 7,
    shortTitle: "Plano 2027",
    kicker: "07 · Recesso & Aceleração",
    title: "Dezembro, Recesso Blindado & Pré-CIOSP",
    subtitle: "Operação contínua no fim de ano e frentes prioritárias para acelerar vendas e audiência em janeiro.",
  },
];

const PERIOD_LABEL: Record<number, string> = {
  30: "Últimos 30 dias",
  90: "Últimos 90 dias",
  180: "Últimos 6 meses",
  0: "Retrospectiva acumulada (todo o histórico)",
};

const AWARENESS_CAMPAIGN_RE =
  /tabuse|hirata|cercamento|renato|visita no perfil|ig growth|seguidor|awareness|alcance|post do instagram|traffic/i;

function isAwarenessCampaign(c: MediaCampaignItem): boolean {
  if (AWARENESS_CAMPAIGN_RE.test(c.campaign_name)) return true;
  return c.leads === 0 && c.spend > 0;
}

function awarenessObjectiveLabel(name: string): string {
  if (/seguidor|ig growth|visita no perfil/i.test(name)) return "Crescimento de seguidores";
  if (/cercamento/i.test(name)) return "Remarketing / Lembrança";
  return "Marca & Alcance";
}

function fmtBRL(value: number): string {
  return value.toLocaleString("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 });
}

function fmtBRL2(value: number): string {
  return value.toLocaleString("pt-BR", { style: "currency", currency: "BRL", minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function fmtCompactBRL(value: number): string {
  if (value >= 1_000_000) return `R$ ${(value / 1_000_000).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} mi`;
  if (value >= 1_000) return `R$ ${(value / 1_000).toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} mil`;
  return fmtBRL(value);
}

function fmtInt(value: number): string {
  return Math.round(value).toLocaleString("pt-BR");
}

function fmtPct(ratio: number, digits = 1): string {
  return `${(ratio * 100).toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits })}%`;
}

function platformLabel(platform: string): string {
  return platform.toLowerCase().includes("google") ? "Google Ads" : "Meta Ads";
}

function cleanCaption(raw: string | null | undefined): string {
  if (!raw) return "Publicação no Instagram";
  const single = raw.replace(/\s+/g, " ").trim();
  return single.length > 78 ? `${single.slice(0, 77)}…` : single;
}

function getDimension(data: KommoDashboard, key: string) {
  const dim = (data.dimensions ?? []).find((d) => d.key === key);
  if (!dim) return { filled: 0, total: 0, items: [] as { label: string; count: number }[] };
  // Proteção de curadoria: oculta o segmento legado "Beauty" na visão executiva
  const filtered = dim.items
    .filter((item) => item.label && item.label.trim().toLowerCase() !== "beauty")
    .sort((a, b) => b.count - a.count);
  const filled = filtered.reduce((acc, item) => acc + item.count, 0);
  return { filled, total: dim.total, items: filtered };
}

interface AlignmentItem {
  id: string;
  label: string;
  owner: string;
  status: "done" | "in_progress" | "pending";
  note: string;
}

const ALIGNMENT_CHECKLIST: AlignmentItem[] = [
  {
    id: "seo-pages",
    label: "Páginas de especialidades, produtos e arquitetura SEO/GEO no site",
    owner: "EverGreen",
    status: "done",
    note: "Publicado no ar com sitemap dinâmico e llms.txt.",
  },
  {
    id: "ig-growth",
    label: "Campanha dedicada de crescimento de seguidores no Instagram",
    owner: "Gustavo",
    status: "done",
    note: "Ativa (05 | TRAFFIC | IG GROWTH | BR) gerando cliques iniciais.",
  },
  {
    id: "maia-followup",
    label: "Regra da IA Maia: follow-up 15m + 15m → Primeiro atendimento",
    owner: "EverGreen",
    status: "done",
    note: "Configurada no Kommo para não deixar leads parados na etapa da IA.",
  },
  {
    id: "recesso",
    label: "Automação de recesso (22/12–05/01) + contato de emergência",
    owner: "EverGreen + Mayara",
    status: "done",
    note: "Fluxo estruturado com aviso de recesso, catálogo de preços e telefone de emergência.",
  },
  {
    id: "budget-dec",
    label: "Aumento de verba de dezembro rumo à meta de R$ 10 mil",
    owner: "Gustavo",
    status: "done",
    note: "Orçamentos elevados para absorver a sobra de novembro; acompanhar ritmo diário.",
  },
  {
    id: "optics-backlink",
    label: "Alinhar backlink/menção no site da Optics com o Gabriel",
    owner: "EverGreen + Mayara",
    status: "in_progress",
    note: "Ação de SEO off-page em aberto para acelerar indexação orgânica.",
  },
  {
    id: "estudos-fotos",
    label: "Estudos científicos para blog/especialidades + fotos de congressos/feiras",
    owner: "Mayara + EverGreen",
    status: "in_progress",
    note: "Enriquecer capas do blog e artigos técnicos para o pré-CIOSP.",
  },
  {
    id: "kommo-media",
    label: "Retorno suporte Kommo (envio de imagens/vídeos pelo agente IA)",
    owner: "EverGreen",
    status: "in_progress",
    note: "Hoje a Maia envia PDF normalmente; acompanhamento de imagens abertas em andamento.",
  },
];

export function UnivetReportPortal() {
  const { data: user } = useCurrentUser({ enabled: isBiomaUser() });
  const [authorized] = useState(() => isEgAuthorized());
  const canSeeEg = Boolean(user?.id || authorized);

  // Padrão definido no planejamento: retrospectiva acumulada (0 = todo histórico)
  const [days, setDays] = useState<number>(0);
  const [viewMode, setViewMode] = useState<ViewMode>("slides");
  const [currentSlide, setCurrentSlide] = useState<number>(0);
  const [showAlignment, setShowAlignment] = useState<boolean>(false);
  const [selectedUf, setSelectedUf] = useState<string | null>(null);

  const mainQuery = useQuery({
    queryKey: ["portal-dashboard", SLUG, days, "todos"],
    queryFn: () => portalApi.dashboard(SLUG, days, "todos"),
  });

  // Query leve paralela de 30d para o comparativo recente no Slide 1 e pacing no Alinhamento
  const recentQuery = useQuery({
    queryKey: ["portal-dashboard", SLUG, 30, "todos"],
    queryFn: () => portalApi.dashboard(SLUG, 30, "todos"),
  });

  const data = mainQuery.data?.dashboard ?? null;
  const recent = recentQuery.data?.dashboard ?? null;
  const fetchedAt = mainQuery.data?.fetched_at ?? null;

  const totalSlides = REPORT_SLIDES.length + (canSeeEg && showAlignment ? 1 : 0);

  useEffect(() => {
    if (currentSlide >= totalSlides) {
      setCurrentSlide(Math.max(0, totalSlides - 1));
    }
  }, [currentSlide, totalSlides]);

  const handlePrev = useCallback(() => {
    setCurrentSlide((prev) => Math.max(0, prev - 1));
  }, []);

  const handleNext = useCallback(() => {
    setCurrentSlide((prev) => Math.min(totalSlides - 1, prev + 1));
  }, [totalSlides]);

  useEffect(() => {
    if (viewMode !== "slides") return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement) return;
      if (event.key === "ArrowRight" || event.key === "PageDown" || event.key === " ") {
        event.preventDefault();
        handleNext();
      } else if (event.key === "ArrowLeft" || event.key === "PageUp") {
        event.preventDefault();
        handlePrev();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [viewMode, handleNext, handlePrev]);

  const derived = useMemo(() => {
    if (!data) return null;

    const nomus = data.nomus;
    const tri = nomus?.triangulation ?? null;
    const media = data.media;
    const campaigns = media?.campaigns ?? [];
    const conversionCampaigns = campaigns
      .filter((c) => !isAwarenessCampaign(c))
      .sort((a, b) => b.leads - a.leads || b.spend - a.spend);
    const awarenessCampaigns = campaigns
      .filter((c) => isAwarenessCampaign(c))
      .sort((a, b) => b.spend - a.spend);

    // Funil pós-limpeza (oculta etapas com 0 leads na visão diretoria)
    const primaryPipeline = data.pipelines?.[0] ?? null;
    const activeStages = (primaryPipeline?.stages ?? []).filter((s) => s.count > 0);
    const maxStageCount = Math.max(1, ...activeStages.map((s) => s.count));
    const repescagemCount =
      activeStages.find((s) => /repescagem/i.test(s.name))?.count ?? 0;
    const posVendaCount =
      activeStages.find((s) => /p[oó]s-?venda/i.test(s.name))?.count ?? 0;
    const incomingCount =
      activeStages.find((s) => /incoming|entrada/i.test(s.name))?.count ?? 0;

    // Classificações curadas (sem Beauty)
    const produtoDim = getDimension(data, "produto");
    const solicitacaoDim = getDimension(data, "solicitacao");
    const atendimentoDim = getDimension(data, "tipo_atendimento");

    // Geografia exclusivamente do Nomus ERP (fonte da verdade — evita outlier PA do CRM)
    const ufEntries = Object.entries(nomus?.orders_by_uf ?? {})
      .filter(([uf, stats]) => uf && uf !== "EX" && stats.revenue > 0)
      .sort((a, b) => b[1].revenue - a[1].revenue);
    const ufRevenueMap = new Map<string, number>(
      ufEntries.map(([uf, stats]) => [uf.toUpperCase(), stats.revenue]),
    );
    const ufStatsMap = new Map<string, { orders: number; revenue: number }>(
      ufEntries.map(([uf, stats]) => [uf.toUpperCase(), stats]),
    );

    const topProducts = [...(nomus?.top_products ?? [])]
      .sort((a, b) => b.valor_estimado - a.valor_estimado)
      .slice(0, 6);

    const vendorEntries = Object.entries(nomus?.orders_by_vendor ?? {})
      .sort((a, b) => b[1].revenue - a[1].revenue)
      .slice(0, 7);

    // Diagnósticos ao vivo para a camada interna "Alinhamento 10/12"
    const rawSegment = (data.dimensions ?? []).find((d) => d.key === "segmento");
    const beautyCount =
      rawSegment?.items.find((i) => i.label.trim().toLowerCase() === "beauty")?.count ?? 0;
    const rawUf = (data.dimensions ?? []).find((d) => d.key === "uf");
    const crmPaCount =
      rawUf?.items.find((i) => i.label.trim().toUpperCase() === "PA")?.count ?? 0;
    const nomusPaOrders = nomus?.orders_by_uf?.["PA"]?.orders ?? 0;
    const claritySessions = data.site_clarity?.totals?.sessions ?? 0;
    const clarityWaClicks = data.site_clarity?.totals?.whatsapp_clicks ?? 0;
    const clarityLeads = data.site_clarity?.totals?.leads ?? 0;
    const igGrowthCampaign = (recent?.media?.campaigns ?? campaigns).find((c) =>
      /ig growth|seguidor/i.test(c.campaign_name),
    );

    return {
      nomus,
      tri,
      media,
      conversionCampaigns,
      awarenessCampaigns,
      activeStages,
      maxStageCount,
      repescagemCount,
      posVendaCount,
      incomingCount,
      produtoDim,
      solicitacaoDim,
      atendimentoDim,
      ufEntries,
      ufRevenueMap,
      ufStatsMap,
      topProducts,
      vendorEntries,
      beautyCount,
      crmPaCount,
      nomusPaOrders,
      claritySessions,
      clarityWaClicks,
      clarityLeads,
      igGrowthCampaign,
    };
  }, [data, recent]);

  const actions = (
    <>
      <PeriodSegmented value={days} onChange={setDays} />
      <div className="uvSegmented" role="group" aria-label="Modo de exibição do relatório">
        <button
          type="button"
          className="uvSegmentedBtn"
          aria-pressed={viewMode === "slides"}
          onClick={() => setViewMode("slides")}
          title="Apresentar 1 slide por tela (use as setas do teclado)"
        >
          <Presentation size={13} />
          <span>Slides</span>
        </button>
        <button
          type="button"
          className="uvSegmentedBtn"
          aria-pressed={viewMode === "continuous"}
          onClick={() => setViewMode("continuous")}
          title="Ver todos os slides em rolagem contínua"
        >
          <LayoutList size={13} />
          <span>Contínuo</span>
        </button>
      </div>
      {canSeeEg && (
        <button
          type="button"
          className={`uvReportAlignToggle${showAlignment ? " is-active" : ""}`}
          aria-pressed={showAlignment}
          onClick={() => {
            const next = !showAlignment;
            setShowAlignment(next);
            if (next && viewMode === "slides") {
              setCurrentSlide(REPORT_SLIDES.length);
            }
          }}
          title="Exibir ou ocultar notas internas de alinhamento de 10/12 (nunca entra no PDF)"
        >
          <ShieldCheck size={13} />
          <span>Alinhamento 10/12</span>
        </button>
      )}
      <button
        type="button"
        className="uvBtnSecondary"
        onClick={() => window.print()}
        title="Exportar os 7 slides da Diretoria em PDF (1 slide por página, sem notas internas)"
      >
        <Download size={14} />
        <span>Exportar PDF</span>
      </button>
    </>
  );

  const isSlideVisible = (index: number) => viewMode === "continuous" || currentSlide === index;

  const navItems = [
    ...REPORT_SLIDES.map((s) => ({ id: s.id, label: `${s.number}. ${s.shortTitle}`, internal: false })),
    ...(canSeeEg && showAlignment ? [{ id: "alinhamento", label: "Alinhamento 10/12", internal: true }] : []),
  ];

  return (
    <UnivetPortalChrome subtitle="Relatório Executivo · Fechamento de Ano" actions={actions}>
      <div className={`uvReportRoot uvReportMode--${viewMode}`}>
        {/* Barra de controle de capítulos (oculta no PDF) */}
        <div className="uvReportNavBar">
          <div className="uvReportPills" role="tablist" aria-label="Slides do relatório">
            {navItems.map((item, idx) => (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={viewMode === "slides" ? currentSlide === idx : false}
                className={`uvReportPill${viewMode === "slides" && currentSlide === idx ? " is-active" : ""}${item.internal ? " is-internal" : ""}`}
                onClick={() => {
                  if (viewMode === "slides") {
                    setCurrentSlide(idx);
                  } else {
                    document.getElementById(`report-slide-${item.id}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
                  }
                }}
              >
                {item.label}
              </button>
            ))}
          </div>

          {viewMode === "slides" && (
            <div className="uvReportPager">
              <span className="uvReportPagerCount">
                {currentSlide + 1} / {totalSlides}
              </span>
              <button
                type="button"
                className="uvReportPagerBtn"
                onClick={handlePrev}
                disabled={currentSlide === 0}
                aria-label="Slide anterior"
                title="Slide anterior (←)"
              >
                <ChevronLeft size={16} />
              </button>
              <button
                type="button"
                className="uvReportPagerBtn"
                onClick={handleNext}
                disabled={currentSlide >= totalSlides - 1}
                aria-label="Próximo slide"
                title="Próximo slide (→ ou Espaço)"
              >
                <ChevronRight size={16} />
              </button>
            </div>
          )}
        </div>

        {mainQuery.isLoading ? (
          <div className="uvReportLoading">
            <div className="uvSkeleton" style={{ height: 96 }} />
            <div className="uvSkeleton" style={{ height: 220 }} />
            <div className="uvSkeleton" style={{ height: 220 }} />
          </div>
        ) : mainQuery.error ? (
          <div className="uvNotice uvNoticeError" role="alert">
            <h4>Não foi possível carregar os dados do relatório</h4>
            <p>{mainQuery.error instanceof Error ? mainQuery.error.message : "Erro inesperado ao consultar a API."}</p>
          </div>
        ) : !data || !derived ? (
          <div className="uvNotice">
            <h4>Painel ainda sem dados sincronizados</h4>
            <p>Execute a sincronização na aba Operação EG para alimentar os slides executivos.</p>
          </div>
        ) : (
          <div className="uvReportDeck">
            {/* ==================== SLIDE 1: RESUMO EXECUTIVO ==================== */}
            <article
              id="report-slide-resumo"
              className={`uvReportSlide${!isSlideVisible(0) ? " uvReportSlide--hidden" : ""}`}
            >
              <header className="uvReportSlideHead">
                <div>
                  <span className="uvReportKicker">{REPORT_SLIDES[0].kicker}</span>
                  <h2 className="uvReportTitle">{REPORT_SLIDES[0].title}</h2>
                  <p className="uvReportSubtitle">
                    {PERIOD_LABEL[days] ?? `Últimos ${days} dias`}
                    {fetchedAt ? ` · Atualizado ao vivo em ${formatDateTime(fetchedAt)}` : ""}
                  </p>
                </div>
                <span className="uvReportBadgeAccent">100% Dados Reais · Bioma</span>
              </header>

              <div className="uvReportKpiGrid">
                <div className="uvReportKpi uvReportKpi--hero">
                  <span className="uvReportKpiLabel">Faturamento (Nomus ERP)</span>
                  <strong className="uvReportKpiVal">
                    {derived.nomus ? fmtCompactBRL(derived.nomus.faturamento_total) : "n/d"}
                  </strong>
                  <span className="uvReportKpiMeta">
                    {derived.nomus ? `${fmtInt(derived.nomus.pedidos_count)} pedidos faturados` : "Sem leitura ERP"}
                  </span>
                </div>

                <div className="uvReportKpi">
                  <span className="uvReportKpiLabel">Ticket Médio</span>
                  <strong className="uvReportKpiVal">
                    {derived.nomus ? fmtBRL(derived.nomus.ticket_medio) : "n/d"}
                  </strong>
                  <span className="uvReportKpiMeta">Personalização óptica + fotóforos</span>
                </div>

                <div className="uvReportKpi">
                  <span className="uvReportKpiLabel">Leads no Kommo CRM</span>
                  <strong className="uvReportKpiVal">{fmtInt(data.totals.leads)}</strong>
                  <span className="uvReportKpiMeta">
                    {data.totals.excluded_internal
                      ? `${fmtInt(data.totals.excluded_internal)} contatos internos filtrados`
                      : "Base comercial ativa"}
                  </span>
                </div>

                <div className="uvReportKpi">
                  <span className="uvReportKpiLabel">Investimento em Mídia</span>
                  <strong className="uvReportKpiVal">
                    {derived.media ? fmtBRL(derived.media.total_spend) : "n/d"}
                  </strong>
                  <span className="uvReportKpiMeta">
                    {derived.media
                      ? `Google ${fmtCompactBRL(derived.media.google_ads.spend)} · Meta ${fmtCompactBRL(derived.media.meta_ads.spend)}`
                      : "Google Ads + Meta Ads"}
                  </span>
                </div>

                <div className="uvReportKpi uvReportKpi--good">
                  <span className="uvReportKpiLabel">Conciliação CRM ⟷ ERP</span>
                  <strong className="uvReportKpiVal">
                    {derived.tri ? fmtPct(derived.tri.conciliated_pct) : "n/d"}
                  </strong>
                  <span className="uvReportKpiMeta">
                    {derived.tri
                      ? `${fmtInt(derived.tri.conciliated_orders_count)} pedidos · ${fmtCompactBRL(derived.tri.conciliated_revenue)}`
                      : "Triangulação ativa"}
                  </span>
                </div>
              </div>

              {recent && days !== 30 && (
                <div className="uvReportRecentStrip">
                  <div className="uvReportRecentHead">
                    <TrendingUp size={15} />
                    <strong>Ritmo dos últimos 30 dias (recorte mais recente)</strong>
                  </div>
                  <div className="uvReportRecentItems">
                    <div>
                      <span>Faturamento 30d</span>
                      <strong>{recent.nomus ? fmtCompactBRL(recent.nomus.faturamento_total) : "n/d"}</strong>
                      <small>{recent.nomus ? `${fmtInt(recent.nomus.pedidos_count)} pedidos` : ""}</small>
                    </div>
                    <div>
                      <span>Novos leads CRM</span>
                      <strong>{fmtInt(recent.totals.leads)}</strong>
                      <small>
                        {recent.totals.leads_previous && recent.totals.leads_previous > 0
                          ? `${recent.totals.leads >= recent.totals.leads_previous ? "+" : ""}${Math.round(((recent.totals.leads - recent.totals.leads_previous) / recent.totals.leads_previous) * 100)}% vs. 30d anteriores`
                          : "Entrada contínua"}
                      </small>
                    </div>
                    <div>
                      <span>Mídia paga 30d</span>
                      <strong>{recent.media ? fmtBRL(recent.media.total_spend) : "n/d"}</strong>
                      <small>{recent.media ? `${fmtInt(recent.media.total_leads)} leads nas plataformas` : ""}</small>
                    </div>
                    <div>
                      <span>Site → WhatsApp (6d)</span>
                      <strong>{fmtInt(recent.site_clarity?.totals?.whatsapp_clicks ?? 0)} cliques</strong>
                      <small>{fmtInt(recent.site_clarity?.totals?.leads ?? 0)} leads rastreados via REF</small>
                    </div>
                  </div>
                </div>
              )}

              <div className="uvReportTakeaways">
                <div className="uvReportTakeaway">
                  <Sparkles size={15} />
                  <p>
                    <strong>Rastreabilidade 3x acima do esperado:</strong>{" "}
                    {derived.tri
                      ? `${fmtPct(derived.tri.conciliated_pct)} dos pedidos faturados (${fmtCompactBRL(derived.tri.conciliated_revenue)}) já conciliam com o CRM`
                      : "A triangulação CRM ⟷ ERP já está ativa"}
                    , superando a estimativa inicial de ~10% para venda consultiva B2B.
                  </p>
                </div>
                <div className="uvReportTakeaway">
                  <Target size={15} />
                  <p>
                    <strong>Eficiência em mídia de fundo de funil:</strong>{" "}
                    {recent?.media
                      ? `nos últimos 30 dias, Google Ads entregou CPL de ${recent.media.google_ads.cpl ? fmtBRL2(recent.media.google_ads.cpl) : "n/d"} e Meta Ads ${recent.media.meta_ads.cpl ? fmtBRL2(recent.media.meta_ads.cpl) : "n/d"}.`
                      : "Google Ads e Meta Ads captam demanda qualificada continuamente."}
                  </p>
                </div>
                <div className="uvReportTakeaway">
                  <Layers size={15} />
                  <p>
                    <strong>Ativo comercial pronto para janeiro:</strong>{" "}
                    {fmtInt(derived.repescagemCount)} leads organizados em <em>Repescagem</em> no Kommo formam uma base imediata de reativação para o pré-CIOSP.
                  </p>
                </div>
              </div>
            </article>

            {/* ==================== SLIDE 2: MÍDIA PAGA ==================== */}
            <article
              id="report-slide-midia"
              className={`uvReportSlide${!isSlideVisible(1) ? " uvReportSlide--hidden" : ""}`}
            >
              <header className="uvReportSlideHead">
                <div>
                  <span className="uvReportKicker">{REPORT_SLIDES[1].kicker}</span>
                  <h2 className="uvReportTitle">{REPORT_SLIDES[1].title}</h2>
                  <p className="uvReportSubtitle">{REPORT_SLIDES[1].subtitle}</p>
                </div>
                <span className="uvReportBadgeNeutral">{PERIOD_LABEL[days] ?? `${days}d`}</span>
              </header>

              {derived.media && (
                <div className="uvReportTwoCol">
                  <div className="uvReportChannelCard">
                    <div className="uvReportChannelTop">
                      <span className="uvReportDot uvReportDot--google" />
                      <h3>Google Ads · Alta Intenção de Busca</h3>
                    </div>
                    <div className="uvReportChannelStats">
                      <div>
                        <span>Investido</span>
                        <strong>{fmtBRL(derived.media.google_ads.spend)}</strong>
                      </div>
                      <div>
                        <span>Cliques</span>
                        <strong>{fmtInt(derived.media.google_ads.clicks)}</strong>
                      </div>
                      <div>
                        <span>CTR</span>
                        <strong>{fmtPct(derived.media.google_ads.ctr, 2)}</strong>
                      </div>
                      <div>
                        <span>Conversões</span>
                        <strong>{fmtInt(derived.media.google_ads.leads)}</strong>
                      </div>
                      <div>
                        <span>CPL Médio</span>
                        <strong className="uvReportAccentText">
                          {derived.media.google_ads.cpl !== null ? fmtBRL2(derived.media.google_ads.cpl) : "n/d"}
                        </strong>
                      </div>
                    </div>
                  </div>

                  <div className="uvReportChannelCard">
                    <div className="uvReportChannelTop">
                      <span className="uvReportDot uvReportDot--meta" />
                      <h3>Meta Ads · Demanda + Alcance de Marca</h3>
                    </div>
                    <div className="uvReportChannelStats">
                      <div>
                        <span>Investido</span>
                        <strong>{fmtBRL(derived.media.meta_ads.spend)}</strong>
                      </div>
                      <div>
                        <span>Impressões</span>
                        <strong>{fmtInt(derived.media.meta_ads.impressions)}</strong>
                      </div>
                      <div>
                        <span>Cliques</span>
                        <strong>{fmtInt(derived.media.meta_ads.clicks)}</strong>
                      </div>
                      <div>
                        <span>Leads Diretos</span>
                        <strong>{fmtInt(derived.media.meta_ads.leads)}</strong>
                      </div>
                      <div>
                        <span>CPL (em leads)</span>
                        <strong className="uvReportAccentText">
                          {derived.media.meta_ads.cpl !== null ? fmtBRL2(derived.media.meta_ads.cpl) : "n/d"}
                        </strong>
                      </div>
                    </div>
                  </div>
                </div>
              )}

              <div className="uvReportTwoCol uvReportTablesGrid">
                <div className="uvReportPanel">
                  <div className="uvReportPanelHead">
                    <h4>Campanhas de Conversão (Geração de Leads)</h4>
                    <span className="uvReportMuted">Foco: custo por lead qualificado</span>
                  </div>
                  <div className="uvReportTableWrap">
                    <table className="uvReportTable">
                      <thead>
                        <tr>
                          <th>Campanha</th>
                          <th>Canal</th>
                          <th className="num">Investido</th>
                          <th className="num">Leads</th>
                          <th className="num">CPL</th>
                        </tr>
                      </thead>
                      <tbody>
                        {derived.conversionCampaigns.slice(0, 8).map((c) => (
                          <tr key={c.campaign_id}>
                            <td className="uvReportCampName" title={c.campaign_name}>
                              {c.campaign_name}
                            </td>
                            <td>
                              <span className={`uvReportTag ${c.platform.includes("google") ? "is-google" : "is-meta"}`}>
                                {platformLabel(c.platform)}
                              </span>
                            </td>
                            <td className="num">{fmtBRL(c.spend)}</td>
                            <td className="num">
                              <strong>{fmtInt(c.leads)}</strong>
                            </td>
                            <td className="num uvReportAccentText">
                              {c.cpl !== null ? fmtBRL2(c.cpl) : "n/d"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                <div className="uvReportPanel">
                  <div className="uvReportPanelHead">
                    <h4>Presença, Marca & Crescimento de Seguidores</h4>
                    <span className="uvReportMuted">Objetivo: alcance e audiência (não medidas por CPL)</span>
                  </div>
                  <div className="uvReportTableWrap">
                    <table className="uvReportTable">
                      <thead>
                        <tr>
                          <th>Campanha</th>
                          <th>Objetivo</th>
                          <th className="num">Investido</th>
                          <th className="num">Cliques</th>
                        </tr>
                      </thead>
                      <tbody>
                        {derived.awarenessCampaigns.slice(0, 7).map((c) => (
                          <tr key={c.campaign_id}>
                            <td className="uvReportCampName" title={c.campaign_name}>
                              {c.campaign_name.replace(/\s+/g, " ").trim()}
                            </td>
                            <td>
                              <span className="uvReportTag is-brand">{awarenessObjectiveLabel(c.campaign_name)}</span>
                            </td>
                            <td className="num">{fmtBRL(c.spend)}</td>
                            <td className="num">
                              <strong>{fmtInt(c.clicks)}</strong>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            </article>

            {/* ==================== SLIDE 3: SITE, INSTAGRAM & SEO/GEO ==================== */}
            <article
              id="report-slide-digital"
              className={`uvReportSlide${!isSlideVisible(2) ? " uvReportSlide--hidden" : ""}`}
            >
              <header className="uvReportSlideHead">
                <div>
                  <span className="uvReportKicker">{REPORT_SLIDES[2].kicker}</span>
                  <h2 className="uvReportTitle">{REPORT_SLIDES[2].title}</h2>
                  <p className="uvReportSubtitle">{REPORT_SLIDES[2].subtitle}</p>
                </div>
                <span className="uvReportBadgeNeutral">Orgânico + Rastreamento Site</span>
              </header>

              <div className="uvReportThreeCol">
                {/* Bloco 1: Site -> WhatsApp */}
                <div className="uvReportPanel">
                  <div className="uvReportPanelHead">
                    <h4>
                      <Globe size={15} /> Vitrine que Converte (Site → WhatsApp)
                    </h4>
                    <span className="uvReportMuted">
                      {data.site_clarity?.captured_days
                        ? `Primeiros ${data.site_clarity.captured_days} dias de rastreamento REF`
                        : "Rastreamento ativo"}
                    </span>
                  </div>
                  <div className="uvReportMiniKpis">
                    <div>
                      <span>Cliques WhatsApp</span>
                      <strong>{fmtInt(derived.clarityWaClicks)}</strong>
                    </div>
                    <div>
                      <span>Leads atribuídos</span>
                      <strong className="uvReportAccentText">{fmtInt(derived.clarityLeads)}</strong>
                    </div>
                  </div>
                  <div className="uvReportBarList">
                    {(data.site_clarity?.pages ?? []).slice(0, 6).map((page) => {
                      const maxClicks = Math.max(
                        1,
                        ...(data.site_clarity?.pages ?? []).map((p) => p.whatsapp_clicks),
                      );
                      const pct = Math.round((page.whatsapp_clicks / maxClicks) * 100);
                      return (
                        <div key={page.path} className="uvReportBarRow">
                          <div className="uvReportBarMeta">
                            <code>{page.path}</code>
                            <span>
                              <strong>{fmtInt(page.whatsapp_clicks)}</strong> cliques ·{" "}
                              <em className="uvReportAccentText">{fmtInt(page.leads)} leads</em>
                            </span>
                          </div>
                          <div className="uvReportBarTrack">
                            <div className="uvReportBarFill" style={{ width: `${pct}%` }} />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>

                {/* Bloco 2: Instagram Orgânico */}
                <div className="uvReportPanel">
                  <div className="uvReportPanelHead">
                    <h4>
                      <Instagram size={15} /> Instagram ({derived.media?.instagram?.username ? `@${derived.media.instagram.username}` : "@univetloupesbrasil"})
                    </h4>
                    <span className="uvReportMuted">Base e alcance orgânico</span>
                  </div>
                  <div className="uvReportMiniKpis uvReportMiniKpis--3">
                    <div>
                      <span>Seguidores</span>
                      <strong>{fmtInt(derived.media?.instagram?.followers_count ?? 0)}</strong>
                    </div>
                    <div>
                      <span>Visitas perfil (28d)</span>
                      <strong>{fmtInt(derived.media?.instagram?.profile_views ?? 0)}</strong>
                    </div>
                    <div>
                      <span>Cliques bio (28d)</span>
                      <strong>{fmtInt(derived.media?.instagram?.website_clicks ?? 0)}</strong>
                    </div>
                  </div>
                  <div className="uvReportIgSummary">
                    <span>
                      <strong>{fmtInt(derived.media?.instagram?.views ?? 0)}</strong> visualizações ·{" "}
                      <strong>{fmtInt(derived.media?.instagram?.reach ?? 0)}</strong> de alcance ·{" "}
                      <strong>{fmtInt(derived.media?.instagram?.engagement_total ?? 0)}</strong> interações
                    </span>
                  </div>
                  <div className="uvReportPostList">
                    {(derived.media?.instagram?.top_posts ?? []).slice(0, 3).map((post) => (
                      <div key={post.ig_media_id} className="uvReportPostItem">
                        <p>{cleanCaption(post.caption)}</p>
                        <small>
                          Alcance <strong>{fmtInt(post.reach)}</strong> · Views <strong>{fmtInt(post.views)}</strong>
                        </small>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Bloco 3: SEO & GEO */}
                <div className="uvReportPanel">
                  <div className="uvReportPanelHead">
                    <h4>
                      <Search size={15} /> Busca Orgânica (SEO & GEO)
                    </h4>
                    <span className="uvReportMuted">Google Search Console + nova estrutura</span>
                  </div>
                  <div className="uvReportMiniKpis">
                    <div>
                      <span>Impressões iniciais</span>
                      <strong>{fmtInt(derived.media?.search_console?.impressions ?? 0)}</strong>
                    </div>
                    <div>
                      <span>Posição média</span>
                      <strong>
                        {derived.media?.search_console?.avg_position
                          ? `${derived.media.search_console.avg_position.toFixed(1)}ª`
                          : "n/d"}
                      </strong>
                    </div>
                  </div>
                  <div className="uvReportSeoHighlights">
                    <h5>Entregas de indexação já no ar</h5>
                    <ul>
                      <li>
                        <CheckCircle2 size={14} /> Páginas dedicadas por <strong>especialidade</strong> (Odonto e Medicina)
                      </li>
                      <li>
                        <CheckCircle2 size={14} /> Páginas individuais de <strong>lupas, fotóforos e guias</strong>
                      </li>
                      <li>
                        <CheckCircle2 size={14} /> <code>llms.txt</code> e sitemap dinâmico para buscas por IA (GEO)
                      </li>
                      <li>
                        <ArrowUpRight size={14} /> Termos de marca (<em>univetloupes</em>, <em>univet cotia</em>) já na 1ª página
                      </li>
                    </ul>
                  </div>
                </div>
              </div>
            </article>

            {/* ==================== SLIDE 4: INTELIGÊNCIA COMERCIAL (CRM + IA) ==================== */}
            <article
              id="report-slide-crm"
              className={`uvReportSlide${!isSlideVisible(3) ? " uvReportSlide--hidden" : ""}`}
            >
              <header className="uvReportSlideHead">
                <div>
                  <span className="uvReportKicker">{REPORT_SLIDES[3].kicker}</span>
                  <h2 className="uvReportTitle">{REPORT_SLIDES[3].title}</h2>
                  <p className="uvReportSubtitle">{REPORT_SLIDES[3].subtitle}</p>
                </div>
                <span className="uvReportBadgeNeutral">{fmtInt(data.totals.leads)} leads comerciais</span>
              </header>

              <div className="uvReportCrmLayout">
                {/* Coluna Esquerda: Funil pós-limpeza */}
                <div className="uvReportPanel">
                  <div className="uvReportPanelHead">
                    <h4>Funil Comercial Pós-Limpeza (Kommo CRM)</h4>
                    <span className="uvReportMuted">
                      {data.totals.excluded_internal
                        ? `${fmtInt(data.totals.excluded_internal)} contatos internos removidos`
                        : "Base limpa"}
                    </span>
                  </div>

                  <div className="uvReportFunnelHighlight">
                    <div>
                      <span>Oportunidade de Repescagem</span>
                      <strong className="uvReportAccentText">{fmtInt(derived.repescagemCount)} leads</strong>
                      <small>Prontos para ação de reativação pré-CIOSP</small>
                    </div>
                    <div>
                      <span>Base em Pós-Venda</span>
                      <strong>{fmtInt(derived.posVendaCount)} clientes</strong>
                      <small>Manutenção, garantia e suporte organizados</small>
                    </div>
                  </div>

                  <div className="uvReportBarList">
                    {derived.activeStages.map((stage) => {
                      const pct = Math.max(4, Math.round((stage.count / derived.maxStageCount) * 100));
                      const isRepescagem = /repescagem/i.test(stage.name);
                      const isWon = stage.kind === "won";
                      return (
                        <div key={stage.id} className="uvReportBarRow">
                          <div className="uvReportBarMeta">
                            <span>{stage.name}</span>
                            <strong>{fmtInt(stage.count)}</strong>
                          </div>
                          <div className="uvReportBarTrack">
                            <div
                              className={`uvReportBarFill${isWon ? " is-won" : isRepescagem ? " is-highlight" : ""}`}
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>

                {/* Coluna Direita: O que o mercado procura (IA) */}
                <div className="uvReportCrmDims">
                  <div className="uvReportPanel">
                    <div className="uvReportPanelHead">
                      <h4>O que o cliente pede no 1º contato</h4>
                      <span className="uvReportMuted">Amostra: {fmtInt(derived.solicitacaoDim.filled)} leads</span>
                    </div>
                    <div className="uvReportBarList">
                      {derived.solicitacaoDim.items.slice(0, 5).map((item) => {
                        const share = derived.solicitacaoDim.filled > 0 ? item.count / derived.solicitacaoDim.filled : 0;
                        return (
                          <div key={item.label} className="uvReportBarRow">
                            <div className="uvReportBarMeta">
                              <span>{item.label}</span>
                              <span>
                                <strong>{fmtInt(item.count)}</strong> ({fmtPct(share, 0)})
                              </span>
                            </div>
                            <div className="uvReportBarTrack">
                              <div className="uvReportBarFill" style={{ width: `${Math.round(share * 100)}%` }} />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  <div className="uvReportTwoCol">
                    <div className="uvReportPanel">
                      <div className="uvReportPanelHead">
                        <h4>Produto de interesse</h4>
                        <span className="uvReportMuted">n = {fmtInt(derived.produtoDim.filled)}</span>
                      </div>
                      <div className="uvReportRankCompact">
                        {derived.produtoDim.items.slice(0, 5).map((item) => {
                          const share = derived.produtoDim.filled > 0 ? item.count / derived.produtoDim.filled : 0;
                          return (
                            <div key={item.label} className="uvReportRankRow">
                              <span>{item.label}</span>
                              <strong>
                                {fmtInt(item.count)} <small>({fmtPct(share, 0)})</small>
                              </strong>
                            </div>
                          );
                        })}
                      </div>
                    </div>

                    <div className="uvReportPanel">
                      <div className="uvReportPanelHead">
                        <h4>Tipo de atendimento</h4>
                        <span className="uvReportMuted">n = {fmtInt(derived.atendimentoDim.filled)}</span>
                      </div>
                      <div className="uvReportRankCompact">
                        {derived.atendimentoDim.items.slice(0, 5).map((item) => {
                          const share = derived.atendimentoDim.filled > 0 ? item.count / derived.atendimentoDim.filled : 0;
                          return (
                            <div key={item.label} className="uvReportRankRow">
                              <span>{item.label}</span>
                              <strong>
                                {fmtInt(item.count)} <small>({fmtPct(share, 0)})</small>
                              </strong>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </article>

            {/* ==================== SLIDE 5: NOMUS ERP, PRODUTOS & MAPA ==================== */}
            <article
              id="report-slide-nomus"
              className={`uvReportSlide${!isSlideVisible(4) ? " uvReportSlide--hidden" : ""}`}
            >
              <header className="uvReportSlideHead">
                <div>
                  <span className="uvReportKicker">{REPORT_SLIDES[4].kicker}</span>
                  <h2 className="uvReportTitle">{REPORT_SLIDES[4].title}</h2>
                  <p className="uvReportSubtitle">{REPORT_SLIDES[4].subtitle}</p>
                </div>
                <span className="uvReportBadgeNeutral">Fonte da verdade: Nomus ERP</span>
              </header>

              <div className="uvReportNomusLayout">
                {/* Mapa real do Brasil (Nomus ERP) */}
                <div className="uvReportPanel uvReportMapPanel">
                  <div className="uvReportPanelHead">
                    <h4>
                      <MapPin size={15} /> Faturamento por Estado (Nomus ERP)
                    </h4>
                    <span className="uvReportMuted">{derived.ufEntries.length} estados com pedidos</span>
                  </div>
                  <div className="uvReportMapGrid">
                    <div className="uvReportMapBox">
                      <BrazilMap
                        values={derived.ufRevenueMap}
                        selected={selectedUf}
                        onSelect={setSelectedUf}
                        legendFormat={fmtCompactBRL}
                        ariaLabel="Mapa de faturamento real do Nomus ERP por estado"
                        renderTooltip={(uf) => {
                          const info = derived.ufStatsMap.get(uf);
                          return (
                            <div>
                              <strong>{uf}</strong>
                              <div>{info ? `${fmtBRL(info.revenue)} · ${fmtInt(info.orders)} pedidos` : "Sem pedidos no recorte"}</div>
                            </div>
                          );
                        }}
                      />
                    </div>
                    <div className="uvReportRankCompact">
                      {derived.ufEntries.slice(0, 7).map(([uf, info]) => (
                        <div
                          key={uf}
                          className={`uvReportRankRow${selectedUf === uf ? " is-selected" : ""}`}
                          onClick={() => setSelectedUf(selectedUf === uf ? null : uf)}
                          style={{ cursor: "pointer" }}
                        >
                          <span>
                            <strong>{uf}</strong> · {fmtInt(info.orders)} ped.
                          </span>
                          <strong>{fmtCompactBRL(info.revenue)}</strong>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>

                {/* Produtos + Canais/Representantes */}
                <div className="uvReportNomusRight">
                  <div className="uvReportPanel">
                    <div className="uvReportPanelHead">
                      <h4>Top Produtos Faturados</h4>
                      <span className="uvReportMuted">Por receita no Nomus</span>
                    </div>
                    <div className="uvReportRankCompact">
                      {derived.topProducts.slice(0, 5).map((prod) => (
                        <div key={prod.label} className="uvReportRankRow">
                          <span className="uvReportTruncate" title={prod.label}>
                            {prod.label}
                          </span>
                          <strong>
                            {fmtCompactBRL(prod.valor_estimado)} <small>({fmtInt(prod.quantidade)} un.)</small>
                          </strong>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="uvReportPanel">
                    <div className="uvReportPanelHead">
                      <h4>Principais Canais & Representantes</h4>
                      <span className="uvReportMuted">Faturamento real (sem taxas distorcidas)</span>
                    </div>
                    <div className="uvReportRankCompact">
                      {derived.vendorEntries.slice(0, 6).map(([vendor, info]) => {
                        const totalRev = derived.nomus?.faturamento_total ?? 1;
                        const share = totalRev > 0 ? info.revenue / totalRev : 0;
                        return (
                          <div key={vendor} className="uvReportRankRow">
                            <span className="uvReportTruncate" title={vendor}>
                              {vendor} <small>({fmtInt(info.orders)} ped.)</small>
                            </span>
                            <strong>
                              {fmtCompactBRL(info.revenue)} <small>({fmtPct(share, 0)})</small>
                            </strong>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </div>
            </article>

            {/* ==================== SLIDE 6: BASTIDORES DA MÁQUINA ==================== */}
            <article
              id="report-slide-bastidores"
              className={`uvReportSlide${!isSlideVisible(5) ? " uvReportSlide--hidden" : ""}`}
            >
              <header className="uvReportSlideHead">
                <div>
                  <span className="uvReportKicker">{REPORT_SLIDES[5].kicker}</span>
                  <h2 className="uvReportTitle">{REPORT_SLIDES[5].title}</h2>
                  <p className="uvReportSubtitle">{REPORT_SLIDES[5].subtitle}</p>
                </div>
                <span className="uvReportBadgeAccent">Entregas Estruturais no Ar</span>
              </header>

              <div className="uvReportPillarsGrid">
                <div className="uvReportPillar">
                  <div className="uvReportPillarIcon">
                    <Layers size={18} />
                  </div>
                  <h4>1. Central de Inteligência em Tempo Real</h4>
                  <p>
                    Unificamos <strong>7 fontes</strong> num painel único (Google Ads, Meta Ads, Instagram, Search Console,
                    Site/Clarity, Kommo CRM e Nomus ERP), eliminando planilhas manuais e cegueira de funil.
                  </p>
                  <span className="uvReportPillarProof">Portal ao vivo · atualização contínua</span>
                </div>

                <div className="uvReportPillar">
                  <div className="uvReportPillarIcon">
                    <Bot size={18} />
                  </div>
                  <h4>2. Agente de IA Maia 24/7 no WhatsApp</h4>
                  <p>
                    Atende fora do horário, tira dúvidas iniciais de preço/catálogo, coleta dados e transfere leads inativos
                    para o time comercial pela regra <strong>15 min + 15 min → Primeiro atendimento</strong>.
                  </p>
                  <span className="uvReportPillarProof">Regra de transbordo + recesso ativos</span>
                </div>

                <div className="uvReportPillar">
                  <div className="uvReportPillarIcon">
                    <Radar size={18} />
                  </div>
                  <h4>3. Rastreamento Ponta a Ponta (Site → CRM → Ads)</h4>
                  <p>
                    Captura automática de UTMs, cliques de anúncio e código <strong>REF invisível</strong> no WhatsApp,
                    preparando o retorno de conversões reais (Meta CAPI / Google) para o algoritmo buscar mais compradores.
                  </p>
                  <span className="uvReportPillarProof">
                    {fmtInt(derived.clarityWaClicks)} cliques e {fmtInt(derived.clarityLeads)} leads atribuídos por página
                  </span>
                </div>

                <div className="uvReportPillar">
                  <div className="uvReportPillarIcon">
                    <Cpu size={18} />
                  </div>
                  <h4>4. Motor Próprio de Classificação por IA</h4>
                  <p>
                    Organizou o histórico de conversas do WhatsApp, filtrou contatos internos da empresa e estruturou
                    etapas, produtos, intenções e triangulação comercial com o Nomus ERP.
                  </p>
                  <span className="uvReportPillarProof">
                    {fmtInt(data.totals.leads)} leads limpos ·{" "}
                    {derived.tri ? `${fmtPct(derived.tri.conciliated_pct)} conciliados com ERP` : "ERP integrado"}
                  </span>
                </div>

                <div className="uvReportPillar uvReportPillar--wide">
                  <div className="uvReportPillarIcon">
                    <Search size={18} />
                  </div>
                  <div>
                    <h4>5. Nova Arquitetura Orgânica (SEO & Busca por IA / GEO)</h4>
                    <p>
                      Publicamos páginas dedicadas por <strong>especialidade médica e odontológica</strong>, páginas
                      individuais de lupas, fotóforos e guias técnicos, além de sitemap dinâmico e <code>llms.txt</code>{" "}
                      para posicionar a Univet tanto no Google quanto em respostas de IA (ChatGPT, Gemini e Perplexity).
                    </p>
                  </div>
                  <span className="uvReportPillarProof">Base publicada no ar</span>
                </div>
              </div>
            </article>

            {/* ==================== SLIDE 7: PLANO DE AÇÃO ==================== */}
            <article
              id="report-slide-proximos-passos"
              className={`uvReportSlide${!isSlideVisible(6) ? " uvReportSlide--hidden" : ""}`}
            >
              <header className="uvReportSlideHead">
                <div>
                  <span className="uvReportKicker">{REPORT_SLIDES[6].kicker}</span>
                  <h2 className="uvReportTitle">{REPORT_SLIDES[6].title}</h2>
                  <p className="uvReportSubtitle">{REPORT_SLIDES[6].subtitle}</p>
                </div>
                <span className="uvReportBadgeNeutral">Dezembro 2026 → CIOSP 2027</span>
              </header>

              <div className="uvReportRoadmapGrid">
                <div className="uvReportRoadCard">
                  <div className="uvReportRoadBadge">
                    <Calendar size={14} /> 22/12 a 05/01
                  </div>
                  <h4>1. Recesso Blindado</h4>
                  <ul>
                    <li>
                      <strong>Campanhas 100% ativas:</strong> mantemos mídia rodando sem desligar para não desaquecer o
                      aprendizado dos algoritmos.
                    </li>
                    <li>
                      <strong>IA Maia em operação 24/7:</strong> avisa sobre o recesso (retorno em 05/01), envia catálogo de
                      preços e informa contato de emergência.
                    </li>
                    <li>
                      <strong>Zero lead perdido:</strong> todos os interessados ficam registrados no Kommo para retorno
                      prioritário na volta.
                    </li>
                  </ul>
                </div>

                <div className="uvReportRoadCard uvReportRoadCard--accent">
                  <div className="uvReportRoadBadge">
                    <TrendingUp size={14} /> Dezembro
                  </div>
                  <h4>2. Aceleração de Verba & Seguidores</h4>
                  <ul>
                    <li>
                      <strong>Meta de investimento de R$ 10 mil:</strong> R$ 8 mil mensais + R$ 2 mil de novembro já
                      direcionados para dar escala e clareza de ROI.
                    </li>
                    <li>
                      <strong>Frente de crescimento no Instagram:</strong> campanha dedicada ativa{" "}
                      {derived.igGrowthCampaign
                        ? `(${fmtInt(derived.igGrowthCampaign.clicks)} cliques iniciais)`
                        : "(em execução)"}{" "}
                      rumo à meta de <strong>+1.000 seguidores/mês</strong> até 40 mil.
                    </li>
                    <li>
                      <strong>Otimização por conversão real:</strong> direcionar mais verba para as campanhas com menor CPL
                      em busca e WhatsApp.
                    </li>
                  </ul>
                </div>

                <div className="uvReportRoadCard">
                  <div className="uvReportRoadBadge">
                    <Sparkles size={14} /> Janeiro · Pré-CIOSP
                  </div>
                  <h4>3. Reativação & Autoridade Científica</h4>
                  <ul>
                    <li>
                      <strong>Ataque à base de Repescagem:</strong> campanha de reativação para os{" "}
                      <strong>{fmtInt(derived.repescagemCount)} leads</strong> já organizados no CRM antes do CIOSP.
                    </li>
                    <li>
                      <strong>Conteúdo com base científica:</strong> artigos e páginas de especialidade apoiados em estudos
                      acadêmicos de magnificação e ergonomia.
                    </li>
                    <li>
                      <strong>SEO Off-page:</strong> implementação do backlink da Optics para acelerar o ranqueamento
                      orgânico do site.
                    </li>
                  </ul>
                </div>
              </div>

              <div className="uvReportClosingBar">
                <strong>Objetivo 2027:</strong> transformar o ecossistema integrado (Mídia + Site + IA Maia + Kommo + Nomus)
                em uma máquina previsível de demanda qualificada — com visibilidade mensal clara para toda a liderança.
              </div>
            </article>

            {/* ==================== CAMADA INTERNA: ALINHAMENTO 10/12 (SÓ EG, OCULTA NO PDF) ==================== */}
            {canSeeEg && showAlignment && (
              <article
                id="report-slide-alinhamento"
                className={`uvReportSlide uvReportInternalOnly${!isSlideVisible(7) ? " uvReportSlide--hidden" : ""}`}
              >
                <header className="uvReportSlideHead">
                  <div>
                    <span className="uvReportKicker uvReportKicker--warn">
                      Uso Interno · Alinhamento Mayara (10/12) · Oculto no PDF
                    </span>
                    <h2 className="uvReportTitle">Checklist de 03/12 & Saúde da Base</h2>
                    <p className="uvReportSubtitle">
                      Painel exclusivo para a revisão de amanhã (10/12) antes de congelar a apresentação da diretoria (18/12).
                    </p>
                  </div>
                  <span className="uvReportBadgeWarn">
                    <Eye size={13} /> Não entra na exportação PDF
                  </span>
                </header>

                <div className="uvReportTwoCol">
                  {/* Checklist dos combinados de 03/12 */}
                  <div className="uvReportPanel">
                    <div className="uvReportPanelHead">
                      <h4>Placar dos Combinados da Reunião de 03/12</h4>
                      <span className="uvReportAccentText">
                        <strong>5 / 6 principais concluídos</strong>
                      </span>
                    </div>
                    <div className="uvReportCheckList">
                      {ALIGNMENT_CHECKLIST.map((item) => (
                        <div key={item.id} className="uvReportCheckItem">
                          <span className={`uvReportStatusDot is-${item.status}`}>
                            {item.status === "done" ? <CheckCircle2 size={14} /> : <Clock size={14} />}
                          </span>
                          <div>
                            <div className="uvReportCheckTitle">
                              <strong>{item.label}</strong>
                              <small>{item.owner}</small>
                            </div>
                            <p>{item.note}</p>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>

                  {/* Diagnósticos vivos + Cronograma */}
                  <div className="uvReportAlignRight">
                    <div className="uvReportPanel">
                      <div className="uvReportPanelHead">
                        <h4>Alertas de Curadoria da Base (ao vivo)</h4>
                        <span className="uvReportMuted">Protegidos na visão Diretoria</span>
                      </div>
                      <div className="uvReportAlertsList">
                        {derived.beautyCount > 0 ? (
                          <div className="uvReportAlertRow is-warn">
                            <AlertTriangle size={15} />
                            <div>
                              <strong>Beauty residual no Kommo ({fmtInt(derived.beautyCount)} leads)</strong>
                              <p>
                                Já ocultado nos slides acima. Reordene esses leads direto no Kommo e clique em{" "}
                                <em>Sincronizar</em> em Operação EG quando concluir.
                              </p>
                            </div>
                          </div>
                        ) : (
                          <div className="uvReportAlertRow is-ok">
                            <CheckCircle2 size={15} />
                            <div>
                              <strong>Segmento Beauty limpo (0 leads)</strong>
                              <p>Base de segmentos já consolidada apenas em Dental e Medical.</p>
                            </div>
                          </div>
                        )}

                        {derived.crmPaCount > 20 && derived.nomusPaOrders <= 3 && (
                          <div className="uvReportAlertRow is-warn">
                            <AlertTriangle size={15} />
                            <div>
                              <strong>Outlier na UF do CRM: PA = {fmtInt(derived.crmPaCount)} leads</strong>
                              <p>
                                Nomus ERP registra apenas {fmtInt(derived.nomusPaOrders)} pedido(s) no PA. Por segurança, o
                                Slide 5 usa 100% geografia do Nomus.
                              </p>
                            </div>
                          </div>
                        )}

                        {data.totals.lost === 0 && (
                          <div className="uvReportAlertRow is-info">
                            <Clock size={15} />
                            <div>
                              <strong>Venda perdida = 0 (Motivos de perda não preenchidos)</strong>
                              <p>
                                Alinhar com Mayara/Bruna a rotina de encerrar leads perdidos no Kommo para destravar motivos
                                de perda em 2027.
                              </p>
                            </div>
                          </div>
                        )}

                        {(derived.claritySessions === 0 || !data.media?.ga4) && (
                          <div className="uvReportAlertRow is-info">
                            <Clock size={15} />
                            <div>
                              <strong>Telemetria complementar do site</strong>
                              <p>
                                Rastreamento de cliques WhatsApp está ativo ({fmtInt(derived.clarityWaClicks)} cliques /{" "}
                                {fmtInt(derived.clarityLeads)} leads). Verificar token de sessões do Clarity e vinculação do
                                GA4.
                              </p>
                            </div>
                          </div>
                        )}

                        {recent?.media && (
                          <div className="uvReportAlertRow is-info">
                            <TrendingUp size={15} />
                            <div>
                              <strong>Ritmo de mídia (30d: {fmtBRL(recent.media.total_spend)})</strong>
                              <p>
                                Confirmar com o Gu na call o gasto fechado de 01/11–30/11 e o ritmo diário para cravar os{" "}
                                <strong>R$ 10 mil</strong> em dezembro.
                              </p>
                            </div>
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="uvReportPanel">
                      <div className="uvReportPanelHead">
                        <h4>Agenda de Fechamento até a Diretoria</h4>
                      </div>
                      <div className="uvReportTimeline">
                        <div>
                          <span>10/12</span>
                          <strong>Revisão ao vivo com Mayara</strong>
                          <small>Validar números, narrativa e fotos/estudos</small>
                        </div>
                        <div>
                          <span>14/12</span>
                          <strong>Refino final</strong>
                          <small>Ajustes pós-feedback e exportação do PDF</small>
                        </div>
                        <div>
                          <span>18/12</span>
                          <strong>Apresentação para Diretoria</strong>
                          <small>Uso direto do deck (modo Slides ou PDF)</small>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </article>
            )}
          </div>
        )}
      </div>
    </UnivetPortalChrome>
  );
}
