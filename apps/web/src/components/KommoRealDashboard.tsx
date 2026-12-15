import React, { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  ExternalLink,
  Instagram,
  Minus,
  Play,
  RefreshCw,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { api, KommoDashboard, MediaCampaignItem, MediaCreativeItem } from "../lib/api";
import { BRAZIL_STATES } from "../data/univet/brazilStatesGeo";
import { BrazilMap, Sparkline, StackedColumns, TERRITORY_COLORS, toUfCode } from "../views/univet/UnivetCharts";

export type SegmentId = "todos" | "odonto" | "medicina";

const PERIODS = [
  { id: 30, label: "30 dias" },
  { id: 90, label: "90 dias" },
  { id: 180, label: "6 meses" },
  { id: 0, label: "Todo o histórico" },
];

const SEGMENTS: { id: SegmentId; label: string }[] = [
  { id: "todos", label: "Geral" },
  { id: "odonto", label: "Odonto" },
  { id: "medicina", label: "Medicina" },
];

type MapMetric = "revenue" | "orders" | "leads" | "convRate";
type PlatformFilter = "todas" | "google_ads" | "meta_ads";
type CreativeSort = "spend" | "leads" | "cpl";
type CreativeStatusFilter = "active" | "all";

const CREATIVE_STATUS_OPTIONS: { id: CreativeStatusFilter; label: string }[] = [
  { id: "active", label: "Em veiculação" },
  { id: "all", label: "Todos (90d)" },
];

const MAP_METRICS: { id: MapMetric; label: string; format: (v: number) => string }[] = [
  { id: "revenue", label: "Faturamento", format: (v) => fmtCompactBRL(v) },
  { id: "orders", label: "Pedidos", format: (v) => fmtInt(v) },
  { id: "leads", label: "Leads", format: (v) => fmtInt(v) },
  { id: "convRate", label: "Conversão", format: (v) => fmtPct(v) },
];

const PLATFORM_OPTIONS: { id: PlatformFilter; label: string }[] = [
  { id: "todas", label: "Todas" },
  { id: "google_ads", label: "Google Ads" },
  { id: "meta_ads", label: "Meta Ads" },
];

const CREATIVE_SORTS: { id: CreativeSort; label: string }[] = [
  { id: "spend", label: "Maior investimento" },
  { id: "leads", label: "Mais conversões" },
  { id: "cpl", label: "Menor CPL" },
];

const RANKED_DIMENSIONS = [
  "origem",
  "produto_venda_nova",
  "produto",
  "horario_atendimento",
  "solicitacao",
  "tipo_atendimento",
  "tipo_comprador",
] as const;
const CREATIVES_COLLAPSED = 8;

const PLATFORM_META: Record<string, { label: string; color: string }> = {
  google_ads: { label: "Google Ads", color: "var(--uv-series-1)" },
  meta_ads: { label: "Meta Ads", color: "var(--uv-series-2)" },
};

const CHANNEL_COLOR: Record<string, string> = {
  paga: "var(--uv-series-1)",
  organica: "var(--uv-series-3)",
  relacionamento: "var(--uv-series-2)",
};

const FORMAT_LABEL: Record<string, string> = {
  search: "Anúncio de pesquisa",
  imagem: "Imagem",
  video: "Vídeo",
  carrossel: "Carrossel",
};

const INSIGHT_TONE: Record<string, { label: string; icon: React.ReactNode }> = {
  oportunidade: { label: "Oportunidade", icon: <TrendingUp size={13} /> },
  risco: { label: "Atenção", icon: <AlertTriangle size={13} /> },
  destaque: { label: "Destaque", icon: <Sparkles size={13} /> },
};

const PROVIDER_LABELS: Record<string, string> = {
  google_ads: "Google Ads",
  meta_ads: "Meta Ads",
  instagram_organic: "Instagram Orgânico",
  ga4: "Google Analytics 4",
  search_console: "Search Console",
  gtm: "Google Tag Manager",
};

export function formatDateTime(value: string | number | null) {
  if (!value) return "n/d";
  const date = typeof value === "number" ? new Date(value * 1000) : new Date(value);
  return date.toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function fmtInt(value: number) {
  return Math.round(value).toLocaleString("pt-BR");
}

function fmtBRL(value: number) {
  return `R$ ${Math.round(value).toLocaleString("pt-BR")}`;
}

function fmtCompactBRL(value: number) {
  if (value >= 1_000_000) return `R$ ${(value / 1_000_000).toLocaleString("pt-BR", { maximumFractionDigits: 2 })} mi`;
  if (value >= 10_000) return `R$ ${(value / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 0 })} mil`;
  if (value >= 1000) return `R$ ${(value / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} mil`;
  return fmtBRL(value);
}

function fmtPct(value: number, digits = 1) {
  return `${(value * 100).toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits })}%`;
}

function fmtDelta(current: number | null | undefined, previous: number | null | undefined, goodWhen: "up" | "down" = "up") {
  if (current == null || previous == null || previous <= 0) return null;
  const pct = ((current - previous) / previous) * 100;
  if (!Number.isFinite(pct) || Math.abs(pct) < 0.05) return null;
  const up = pct > 0;
  const good = goodWhen === "up" ? up : !up;
  return (
    <span className={`uvDelta ${good ? "uvDeltaGood" : "uvDeltaBad"}`}>
      {up ? <ArrowUpRight size={13} /> : <ArrowDownRight size={13} />}
      {Math.abs(pct).toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%
    </span>
  );
}

export function PeriodSegmented({ value, onChange }: { value: number; onChange: (id: number) => void }) {
  return (
    <div className="uvSegmented" role="group" aria-label="Período">
      {PERIODS.map((period) => (
        <button
          key={period.id}
          type="button"
          className="uvSegmentedBtn"
          aria-pressed={value === period.id}
          onClick={() => onChange(period.id)}
        >
          {period.label}
        </button>
      ))}
    </div>
  );
}

export function SegmentSegmented({ value, onChange }: { value: SegmentId; onChange: (id: SegmentId) => void }) {
  return (
    <div className="uvSegmented" role="group" aria-label="Segmento">
      {SEGMENTS.map((seg) => (
        <button
          key={seg.id}
          type="button"
          className="uvSegmentedBtn"
          aria-pressed={value === seg.id}
          onClick={() => onChange(seg.id)}
        >
          {seg.label}
        </button>
      ))}
    </div>
  );
}

function Segmented<T extends string>({
  options,
  value,
  onChange,
  label,
}: {
  options: { id: T; label: string }[];
  value: T;
  onChange: (id: T) => void;
  label: string;
}) {
  return (
    <div className="uvSegmented" role="group" aria-label={label}>
      {options.map((opt) => (
        <button
          key={opt.id}
          type="button"
          className="uvSegmentedBtn"
          aria-pressed={value === opt.id}
          onClick={() => onChange(opt.id)}
        >
          {opt.label}
        </button>
      ))}
    </div>
  );
}

interface RailSection {
  id: string;
  label: string;
}

function SectionRail({ sections }: { sections: RailSection[] }) {
  const [activeId, setActiveId] = useState<string>(sections[0]?.id ?? "");

  useEffect(() => {
    if (sections.length === 0 || typeof IntersectionObserver === "undefined") return;
    const elements = sections
      .map((s) => document.getElementById(s.id))
      .filter((el): el is HTMLElement => el !== null);
    if (elements.length === 0) return;

    const ratios = new Map<string, number>();
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          ratios.set(entry.target.id, entry.isIntersecting ? entry.intersectionRatio : 0);
        }
        let bestId = "";
        let bestScore = 0;
        for (const s of sections) {
          const score = ratios.get(s.id) ?? 0;
          if (score > bestScore) {
            bestScore = score;
            bestId = s.id;
          }
        }
        if (bestId) setActiveId(bestId);
      },
      { rootMargin: "-18% 0px -55% 0px", threshold: [0, 0.15, 0.4, 0.7] },
    );

    elements.forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  }, [sections]);

  if (sections.length < 3) return null;

  return (
    <nav className="uvSectionRail" aria-label="Navegação rápida das seções">
      <div className="uvSectionRailBars" aria-hidden="true">
        {sections.map((sec) => (
          <span
            key={`bar-${sec.id}`}
            className={`uvSectionRailTick${activeId === sec.id ? " is-active" : ""}`}
          />
        ))}
      </div>
      <div className="uvSectionRailPanel">
        <span className="uvSectionRailHead">Seções do painel</span>
        <ul>
          {sections.map((sec) => (
            <li key={sec.id}>
              <a
                href={`#${sec.id}`}
                className={activeId === sec.id ? "is-active" : undefined}
                onClick={(e) => {
                  e.preventDefault();
                  const target = document.getElementById(sec.id);
                  if (target) {
                    target.scrollIntoView({ behavior: "smooth", block: "start" });
                    setActiveId(sec.id);
                  }
                }}
              >
                {sec.label}
              </a>
            </li>
          ))}
        </ul>
      </div>
    </nav>
  );
}

function CardHeader({ title, subtitle, children }: { title: string; subtitle?: string; children?: React.ReactNode }) {
  return (
    <header className="uvCardHeader">
      <div>
        <h3 className="uvCardTitle">{title}</h3>
        {subtitle && <p className="uvCardSubtitle">{subtitle}</p>}
      </div>
      {children}
    </header>
  );
}

function InlineBar({ share, color = "var(--uv-accent)" }: { share: number; color?: string }) {
  const pct = Number.isFinite(share) ? Math.max(0, Math.min(100, share * 100)) : 0;
  const width = pct > 0 ? Math.max(pct, 2) : 0;
  return (
    <span
      className="uvInlineBar"
      style={{ width: `${width}%`, background: color }}
      aria-hidden="true"
    />
  );
}

