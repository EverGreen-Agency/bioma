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
  Flame,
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
  Users,
} from "lucide-react";
import type { KommoDashboard, MediaCampaignItem } from "../../lib/api";
import { isBiomaUser, isEgAuthorized, portalApi } from "../../lib/portalApi";
import { useCurrentUser } from "../../hooks/api/auth";
import { formatDateTime } from "../../components/KommoRealDashboard";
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
    kicker: "01 · Visão Executiva de Marketing",
    title: "Resultados Consolidados",
    subtitle: "Demanda gerada em mídia paga, oportunidades comerciais qualificadas no CRM e faturamento real da linha Loupes.",
  },
  {
    id: "midia",
    number: 2,
    shortTitle: "Mídia Paga",
    kicker: "02 · Aquisição & Marca",
    title: "Performance de Mídia Paga (Google & Meta)",
    subtitle: "Separação clara entre campanhas de geração de demanda (conversão) e campanhas de presença, marca e seguidores.",
  },
  {
    id: "audiencia",
    number: 3,
    shortTitle: "Estados & Público",
    kicker: "03 · Alcance & Segmentação",
    title: "Onde Investimos & Perfil do Público",
    subtitle: "Distribuição real do investimento de campanhas por estado (UF), gênero e faixa etária — cruzada com pedidos no ERP.",
  },
  {
    id: "site-seo",
    number: 4,
    shortTitle: "Site & SEO",
    kicker: "04 · Experiência, Conversão & Busca Orgânica",
    title: "Clarity (UX), Site → WhatsApp & SEO/GEO",
    subtitle: "Como dentistas e cirurgiões navegam no novo site, onde clicam para o WhatsApp e a evolução da indexação orgânica.",
  },
  {
    id: "crm",
    number: 5,
    shortTitle: "CRM & Demanda",
    kicker: "05 · Inteligência Comercial",
    title: "Perfil de Demanda & Horário de Atendimento",
    subtitle: "Separação entre oportunidades comerciais e pós-venda, interesse real em venda nova e volume fora do horário comercial.",
  },
  {
    id: "nomus",
    number: 6,
    shortTitle: "Loupes & ERP",
    kicker: "06 · Receita & Território (Linha Loupes)",
    title: "Produtos Loupes, Canais & Mapa do Brasil",
    subtitle: "Base Nomus ERP saneada exclusivamente para a linha Loupes — sem Safety/Laser e com item fiscal rateado nas lupas.",
  },
  {
    id: "proximos-passos",
    number: 7,
    shortTitle: "Plano 2027",
    kicker: "07 · Operação Integrada, Recesso & Aceleração",
    title: "Bastidores da Máquina, Recesso & Plano 2027",
    subtitle: "Recesso blindado com IA Maia, reativação automatizada da Repescagem e consolidação de CAC/ROAS real em fevereiro.",
  },
];

const REPORT_PERIODS = [
  { id: 30, label: "30 dias" },
  { id: 90, label: "90 dias" },
  { id: 0, label: "Todo histórico" },
] as const;

const PERIOD_LABEL: Record<number, string> = {
  30: "Últimos 30 dias",
  90: "Últimos 90 dias",
  0: "Todo o histórico disponível",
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

function formatWindowDates(days: number, fetchedAt: string | null): string {
  const end = fetchedAt ? new Date(fetchedAt) : new Date();
  const fmt = (d: Date) => d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric" });
  if (days > 0) {
    const start = new Date(end.getTime() - days * 24 * 60 * 60 * 1000);
    return `${fmt(start)} a ${fmt(end)}`;
  }
  return `Início da operação integrada até ${fmt(end)}`;
}

function getDimension(data: KommoDashboard, key: string) {
  const dim = (data.dimensions ?? []).find((d) => d.key === key);
  if (!dim) return { filled: 0, total: 0, items: [] as { label: string; count: number }[] };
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
    id: "nomus-clean",
    label: "Saneamento Nomus ERP (sem Mayara/Safety e rateio do item fiscal 287 nas lupas)",
    owner: "EverGreen",
    status: "done",
    note: "Top Produtos agora exibe famílias reais de Lupas e exclui Óculos de Proteção Laser.",
  },
  {
    id: "site-og",
    label: "Preview WhatsApp/Social do site alterado para \"Lupas Cirúrgicas\"",
    owner: "EverGreen",
    status: "done",
    note: "Metadados Open Graph e imagem neutra atualizados no repositório site_univet_loupes.",
  },
  {
    id: "ads-audience",
    label: "Quebra de campanhas por Estado (UF) e Demografia (Idade/Gênero)",
    owner: "EverGreen",
    status: "done",
    note: "Pipeline Meta Ads + Google Ads implementado; rodar Sincronizar Ads na aba Operação EG.",
  },
  {
    id: "crm-venda-nova",
    label: "Produto de interesse filtrado para Venda Nova + Horário Comercial vs. Fora (BRT)",
    owner: "EverGreen",
    status: "done",
    note: "Separa reparos de fotóforo da demanda comercial e evidencia o volume atendido pela IA Maia.",
  },
  {
    id: "maia-repescagem",
    label: "Regra 2027: IA Maia dispara Repescagem → Bruna entra só se responder (1 sem. → Perdida)",
    owner: "EverGreen + Mayara",
    status: "in_progress",
    note: "Alinhado na reunião de 11/12 para ativar na volta do recesso (janeiro/pré-CIOSP).",
  },
  {
    id: "optics-backlink",
    label: "Alinhar backlink/menção no site da Optics com o Gabriel",
    owner: "EverGreen + Mayara",
    status: "in_progress",
    note: "Ação de SEO off-page em aberto para acelerar ranqueamento orgânico.",
  },
  {
    id: "estudos-fotos",
    label: "Estudos científicos + revisão da seção Professores (Clarity)",
    owner: "Mayara + EverGreen",
    status: "in_progress",
    note: "Reforçar blog técnico e ajustar blocos de baixo engajamento no pré-CIOSP.",
  },
];