function Sources({ data, subdomain }: { data: KommoDashboard; subdomain: string | null }) {
  const mediaSources = data.media?.sources ?? [];
  const nomus = data.nomus;
  const g = mediaSources.find((s) => s.provider === "google_ads");
  const m = mediaSources.find((s) => s.provider === "meta_ads");
  const ig = mediaSources.find((s) => s.provider === "instagram_organic");
  const ga4 = mediaSources.find((s) => s.provider === "ga4");
  const gsc = mediaSources.find((s) => s.provider === "search_console");

  const sources = [
    {
      name: "Kommo CRM",
      detail: subdomain ? `${subdomain}.kommo.com` : "Subdomínio conectado",
      on: true,
      state: `${fmtInt(data.totals.leads_all_time)} leads no histórico`,
    },
    {
      name: "Nomus ERP",
      detail: nomus?.configured ? `${fmtInt(nomus.pedidos_count)} pedidos no recorte` : "Faturamento e pedidos",
      on: Boolean(nomus?.configured && nomus.pedidos_count > 0),
      state: nomus?.configured ? (nomus.pedidos_count > 0 ? "Sincronizado" : "Sem pedidos no recorte") : "Desconectado",
    },
    {
      name: "Google Ads",
      detail: g?.account_id ? `Conta ${g.account_id}` : "Mídia paga de pesquisa",
      on: Boolean(g?.connected && g.status !== "error"),
      state: g?.status === "error" ? "Erro na coleta" : g?.last_synced_at ? `Lido ${formatDateTime(g.last_synced_at)}` : g?.connected ? "Aguardando worker" : "Pendente",
    },
    {
      name: "Meta Ads",
      detail: m?.account_id ? `Conta ${m.account_id}` : "Campanhas Instagram/Facebook",
      on: Boolean(m?.connected && m.status !== "error"),
      state: m?.status === "error" ? "Erro na coleta" : m?.last_synced_at ? `Lido ${formatDateTime(m.last_synced_at)}` : m?.connected ? "Aguardando worker" : "Pendente",
    },
    {
      name: "Instagram",
      detail: data.media?.instagram?.username ? `@${data.media.instagram.username}` : ig?.account_id ? `Conta ${ig.account_id}` : "Alcance orgânico",
      on: Boolean(ig?.connected && ig.status !== "error"),
      state: ig?.status === "error" ? "Erro na coleta" : ig?.last_synced_at ? `Lido ${formatDateTime(ig.last_synced_at)}` : ig?.connected ? "Aguardando worker" : "Pendente",
    },
    {
      name: "GA4 (Site)",
      detail: ga4?.account_id ? ga4.account_id.replace("properties/", "Prop. ") : "Sessões e eventos",
      on: Boolean(ga4?.connected && ga4.status !== "error"),
      state: ga4?.status === "error" ? "Erro na coleta" : ga4?.last_synced_at ? `Lido ${formatDateTime(ga4.last_synced_at)}` : ga4?.connected ? "Aguardando worker" : "Não configurado",
    },
    {
      name: "Search Console",
      detail: gsc?.account_id ? gsc.account_id : "Buscas orgânicas Google",
      on: Boolean(gsc?.connected && gsc.status !== "error"),
      state: gsc?.status === "error" ? "Erro na coleta" : gsc?.last_synced_at ? `Lido ${formatDateTime(gsc.last_synced_at)}` : gsc?.connected ? "Aguardando worker" : "Não configurado",
    },
  ];

  return (
    <div className="uvSources" role="region" aria-label="Fontes de dados conectadas">
      {sources.map((src) => (
        <div key={src.name} className={`uvSource ${src.on ? "uvSourceOn" : ""}`}>
          <div>
            <strong>{src.name}</strong>
            <span>{src.detail}</span>
          </div>
          <span className="uvSourceState">{src.state}</span>
        </div>
      ))}
    </div>
  );
}

function CreativeCard({ creative }: { creative: MediaCreativeItem }) {
  const isSearch = creative.format === "search";
  const isVideo = creative.format === "video";
  const statusUpper = (creative.status || "").toUpperCase();
  const isPaused = statusUpper === "PAUSED" || statusUpper === "CAMPAIGN_PAUSED" || statusUpper === "ADSET_PAUSED";
  const hasIssues = statusUpper === "WITH_ISSUES";
  const statusBadge =
    statusUpper === "CAMPAIGN_PAUSED"
      ? " · Campanha pausada"
      : isPaused
        ? " · Pausado"
        : hasIssues
          ? " · Com alerta"
          : "";
  const platform = PLATFORM_META[creative.platform] ?? { label: creative.platform, color: "var(--uv-series-neutral)" };
  const ctr = creative.impressions > 0 ? creative.clicks / creative.impressions : creative.ctr;

  return (
    <article className={`uvCreative ${isPaused ? "uvCreativePaused" : ""}`}>
      <div className="uvCreativeCover">
        {isSearch || !creative.thumbnail_url ? (
          <div className="uvSearchPreview">
            <span>{isSearch ? "Anúncio · Google Pesquisa" : `${platform.label} · ${FORMAT_LABEL[creative.format] ?? creative.format}`}</span>
            <strong>{creative.headline || creative.ad_name}</strong>
            {creative.body && <p>{creative.body}</p>}
          </div>
        ) : (
          <img src={creative.thumbnail_url} alt={creative.ad_name} loading="lazy" />
        )}
        {isVideo && creative.thumbnail_url && (
          <span className="uvCreativePlay" aria-hidden="true">
            <Play size={18} fill="currentColor" />
          </span>
        )}
      </div>

      <div className="uvCreativeBody">
        <div className="uvCreativeHead">
          <strong>{creative.ad_name}</strong>
          <span className="uvTag">{FORMAT_LABEL[creative.format] ?? creative.format}</span>
        </div>
        <span className="uvCellSub">
          <span className="uvSwatch uvSwatchDot" style={{ background: platform.color }} />
          {platform.label}
          {creative.campaign_name ? ` · ${creative.campaign_name}` : ""}
          {statusBadge}
        </span>
        {!isSearch && creative.body && <p className="uvCreativeCopy">{creative.body}</p>}
        <dl className="uvCreativeStats">
          <div><dt>Investimento</dt><dd>{fmtBRL(creative.spend)}</dd></div>
          <div><dt>Cliques</dt><dd>{fmtInt(creative.clicks)}</dd></div>
          <div><dt>CTR</dt><dd>{fmtPct(ctr, 2)}</dd></div>
          <div><dt>Conversões</dt><dd>{fmtInt(creative.leads > 0 ? creative.leads : creative.conversions)}</dd></div>
          <div><dt>CPL</dt><dd>{creative.cpl != null ? fmtBRL(creative.cpl) : "n/d"}</dd></div>
          <div><dt>Impressões</dt><dd>{fmtInt(creative.impressions)}</dd></div>
        </dl>
      </div>
    </article>
  );
}

function isVisibilityCampaign(c: MediaCampaignItem): boolean {
  if (c.strategy_group === "reach_eg" || c.strategy_group === "legacy") return true;
  if (c.strategy_group === "leads") return false;
  const name = c.campaign_name
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase();
  if (/(visita no perfil|seguidores|awareness|traffic|ig growth|post do instagram|alcance|trfego|trafego)/.test(name)) {
    return true;
  }
  return c.leads === 0 && (c.crm_leads ?? 0) === 0 && !/(leads|search|whapp|whatsapp|website|convers|cercamento)/.test(name);
}

function classifyNomusQueueRole(name: string): "after_sales" | "event" | "sales" {
  const norm = name
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase();
  if (norm.includes("manutencao") || norm.includes("garantia")) return "after_sales";
  if (norm.includes("congresso") || norm.includes("evento")) return "event";
  return "sales";
}

function campaignVerdict(c: MediaCampaignItem, avgCpl: number | null) {
  if (isVisibilityCampaign(c)) {
    return { label: "Visibilidade / Alcance", icon: <Sparkles size={13} />, className: "uvVerdictNeutral" };
  }
  if (c.spend > 150 && c.leads === 0 && (c.crm_orders ?? 0) === 0) {
    return { label: "Revisar", icon: <AlertTriangle size={13} />, className: "uvVerdictWarn" };
  }
  if ((c.crm_orders ?? 0) > 0 || (c.leads > 0 && c.cpl != null && avgCpl != null && c.cpl <= avgCpl * 0.85)) {
    return { label: "Escalar", icon: <ArrowUpRight size={13} />, className: "uvVerdictGood" };
  }
  return { label: "Manter", icon: <Minus size={13} />, className: "uvVerdictNeutral" };
}

function normalizeRepKey(name: string) {
  return name.normalize("NFD").replace(/\p{M}/gu, "").trim().toLowerCase();
}

const CANONICAL_REP_GROUPS: [string, string[]][] = [
  ["dvdent", ["dvdent", "dv dent", "edicarlos", "vitor guerino", "vanessa"]],
  ["w de faria rj", ["w de faria", "faria", "william", "roberta costa"]],
  ["federal doctor", ["federal doctor", "federal", "anderson rodor", "lucas rodor", "rodor"]],
  ["odontosul rs", ["odontosul", "doctor sul", "sulivan", "sandro jorge", "sandro", "renata"]],
  ["kau - dk representacoes ltda", ["kau", "dk", "carol lamego"]],
  ["somar recife", ["somar recife", "somar", "elis"]],
  ["vigor odonto", ["vigor odonto", "vigor", "claudecio"]],
  ["doctor master cuiaba", ["doctor master", "milton"]],
  ["lucas portela", ["lucas portela", "portela"]],
  ["bruno loupes", ["bruno loupes", "bruno lupas"]],
  ["mayara galhardo", ["mayara galhardo", "mayara"]],
];

function canonicalRepGroupKey(name: string) {
  const norm = normalizeRepKey(name);
  if (!norm) return norm;
  if (norm.includes("congresso")) return norm;
  for (const [group, aliases] of CANONICAL_REP_GROUPS) {
    if (norm.includes(group)) return group;
    if (aliases.some((a) => new RegExp(`(?<![a-z0-9])${a}(?![a-z0-9])`).test(norm))) {
      return group;
    }
  }
  return norm;
}

export function KommoDashboardBody({
  data,
  subdomain,
  selectedUf: controlledUf,
  onSelectUf,
}: {
  data: KommoDashboard;
  subdomain: string | null;
  selectedUf?: string | null;
  onSelectUf?: (uf: string | null) => void;
}) {
  const [internalUf, setInternalUf] = useState<string | null>(null);
  const selectedUf = controlledUf !== undefined ? controlledUf : internalUf;
  const handleSelectUf = onSelectUf ?? setInternalUf;

  const [mapMetric, setMapMetric] = useState<MapMetric>("revenue");
  const [hoverBucket, setHoverBucket] = useState<number | null>(null);
  const [platformFilter, setPlatformFilter] = useState<PlatformFilter>("todas");
  const [creativeSort, setCreativeSort] = useState<CreativeSort>("spend");
  const [creativeStatusFilter, setCreativeStatusFilter] = useState<CreativeStatusFilter>("active");
  const [showAllCreatives, setShowAllCreatives] = useState(false);
  const [activeDim, setActiveDim] = useState<string>("origem");

  const media = data.media;
  const nomus = data.nomus;
  const hasNomus = Boolean(nomus?.configured && (nomus.pedidos_count > 0 || nomus.faturamento_total > 0));
  const totalRevenue = nomus?.faturamento_total ?? 0;
  const totalOrders = nomus?.pedidos_count ?? 0;
  const totalSpend = media?.total_spend ?? 0;
  const totalLeads = data.totals.leads;
  const commercialLeads = data.totals.commercial_leads ?? totalLeads;
  const postSaleContacts = data.totals.post_sale_contacts ?? 0;
  const mediaLeads = media?.total_leads ?? 0;
  const mediaCpl = totalSpend > 0 && mediaLeads > 0 ? totalSpend / mediaLeads : null;

  const conciliatedOrders = nomus?.triangulation?.conciliated_orders_count ?? 0;
  const directOrders = nomus?.triangulation?.direct_orders_count ?? Math.max(0, totalOrders - conciliatedOrders);
  const conciliatedPct = nomus?.triangulation?.conciliated_pct ?? null;

  const periodLabel = PERIODS.find((p) => p.id === data.period_days)?.label ?? "histórico";
  const cplReal = totalSpend > 0 && commercialLeads > 0 ? totalSpend / commercialLeads : null;
  const primaryStages = data.pipelines?.[0]?.stages ?? [];
  const inNegotiationCount = primaryStages
    .filter((s) =>
      s.kind === "won" ||
      /primeiro atendimento|d[uú]vida|representante|visita/i.test(s.name),
    )
    .reduce((acc, s) => acc + s.count, 0);
  const repescagemStageCount =
    primaryStages.find((s) => /repescagem/i.test(s.name))?.count ?? 0;

  const mediaErrors = (media?.sources ?? []).filter((s) => s.status === "error" && s.last_error);

  // Série temporal cruzando Nomus ERP + Mídia Paga (com marco literal de entrada EG em 28/09)
  const timeline = data.timeline ?? [];
  const hasAnyRevenueSeries = timeline.some((b) => (b.revenue ?? 0) > 0);
  const hasAnySpendSeries = timeline.some((b) => (b.spend ?? 0) > 0);
  const egMilestone = useMemo(() => {
    if (timeline.length === 0) return undefined;
    const iso = data.eg_milestone_date ?? "2026-09-28";
    const egTs = Math.floor(Date.parse(`${iso}T03:00:00Z`) / 1000);
    if (!Number.isFinite(egTs)) return undefined;
    const idx = timeline.findIndex(
      (b) => b.start_ts != null && b.end_ts != null && egTs >= b.start_ts && egTs <= b.end_ts,
    );
    if (idx >= 0) {
      const b = timeline[idx];
      const frac = b.end_ts! > b.start_ts! ? (egTs - b.start_ts!) / (b.end_ts! - b.start_ts!) : 0;
      return { position: idx + frac, label: "Entrada EG · 28/09" };
    }
    return undefined;
  }, [data.eg_milestone_date, timeline]);

  // Mapa por estado (Kommo UF + Nomus orders_by_uf)
  const ufStateRows = useMemo(() => {
    const ufDim = data.dimensions.find((d) => d.key === "uf");
    const leadsByUf = new Map<string, number>();
    ufDim?.items.forEach((item) => {
      const code = toUfCode(item.label);
      if (code) leadsByUf.set(code, (leadsByUf.get(code) ?? 0) + item.count);
    });
    const nomusByUf = nomus?.orders_by_uf ?? {};

    const repByUf = new Map<string, string>();
    data.reps.forEach((r) => {
      r.ufs.forEach((u) => {
        const code = toUfCode(u.label);
        if (code && !repByUf.has(code)) repByUf.set(code, r.label);
      });
    });

    return BRAZIL_STATES.map((st) => {
      const leads = leadsByUf.get(st.uf) ?? 0;
      const erp = nomusByUf[st.uf];
      const orders = erp?.orders ?? 0;
      const revenue = erp?.revenue ?? 0;
      return {
        uf: st.uf,
        name: st.name,
        rep: repByUf.get(st.uf) ?? null,
        leads,
        orders,
        revenue,
        convRate: leads > 0 && orders > 0 ? orders / leads : null,
        ticket: orders > 0 ? revenue / orders : null,
      };
    });
  }, [data.dimensions, data.reps, nomus?.orders_by_uf]);

  const stateByCode = useMemo(() => new Map(ufStateRows.map((s) => [s.uf, s])), [ufStateRows]);
  const activeMapMetric = MAP_METRICS.find((m) => m.id === mapMetric) ?? MAP_METRICS[0];
  const mapValues = useMemo(() => {
    const m = new Map<string, number>();
    ufStateRows.forEach((st) => {
      const val =
        mapMetric === "revenue"
          ? st.revenue
          : mapMetric === "orders"
            ? st.orders
            : mapMetric === "leads"
              ? st.leads
              : st.convRate ?? 0;
      m.set(st.uf, val);
    });
    return m;
  }, [ufStateRows, mapMetric]);

  const topStates = useMemo(
    () =>
      [...ufStateRows]
        .filter((s) => s.revenue > 0 || s.leads > 0 || s.orders > 0)
        .sort((a, b) => b.revenue - a.revenue || b.leads - a.leads)
        .slice(0, 6),
    [ufStateRows],
  );
  const selectedState = selectedUf ? stateByCode.get(selectedUf) ?? null : null;

  // Unifica representantes Kommo + Nomus sem duplicar tabelas
  const unifiedReps = useMemo(() => {
    const byKey = new Map<
      string,
      {
        name: string;
        territory: string;
        ufs: string[];
        leads: number;
        open: number;
        wonCrm: number;
        staleOpen: number;
        orders: number;
        conciliatedOrders: number;
        conciliatedRevenue: number;
        directOrders: number;
        revenue: number;
        color: string;
      }
    >();
    data.reps.forEach((rep, idx) => {
      const k = canonicalRepGroupKey(rep.label);
      const existing = byKey.get(k);
      if (existing) {
        existing.leads += rep.leads;
        existing.open += rep.open;
        existing.wonCrm += rep.won;
        existing.staleOpen += rep.stale_open;
        for (const u of rep.ufs) {
          const code = toUfCode(u.label) ?? u.label;
          if (!existing.ufs.includes(code)) existing.ufs.push(code);
        }
        return;
      }
      byKey.set(k, {
        name: rep.label,
        territory: rep.ufs.slice(0, 3).map((u) => toUfCode(u.label) ?? u.label).join(", ") || "Carteira CRM",
        ufs: rep.ufs.map((u) => toUfCode(u.label) ?? u.label),
        leads: rep.leads,
        open: rep.open,
        wonCrm: rep.won,
        staleOpen: rep.stale_open,
        orders: 0,
        conciliatedOrders: 0,
        conciliatedRevenue: 0,
        directOrders: 0,
        revenue: 0,
        color: TERRITORY_COLORS[idx % TERRITORY_COLORS.length],
      });
    });

    (nomus?.reps ?? []).forEach((nr, idx) => {
      const k = canonicalRepGroupKey(nr.label);
      const matchKey =
        byKey.has(k)
          ? k
          : Array.from(byKey.keys()).find((ek) => ek.includes(k) || k.includes(ek));
      if (matchKey) {
        const entry = byKey.get(matchKey)!;
        entry.orders += nr.pedidos;
        entry.conciliatedOrders += nr.conciliated_pedidos ?? 0;
        entry.conciliatedRevenue += nr.conciliated_faturamento ?? 0;
        entry.directOrders += nr.direct_pedidos ?? 0;
        entry.revenue += nr.faturamento;
        if (nr.territorio && entry.territory === "Carteira CRM") entry.territory = nr.territorio;
      } else {
        byKey.set(k, {
          name: nr.label,
          territory: nr.territorio || "Nomus ERP",
          ufs: [],
          leads: 0,
          open: 0,
          wonCrm: 0,
          staleOpen: 0,
          orders: nr.pedidos,
          conciliatedOrders: nr.conciliated_pedidos ?? 0,
          conciliatedRevenue: nr.conciliated_faturamento ?? 0,
          directOrders: nr.direct_pedidos ?? 0,
          revenue: nr.faturamento,
          color: TERRITORY_COLORS[(data.reps.length + idx) % TERRITORY_COLORS.length],
        });
      }
    });

    return Array.from(byKey.values()).sort((a, b) => b.revenue - a.revenue || b.leads - a.leads);
  }, [data.reps, nomus?.reps]);

  // Funil comercial (apenas Leads CRM -> Avanço no Funil -> Visitas -> Pedidos Nomus conciliados)
  const funnelStages = useMemo(() => {
    const inCommercialFlow = data.pipelines.reduce((sum, pipeline) => {
      return (
        sum +
        pipeline.stages.reduce((stSum, st) => {
          const norm = st.name
            .normalize("NFD")
            .replace(/\p{M}/gu, "")
            .toLowerCase();
          if (norm.includes("incoming") || norm.includes("pos-venda") || norm.includes("pos venda")) {
            return stSum;
          }
          return stSum + st.count;
        }, 0)
      );
    }, 0);

    const qualifiedCount = inCommercialFlow > 0 ? inCommercialFlow : data.totals.open + data.totals.won;
    const rows = [
      { id: "leads", label: "Contatos recebidos (CRM)", source: "Kommo CRM", count: totalLeads },
      { id: "qualified", label: "Em atendimento / qualificados", source: "Kommo CRM (excl. entrada e pós-venda)", count: qualifiedCount },
      { id: "visits", label: "Interesse em visita / demonstração", source: "Kommo CRM", count: data.totals.with_visit },
    ];
    if (hasNomus) {
      rows.push({
        id: "orders",
        label: "Pedidos faturados (via CRM)",
        source: "Nomus ERP · conciliados ao CRM",
        count: conciliatedOrders,
      });
    } else {
      rows.push({ id: "won", label: "Negócios ganhos", source: "Kommo CRM", count: data.totals.won });
    }
    return rows.map((row, idx) => ({
      ...row,
      stepRate: idx === 0 ? null : rows[idx - 1].count > 0 && row.count <= rows[idx - 1].count ? row.count / rows[idx - 1].count : null,
      costPer: totalSpend > 0 && row.count > 0 ? totalSpend / row.count : null,
    }));
  }, [conciliatedOrders, data.pipelines, data.totals, hasNomus, totalLeads, totalSpend]);

  const maxFunnel = funnelStages[0]?.count || 1;
  const maxChannelRev = Math.max(...(data.channels ?? []).map((c) => c.revenue), 1);

  const allCampaigns = media?.campaigns ?? [];
  const filteredCampaigns =
    platformFilter === "todas" ? allCampaigns : allCampaigns.filter((c) => c.platform === platformFilter);
  const maxCampSpend = Math.max(...filteredCampaigns.map((c) => c.spend), 1);
  const avgPaidCpl = cplReal;

  const creatives = useMemo(() => {
    const raw = media?.creatives ?? [];
    const byPlatform = platformFilter === "todas" ? raw : raw.filter((c) => c.platform === platformFilter);
    const hasActive = byPlatform.some((c) => (c.status || "").toUpperCase() === "ACTIVE");
    const list =
      creativeStatusFilter === "active" && hasActive
        ? byPlatform.filter((c) => {
            const st = (c.status || "").toUpperCase();
            return st === "ACTIVE" || st === "ENABLED" || st === "";
          })
        : byPlatform;
    return [...list].sort((a, b) => {
      if (creativeSort === "cpl") return (a.cpl ?? Infinity) - (b.cpl ?? Infinity);
      if (creativeSort === "leads") return b.leads - a.leads || b.clicks - a.clicks;
      return b.spend - a.spend;
    });
  }, [media?.creatives, platformFilter, creativeSort, creativeStatusFilter]);
  const visibleCreatives = showAllCreatives ? creatives : creatives.slice(0, CREATIVES_COLLAPSED);

  const topProducts = nomus?.top_products ?? [];
  const maxProdRev = Math.max(...topProducts.map((p) => p.valor_estimado), 1);
  const segDim = data.dimensions.find((d) => d.key === "segmento");
  const prodDim = data.dimensions.find((d) => d.key === "produto");
  const secondaryDim = segDim && segDim.items.length > 0 ? segDim : prodDim;
  const maxSecondaryCount = Math.max(...(secondaryDim?.items.map((i) => i.count) ?? [0]), 1);

  const ig = media?.instagram;
  const igEngagementRate = ig && ig.reach > 0 ? ig.engagement_total / ig.reach : null;
  const siteClarity = data.site_clarity;
  const rankedDimTabs = RANKED_DIMENSIONS.map((key) => data.dimensions.find((d) => d.key === key)).filter(Boolean) as NonNullable<
    typeof data.dimensions[number]
  >[];
  const currentDim = rankedDimTabs.find((d) => d.key === activeDim) ?? rankedDimTabs[0];

  const mediaGeo = media?.geo_breakdown ?? [];
  const mediaGender = media?.demographics?.by_gender ?? [];
  const mediaAge = media?.demographics?.by_age ?? [];
  const hasMediaAudience = mediaGeo.length > 0 || mediaGender.length > 0 || mediaAge.length > 0;
  const mediaGeoMap = useMemo(() => {
    const map = new Map<string, number>();
    for (const row of mediaGeo) {
      if (row.uf && row.spend > 0) map.set(row.uf.toUpperCase(), row.spend);
    }
    return map;
  }, [mediaGeo]);
  const mediaGeoByUf = useMemo(() => {
    const map = new Map(mediaGeo.map((row) => [row.uf.toUpperCase(), row]));
    return map;
  }, [mediaGeo]);

  const railSections = useMemo<RailSection[]>(() => {
    const items: RailSection[] = [{ id: "sec-kpis", label: "Indicadores principais" }];
    if ((data.insights?.length ?? 0) > 0) items.push({ id: "sec-insights", label: "Leituras do período" });
    items.push({ id: "sec-funnel", label: "Receita & Funil" });
    if (data.pipelines.length > 0) items.push({ id: "sec-stages", label: "Etapas do CRM" });
    items.push(
      { id: "sec-geo", label: "Geografia & Vendedores" },
      { id: "sec-channels", label: "Canais de aquisição" },
      { id: "sec-campaigns", label: "Campanhas" },
    );
    if (hasMediaAudience) items.push({ id: "sec-audience", label: "Estados & Público (Ads)" });
    items.push(
      { id: "sec-creatives", label: "Criativos" },
      { id: "sec-products", label: "Produtos & Segmentos" },
      { id: "sec-instagram", label: "Perdas & Instagram" },
    );
    if (nomus?.triangulation && totalOrders > 0) items.push({ id: "sec-triangulation", label: "Auditoria ERP ⟷ CRM" });
    items.push(
      { id: "sec-site", label: "Site, Clarity & Busca" },
      { id: "sec-quality", label: "Qualidade & Rankings" },
    );
    return items;
  }, [data.insights?.length, data.pipelines.length, hasMediaAudience, nomus?.triangulation, totalOrders]);

  return (
    <div className="uvScope">
      <SectionRail sections={railSections} />

      {/* Fontes conectadas */}
      <Sources data={data} subdomain={subdomain} />

      {mediaErrors.length > 0 && (
        <div className="uvNotice uvNoticeError" role="alert">
          <h4><AlertTriangle size={15} /> Falha recente na sincronização de mídia</h4>
          {mediaErrors.map((err) => (
            <p key={err.provider}>
              <strong>{PROVIDER_LABELS[err.provider] ?? err.provider}:</strong> {err.last_error}
            </p>
          ))}
        </div>
      )}

      {/* Indicadores principais */}
      <section id="sec-kpis" className="uvKpiBand" aria-label="Indicadores principais">
        <div className="uvHeroTile">
          <div className="uvTileLabel">{hasNomus ? "Faturamento (Nomus ERP)" : "Valor ganho (Kommo CRM)"}</div>
          <div className="uvHeroValue">{fmtBRL(hasNomus ? totalRevenue : data.totals.won_value)}</div>
          <div className="uvTileFoot">
            {fmtDelta(hasNomus ? totalRevenue : null, nomus?.previous_faturamento_total, "up")}
            <span>{data.period_days > 0 ? `vs. ${periodLabel} anteriores` : "em todo o histórico"}</span>
          </div>
          <dl className="uvHeroFacts">
            <div>
              <dt>Pedidos faturados</dt>
              <dd>{hasNomus ? fmtInt(totalOrders) : fmtInt(data.totals.won)}</dd>
            </div>
            <div>
              <dt>Ticket médio</dt>
              <dd>{hasNomus && nomus?.ticket_medio ? fmtBRL(nomus.ticket_medio) : "n/d"}</dd>
            </div>
            <div>
              <dt>Conciliação CRM</dt>
              <dd>{conciliatedPct != null && hasNomus ? fmtPct(conciliatedPct, 0) : "n/d"}</dd>
            </div>
          </dl>
          <Sparkline
            points={timeline.map((b) => ({
              label: b.range_label || b.label,
              value: hasAnyRevenueSeries ? (b.revenue ?? 0) : b.leads,
            }))}
            format={hasAnyRevenueSeries ? fmtBRL : fmtInt}
            label="Evolução no período"
          />
        </div>

        <div className="uvTile">
          <div className="uvTileLabel">Investimento em mídia</div>
          <div className="uvTileValue">{media ? fmtBRL(totalSpend) : "n/d"}</div>
          <div className="uvTileFoot">
            {fmtDelta(totalSpend, media?.previous_spend, "up")}
            <span>
              Google {fmtBRL(media?.google_ads.spend ?? 0)} · Meta {fmtBRL(media?.meta_ads.spend ?? 0)}
            </span>
          </div>
        </div>

        <div className="uvTile">
          <div className="uvTileLabel">Demanda gerada (Anúncios)</div>
          <div className="uvTileValue">{media ? fmtInt(mediaLeads) : "n/d"}</div>
          <div className="uvTileFoot">
            <span>
              {mediaCpl != null
                ? `Custo/conversão: ${fmtBRL(mediaCpl)} · ${fmtInt(media?.total_clicks ?? 0)} cliques`
                : `${fmtInt(media?.total_clicks ?? 0)} cliques em mídia`}
            </span>
          </div>
        </div>

        <div className="uvTile">
          <div className="uvTileLabel">Oportunidades comerciais (CRM)</div>
          <div className="uvTileValue">{fmtInt(commercialLeads)}</div>
          <div className="uvTileFoot">
            {fmtDelta(totalLeads, data.totals.leads_previous, "up")}
            <span>
              {postSaleContacts > 0
                ? `De ${fmtInt(totalLeads)} contatos (${fmtInt(postSaleContacts)} pós-venda separados)`
                : `${fmtInt(totalLeads)} contatos comerciais no período`}
            </span>
          </div>
        </div>

        <div className="uvTile">
          <div className="uvTileLabel">Em atendimento / negociação</div>
          <div className="uvTileValue">{fmtInt(inNegotiationCount)}</div>
          <div className="uvTileFoot">
            <span>
              {repescagemStageCount > 0 ? `${fmtInt(repescagemStageCount)} em repescagem · ` : ""}
              {fmtInt(data.totals.with_visit)} c/ visita · CAC real em fev/27
            </span>
          </div>
        </div>
      </section>

      {/* Leituras do período (geradas exclusivamente sobre os dados reais) */}
      {(data.insights?.length ?? 0) > 0 && (
        <section id="sec-insights" className="uvInsights" aria-label="Leituras do período">
          <h3 className="uvInsightsTitle">Leituras do período</h3>
          <div className="uvInsightsGrid">
            {data.insights!.map((insight) => {
              const tone = INSIGHT_TONE[insight.tone] ?? INSIGHT_TONE.destaque;
              return (
                <article key={insight.id} className={`uvInsight uvInsight-${insight.tone}`}>
                  <span className="uvInsightTone">
                    {tone.icon}
                    {tone.label}
                  </span>
                  <h4>{insight.title}</h4>
                  <p>{insight.body}</p>
                  <div className="uvInsightMetric">
                    <strong>{insight.metric}</strong>
                    <span>{insight.metric_label}</span>
                  </div>
                </article>
              );
            })}
          </div>
        </section>
      )}

      {/* Evolução + Funil */}
      <div id="sec-funnel" className="uvRow uvRow-7-5">
        <section className="uvCard">
          <CardHeader title="Receita faturada & investimento em mídia" subtitle="Evolução única do faturamento Nomus ERP comparada ao investimento em anúncios">
            <ul className="uvLegend">
              <li><span className="uvSwatch" style={{ background: "var(--uv-series-3)" }} />Faturamento Nomus ERP</li>
              <li><span className="uvSwatch" style={{ background: "var(--uv-series-1)" }} />Google Ads</li>
              <li><span className="uvSwatch" style={{ background: "var(--uv-series-2)" }} />Meta Ads</li>
            </ul>
          </CardHeader>
          {timeline.length === 0 ? (
            <div className="uvEmpty">Sem registros na linha do tempo para este recorte.</div>
          ) : (
            <>
              {hasAnyRevenueSeries ? (
                <StackedColumns
                  data={timeline.map((b) => ({
                    label: b.label,
                    rangeLabel: b.range_label,
                    values: [b.revenue ?? 0],
                  }))}
                  series={[
                    { label: "Faturamento Nomus ERP", color: "var(--uv-series-3)" },
                  ]}
                  height={210}
                  format={fmtBRL}
                  axisFormat={fmtCompactBRL}
                  hoverIndex={hoverBucket}
                  onHover={setHoverBucket}
                  milestone={egMilestone}
                  showXAxis={!hasAnySpendSeries}
                  ariaLabel="Faturamento total Nomus por período"
                />
              ) : (
                <StackedColumns
                  data={timeline.map((b) => ({
                    label: b.label,
                    rangeLabel: b.range_label,
                    values: [b.leads],
                  }))}
                  series={[{ label: "Leads no Kommo", color: "var(--uv-series-3)" }]}
                  height={210}
                  format={fmtInt}
                  axisFormat={fmtInt}
                  hoverIndex={hoverBucket}
                  onHover={setHoverBucket}
                  milestone={egMilestone}
                  showXAxis={!hasAnySpendSeries}
                  ariaLabel="Leads captados por período"
                />
              )}

              {hasAnySpendSeries && (
                <>
                  <div className="uvSubChartTitle">Investimento diário em mídia paga (Google Ads + Meta Ads)</div>
                  <StackedColumns
                    data={timeline.map((b) => ({
                      label: b.label,
                      rangeLabel: b.range_label,
                      values: [b.google_spend ?? 0, b.meta_spend ?? 0],
                    }))}
                    series={[
                      { label: "Google Ads", color: "var(--uv-series-1)" },
                      { label: "Meta Ads", color: "var(--uv-series-2)" },
                    ]}
                    height={120}
                    format={fmtBRL}
                    axisFormat={fmtCompactBRL}
                    hoverIndex={hoverBucket}
                    onHover={setHoverBucket}
                    milestone={egMilestone}
                    ariaLabel="Investimento em mídia por período"
                  />
                </>
              )}
            </>
          )}
        </section>

        <section className="uvCard">
          <CardHeader title="Funil do inbound (CRM → ERP)" subtitle="Passagem de leads do Kommo até pedidos conciliados no Nomus" />
          <div className="uvFunnel">
            {funnelStages.map((stage) => (
              <div key={stage.id} className="uvFunnelRow">
                <div className="uvFunnelHead">
                  <div className="uvFunnelLabel">
                    <strong>{stage.label}</strong>
                    <span>{stage.source}</span>
                  </div>
                  <span>{stage.stepRate !== null ? `${fmtPct(stage.stepRate)} da etapa anterior` : ""}</span>
                </div>
                <div className="uvFunnelBarCell">
                  <InlineBar
                    share={stage.count / maxFunnel}
                    color={stage.id === "orders" ? "var(--uv-series-3)" : "var(--uv-series-1)"}
                  />
                  <span className="uvFunnelCount">{fmtInt(stage.count)}</span>
                  <span className="uvFunnelCost">{stage.costPer != null ? fmtBRL(stage.costPer) : "n/d"}</span>
                </div>
              </div>
            ))}
          </div>
          <dl className="uvFactRow">
            {hasNomus ? (
              <>
                <div><dt>Total Nomus ERP</dt><dd>{fmtInt(totalOrders)} pedidos</dd></div>
                <div><dt>Venda direta (carteira)</dt><dd>{fmtInt(directOrders)}</dd></div>
                <div><dt>Ganhos no CRM</dt><dd>{fmtInt(data.totals.won)}</dd></div>
              </>
            ) : (
              <>
                <div><dt>Parados &gt; {data.stale_after_days}d</dt><dd>{fmtInt(data.totals.stale_open)}</dd></div>
                <div><dt>Sem consultor</dt><dd>{fmtInt(data.totals.without_rep)}</dd></div>
                <div><dt>Ganhos CRM</dt><dd>{fmtInt(data.totals.won)}</dd></div>
              </>
            )}
          </dl>
        </section>
      </div>

      {/* Etapas detalhadas dos funis dentro do Kommo CRM */}
      {data.pipelines.length > 0 && (
        <section id="sec-stages" className="uvCard" aria-label="Etapas dos funis no Kommo CRM">
          <CardHeader
            title="Etapas dos leads nos funis (Kommo CRM)"
            subtitle="Distribuição exata de onde cada oportunidade do recorte está agora dentro dos pipelines do Kommo"
          />
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: "20px 28px" }}>
            {data.pipelines.map((pipeline) => {
              const pipeMax = Math.max(...pipeline.stages.map((s) => s.count), 1);
              return (
                <div key={pipeline.id} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", paddingBottom: 8, borderBottom: "1px solid var(--uv-line)" }}>
                    <strong style={{ fontSize: 14 }}>{pipeline.name}</strong>
                    <span style={{ fontSize: 12, color: "var(--uv-text-3)" }}>{fmtInt(pipeline.leads)} leads</span>
                  </div>
                  <ul className="uvBarList uvBarListStatic uvPipelineStages">
                    {pipeline.stages.map((stage) => {
                      const barColor =
                        stage.kind === "won"
                          ? "var(--uv-good)"
                          : stage.kind === "lost"
                            ? "var(--uv-critical)"
                            : "var(--uv-accent)";
                      const pct = pipeline.leads > 0 ? stage.count / pipeline.leads : 0;
                      return (
                        <li key={stage.id} className="uvBarListRow">
                          <span className="uvBarListName">{stage.name}</span>
                          <span className="uvBarListTrack">
                            <InlineBar share={stage.count / pipeMax} color={barColor} />
                          </span>
                          <span className="uvBarListValue">
                            {fmtInt(stage.count)} <em style={{ fontStyle: "normal", color: "var(--uv-text-3)", fontSize: 11 }}>({fmtPct(pct, 0)})</em>
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Geografia + Consultores */}
      <section id="sec-geo" className="uvCard">
        <CardHeader
          title="Onde vendemos e quem atende"
          subtitle="Mapa geográfico em tempo real (Nomus + Kommo) e carteira unificada de consultores"
        >
          <Segmented options={MAP_METRICS} value={mapMetric} onChange={setMapMetric} label="Métrica do mapa" />
        </CardHeader>

        <div className="uvGeo">
          <BrazilMap
            values={mapValues}
            selected={selectedUf}
            onSelect={handleSelectUf}
            legendFormat={activeMapMetric.format}
            ariaLabel={`Mapa do Brasil por ${activeMapMetric.label}`}
            renderTooltip={(code) => {
              const st = stateByCode.get(code);
              if (!st) return null;
              return (
                <>
                  <div className="uvTooltipTitle">{st.name} ({st.uf})</div>
                  <div className="uvTooltipRow"><span /><span>Faturamento</span><strong>{fmtBRL(st.revenue)}</strong></div>
                  <div className="uvTooltipRow"><span /><span>Pedidos</span><strong>{fmtInt(st.orders)}</strong></div>
                  <div className="uvTooltipRow"><span /><span>Leads CRM</span><strong>{fmtInt(st.leads)}</strong></div>
                  <div className="uvTooltipRow"><span /><span>Consultor</span><strong>{st.rep ?? "Sem consultor no CRM"}</strong></div>
                </>
              );
            }}
          />

          <div className="uvGeoSide">
            {selectedState ? (
              <div className="uvStateDetail">
                <div className="uvStateDetailHead">
                  <div>
                    <h4>{selectedState.name}</h4>
                    <span>{selectedState.rep ?? "Sem consultor atribuído no CRM"}</span>
                  </div>
                  <button type="button" className="uvBtnGhost" onClick={() => handleSelectUf(null)}>
                    Limpar
                  </button>
                </div>
                <dl className="uvStatGrid">
                  <div><dt>Faturamento</dt><dd>{fmtBRL(selectedState.revenue)}</dd></div>
                  <div><dt>Pedidos</dt><dd>{fmtInt(selectedState.orders)}</dd></div>
                  <div><dt>Leads CRM</dt><dd>{fmtInt(selectedState.leads)}</dd></div>
                  <div><dt>Conversão</dt><dd>{selectedState.convRate != null ? fmtPct(selectedState.convRate) : "n/d"}</dd></div>
                  <div><dt>Ticket médio</dt><dd>{selectedState.ticket != null ? fmtBRL(selectedState.ticket) : "n/d"}</dd></div>
                </dl>
              </div>
            ) : (
              <>
                <div className="uvSideTitle">Estados com maior volume</div>
                {topStates.length === 0 ? (
                  <div className="uvGeoEmpty">
                    <strong>Sem movimentação por UF</strong>
                    <p>Nenhum estado com leads ou pedidos neste recorte.</p>
                  </div>
                ) : (
                  <ul className="uvBarList">
                    {topStates.map((st) => {
                      const val =
                        mapMetric === "leads"
                          ? st.leads
                          : mapMetric === "orders"
                            ? st.orders
                            : mapMetric === "convRate"
                              ? st.convRate ?? 0
                              : st.revenue;
                      const maxVal = Math.max(
                        ...topStates.map((item) =>
                          mapMetric === "leads"
                            ? item.leads
                            : mapMetric === "orders"
                              ? item.orders
                              : mapMetric === "convRate"
                                ? item.convRate ?? 0
                                : item.revenue,
                        ),
                        1,
                      );
                      return (
                        <li key={st.uf}>
                          <button
                            type="button"
                            className="uvBarListRow"
                            onClick={() => handleSelectUf(st.uf)}
                            aria-pressed={selectedUf === st.uf}
                          >
                            <span className="uvBarListName">
                              {st.uf} · {st.name}
                              <em>{st.orders} pedidos · {st.leads} leads</em>
                            </span>
                            <span className="uvBarListTrack"><InlineBar share={val / maxVal} /></span>
                            <span className="uvBarListValue">{activeMapMetric.format(val)}</span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </>
            )}
          </div>
        </div>

        <div className="uvTableWrap">
          <table className="uvTable">
            <thead>
              <tr>
                <th>Vendedor / representante</th>
                <th className="uvNum">Pedidos Nomus</th>
                <th className="uvNum">Faturamento Nomus</th>
                <th className="uvNum">Participação</th>
                <th className="uvNum">Ticket médio</th>
              </tr>
            </thead>
            <tbody>
              {unifiedReps
                .filter((rep) => (hasNomus ? rep.orders > 0 : rep.leads > 0))
                .map((rep) => {
                  const role = classifyNomusQueueRole(rep.name);
                  const roleTag = role === "after_sales" ? "Pós-venda / Operação" : role === "event" ? "Evento / Congresso" : null;
                  const share = totalRevenue > 0 && rep.revenue > 0 ? rep.revenue / totalRevenue : null;
                  const ticket = rep.orders > 0 && rep.revenue > 0 ? rep.revenue / rep.orders : null;
                  return (
                    <tr key={rep.name}>
                      <td>
                        <span className="uvSwatch uvSwatchDot" style={{ background: rep.color }} />
                        <strong>{rep.name}</strong>
                        <span className="uvCellSub">
                          {roleTag ? `${roleTag} · ${rep.territory}` : rep.territory}
                        </span>
                      </td>
                      <td className="uvNum" title={rep.orders > 0 ? `${fmtInt(rep.conciliatedOrders)} conciliados com CRM · ${fmtInt(rep.directOrders)} diretos` : undefined}>
                        {fmtInt(rep.orders)}
                        {rep.conciliatedOrders > 0 && (
                          <span className="uvCellSub">{fmtInt(rep.conciliatedOrders)} via CRM</span>
                        )}
                      </td>
                      <td className="uvNum"><strong>{rep.revenue > 0 ? fmtBRL(rep.revenue) : "n/d"}</strong></td>
                      <td className="uvNum">{share != null ? fmtPct(share, 1) : "—"}</td>
                      <td className="uvNum">{ticket != null ? fmtBRL(ticket) : "—"}</td>
                    </tr>
                  );
                })}
              {unifiedReps.filter((rep) => (hasNomus ? rep.orders > 0 : rep.leads > 0)).length === 0 && (
                <tr>
                  <td colSpan={5}>Nenhum faturamento ou vendedor registrado neste recorte.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Canais de aquisição */}
      <section id="sec-channels" className="uvCard">
        <CardHeader
          title="Canais de aquisição e origem da receita"
          subtitle="Composição real entre carteira direta (Nomus) e canais digitais/CRM identificados no período"
        />
        <div className="uvTableWrap">
          <table className="uvTable">
            <thead>
              <tr>
                <th>Canal / Origem</th>
                <th className="uvNum">Contatos CRM</th>
                <th className="uvNum">Pedidos Nomus</th>
                <th>Receita Nomus</th>
                <th className="uvNum">Participação</th>
                <th className="uvNum">Investimento</th>
              </tr>
            </thead>
            <tbody>
              {(data.channels ?? []).map((ch) => (
                <tr key={ch.id}>
                  <td>
                    <span className="uvSwatch" style={{ background: CHANNEL_COLOR[ch.group] ?? "var(--uv-series-neutral)" }} />
                    <strong>{ch.id === "venda_direta" ? "Carteira Direta / Representantes (sem vínculo CRM)" : ch.label}</strong>
                  </td>
                  <td className="uvNum">{ch.id === "venda_direta" ? "—" : fmtInt(ch.leads)}</td>
                  <td className="uvNum">{fmtInt(ch.orders)}</td>
                  <td>
                    <span className="uvBarCell">
                      <span className="uvBarCellTrack">
                        <InlineBar share={ch.revenue / maxChannelRev} color={CHANNEL_COLOR[ch.group] ?? "var(--uv-series-neutral)"} />
                      </span>
                      <strong>{fmtBRL(ch.revenue)}</strong>
                    </span>
                  </td>
                  <td className="uvNum">{totalRevenue > 0 ? fmtPct(ch.revenue / totalRevenue, 1) : "—"}</td>
                  <td className="uvNum">{ch.spend > 0 ? fmtBRL(ch.spend) : "—"}</td>
                </tr>
              ))}
              {(data.channels?.length ?? 0) === 0 && (
                <tr>
                  <td colSpan={6}>Sem dados de canais para este recorte.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Campanhas e segmentações */}
      <section id="sec-campaigns" className="uvCard">
        <CardHeader
          title="Campanhas e segmentações"
          subtitle={`Google Ads e Meta Ads · campanhas de visibilidade/influenciadores avaliadas por alcance e CTR, e captação por CPL e pedidos (modelo: ${
            data.attribution_model === "last_touch" ? "último toque" : "primeiro toque"
          })`}
        >
          <Segmented options={PLATFORM_OPTIONS} value={platformFilter} onChange={setPlatformFilter} label="Plataforma" />
        </CardHeader>
        <div className="uvTableWrap">
          <table className="uvTable">
            <thead>
              <tr>
                <th>Campanha</th>
                <th>Investimento</th>
                <th className="uvNum">Cliques · CTR</th>
                <th className="uvNum">Leads (Plat.)</th>
                <th className="uvNum">CPL</th>
                <th className="uvNum">Pedidos (UTM)</th>
                <th className="uvNum">Receita (UTM)</th>
                <th>Leitura</th>
              </tr>
            </thead>
            <tbody>
              {filteredCampaigns.map((c) => {
                const pMeta = PLATFORM_META[c.platform] ?? { label: c.platform, color: "var(--uv-series-neutral)" };
                const visibility = isVisibilityCampaign(c);
                const verdict = campaignVerdict(c, avgPaidCpl);
                const crmOrders = c.crm_orders ?? 0;
                const crmRev = c.crm_revenue ?? 0;
                return (
                  <tr key={`${c.platform}-${c.campaign_id}`}>
                    <td>
                      <strong>{c.campaign_name}</strong>
                      <span className="uvCellSub">
                        <span className="uvSwatch uvSwatchDot" style={{ background: pMeta.color }} />
                        {pMeta.label}
                        {c.phase_tag ? ` · ${c.phase_tag}` : visibility ? " · Topo / Visibilidade" : ""}
                        {(c.crm_leads ?? 0) > 0 ? ` · ${c.crm_leads} no CRM` : ""}
                      </span>
                    </td>
                    <td>
                      <span className="uvBarCell">
                        <span className="uvBarCellTrack"><InlineBar share={c.spend / maxCampSpend} color="var(--uv-series-neutral)" /></span>
                        <strong>{fmtBRL(c.spend)}</strong>
                      </span>
                    </td>
                    <td className="uvNum">{fmtInt(c.clicks)} · {fmtPct(c.ctr, 2)}</td>
                    <td className="uvNum">{visibility && c.leads === 0 ? "—" : fmtInt(c.leads)}</td>
                    <td className="uvNum">{visibility && c.cpl == null ? "—" : c.cpl != null ? fmtBRL(c.cpl) : "n/d"}</td>
                    <td className="uvNum">{visibility ? "—" : crmOrders > 0 ? fmtInt(crmOrders) : "n/d"}</td>
                    <td className="uvNum">{visibility ? "—" : crmRev > 0 ? fmtBRL(crmRev) : "n/d"}</td>
                    <td>
                      <span className={`uvVerdict ${verdict.className}`}>
                        {verdict.icon}
                        {verdict.label}
                      </span>
                    </td>
                  </tr>
                );
              })}
              {filteredCampaigns.length === 0 && (
                <tr>
                  <td colSpan={8}>Nenhuma campanha sincronizada para este filtro neste período.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Estados e Perfil de Público das Campanhas (Meta + Google Ads) */}
      {hasMediaAudience && (
        <section id="sec-audience" className="uvCard">
          <CardHeader
            title="Onde investimos & perfil do público (Meta + Google Ads)"
            subtitle="Distribuição real do investimento em mídia paga por estado (UF), gênero e faixa etária"
          />
          <div className="uvRow uvRow-7-5">
            <div>
              {mediaGeo.length > 0 ? (
                <div className="uvReportMapGrid">
                  <div className="uvReportMapBox">
                    <BrazilMap
                      values={mediaGeoMap}
                      selected={selectedUf ?? null}
                      onSelect={(uf) => onSelectUf?.(uf)}
                      legendFormat={fmtCompactBRL}
                      ariaLabel="Mapa de investimento em mídia paga por estado"
                      renderTooltip={(uf) => {
                        const row = mediaGeoByUf.get(uf);
                        return (
                          <div>
                            <strong>{row?.label ?? uf}</strong>
                            <div>
                              {row
                                ? `${fmtBRL(row.spend)} · ${fmtInt(row.clicks)} cliques · ${fmtInt(row.leads)} conv.`
                                : "Sem entrega registrada no recorte"}
                            </div>
                          </div>
                        );
                      }}
                    />
                  </div>
                  <div className="uvReportRankCompact">
                    {mediaGeo.slice(0, 8).map((row) => (
                      <div key={row.uf} className="uvReportRankRow">
                        <span>
                          <strong>{row.uf}</strong> · {fmtInt(row.clicks)} cliques
                        </span>
                        <strong>
                          {fmtCompactBRL(row.spend)}{" "}
                          <small>({fmtInt(row.leads)} conv.)</small>
                        </strong>
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="uvEmpty">Quebra por estado aparecerá após a próxima sincronização de Ads.</div>
              )}
            </div>

            <div className="uvReportCrmDims">
              {mediaGender.length > 0 && (
                <div>
                  <div className="uvSubChartTitle" style={{ marginTop: 0, marginBottom: 8 }}>
                    Distribuição por gênero (por investimento)
                  </div>
                  <div className="uvReportBarList">
                    {mediaGender.map((bucket) => (
                      <div key={bucket.key} className="uvReportBarRow">
                        <div className="uvReportBarMeta">
                          <span>{bucket.label}</span>
                          <span>
                            <strong>{fmtPct(bucket.share, 0)}</strong> · {fmtCompactBRL(bucket.spend)}
                          </span>
                        </div>
                        <div className="uvReportBarTrack">
                          <div className="uvReportBarFill" style={{ width: `${Math.max(3, Math.round(bucket.share * 100))}%` }} />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {mediaAge.length > 0 && (
                <div>
                  <div className="uvSubChartTitle" style={{ marginBottom: 8 }}>
                    Distribuição por faixa etária (por investimento)
                  </div>
                  <div className="uvReportBarList">
                    {mediaAge.map((bucket) => (
                      <div key={bucket.key} className="uvReportBarRow">
                        <div className="uvReportBarMeta">
                          <span>{bucket.label}</span>
                          <span>
                            <strong>{fmtPct(bucket.share, 0)}</strong> · {fmtInt(bucket.clicks)} cliques
                          </span>
                        </div>
                        <div className="uvReportBarTrack">
                          <div className="uvReportBarFill" style={{ width: `${Math.max(3, Math.round(bucket.share * 100))}%` }} />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </section>
      )}

      {/* Criativos em veiculação */}
      <section id="sec-creatives" className="uvCard">
        <CardHeader title="Criativos em veiculação" subtitle="Anúncios individuais do Meta Ads e Google Ads sincronizados pelo Bioma Worker (últimos 90d)">
          <div className="uvControlGroup">
            <Segmented options={CREATIVE_STATUS_OPTIONS} value={creativeStatusFilter} onChange={setCreativeStatusFilter} label="Status dos criativos" />
            <Segmented options={PLATFORM_OPTIONS} value={platformFilter} onChange={setPlatformFilter} label="Plataforma dos criativos" />
            <Segmented options={CREATIVE_SORTS} value={creativeSort} onChange={setCreativeSort} label="Ordenação dos criativos" />
          </div>
        </CardHeader>
        {visibleCreatives.length > 0 ? (
          <>
            <div className="uvCreativeGrid">
              {visibleCreatives.map((creative) => (
                <CreativeCard key={`${creative.platform}-${creative.ad_id}`} creative={creative} />
              ))}
            </div>
            {creatives.length > CREATIVES_COLLAPSED && (
              <button
                type="button"
                className="uvBtnGhost uvShowMore"
                aria-expanded={showAllCreatives}
                onClick={() => setShowAllCreatives((open) => !open)}
              >
                {showAllCreatives ? "Mostrar menos" : `Ver todos os ${creatives.length} criativos`}
              </button>
            )}
          </>
        ) : (
          <div className="uvEmpty">
            Criativos ainda não sincronizados. Eles aparecem automaticamente após a próxima rodada do worker de mídia.
          </div>
        )}
      </section>

      {/* Produtos e Segmentos */}
      <div id="sec-products" className="uvRow uvRow-7-5">
        <section className="uvCard">
          <CardHeader title="Produtos mais vendidos" subtitle="Pedidos faturados no Nomus ERP por receita" />
          {topProducts.length > 0 ? (
            <ul className="uvProductList">
              {topProducts.map((product) => {
                const share = totalRevenue > 0 ? product.valor_estimado / totalRevenue : 0;
                const avgUnit = product.quantidade > 0 ? product.valor_estimado / product.quantidade : 0;
                return (
                  <li key={product.label}>
                    <div className="uvProductHead">
                      <span><strong>{product.label}</strong></span>
                      <strong>{fmtBRL(product.valor_estimado)}</strong>
                    </div>
                    <div className="uvProductBar"><InlineBar share={product.valor_estimado / maxProdRev} /></div>
                    <div className="uvProductMeta">
                      <span>{fmtInt(product.quantidade)} unid.</span>
                      <span>Valor médio {fmtBRL(avgUnit)}</span>
                      <span>{fmtPct(share, 0)} da receita</span>
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : (
            <div className="uvEmpty">Nenhum produto faturado registrado no Nomus ERP para este período.</div>
          )}
        </section>

        <section className="uvCard">
          <CardHeader title={secondaryDim?.label ?? "Segmentos no CRM"} subtitle="Informação preenchida no Kommo CRM neste recorte" />
          {(secondaryDim?.items.length ?? 0) > 0 ? (
            <ul className="uvBarList uvBarListStatic">
              {secondaryDim!.items.slice(0, 7).map((item) => (
                <li key={item.label} className="uvBarListRow">
                  <span className="uvBarListName">
                    {item.label}
                    <em>{fmtPct(item.share, 0)} do preenchido</em>
                  </span>
                  <span className="uvBarListTrack"><InlineBar share={item.count / maxSecondaryCount} /></span>
                  <span className="uvBarListValue">{fmtInt(item.count)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <div className="uvEmpty">Sem registros preenchidos para este campo no Kommo CRM.</div>
          )}
        </section>
      </div>

      {/* Perdas e Instagram */}
      <div id="sec-instagram" className="uvRow uvRow-7-5">
        <section className="uvCard">
          <CardHeader title="Por que perdemos oportunidades" subtitle={`${fmtInt(data.totals.lost)} negociações perdidas no Kommo neste recorte`} />
          {data.loss_reasons.length > 0 ? (
            <ul className="uvLossList">
              {data.loss_reasons.slice(0, 6).map((loss) => (
                <li key={loss.label}>
                  <div className="uvLossHead">
                    <strong>{loss.label}</strong>
                    <span>{fmtPct(loss.share, 0)} · {fmtInt(loss.count)} perdas</span>
                  </div>
                  <div className="uvLossBar">
                    <InlineBar share={loss.share / (data.loss_reasons[0]?.share || 1)} color="var(--uv-critical)" />
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <div className="uvEmpty">Nenhuma perda com motivo preenchido neste recorte.</div>
          )}
        </section>

        <section className="uvCard">
          <CardHeader title="Instagram Orgânico" subtitle={ig?.username ? `@${ig.username} · métricas da Graph API` : "Monitoramento orgânico do perfil"}>
            <span className="uvTag"><Instagram size={13} /> {fmtInt(ig?.posts_count ?? 0)} posts</span>
          </CardHeader>
          <dl className="uvStatGrid">
            <div><dt>Seguidores</dt><dd>{ig?.followers_count != null ? fmtInt(ig.followers_count) : "n/d"}</dd></div>
            <div><dt>Alcance (posts)</dt><dd>{fmtInt(ig?.reach ?? 0)}</dd></div>
            <div><dt>Engajamento</dt><dd>{igEngagementRate != null ? fmtPct(igEngagementRate) : "n/d"}</dd></div>
            <div><dt>Visitas ao perfil (28d)</dt><dd>{ig?.profile_views != null ? fmtInt(ig.profile_views) : "n/d"}</dd></div>
            <div><dt>Cliques no link (28d)</dt><dd>{ig?.website_clicks != null ? fmtInt(ig.website_clicks) : "n/d"}</dd></div>
          </dl>
          {(ig?.post_timeline?.length ?? 0) >= 2 && (
            <Sparkline
              points={ig!.post_timeline!.map((pt) => ({
                label: pt.date,
                value: pt.reach,
                meta: pt.caption ?? undefined,
              }))}
              format={(v) => `${fmtInt(v)} alcance`}
              label="Alcance orgânico por post publicado"
            />
          )}
          <div className="uvSideTitle">Conteúdos de maior alcance</div>
          {(ig?.top_posts.length ?? 0) > 0 ? (
            <ul className="uvPostList">
              {ig!.top_posts.slice(0, 4).map((post) => {
                const previewSrc = post.thumbnail_url || post.media_url;
                const mediaLabel =
                  post.media_type === "VIDEO"
                    ? "Reel"
                    : post.media_type === "CAROUSEL_ALBUM"
                      ? "Carrossel"
                      : "Imagem";
                return (
                  <li key={post.ig_media_id} className="uvPostItem">
                    <div className="uvPostThumbWrap">
                      {previewSrc ? (
                        <img
                          src={previewSrc}
                          alt={post.caption || "Post Instagram"}
                          className="uvPostThumb"
                          loading="lazy"
                          onError={(e) => {
                            (e.currentTarget as HTMLImageElement).style.display = "none";
                          }}
                        />
                      ) : (
                        <span className="uvPostThumbFallback" aria-hidden="true">
                          <Instagram size={16} />
                        </span>
                      )}
                      {post.media_type === "VIDEO" && (
                        <span className="uvPostPlayBadge" aria-hidden="true">
                          <Play size={10} fill="currentColor" />
                        </span>
                      )}
                    </div>
                    <div className="uvPostContent">
                      <strong>
                        {post.permalink ? (
                          <a href={post.permalink} target="_blank" rel="noreferrer" className="uvLink">
                            {post.caption || `Publicação ${post.ig_media_id}`}
                          </a>
                        ) : (
                          post.caption || `Publicação ${post.ig_media_id}`
                        )}
                      </strong>
                      <div className="uvPostStatsRow">
                        <span className="uvTag">{mediaLabel}</span>
                        <span className="uvPostStats">
                          {fmtInt(post.reach)} alcance · {fmtInt(post.likes)} curtidas · {fmtInt(post.saved)} salvos
                        </span>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : (
            <div className="uvEmpty">Nenhuma publicação sincronizada para este recorte.</div>
          )}
        </section>
      </div>

      {/* Auditoria de Triangulação (Kommo CRM <-> Nomus ERP) */}
      {nomus?.triangulation && totalOrders > 0 && (
        <section id="sec-triangulation" className="uvCard">
          <CardHeader
            title="Auditoria de atribuição · Kommo CRM ⟷ Nomus ERP"
            subtitle="Cruzamento determinístico por documento, telefone, e-mail, nome/UF e janela temporal entre vendas faturadas e leads do CRM"
          >
            <span className="uvTag">{fmtPct(nomus.triangulation.conciliated_pct, 0)} conciliados</span>
          </CardHeader>
          <dl className="uvStatGrid">
            <div>
              <dt>Pedidos conciliados ao CRM</dt>
              <dd>{fmtInt(nomus.triangulation.conciliated_orders_count)} pedidos</dd>
            </div>
            <div>
              <dt>Receita conciliada ao CRM</dt>
              <dd>{fmtBRL(nomus.triangulation.conciliated_revenue)}</dd>
            </div>
            <div>
              <dt>Receita atribuída a Mídia (Ads)</dt>
              <dd>{fmtBRL(nomus.triangulation.marketing_attributed_revenue)}</dd>
            </div>
            <div>
              <dt>Venda direta / sem vínculo CRM</dt>
              <dd>{fmtInt(nomus.triangulation.direct_orders_count)} pedidos · {fmtCompactBRL(nomus.triangulation.direct_revenue)}</dd>
            </div>
          </dl>
          <div style={{ marginTop: 14 }}>
            <div className="uvProductHead" style={{ marginBottom: 6 }}>
              <span>Composição da receita faturada</span>
              <strong>{fmtBRL(nomus.triangulation.conciliated_revenue)} conciliados vs. {fmtBRL(nomus.triangulation.direct_revenue)} diretos</strong>
            </div>
            <div className="uvProductBar">
              <InlineBar share={nomus.triangulation.conciliated_pct} color="var(--uv-series-1)" />
            </div>
          </div>
        </section>
      )}

      {/* Comportamento no Site (Clarity), GA4 & Busca Orgânica */}
      <div id="sec-site" style={{ display: "flex", flexDirection: "column", gap: "var(--uv-gap)" }}>
        {siteClarity && (
          <section className="uvCard" aria-label="Comportamento no site e mapa de calor">
            <CardHeader
              title="Site, Landing Pages & Mapas de Calor (Microsoft Clarity)"
              subtitle={
                siteClarity.captured_days > 0
                  ? `Comportamento real de leitura, retenção e cliques de WhatsApp (${siteClarity.first_capture ?? ""} a ${siteClarity.last_capture ?? ""})`
                  : "Cliques no WhatsApp por página e comportamento dos visitantes no site"
              }
            >
              {siteClarity.clarity_url && (
                <a
                  href={siteClarity.clarity_url}
                  target="_blank"
                  rel="noreferrer"
                  className="uvBtnSecondary"
                  style={{ fontSize: 12, padding: "5px 10px" }}
                >
                  Mapas de calor <ExternalLink size={12} />
                </a>
              )}
            </CardHeader>

            <dl className="uvStatGrid" style={{ marginBottom: 16 }}>
              <div>
                <dt>Sessões no site</dt>
                <dd>{fmtInt(siteClarity.totals.sessions)}</dd>
              </div>
              <div>
                <dt>Rolagem média (scroll)</dt>
                <dd>{siteClarity.totals.scroll_depth != null ? `${Math.round(siteClarity.totals.scroll_depth)}%` : "n/d"}</dd>
              </div>
              <div>
                <dt>Tempo ativo médio</dt>
                <dd>{siteClarity.totals.engagement_active != null ? `${Math.round(siteClarity.totals.engagement_active)}s` : "n/d"}</dd>
              </div>
              <div>
                <dt>Cliques WhatsApp (site)</dt>
                <dd>{fmtInt(siteClarity.totals.whatsapp_clicks)}</dd>
              </div>
              <div>
                <dt>Retorno rápido / Raiva</dt>
                <dd>
                  {siteClarity.totals.quickback_pct != null ? `${Math.round(siteClarity.totals.quickback_pct)}%` : "n/d"}
                  {siteClarity.totals.rage_clicks_pct != null ? ` · ${siteClarity.totals.rage_clicks_pct.toFixed(1)}% raiva` : ""}
                </dd>
              </div>
            </dl>

            {(siteClarity.devices.length > 0 || siteClarity.geo.length > 0) && (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 14 }}>
                {siteClarity.devices.map((d) => (
                  <span key={d.device} className="uvTag">
                    {d.device}: {fmtInt(d.sessions)} sessões
                    {d.scroll_depth != null ? ` · ${Math.round(d.scroll_depth)}% scroll` : ""}
                  </span>
                ))}
                {siteClarity.geo.map((g) => (
                  <span key={g.platform} className="uvTag" style={{ borderColor: "var(--uv-accent)", color: "var(--uv-accent-ink)" }}>
                    IA ({g.platform}): {fmtInt(g.sessions)} visitas · {fmtInt(g.whatsapp_clicks)} WhatsApp
                  </span>
                ))}
              </div>
            )}

            {siteClarity.pages.length > 0 && (
              <div className="uvTableWrap">
                <table className="uvTable">
                  <thead>
                    <tr>
                      <th>Página no site</th>
                      <th className="uvNum">Sessões</th>
                      <th className="uvNum">Scroll médio</th>
                      <th className="uvNum">Tempo ativo</th>
                      <th className="uvNum">Cliques WhatsApp</th>
                      <th className="uvNum">Leads CRM</th>
                    </tr>
                  </thead>
                  <tbody>
                    {siteClarity.pages.slice(0, 8).map((p) => (
                      <tr key={p.path}>
                        <td><strong>{p.path}</strong></td>
                        <td className="uvNum">{fmtInt(p.sessions)}</td>
                        <td className="uvNum">{p.scroll_depth != null ? `${Math.round(p.scroll_depth)}%` : "—"}</td>
                        <td className="uvNum">{p.engagement_active != null ? `${Math.round(p.engagement_active)}s` : "—"}</td>
                        <td className="uvNum">{fmtInt(p.whatsapp_clicks)}</td>
                        <td className="uvNum">{fmtInt(p.leads)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}

      <div className="uvRow uvRow-7-5">
        <section className="uvCard">
          <CardHeader
            title="Site & Landing Pages · Google Analytics 4"
            subtitle="Sessões, engajamento e eventos-chave de conversão do site Univet"
          />
          {media?.ga4 ? (
            <>
              <dl className="uvStatGrid" style={{ marginBottom: 16 }}>
                <div><dt>Sessões</dt><dd>{fmtInt(media.ga4.sessions)}</dd></div>
                <div><dt>Usuários</dt><dd>{fmtInt(media.ga4.total_users)}</dd></div>
                <div><dt>Engajamento</dt><dd>{fmtPct(media.ga4.engagement_rate)}</dd></div>
                <div><dt>Eventos-chave</dt><dd>{fmtInt(media.ga4.key_events)}</dd></div>
              </dl>
              {media.ga4.top_sources.length > 0 && (
                <div className="uvTableWrap">
                  <table className="uvTable">
                    <thead>
                      <tr>
                        <th>Origem / Mídia</th>
                        <th className="uvNum">Sessões</th>
                        <th className="uvNum">Engajamento</th>
                        <th className="uvNum">Eventos</th>
                      </tr>
                    </thead>
                    <tbody>
                      {media.ga4.top_sources.slice(0, 6).map((src, i) => (
                        <tr key={`${src.source}-${src.medium}-${i}`}>
                          <td>
                            <strong>{src.source} / {src.medium}</strong>
                            {src.campaign && <span className="uvCellSub">{src.campaign}</span>}
                          </td>
                          <td className="uvNum">{fmtInt(src.sessions)}</td>
                          <td className="uvNum">{fmtPct(src.engagement_rate)}</td>
                          <td className="uvNum">{fmtInt(src.key_events)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          ) : (
            <div className="uvEmpty">
              GA4 ainda não vinculado. Adicione o <strong>Property ID</strong> em <code>Operação EG</code> e dê acesso de Leitor para <code>bioma-worker@bioma-integracoes.iam.gserviceaccount.com</code>.
            </div>
          )}
        </section>

        <section className="uvCard">
          <CardHeader
            title="Busca orgânica · Google Search Console"
            subtitle="Termos pesquisados no Google que levam tráfego orgânico ao site"
          />
          {media?.search_console ? (
            <>
              <dl className="uvStatGrid" style={{ marginBottom: 16 }}>
                <div><dt>Cliques orgânicos</dt><dd>{fmtInt(media.search_console.clicks)}</dd></div>
                <div><dt>Impressões</dt><dd>{fmtInt(media.search_console.impressions)}</dd></div>
                <div><dt>CTR médio</dt><dd>{fmtPct(media.search_console.ctr)}</dd></div>
                <div><dt>Posição média</dt><dd>{media.search_console.avg_position != null ? `${media.search_console.avg_position.toLocaleString("pt-BR")}ª` : "n/d"}</dd></div>
              </dl>
              {media.search_console.top_queries.length > 0 && (
                <div className="uvTableWrap">
                  <table className="uvTable">
                    <thead>
                      <tr>
                        <th>Termo buscado</th>
                        <th className="uvNum">Cliques</th>
                        <th className="uvNum">Impressões</th>
                        <th className="uvNum">Posição</th>
                      </tr>
                    </thead>
                    <tbody>
                      {media.search_console.top_queries.slice(0, 6).map((q) => (
                        <tr key={q.query}>
                          <td><strong>{q.query}</strong></td>
                          <td className="uvNum">{fmtInt(q.clicks)}</td>
                          <td className="uvNum">{fmtInt(q.impressions)}</td>
                          <td className="uvNum">{q.position.toLocaleString("pt-BR")}ª</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          ) : (
            <div className="uvEmpty">
              Search Console ainda não vinculado. Adicione a propriedade (<code>sc-domain:...</code>) em <code>Operação EG</code> com acesso de Leitor para a conta de serviço.
            </div>
          )}
        </section>
      </div>
      </div>

      {/* Governança CRM: Qualidade do cadastro + Rankings detalhados */}
      <div id="sec-quality" className="uvRow uvRow-7-5">
        <section className="uvCard">
          <CardHeader title="Qualidade do cadastro" subtitle="Quanto dos campos obrigatórios está preenchido nos leads do período" />
          <ul style={{ display: "flex", flexDirection: "column" }}>
            {data.quality.map((row) => {
              const rate = row.total > 0 ? row.filled / row.total : 0;
              const low = rate < 0.5;
              return (
                <li key={row.key} className="uvQualityRow">
                  <span>{row.label}</span>
                  <InlineBar share={rate} color={low ? "var(--uv-warning)" : "var(--uv-accent)"} />
                  <span>
                    <strong>{fmtPct(rate, 0)}</strong> · {fmtInt(row.filled)}/{fmtInt(row.total)}
                  </span>
                </li>
              );
            })}
          </ul>
        </section>

        <section className="uvCard">
          <CardHeader title="Rankings do Kommo" subtitle="Distribuição nos campos preenchidos do CRM">
            {rankedDimTabs.length > 0 && (
              <Segmented
                options={rankedDimTabs.map((d) => ({ id: d.key, label: d.label.split(" ")[0] }))}
                value={currentDim?.key ?? "origem"}
                onChange={setActiveDim}
                label="Dimensão do CRM"
              />
            )}
          </CardHeader>
          {currentDim && currentDim.items.length > 0 ? (
            <ul className="uvBarList uvBarListStatic">
              {currentDim.items.slice(0, 7).map((item) => (
                <li key={item.label} className="uvBarListRow">
                  <span className="uvBarListName">{item.label}</span>
                  <span className="uvBarListTrack">
                    <InlineBar share={item.share / (currentDim.items[0]?.share || 1)} />
                  </span>
                  <span className="uvBarListValue">{fmtInt(item.count)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <div className="uvEmpty">Nenhum dado preenchido nesta dimensão.</div>
          )}
        </section>
      </div>
    </div>
  );
}

export function KommoRealDashboard({ organizationId, canSync }: { organizationId: string; canSync: boolean }) {
  const [days, setDays] = useState(0);
  const queryClient = useQueryClient();

  const query = useQuery({
    queryKey: ["kommo-dashboard", organizationId, days],
    queryFn: () => api.getKommoDashboard(organizationId, days),
  });

  const syncMutation = useMutation({
    mutationFn: () => api.syncKommoDashboard(organizationId, days),
    onSuccess: (updated) => {
      queryClient.setQueryData(["kommo-dashboard", organizationId, days], updated);
      queryClient.invalidateQueries({ queryKey: ["kommo-dashboard", organizationId] });
    },
  });

  const response = query.data;
  const syncError = syncMutation.error instanceof Error ? syncMutation.error.message : null;

  return (
    <div className="uvScope" style={{ padding: "8px 0 32px", display: "flex", flexDirection: "column", gap: "var(--uv-gap)" }}>
      <header className="uvPanelHeader">
        <div>
          <h2 className="uvPanelTitle">Painel executivo · Dados reais</h2>
          <p className="uvPanelSubtitle">
            {response?.fetched_at
              ? `Lido do Kommo em ${formatDateTime(response.fetched_at)}. Números diretamente do CRM, ERP e plataformas conectadas.`
              : "Leitura direta dos dados reais conectados no projeto."}
          </p>
        </div>
        <div className="uvHeaderActions">
          {response?.dashboard && <PeriodSegmented value={days} onChange={setDays} />}
          {canSync && response?.configured && (
            <button
              type="button"
              className="uvBtnPrimary"
              onClick={() => syncMutation.mutate()}
              disabled={syncMutation.isPending}
            >
              <RefreshCw size={14} className={syncMutation.isPending ? "uvSpin" : undefined} />
              <span>{syncMutation.isPending ? "Lendo Kommo..." : "Sincronizar agora"}</span>
            </button>
          )}
        </div>
      </header>

      {syncError && (
        <div className="uvNotice uvNoticeError" role="alert">
          <h4><AlertTriangle size={15} /> Não foi possível sincronizar</h4>
          <p>{syncError}</p>
        </div>
      )}

      {query.isLoading ? (
        <>
          <div className="uvSkeleton" style={{ height: 78 }} />
          <div className="uvSkeleton" style={{ height: 110 }} />
          <div className="uvSkeleton" style={{ height: 300 }} />
        </>
      ) : query.error ? (
        <div className="uvNotice uvNoticeError" role="alert">
          <h4>Não foi possível carregar o painel</h4>
          <p>{query.error instanceof Error ? query.error.message : "Erro inesperado."}</p>
        </div>
      ) : !response?.configured ? (
        <div className="uvNotice">
          <h4>Kommo ainda não conectado</h4>
          <p>
            Para este painel funcionar, salve o subdomínio e o token de longa duração do Kommo em Configurações, aba Integrações, para este cliente.
            Depois volte aqui e sincronize.
          </p>
        </div>
      ) : !response.dashboard ? (
        <div className="uvNotice">
          <h4>Conectado, falta a primeira leitura</h4>
          <p>
            {canSync
              ? "A conta está conectada, mas os leads ainda não foram lidos. Use Sincronizar agora: a leitura não altera nada no Kommo."
              : "A conta está conectada, mas os leads ainda não foram lidos. Peça ao time da EverGreen para fazer a primeira sincronização."}
          </p>
        </div>
      ) : (
        <KommoDashboardBody data={response.dashboard} subdomain={response.subdomain} />
      )}
    </div>
  );
}