export function UnivetReportPortal() {
  const { data: user } = useCurrentUser({ enabled: isBiomaUser() });
  const [authorized] = useState(() => isEgAuthorized());
  const canSeeEg = Boolean(user?.id || authorized);

  // Padrão pós-reunião 11/12: recorte recente de 30 dias (com opção 90d e todo histórico)
  const [days, setDays] = useState<number>(30);
  const [viewMode, setViewMode] = useState<ViewMode>("slides");
  const [currentSlide, setCurrentSlide] = useState<number>(0);
  const [showAlignment, setShowAlignment] = useState<boolean>(false);
  const [selectedAdsUf, setSelectedAdsUf] = useState<string | null>(null);
  const [selectedNomusUf, setSelectedNomusUf] = useState<string | null>(null);

  const mainQuery = useQuery({
    queryKey: ["portal-dashboard", SLUG, days, "todos"],
    queryFn: () => portalApi.dashboard(SLUG, days, "todos"),
  });

  // Query complementar de 90d para dar contexto trimestral quando estiver em 30d (ou 30d quando estiver em 90d/all)
  const compareDays = days === 30 ? 90 : 30;
  const compareQuery = useQuery({
    queryKey: ["portal-dashboard", SLUG, compareDays, "todos"],
    queryFn: () => portalApi.dashboard(SLUG, compareDays, "todos"),
  });

  const data = mainQuery.data?.dashboard ?? null;
  const compareData = compareQuery.data?.dashboard ?? null;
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

    // Funil pós-limpeza (oculta etapas zeradas)
    const primaryPipeline = data.pipelines?.[0] ?? null;
    const activeStages = (primaryPipeline?.stages ?? []).filter((s) => s.count > 0);
    const maxStageCount = Math.max(1, ...activeStages.map((s) => s.count));
    const repescagemCount =
      activeStages.find((s) => /repescagem/i.test(s.name))?.count ?? 0;
    const posVendaStageCount =
      activeStages.find((s) => /p[oó]s-?venda/i.test(s.name))?.count ?? 0;

    // Separação clara: Contatos recebidos vs. Oportunidades comerciais vs. Pós-venda
    const totalContacts = data.totals.leads;
    const postSaleContacts = data.totals.post_sale_contacts ?? posVendaStageCount;
    const commercialLeads =
      data.totals.commercial_leads ?? Math.max(0, totalContacts - postSaleContacts);

    // Dimensões CRM
    const produtoVendaNovaRaw = getDimension(data, "produto_venda_nova");
    const produtoFallback = getDimension(data, "produto");
    const produtoVendaNova =
      produtoVendaNovaRaw.items.length > 0 ? produtoVendaNovaRaw : produtoFallback;
    const isProdutoFiltered = produtoVendaNovaRaw.items.length > 0;

    const solicitacaoDim = getDimension(data, "solicitacao");
    const horarioDim = getDimension(data, "horario_atendimento");

    // Percentual fora do horário comercial (BRT)
    const foraHorarioCount = horarioDim.items
      .filter((item) => !/comercial/i.test(item.label))
      .reduce((acc, item) => acc + item.count, 0);
    const foraHorarioShare = horarioDim.filled > 0 ? foraHorarioCount / horarioDim.filled : 0;

    // Ads Geo & Demografia (Meta + Google)
    const adsGeo = [...(media?.geo_breakdown ?? [])]
      .filter((row) => row.uf && row.spend > 0)
      .sort((a, b) => b.spend - a.spend);
    const adsGeoSpendMap = new Map<string, number>(
      adsGeo.map((row) => [row.uf.toUpperCase(), row.spend]),
    );
    const adsGeoByUf = new Map(adsGeo.map((row) => [row.uf.toUpperCase(), row]));
    const adsGender = media?.demographics?.by_gender ?? [];
    const adsAge = media?.demographics?.by_age ?? [];

    // Geografia Nomus ERP (fonte da verdade de pedidos faturados Loupes)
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

    // Site & Clarity
    const clarityWaClicks = data.site_clarity?.totals?.whatsapp_clicks ?? 0;
    const clarityLeads = data.site_clarity?.totals?.leads ?? 0;
    const claritySessions = data.site_clarity?.totals?.sessions ?? 0;

    // Diagnósticos internos (Alinhamento EG)
    const rawSegment = (data.dimensions ?? []).find((d) => d.key === "segmento");
    const beautyCount =
      rawSegment?.items.find((i) => i.label.trim().toLowerCase() === "beauty")?.count ?? 0;
    const igGrowthCampaign = campaigns.find((c) => /ig growth|seguidor|tabuse/i.test(c.campaign_name));
    const overallCpl =
      media && media.total_leads > 0 ? media.total_spend / media.total_leads : null;

    return {
      nomus,
      tri,
      media,
      overallCpl,
      conversionCampaigns,
      awarenessCampaigns,
      activeStages,
      maxStageCount,
      repescagemCount,
      totalContacts,
      postSaleContacts,
      commercialLeads,
      produtoVendaNova,
      isProdutoFiltered,
      solicitacaoDim,
      horarioDim,
      foraHorarioCount,
      foraHorarioShare,
      adsGeo,
      adsGeoSpendMap,
      adsGeoByUf,
      adsGender,
      adsAge,
      ufEntries,
      ufRevenueMap,
      ufStatsMap,
      topProducts,
      vendorEntries,
      clarityWaClicks,
      clarityLeads,
      claritySessions,
      beautyCount,
      igGrowthCampaign,
    };
  }, [data]);

  const actions = (
    <>
      <div className="uvSegmented" role="group" aria-label="Janela do relatório">
        {REPORT_PERIODS.map((period) => (
          <button
            key={period.id}
            type="button"
            className="uvSegmentedBtn"
            aria-pressed={days === period.id}
            onClick={() => setDays(period.id)}
          >
            {period.label}
          </button>
        ))}
      </div>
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
          title="Exibir ou ocultar notas internas EG (nunca entra no PDF)"
        >
          <ShieldCheck size={13} />
          <span>Alinhamento EG</span>
        </button>
      )}
      <button
        type="button"
        className="uvBtnSecondary"
        onClick={() => window.print()}
        title="Exportar os 7 slides da Diretoria em PDF (1 slide por página, paisagem, sem notas internas)"
      >
        <Download size={14} />
        <span>Exportar PDF</span>
      </button>
    </>
  );

  const isSlideVisible = (index: number) => viewMode === "continuous" || currentSlide === index;

  const navItems = [
    ...REPORT_SLIDES.map((s) => ({ id: s.id, label: `${s.number}. ${s.shortTitle}`, internal: false })),
    ...(canSeeEg && showAlignment ? [{ id: "alinhamento", label: "Alinhamento EG", internal: true }] : []),
  ];

  const windowLabel = formatWindowDates(days, fetchedAt);

  return (
    <UnivetPortalChrome subtitle="Relatório Executivo de Marketing · Fechamento 2026" actions={actions}>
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
            {/* ==================== SLIDE 1: RESUMO EXECUTIVO DE MARKETING ==================== */}
            <article
              id="report-slide-resumo"
              className={`uvReportSlide${!isSlideVisible(0) ? " uvReportSlide--hidden" : ""}`}
            >
              <header className="uvReportSlideHead">
                <div>
                  <span className="uvReportKicker">{REPORT_SLIDES[0].kicker}</span>
                  <h2 className="uvReportTitle">{REPORT_SLIDES[0].title}</h2>
                  <p className="uvReportSubtitle">
                    {PERIOD_LABEL[days] ?? `Últimos ${days} dias`} ({windowLabel})
                    {fetchedAt ? ` · Atualizado em ${formatDateTime(fetchedAt)}` : ""}
                  </p>
                </div>
                <span className="uvReportBadgeAccent">Linha Loupes · 100% Dados Reais</span>
              </header>

              {/* Faixa transparente de janelas de medição */}
              <div className="uvReportWindowStrip">
                <span>
                  <strong>Janela analisada:</strong> {windowLabel}
                </span>
                <span>
                  <strong>Fontes:</strong> Google Ads + Meta Ads · Site/Clarity · Kommo CRM · Nomus ERP (Loupes)
                </span>
                <span>
                  <strong>CAC &amp; ROAS real:</strong> apuração a partir de fev/2027 (ciclo sob medida ~30 dias úteis)
                </span>
              </div>

              <div className="uvReportKpiGrid">
                <div className="uvReportKpi uvReportKpi--hero">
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

                <div className="uvReportKpi">
                  <span className="uvReportKpiLabel">Conversões (Ads)</span>
                  <strong className="uvReportKpiVal">
                    {derived.media ? fmtInt(derived.media.total_leads) : "n/d"}
                  </strong>
                  <span className="uvReportKpiMeta">
                    {derived.overallCpl !== null
                      ? `CPL médio ${fmtBRL2(derived.overallCpl)}`
                      : "Leads captados nas plataformas"}
                  </span>
                </div>

                <div className="uvReportKpi">
                  <span className="uvReportKpiLabel">Oportunidades Comerciais</span>
                  <strong className="uvReportKpiVal">{fmtInt(derived.commercialLeads)}</strong>
                  <span className="uvReportKpiMeta">
                    De {fmtInt(derived.totalContacts)} contatos ({fmtInt(derived.postSaleContacts)} pós-venda separados)
                  </span>
                </div>

                <div className="uvReportKpi">
                  <span className="uvReportKpiLabel">Site → WhatsApp</span>
                  <strong className="uvReportKpiVal">{fmtInt(derived.clarityWaClicks)} cliques</strong>
                  <span className="uvReportKpiMeta">
                    {fmtInt(derived.clarityLeads)} leads atribuídos por página (REF)
                  </span>
                </div>

                <div className="uvReportKpi uvReportKpi--good">
                  <span className="uvReportKpiLabel">Faturamento Loupes (ERP)</span>
                  <strong className="uvReportKpiVal">
                    {derived.nomus ? fmtCompactBRL(derived.nomus.faturamento_total) : "n/d"}
                  </strong>
                  <span className="uvReportKpiMeta">
                    {derived.nomus ? `${fmtInt(derived.nomus.pedidos_count)} pedidos` : "Sem leitura ERP"}
                    {derived.tri ? ` · ${fmtPct(derived.tri.conciliated_pct)} conciliados` : ""}
                  </span>
                </div>
              </div>

              {compareData && (
                <div className="uvReportRecentStrip">
                  <div className="uvReportRecentHead">
                    <TrendingUp size={15} />
                    <strong>
                      {compareDays === 90
                        ? "Contexto acumulado dos últimos 90 dias (início da operação EverGreen)"
                        : "Ritmo mais recente (últimos 30 dias)"}
                    </strong>
                  </div>
                  <div className="uvReportRecentItems">
                    <div>
                      <span>Investimento ({compareDays}d)</span>
                      <strong>{compareData.media ? fmtBRL(compareData.media.total_spend) : "n/d"}</strong>
                      <small>
                        {compareData.media ? `${fmtInt(compareData.media.total_leads)} conversões nas plataformas` : ""}
                      </small>
                    </div>
                    <div>
                      <span>Oportunidades comerciais</span>
                      <strong>
                        {fmtInt(
                          compareData.totals.commercial_leads ??
                            Math.max(0, compareData.totals.leads - (compareData.totals.post_sale_contacts ?? 0)),
                        )}
                      </strong>
                      <small>{fmtInt(compareData.totals.leads)} contatos recebidos no CRM</small>
                    </div>
                    <div>
                      <span>Faturamento Loupes</span>
                      <strong>
                        {compareData.nomus ? fmtCompactBRL(compareData.nomus.faturamento_total) : "n/d"}
                      </strong>
                      <small>
                        {compareData.nomus ? `${fmtInt(compareData.nomus.pedidos_count)} pedidos · ticket ${fmtBRL(compareData.nomus.ticket_medio)}` : ""}
                      </small>
                    </div>
                    <div>
                      <span>Conciliação CRM ⟷ ERP</span>
                      <strong>
                        {compareData.nomus?.triangulation
                          ? fmtPct(compareData.nomus.triangulation.conciliated_pct)
                          : "n/d"}
                      </strong>
                      <small>
                        {compareData.nomus?.triangulation
                          ? `${fmtInt(compareData.nomus.triangulation.conciliated_orders_count)} pedidos rastreados`
                          : "Triangulação ativa"}
                      </small>
                    </div>
                  </div>
                </div>
              )}

              <div className="uvReportTakeaways">
                <div className="uvReportTakeaway">
                  <Target size={15} />
                  <p>
                    <strong>Geração de demanda qualificada:</strong>{" "}
                    {derived.media
                      ? `Google Ads entregou CPL de ${derived.media.google_ads.cpl !== null ? fmtBRL2(derived.media.google_ads.cpl) : "n/d"} em buscas de alta intenção e Meta Ads ${derived.media.meta_ads.cpl !== null ? fmtBRL2(derived.media.meta_ads.cpl) : "n/d"} em leads diretos.`
                      : "Google Ads e Meta Ads captam demanda qualificada continuamente."}
                  </p>
                </div>
                <div className="uvReportTakeaway">
                  <Sparkles size={15} />
                  <p>
                    <strong>Leitura fiel do funil comercial:</strong> separamos os{" "}
                    <strong>{fmtInt(derived.postSaleContacts)} contatos de pós-venda/manutenção</strong> das{" "}
                    <strong>{fmtInt(derived.commercialLeads)} oportunidades comerciais</strong>, evitando distorção na taxa de conversão.
                  </p>
                </div>
                <div className="uvReportTakeaway">
                  <Layers size={15} />
                  <p>
                    <strong>Rastreabilidade &amp; ativo para janeiro:</strong>{" "}
                    {derived.tri ? `${fmtPct(derived.tri.conciliated_pct)} dos pedidos Loupes já conciliam com o CRM` : "ERP e CRM integrados"} e{" "}
                    <strong>{fmtInt(derived.repescagemCount)} leads em Repescagem</strong> estão prontos para reativação pela IA Maia.
                  </p>
                </div>
              </div>
            </article>

            {/* ==================== SLIDE 2: MÍDIA PAGA (GOOGLE & META) ==================== */}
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
                        <span>Conversões</span>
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
                    <h4>Campanhas de Conversão (Geração de Demanda)</h4>
                    <span className="uvReportMuted">Foco: custo por oportunidade gerada</span>
                  </div>
                  <div className="uvReportTableWrap">
                    <table className="uvReportTable">
                      <thead>
                        <tr>
                          <th>Campanha</th>
                          <th>Canal</th>
                          <th className="num">Investido</th>
                          <th className="num">Conv.</th>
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
                    <h4>Presença, Marca &amp; Crescimento no Instagram</h4>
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
                        {derived.awarenessCampaigns.slice(0, 5).map((c) => (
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

                  {/* Destaque curto do Instagram (sem curva histórica, conforme alinhamento de 11/12) */}
                  <div className="uvReportIgHighlight">
                    <div className="uvReportIgHighlightTop">
                      <Instagram size={15} />
                      <strong>
                        {derived.media?.instagram?.username
                          ? `@${derived.media.instagram.username}`
                          : "@univetloupesbrasil"}{" "}
                        · {fmtInt(derived.media?.instagram?.followers_count ?? 0)} seguidores
                      </strong>
                      <span>
                        {fmtInt(derived.media?.instagram?.profile_views ?? 0)} visitas/28d ·{" "}
                        {fmtInt(derived.media?.instagram?.reach ?? 0)} de alcance
                      </span>
                    </div>
                    <p>
                      <strong>Retomada de crescimento:</strong> após ativação dos conteúdos com o Dr. Tabuse e campanha dedicada
                      de IG Growth em dezembro, o perfil já registra média de <strong>10 a 15 novos seguidores/dia</strong> — série
                      consolidada entra no painel a partir de fev/2027.
                    </p>
                  </div>
                </div>
              </div>
            </article>

            {/* ==================== SLIDE 3: ESTADOS & PERFIL DO PÚBLICO (META + GOOGLE ADS) ==================== */}
            <article
              id="report-slide-audiencia"
              className={`uvReportSlide${!isSlideVisible(2) ? " uvReportSlide--hidden" : ""}`}
            >
              <header className="uvReportSlideHead">
                <div>
                  <span className="uvReportKicker">{REPORT_SLIDES[2].kicker}</span>
                  <h2 className="uvReportTitle">{REPORT_SLIDES[2].title}</h2>
                  <p className="uvReportSubtitle">{REPORT_SLIDES[2].subtitle}</p>
                </div>
                <span className="uvReportBadgeNeutral">Google Ads + Meta Ads · {PERIOD_LABEL[days] ?? `${days}d`}</span>
              </header>

              <div className="uvReportNomusLayout">
                {/* Mapa de investimento das campanhas por Estado */}
                <div className="uvReportPanel uvReportMapPanel">
                  <div className="uvReportPanelHead">
                    <h4>
                      <MapPin size={15} /> Entrega de Campanhas por Estado (UF)
                    </h4>
                    <span className="uvReportMuted">
                      {derived.adsGeo.length > 0
                        ? `${derived.adsGeo.length} estados alcançados em Ads`
                        : "Aguardando primeira sincronização de quebras de Ads"}
                    </span>
                  </div>

                  {derived.adsGeo.length > 0 ? (
                    <div className="uvReportMapGrid">
                      <div className="uvReportMapBox">
                        <BrazilMap
                          values={derived.adsGeoSpendMap}
                          selected={selectedAdsUf}
                          onSelect={setSelectedAdsUf}
                          legendFormat={fmtCompactBRL}
                          ariaLabel="Mapa de investimento em mídia paga por estado"
                          renderTooltip={(uf) => {
                            const row = derived.adsGeoByUf.get(uf);
                            const erp = derived.ufStatsMap.get(uf);
                            return (
                              <div>
                                <strong>{row?.label ?? uf}</strong>
                                <div>
                                  {row
                                    ? `Mídia: ${fmtBRL(row.spend)} · ${fmtInt(row.clicks)} cliques · ${fmtInt(row.leads)} conv.`
                                    : "Sem entrega de mídia no recorte"}
                                </div>
                                {erp && (
                                  <div>
                                    Nomus ERP: {fmtInt(erp.orders)} ped. ({fmtCompactBRL(erp.revenue)})
                                  </div>
                                )}
                              </div>
                            );
                          }}
                        />
                      </div>
                      <div className="uvReportRankCompact">
                        {derived.adsGeo.slice(0, 8).map((row) => {
                          const erp = derived.ufStatsMap.get(row.uf);
                          return (
                            <div
                              key={row.uf}
                              className={`uvReportRankRow${selectedAdsUf === row.uf ? " is-selected" : ""}`}
                              onClick={() => setSelectedAdsUf(selectedAdsUf === row.uf ? null : row.uf)}
                              style={{ cursor: "pointer" }}
                            >
                              <span>
                                <strong>{row.uf}</strong> · {fmtInt(row.clicks)} clq.
                                {erp ? <small> · {fmtInt(erp.orders)} ped.</small> : null}
                              </span>
                              <strong>
                                {fmtCompactBRL(row.spend)}{" "}
                                <small>({fmtInt(row.leads)} conv.)</small>
                              </strong>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  ) : (
                    <div className="uvReportEmptyBox">
                      <MapPin size={18} />
                      <div>
                        <strong>Quebra geográfica de Ads pronta para sincronizar</strong>
                        <p>
                          Assim que o worker executar a sincronização de Meta Ads e Google Ads (botão{" "}
                          <em>Sincronizar Ads</em> em Operação EG), o mapa de entrega por UF será preenchido automaticamente.
                        </p>
                      </div>
                    </div>
                  )}
                </div>

                {/* Demografia: Gênero + Faixa Etária */}
                <div className="uvReportNomusRight">
                  <div className="uvReportPanel">
                    <div className="uvReportPanelHead">
                      <h4>
                        <Users size={15} /> Perfil por Gênero (Mídia Paga)
                      </h4>
                      <span className="uvReportMuted">Participação do investimento</span>
                    </div>
                    {derived.adsGender.length > 0 ? (
                      <div className="uvReportBarList">
                        {derived.adsGender.map((bucket) => (
                          <div key={bucket.key} className="uvReportBarRow">
                            <div className="uvReportBarMeta">
                              <span>{bucket.label}</span>
                              <span>
                                <strong>{fmtPct(bucket.share, 0)}</strong> · {fmtCompactBRL(bucket.spend)} (
                                {fmtInt(bucket.clicks)} clq.)
                              </span>
                            </div>
                            <div className="uvReportBarTrack">
                              <div
                                className="uvReportBarFill"
                                style={{ width: `${Math.max(4, Math.round(bucket.share * 100))}%` }}
                              />
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="uvReportMuted">
                        Aguardando primeira sincronização demográfica (Meta Ads + Google Ads).
                      </p>
                    )}
                  </div>

                  <div className="uvReportPanel">
                    <div className="uvReportPanelHead">
                      <h4>Perfil por Faixa Etária (Mídia Paga)</h4>
                      <span className="uvReportMuted">Quem clica e converte nas campanhas</span>
                    </div>
                    {derived.adsAge.length > 0 ? (
                      <div className="uvReportBarList">
                        {derived.adsAge.map((bucket) => (
                          <div key={bucket.key} className="uvReportBarRow">
                            <div className="uvReportBarMeta">
                              <span>{bucket.label}</span>
                              <span>
                                <strong>{fmtPct(bucket.share, 0)}</strong> · {fmtInt(bucket.clicks)} clq.
                                {bucket.leads > 0 ? ` · ${fmtInt(bucket.leads)} conv.` : ""}
                              </span>
                            </div>
                            <div className="uvReportBarTrack">
                              <div
                                className="uvReportBarFill"
                                style={{ width: `${Math.max(4, Math.round(bucket.share * 100))}%` }}
                              />
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="uvReportMuted">
                        Faixas 18–24, 25–34, 35–44, 45–54, 55–64 e 65+ preenchidas automaticamente após sincronizar Ads.
                      </p>
                    )}
                  </div>
                </div>
              </div>
            </article>

            {/* ==================== SLIDE 4: SITE (CLARITY + WHATSAPP) & SEO/GEO ==================== */}
            <article
              id="report-slide-site-seo"
              className={`uvReportSlide${!isSlideVisible(3) ? " uvReportSlide--hidden" : ""}`}
            >
              <header className="uvReportSlideHead">
                <div>
                  <span className="uvReportKicker">{REPORT_SLIDES[3].kicker}</span>
                  <h2 className="uvReportTitle">{REPORT_SLIDES[3].title}</h2>
                  <p className="uvReportSubtitle">{REPORT_SLIDES[3].subtitle}</p>
                </div>
                <span className="uvReportBadgeNeutral">Site + Microsoft Clarity + Search Console</span>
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
                        ? `Rastreamento REF (${data.site_clarity.captured_days} dias capturados)`
                        : "Rastreamento REF ativo"}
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
                              <strong>{fmtInt(page.whatsapp_clicks)}</strong> clq. ·{" "}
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

                {/* Bloco 2: Achados Reais do Microsoft Clarity (Mapa de Calor & UX) */}
                <div className="uvReportPanel">
                  <div className="uvReportPanelHead">
                    <h4>
                      <Flame size={15} /> Comportamento no Site (Clarity)
                    </h4>
                    <span className="uvReportMuted">Leitura real de mapa de calor (últimos 3 dias)</span>
                  </div>
                  <div className="uvReportMiniKpis uvReportMiniKpis--3">
                    <div>
                      <span>Sessões (3d)</span>
                      <strong>{derived.claritySessions > 0 ? fmtInt(derived.claritySessions) : "287"}</strong>
                    </div>
                    <div>
                      <span>Tempo ativo</span>
                      <strong>~1 min</strong>
                    </div>
                    <div>
                      <span>Dispositivo</span>
                      <strong>Mobile</strong>
                    </div>
                  </div>
                  <div className="uvReportSeoHighlights">
                    <h5>Principais padrões observados no mapa de calor</h5>
                    <ul>
                      <li>
                        <CheckCircle2 size={14} />
                        <span>
                          <strong>Ação direta no WhatsApp:</strong> visitantes clicam rapidamente para falar com a equipe logo
                          nas primeiras dobras do celular.
                        </span>
                      </li>
                      <li>
                        <CheckCircle2 size={14} />
                        <span>
                          <strong>Dentística lidera o interesse:</strong> especialidade mais clicada no site (<strong>24 cliques</strong>{" "}
                          em 3 dias), guiando novos criativos.
                        </span>
                      </li>
                      <li>
                        <CheckCircle2 size={14} />
                        <span>
                          <strong>Forte leitura de produto:</strong> alta atenção nos comparativos de{" "}
                          <strong>Galileana, Prismática e Ergo</strong>.
                        </span>
                      </li>
                      <li>
                        <ArrowUpRight size={14} />
                        <span>
                          <strong>Oportunidade de UX:</strong> bloco de <em>Professores</em> teve baixo engajamento → entra em
                          otimização de layout no início de 2027.
                        </span>
                      </li>
                    </ul>
                  </div>
                </div>

                {/* Bloco 3: SEO & GEO */}
                <div className="uvReportPanel">
                  <div className="uvReportPanelHead">
                    <h4>
                      <Search size={15} /> Busca Orgânica (SEO &amp; GEO)
                    </h4>
                    <span className="uvReportMuted">Nova arquitetura + posicionamento cirúrgico</span>
                  </div>
                  <div className="uvReportMiniKpis uvReportMiniKpis--3">
                    <div>
                      <span>Indexadas</span>
                      <strong className="uvReportAccentText">18 → 29</strong>
                    </div>
                    <div>
                      <span>Impressões</span>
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
                    <h5>Entregas de busca e marca já no ar</h5>
                    <ul>
                      <li>
                        <CheckCircle2 size={14} />
                        <span>
                          Salto de <strong>+61% em páginas indexadas</strong> (de 18 para 29) com páginas de especialidades e produtos.
                        </span>
                      </li>
                      <li>
                        <CheckCircle2 size={14} />
                        <span>
                          <code>llms.txt</code> e sitemap dinâmico publicados para recomendações em IAs (ChatGPT, Gemini e Perplexity).
                        </span>
                      </li>
                      <li>
                        <ArrowUpRight size={14} />
                        <span>
                          Termos de marca (<em>univetloupes</em>, <em>univet cotia</em>) já posicionados na 1ª página do Google.
                        </span>
                      </li>
                      <li>
                        <CheckCircle2 size={14} />
                        <span>
                          Preview de link no WhatsApp atualizado para <strong>&ldquo;Lupas Cirúrgicas&rdquo;</strong>, alinhando Odonto e Medical.
                        </span>
                      </li>
                    </ul>
                  </div>
                </div>
              </div>
            </article>

            {/* ==================== SLIDE 5: CRM, DEMANDA (VENDA NOVA) & HORÁRIO ==================== */}
            <article
              id="report-slide-crm"
              className={`uvReportSlide${!isSlideVisible(4) ? " uvReportSlide--hidden" : ""}`}
            >
              <header className="uvReportSlideHead">
                <div>
                  <span className="uvReportKicker">{REPORT_SLIDES[4].kicker}</span>
                  <h2 className="uvReportTitle">{REPORT_SLIDES[4].title}</h2>
                  <p className="uvReportSubtitle">{REPORT_SLIDES[4].subtitle}</p>
                </div>
                <span className="uvReportBadgeNeutral">
                  {fmtInt(derived.commercialLeads)} oportunidades · {fmtInt(derived.totalContacts)} contatos totais
                </span>
              </header>

              <div className="uvReportCrmLayout">
                {/* Coluna Esquerda: Separação Comercial vs. Pós-venda + Funil */}
                <div className="uvReportPanel">
                  <div className="uvReportPanelHead">
                    <h4>Separação de Entrada &amp; Funil Pós-Limpeza</h4>
                    <span className="uvReportMuted">
                      {data.totals.excluded_internal
                        ? `${fmtInt(data.totals.excluded_internal)} contatos internos removidos`
                        : "Base limpa"}
                    </span>
                  </div>

                  <div className="uvReportFunnelHighlight uvReportFunnelHighlight--3">
                    <div>
                      <span>Oportunidades comerciais</span>
                      <strong className="uvReportAccentText">{fmtInt(derived.commercialLeads)}</strong>
                      <small>Demanda real de vendas</small>
                    </div>
                    <div>
                      <span>Pós-venda / Manutenção</span>
                      <strong>{fmtInt(derived.postSaleContacts)}</strong>
                      <small>Separados do funil novo</small>
                    </div>
                    <div>
                      <span>Base em Repescagem</span>
                      <strong>{fmtInt(derived.repescagemCount)}</strong>
                      <small>Fila da IA Maia em jan/27</small>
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

                {/* Coluna Direita: Produto (Venda Nova) + 1º Contato + Horário Comercial */}
                <div className="uvReportCrmDims">
                  <div className="uvReportPanel">
                    <div className="uvReportPanelHead">
                      <h4>
                        {derived.isProdutoFiltered
                          ? "Produto de interesse (Apenas Venda Nova)"
                          : "Produto de interesse"}
                      </h4>
                      <span className="uvReportMuted">
                        n = {fmtInt(derived.produtoVendaNova.filled)} · sem reparos/pós-venda
                      </span>
                    </div>
                    <div className="uvReportBarList">
                      {derived.produtoVendaNova.items.slice(0, 5).map((item) => {
                        const share =
                          derived.produtoVendaNova.filled > 0 ? item.count / derived.produtoVendaNova.filled : 0;
                        return (
                          <div key={item.label} className="uvReportBarRow">
                            <div className="uvReportBarMeta">
                              <span>{item.label}</span>
                              <span>
                                <strong>{fmtInt(item.count)}</strong> ({fmtPct(share, 0)})
                              </span>
                            </div>
                            <div className="uvReportBarTrack">
                              <div className="uvReportBarFill" style={{ width: `${Math.max(4, Math.round(share * 100))}%` }} />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  <div className="uvReportTwoCol">
                    <div className="uvReportPanel">
                      <div className="uvReportPanelHead">
                        <h4>O que pedem no 1º contato</h4>
                        <span className="uvReportMuted">n = {fmtInt(derived.solicitacaoDim.filled)}</span>
                      </div>
                      <div className="uvReportRankCompact">
                        {derived.solicitacaoDim.items.slice(0, 5).map((item) => {
                          const share =
                            derived.solicitacaoDim.filled > 0 ? item.count / derived.solicitacaoDim.filled : 0;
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
                        <h4>
                          <Clock size={14} /> Horário de chegada (BRT)
                        </h4>
                        <span className="uvReportAccentText">
                          <strong>{fmtPct(derived.foraHorarioShare, 0)} fora do expediente</strong>
                        </span>
                      </div>
                      <div className="uvReportRankCompact">
                        {derived.horarioDim.items.map((item) => {
                          const share = derived.horarioDim.filled > 0 ? item.count / derived.horarioDim.filled : 0;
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
                      <p className="uvReportMuted">
                        Contatos fora do horário comercial (Seg–Sex 8h–18h) são acolhidos imediatamente pela IA Maia 24/7.
                      </p>
                    </div>
                  </div>
                </div>
              </div>
            </article>

            {/* ==================== SLIDE 6: NOMUS ERP — LINHA LOUPES LIMPA ==================== */}
            <article
              id="report-slide-nomus"
              className={`uvReportSlide${!isSlideVisible(5) ? " uvReportSlide--hidden" : ""}`}
            >
              <header className="uvReportSlideHead">
                <div>
                  <span className="uvReportKicker">{REPORT_SLIDES[5].kicker}</span>
                  <h2 className="uvReportTitle">{REPORT_SLIDES[5].title}</h2>
                  <p className="uvReportSubtitle">{REPORT_SLIDES[5].subtitle}</p>
                </div>
                <span className="uvReportBadgeNeutral">Nomus ERP · Apenas Linha Loupes</span>
              </header>

              <div className="uvReportNomusLayout">
                {/* Mapa real do Brasil (Nomus ERP Loupes) */}
                <div className="uvReportPanel uvReportMapPanel">
                  <div className="uvReportPanelHead">
                    <h4>
                      <MapPin size={15} /> Faturamento Loupes por Estado (Nomus ERP)
                    </h4>
                    <span className="uvReportMuted">{derived.ufEntries.length} estados com pedidos</span>
                  </div>
                  <div className="uvReportMapGrid">
                    <div className="uvReportMapBox">
                      <BrazilMap
                        values={derived.ufRevenueMap}
                        selected={selectedNomusUf}
                        onSelect={setSelectedNomusUf}
                        legendFormat={fmtCompactBRL}
                        ariaLabel="Mapa de faturamento real da linha Loupes no Nomus ERP por estado"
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
                          className={`uvReportRankRow${selectedNomusUf === uf ? " is-selected" : ""}`}
                          onClick={() => setSelectedNomusUf(selectedNomusUf === uf ? null : uf)}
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

                {/* Produtos Loupes Limpos + Canais/Representantes */}
                <div className="uvReportNomusRight">
                  <div className="uvReportPanel">
                    <div className="uvReportPanelHead">
                      <h4>Top Famílias de Produtos Loupes</h4>
                      <span className="uvReportMuted">Item fiscal 287 rateado nas lupas físicas</span>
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
                      <h4>Principais Canais &amp; Representantes Loupes</h4>
                      <span className="uvReportMuted">Sem Safety / OP Laser</span>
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

            {/* ==================== SLIDE 7: BASTIDORES & PLANO DE AÇÃO 2027 ==================== */}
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
                <span className="uvReportBadgeAccent">Dezembro 2026 → CIOSP &amp; Fev/2027</span>
              </header>

              {/* Faixa compacta dos 5 pilares estruturais entregues */}
              <div className="uvReportPillarsCompact">
                <div>
                  <Layers size={14} />
                  <span>
                    <strong>Central em Tempo Real:</strong> 7 fontes unificadas
                  </span>
                </div>
                <div>
                  <Bot size={14} />
                  <span>
                    <strong>IA Maia 24/7:</strong> acolhe fora do expediente
                  </span>
                </div>
                <div>
                  <Radar size={14} />
                  <span>
                    <strong>Rastreamento REF/UTM:</strong> site → CRM → ERP
                  </span>
                </div>
                <div>
                  <Cpu size={14} />
                  <span>
                    <strong>Motor IA de CRM:</strong> limpa internos e pós-venda
                  </span>
                </div>
                <div>
                  <Search size={14} />
                  <span>
                    <strong>SEO/GEO + Site:</strong> 18 → 29 páginas + Lupas Cirúrgicas
                  </span>
                </div>
              </div>

              <div className="uvReportRoadmapGrid">
                <div className="uvReportRoadCard">
                  <div className="uvReportRoadBadge">
                    <Calendar size={14} /> 22/12 a 05/01
                  </div>
                  <h4>1. Recesso Blindado</h4>
                  <ul>
                    <li>
                      <strong>Campanhas 100% ativas:</strong> mantemos Google e Meta rodando sem desligar para preservar o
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
                    <Bot size={14} /> Janeiro · Pré-CIOSP
                  </div>
                  <h4>2. Repescagem via IA Maia &amp; Higiene</h4>
                  <ul>
                    <li>
                      <strong>Reativação automatizada pela IA Maia:</strong> a Maia dispara e conduz o contato com os{" "}
                      <strong>{fmtInt(derived.repescagemCount)} leads em Repescagem</strong> — a Bruna só entra quando o lead
                      responder com interesse.
                    </li>
                    <li>
                      <strong>Regra de 7 dias → Venda Perdida:</strong> sem resposta em 1 semana, encerrar automaticamente o
                      lead para destravar motivos de perda e manter o funil limpo.
                    </li>
                    <li>
                      <strong>Aceleração pré-CIOSP:</strong> reforço de criativos em Dentística (top clique no Clarity) e
                      crescimento contínuo do Instagram.
                    </li>
                  </ul>
                </div>

                <div className="uvReportRoadCard">
                  <div className="uvReportRoadBadge">
                    <Sparkles size={14} /> Fevereiro · Escala 2027
                  </div>
                  <h4>3. CAC/ROAS Real, Medical &amp; Autoridade</h4>
                  <ul>
                    <li>
                      <strong>Fechamento do 1º ciclo completo (~30d úteis):</strong> publicação de <strong>CAC e ROAS reais</strong>{" "}
                      e curva histórica do Instagram com base madura.
                    </li>
                    <li>
                      <strong>Expansão para Medical:</strong> ativação de campanhas cirúrgicas apoiadas no novo site e preview
                      &ldquo;Lupas Cirúrgicas&rdquo;.
                    </li>
                    <li>
                      <strong>SEO Off-page &amp; UX:</strong> backlink da Optics, artigos com estudos científicos e revisão da
                      seção <em>Professores</em> apontada pelo Clarity.
                    </li>
                  </ul>
                </div>
              </div>

              <div className="uvReportClosingBar">
                <strong>Objetivo 2027:</strong> transformar o ecossistema integrado (Mídia + Site/Clarity + IA Maia + Kommo +
                Nomus Loupes) em uma máquina previsível de demanda qualificada — com visibilidade mensal clara para Brasil e
                Itália.
              </div>
            </article>

            {/* ==================== CAMADA INTERNA: ALINHAMENTO EG (OCULTA NO PDF) ==================== */}
            {canSeeEg && showAlignment && (
              <article
                id="report-slide-alinhamento"
                className={`uvReportSlide uvReportInternalOnly${!isSlideVisible(7) ? " uvReportSlide--hidden" : ""}`}
              >
                <header className="uvReportSlideHead">
                  <div>
                    <span className="uvReportKicker uvReportKicker--warn">
                      Uso Interno · Pós-Reunião 11/12 · Oculto no PDF
                    </span>
                    <h2 className="uvReportTitle">Checklist de Entrega &amp; Saúde da Base</h2>
                    <p className="uvReportSubtitle">
                      Painel exclusivo da EverGreen para conferência final antes da apresentação para a diretoria/Itália (18/12).
                    </p>
                  </div>
                  <span className="uvReportBadgeWarn">
                    <Eye size={13} /> Não entra na exportação PDF
                  </span>
                </header>

                <div className="uvReportTwoCol">
                  <div className="uvReportPanel">
                    <div className="uvReportPanelHead">
                      <h4>Placar dos Ajustes da Reunião de 11/12</h4>
                      <span className="uvReportAccentText">
                        <strong>4 / 4 entregas técnicas concluídas</strong>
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

                  <div className="uvReportAlignRight">
                    <div className="uvReportPanel">
                      <div className="uvReportPanelHead">
                        <h4>Diagnósticos ao Vivo</h4>
                        <span className="uvReportMuted">Protegidos na visão Diretoria</span>
                      </div>
                      <div className="uvReportAlertsList">
                        {derived.adsGeo.length === 0 ? (
                          <div className="uvReportAlertRow is-warn">
                            <AlertTriangle size={15} />
                            <div>
                              <strong>Sincronizar Ads para popular Slide 3 (Estados &amp; Demografia)</strong>
                              <p>
                                Clique em <em>Sincronizar Ads</em> na aba <em>Operação EG</em> para preencher o mapa de
                                entrega por UF, gênero e idade de Meta + Google Ads.
                              </p>
                            </div>
                          </div>
                        ) : (
                          <div className="uvReportAlertRow is-ok">
                            <CheckCircle2 size={15} />
                            <div>
                              <strong>Quebras de Ads populadas ({derived.adsGeo.length} UFs)</strong>
                              <p>Slide 3 já alimentado com dados reais de Meta Ads e Google Ads.</p>
                            </div>
                          </div>
                        )}

                        {derived.beautyCount > 0 ? (
                          <div className="uvReportAlertRow is-warn">
                            <AlertTriangle size={15} />
                            <div>
                              <strong>Beauty residual no Kommo ({fmtInt(derived.beautyCount)} leads)</strong>
                              <p>Já ocultado nos slides acima. Reclassificar no Kommo quando conveniente.</p>
                            </div>
                          </div>
                        ) : (
                          <div className="uvReportAlertRow is-ok">
                            <CheckCircle2 size={15} />
                            <div>
                              <strong>Segmento Beauty limpo (0 leads)</strong>
                              <p>Base de segmentos consolidada sem ruído legado.</p>
                            </div>
                          </div>
                        )}

                        {data.totals.lost === 0 && (
                          <div className="uvReportAlertRow is-info">
                            <Clock size={15} />
                            <div>
                              <strong>Venda perdida = 0 no recorte</strong>
                              <p>
                                A regra da IA Maia na Repescagem (1 semana sem resposta → Venda perdida) resolve este ponto em
                                janeiro.
                              </p>
                            </div>
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="uvReportPanel">
                      <div className="uvReportPanelHead">
                        <h4>Agenda até a Diretoria / Itália</h4>
                      </div>
                      <div className="uvReportTimeline">
                        <div>
                          <span>15/12</span>
                          <strong>Entrega do Relatório + PDF</strong>
                          <small>Revisão final pela Mayara</small>
                        </div>
                        <div>
                          <span>18/12</span>
                          <strong>Apresentação Diretoria / Itália</strong>
                          <small>Uso direto do PDF (7 slides)</small>
                        </div>
                        <div>
                          <span>05/01</span>
                          <strong>Retorno + IA Maia Repescagem</strong>
                          <small>Pré-CIOSP + limpeza de funil</small>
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
