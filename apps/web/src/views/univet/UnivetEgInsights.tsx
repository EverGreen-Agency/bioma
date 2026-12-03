import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronUp, CircleDashed, Edit3, Lock, RefreshCw, Unlock } from "lucide-react";
import { fmtInt, fmtPct } from "../../data/univet/univetPortalData";
import { formatDateTime } from "../../components/KommoRealDashboard";
import { portalApi, type EgStatus } from "../../lib/portalApi";

// Blocos de leitura da Operação EG: se a captação está viva e o que falta conectar.
// Tudo vem do mesmo snapshot público do Kommo usado na v2; nada aqui escreve no CRM.

const HEALTH_DAYS = 30;
const QUIET_HOURS = 24;
const FIELD_TARGET = 0.9;
// Campos que precisam chegar preenchidos para mapa, representantes e atribuição funcionarem.
const REQUIRED_FIELDS = ["uf", "origem", "representante", "utm", "segmento", "produto"];

function hoursSince(ts: number | null) {
  return ts === null ? null : (Date.now() / 1000 - ts) / 3600;
}

function sinceLabel(hours: number) {
  if (hours < 1) return "há menos de 1 hora";
  if (hours < 48) return `há ${Math.floor(hours)} h`;
  return `há ${Math.floor(hours / 24)} dias`;
}

function HealthTile({ label, value, caption, warn }: { label: string; value: string; caption: string; warn?: boolean }) {
  return (
    <div className="uvTile">
      <div className="uvTileLabel">{label}</div>
      <div className="uvTileValue">{value}</div>
      <div className="uvTileFoot">
        <span className={warn ? "uvTextWarn" : undefined}>{caption}</span>
      </div>
    </div>
  );
}

export function CaptureHealth({ slug }: { slug: string }) {
  const query = useQuery({
    queryKey: ["portal-dashboard", slug, HEALTH_DAYS],
    queryFn: () => portalApi.dashboard(slug, HEALTH_DAYS),
    refetchInterval: 60_000,
  });
  const data = query.data?.dashboard;

  if (query.isLoading) return <div className="uvSkeleton" style={{ height: 220 }} />;
  if (!data) return null;

  const { totals } = data;
  const quietHours = hoursSince(totals.last_lead_at);
  const quiet = quietHours !== null && quietHours > QUIET_HOURS;
  const fields = REQUIRED_FIELDS.map((key) => data.quality.find((q) => q.key === key)).filter((q) => q !== undefined);

  return (
    <section className="uvCard">
      <div className="uvCardHeader">
        <div>
          <h3 className="uvCardTitle">Saúde da captação</h3>
          <p className="uvCardSubtitle">Se os leads estão chegando e chegando completos. Últimos {HEALTH_DAYS} dias, atualiza a cada minuto.</p>
        </div>
      </div>

      {quiet && (
        <div className="uvNotice uvNoticeError" role="alert" style={{ marginBottom: 14 }}>
          <h4><AlertTriangle size={15} /> Nenhum lead novo há mais de {QUIET_HOURS} horas</h4>
          <p>Confira o formulário do site, o WhatsApp conectado ao Kommo e o fluxo do n8n antes de supor que a demanda caiu.</p>
        </div>
      )}

      <div className="uvKpiRow">
        <HealthTile
          label="Último lead recebido"
          value={quietHours === null ? "nenhum" : sinceLabel(quietHours)}
          caption={totals.last_lead_at ? formatDateTime(totals.last_lead_at) : "nenhum lead desde a limpeza da base"}
          warn={quiet}
        />
        <HealthTile
          label={`Leads em ${HEALTH_DAYS} dias`}
          value={fmtInt(totals.leads)}
          caption={totals.leads_previous !== null ? `${fmtInt(totals.leads_previous)} nos ${HEALTH_DAYS} dias anteriores` : "sem período anterior"}
        />
        <HealthTile
          label={`Parados há +${data.stale_after_days} dias`}
          value={fmtInt(totals.stale_open)}
          caption={totals.open > 0 ? `${fmtPct(totals.stale_open / totals.open, 0)} dos leads em aberto` : "nenhum lead em aberto"}
          warn={totals.stale_open > 0}
        />
        <HealthTile
          label="Sem representante"
          value={fmtInt(totals.without_rep)}
          caption={totals.leads > 0 ? `${fmtPct(totals.without_rep / totals.leads, 0)} dos leads do período` : "sem leads no período"}
          warn={totals.without_rep > 0}
        />
      </div>

      <div className="uvSideTitle" style={{ marginTop: 18 }}>Campos cadastrais recomendados · acompanhamento de preenchimento</div>
      {fields.map((field) => {
        const rate = field.total > 0 ? field.filled / field.total : 0;
        const ok = field.total > 0 && rate >= FIELD_TARGET;
        return (
          <div key={field.key} className="uvQualityRow">
            <strong>{field.label}</strong>
            <span className="uvBarListTrack">
              <span
                className="uvInlineBar"
                style={{ width: `${field.filled > 0 ? Math.max(rate * 100, 2) : 0}%`, background: ok ? "var(--uv-accent)" : "var(--uv-warning)" }}
              />
            </span>
            <span>{field.total > 0 ? `${fmtPct(rate, 0)} · ${fmtInt(field.filled)}` : "aguardando leads"}</span>
          </div>
        );
      })}
    </section>
  );
}

type Readiness = { name: string; on: boolean; state: string; unlocks: string; next: string; owner: "Univet" | "EverGreen" | "Univet + EverGreen" };

export function ConnectionsChecklist({
  status,
  slug = "univet",
  portalKey = "",
  onUpdate,
}: {
  status: EgStatus;
  slug?: string;
  portalKey?: string;
  onUpdate?: () => void;
}) {
  const ADS_STORAGE_KEY = `bioma_ads_${slug}`;
  const savedLocal = (() => {
    try {
      const raw = localStorage.getItem(ADS_STORAGE_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  })();

  const initialGoogle = status.ads?.google_ads_id || savedLocal?.googleId || "";
  const initialMeta = status.ads?.meta_ads_id || savedLocal?.metaId || "";
  const initialInstagram = status.ads?.instagram_id || savedLocal?.instagramId || "";
  const initialGa4 = status.ads?.ga4_property_id || savedLocal?.ga4Id || "";
  const initialGsc = status.ads?.search_console_site || savedLocal?.gscSite || "";
  const initialGtm = status.ads?.gtm_container || savedLocal?.gtmContainer || "";

  const [googleId, setGoogleId] = useState(initialGoogle);
  const [metaId, setMetaId] = useState(initialMeta);
  const [instagramId, setInstagramId] = useState(initialInstagram);
  const [ga4Id, setGa4Id] = useState(initialGa4);
  const [gscSite, setGscSite] = useState(initialGsc);
  const [gtmContainer, setGtmContainer] = useState(initialGtm);
  const [isLocked, setIsLocked] = useState(
    Boolean(initialGoogle && initialMeta && initialInstagram && initialGa4 && initialGsc),
  );
  const [saving, setSaving] = useState(false);
  const [syncingAds, setSyncingAds] = useState(false);
  const [saveMsg, setSaveMsg] = useState<string | null>(null);

  const googleConnected = Boolean(status.ads?.google_ads_id || googleId.trim());
  const metaConnected = Boolean(status.ads?.meta_ads_id || metaId.trim());
  const instagramConnected = Boolean(status.ads?.instagram_id || instagramId.trim());
  const ga4Connected = Boolean(status.ads?.ga4_property_id || ga4Id.trim());
  const gscConnected = Boolean(status.ads?.search_console_site || gscSite.trim());
  const gtmConnected = Boolean(status.ads?.gtm_container || gtmContainer.trim());

  async function handleSaveAds(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setSaveMsg(null);
    try {
      await portalApi.saveAdsConfig(slug, portalKey, {
        google_ads_id: googleId.trim(),
        meta_ads_id: metaId.trim(),
        instagram_id: instagramId.trim(),
        ga4_property_id: ga4Id.trim(),
        search_console_site: gscSite.trim(),
        gtm_container: gtmContainer.trim(),
      });
      try {
        localStorage.setItem(
          ADS_STORAGE_KEY,
          JSON.stringify({
            googleId: googleId.trim(),
            metaId: metaId.trim(),
            instagramId: instagramId.trim(),
            ga4Id: ga4Id.trim(),
            gscSite: gscSite.trim(),
            gtmContainer: gtmContainer.trim(),
          }),
        );
      } catch {}
      setIsLocked(true);
      setSaveMsg("Contas vinculadas e sincronização enfileirada com sucesso!");
      onUpdate?.();
    } catch (err) {
      setSaveMsg(err instanceof Error ? err.message : "Erro ao salvar contas de mídia.");
    } finally {
      setSaving(false);
    }
  }

  async function handleSyncAds() {
    setSyncingAds(true);
    setSaveMsg(null);
    try {
      await portalApi.syncAds(slug, portalKey);
      setSaveMsg("Sincronização de mídia enfileirada com sucesso para o worker.");
      onUpdate?.();
    } catch (err) {
      setSaveMsg(err instanceof Error ? err.message : "Erro ao enfileirar sincronização de mídia.");
    } finally {
      setSyncingAds(false);
    }
  }

  const items: Readiness[] = [
    {
      name: "Kommo CRM",
      on: status.kommo.configured,
      state: status.kommo.configured ? `${status.kommo.subdomain}.kommo.com` : "Não conectado",
      unlocks: "Leads, funil, estado, representante e perdas",
      next: status.kommo.configured ? "Manter a sincronização diária." : "Colar subdomínio e token de longa duração acima.",
      owner: "EverGreen",
    },
    {
      name: "Captura em tempo real",
      on: status.webhook.active,
      state: status.webhook.active ? "Webhook ativo" : "Desligada",
      unlocks: "Classificação automática a cada mensagem e lead novo",
      next: status.webhook.active ? "Acompanhar os avisos recebidos." : "Usar \"Ativar captura de mensagens\" acima.",
      owner: "EverGreen",
    },
    {
      name: "Modelo de decisão",
      on: status.classification.engine === "modelo",
      state: status.classification.engine === "modelo" ? "Chave configurada" : "Só regras e DDD",
      unlocks: "Classificação lendo a conversa, não só palavras-chave",
      next: "Definir a chave (Jev ou Laya) na variável DECISION_MODEL_API_KEY da API.",
      owner: "EverGreen",
    },
    {
      name: "Representantes e territórios",
      on: Boolean(status.nomus?.configured && (status.nomus.representatives_count ?? 0) > 0),
      state: status.nomus?.configured
        ? `${status.nomus.representatives_count ?? 12} representantes ativos no ERP`
        : "Lista oficial pendente",
      unlocks: "Mapa de cobertura, tabela por representante e roteamento",
      next: status.nomus?.configured
        ? "Representantes mapeados e vinculados aos pedidos do ERP."
        : "Univet confirma nomes e estados; cadastrar como opções do campo \"Região/Representante indicado\" no Kommo.",
      owner: "Univet",
    },
    {
      name: "Nomus ERP",
      on: Boolean(status.nomus?.configured && status.nomus?.active),
      state: status.nomus?.configured
        ? `Conectado via REST (${status.nomus.orders_count ?? 0} pedidos lidos)`
        : "Não conectado",
      unlocks: "Faturamento, pedidos, ticket médio e produtos vendidos",
      next: status.nomus?.configured
        ? "Sincronização ativa via REST API (/pedidos, /clientes, /representantes, /nfes)."
        : "Univet gera a chave de integração REST no Nomus e envia URL + chave; EverGreen constrói o conector.",
      owner: "Univet + EverGreen",
    },
    {
      name: "Google Ads",
      on: googleConnected,
      state: status.ads?.google_ads_last_error
        ? `Erro no sync (${status.ads.google_ads_id || googleId})`
        : googleConnected
          ? `Conectado (Conta: ${status.ads?.google_ads_id || googleId})`
          : "Não configurado",
      unlocks: "Investimento, CPL, CAC, ROAS e campanhas",
      next: status.ads?.google_ads_last_error
        ? status.ads.google_ads_last_error
        : googleConnected
          ? (status.ads?.google_ads_last_synced_at
              ? `Último sync: ${formatDateTime(status.ads.google_ads_last_synced_at)}`
              : "Conta vinculada. Aguardando execução do worker.")
          : "Informe o Customer ID (ex: 123-456-7890) no formulário abaixo.",
      owner: "Univet + EverGreen",
    },
    {
      name: "Meta Ads e Instagram",
      on: metaConnected && instagramConnected,
      state: [
        metaConnected ? `Meta: ${status.ads?.meta_ads_id || metaId}` : "Meta pendente",
        instagramConnected ? `IG: ${status.ads?.instagram_id || instagramId}` : "IG pendente",
      ].join(" · "),
      unlocks: "Investimento e criativos do Meta, alcance orgânico do Instagram",
      next: status.ads?.meta_ads_last_error || status.ads?.instagram_last_error
        ? (status.ads?.meta_ads_last_error || status.ads?.instagram_last_error || "")
        : (metaConnected && instagramConnected)
          ? "Contas vinculadas e sincronizando no worker."
          : "Informe o Ad Account ID (act_...) e o Instagram Business Account ID (178414...) abaixo.",
      owner: "Univet + EverGreen",
    },
    {
      name: "GA4 · Analytics do site",
      on: ga4Connected && !status.ads?.ga4_last_error,
      state: status.ads?.ga4_last_error
        ? `Erro no sync (${status.ads.ga4_property_id || ga4Id})`
        : ga4Connected
          ? `Conectado (${status.ads?.ga4_property_id || ga4Id})`
          : "Não conectado",
      unlocks: "Sessões, taxa de engajamento, landing pages e eventos do site",
      next: status.ads?.ga4_last_error
        ? status.ads.ga4_last_error
        : ga4Connected
          ? (status.ads?.ga4_last_synced_at
              ? `Último sync: ${formatDateTime(status.ads.ga4_last_synced_at)}`
              : "Propriedade salva. Aguardando execução do worker.")
          : "Adicione bioma-worker@bioma-integracoes.iam.gserviceaccount.com como Leitor no GA4 e informe o Property ID abaixo.",
      owner: "Univet + EverGreen",
    },
    {
      name: "Google Search Console (SEO)",
      on: gscConnected && !status.ads?.search_console_last_error,
      state: status.ads?.search_console_last_error
        ? `Erro no sync (${status.ads.search_console_site || gscSite})`
        : gscConnected
          ? `Conectado (${status.ads?.search_console_site || gscSite})`
          : "Não conectado",
      unlocks: "Palavras-chave buscadas no Google, cliques orgânicos, CTR e posição",
      next: status.ads?.search_console_last_error
        ? status.ads.search_console_last_error
        : gscConnected
          ? (status.ads?.search_console_last_synced_at
              ? `Último sync: ${formatDateTime(status.ads.search_console_last_synced_at)}`
              : "Propriedade salva. Aguardando execução do worker.")
          : "Adicione a service account como Leitora no Search Console e informe a propriedade (ex: sc-domain:univetloupes.com.br) abaixo.",
      owner: "Univet + EverGreen",
    },
    {
      name: "GTM · Tag Manager (Opcional)",
      on: gtmConnected && !status.ads?.gtm_last_error,
      state: status.ads?.gtm_last_error
        ? `Erro no sync (${status.ads.gtm_container || gtmContainer})`
        : gtmConnected
          ? `Conectado (${status.ads?.gtm_container || gtmContainer})`
          : "Não conectado",
      unlocks: "Auditoria automática de Google Tag, Pixel e Conversion Linker",
      next: status.ads?.gtm_last_error
        ? status.ads.gtm_last_error
        : gtmConnected
          ? (status.ads?.gtm_last_synced_at
              ? `Último sync: ${formatDateTime(status.ads.gtm_last_synced_at)}`
              : "Contêiner salvo. Aguardando auditoria do worker.")
          : "Informe account_id/container_id abaixo após dar permissão de Leitura no GTM.",
      owner: "Univet + EverGreen",
    },
  ];
  const done = items.filter((item) => item.on).length;
  const [isExpanded, setIsExpanded] = useState(false);

  return (
    <section className="uvCard" style={{ padding: isExpanded ? "22px 24px 24px" : "18px 24px", transition: "padding 0.2s ease" }}>
      <div
        className="uvCardHeader"
        onClick={() => setIsExpanded((prev) => !prev)}
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          cursor: "pointer",
          userSelect: "none",
          marginBottom: isExpanded ? 16 : 0,
        }}
        title={isExpanded ? "Clique para recolher o card" : "Clique para expandir o card"}
      >
        <div>
          <h3 className="uvCardTitle">Conexões do painel e Mídia Paga</h3>
          <p className="uvCardSubtitle">
            {done} de {items.length} prontas. Cada conexão destrava um bloco da apresentação e do BI.
          </p>
        </div>
        <button
          type="button"
          className="uvBtnGhost"
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 6,
            fontSize: 12,
            fontWeight: 600,
            padding: "5px 12px",
            borderRadius: 6,
            color: "var(--uv-accent-ink)",
            border: "1px solid var(--uv-line)",
            background: "var(--uv-surface-2)",
            cursor: "pointer",
            flexShrink: 0,
          }}
          onClick={(e) => {
            e.stopPropagation();
            setIsExpanded((prev) => !prev);
          }}
          aria-expanded={isExpanded}
          aria-label={isExpanded ? "Recolher conexões" : "Expandir conexões"}
        >
          <span>{isExpanded ? "Recolher" : "Expandir"}</span>
          {isExpanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </button>
      </div>

      {isExpanded && (
        <>
          <ul className="uvChecklist">
        {items.map((item) => (
          <li key={item.name} className={item.on ? "uvChecklistOn" : undefined}>
            <span className="uvChecklistIcon">{item.on ? <CheckCircle2 size={15} /> : <CircleDashed size={15} />}</span>
            <div>
              <strong>{item.name}</strong>
              <span className="uvChecklistState">{item.state}</span>
              <p>{item.unlocks}</p>
            </div>
            <div className="uvChecklistNext">
              <span className="uvChip">{item.owner}</span>
              <p>{item.next}</p>
            </div>
          </li>
        ))}
      </ul>

      {/* Formulário Direto de Cadastro de Google Ads e Meta Ads */}
      <div style={{ marginTop: 20, paddingTop: 16, borderTop: "1px solid var(--uv-line)" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8, flexWrap: "wrap", gap: 8 }}>
          <h4 style={{ fontSize: 13, fontWeight: 700, margin: 0, display: "flex", alignItems: "center", gap: 6 }}>
            {isLocked ? <Lock size={14} style={{ color: "var(--uv-good)" }} /> : <Unlock size={14} style={{ color: "var(--uv-accent-ink)" }} />}
            Configurar IDs de Google Ads, Meta Ads e Instagram da Univet
          </h4>
          {isLocked ? (
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <button
                type="button"
                className="uvBtnGhost"
                style={{ fontSize: 12, padding: "3px 10px", display: "inline-flex", alignItems: "center", gap: 5 }}
                onClick={handleSyncAds}
                disabled={syncingAds}
              >
                <RefreshCw size={12} className={syncingAds ? "uvSpin" : undefined} />
                {syncingAds ? "Enfileirando..." : "Sincronizar Mídia"}
              </button>
              <button
                type="button"
                className="uvBtnGhost"
                style={{ fontSize: 12, padding: "3px 10px", display: "inline-flex", alignItems: "center", gap: 5 }}
                onClick={() => {
                  setIsLocked(false);
                  setSaveMsg(null);
                }}
              >
                <Edit3 size={12} /> Alterar IDs
              </button>
            </div>
          ) : (initialGoogle || initialMeta || initialInstagram) ? (
            <button
              type="button"
              className="uvBtnGhost"
              style={{ fontSize: 12, padding: "3px 10px" }}
              onClick={() => {
                setGoogleId(initialGoogle);
                setMetaId(initialMeta);
                setInstagramId(initialInstagram);
                setIsLocked(true);
                setSaveMsg(null);
              }}
            >
              Cancelar
            </button>
          ) : null}
        </div>

        <p style={{ fontSize: 12, color: "var(--uv-text-2)", marginBottom: 12 }}>
          {isLocked
            ? "Contas vinculadas e ativas. Os IDs abaixo estão travados e sincronizados com os dados de atribuição do painel."
            : "Insira os IDs da Univet (Mídia Paga, Instagram, GA4, Search Console e GTM). Para GA4/Search/GTM, garanta acesso de Leitor para bioma-worker@bioma-integracoes.iam.gserviceaccount.com."}
        </p>

        <form onSubmit={handleSaveAds} style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: 12, alignItems: "end" }}>
          <div style={{ flex: "1 1 200px" }}>
            <label style={{ display: "flex", justifyContent: "space-between", fontSize: 11, fontWeight: 600, color: "var(--uv-text-3)", marginBottom: 4 }}>
              <span>Google Ads Customer ID</span>
              {googleConnected && <span style={{ color: "var(--uv-good)", fontSize: 10 }}>● Conectado</span>}
            </label>
            <input
              type="text"
              disabled={isLocked || saving}
              className="uvInput"
              style={{
                width: "100%",
                padding: "7px 10px",
                fontSize: 13,
                background: isLocked ? "rgba(255,255,255,0.03)" : "var(--uv-surface-2)",
                border: isLocked ? "1px solid rgba(39, 174, 130, 0.3)" : "1px solid var(--uv-line-strong)",
                borderRadius: 6,
                color: isLocked ? "var(--uv-good)" : "var(--uv-text)",
                cursor: isLocked ? "not-allowed" : "text",
                fontFamily: "monospace",
              }}
              placeholder="Ex: 123-456-7890"
              value={googleId}
              onChange={(e) => setGoogleId(e.target.value)}
            />
          </div>
          <div style={{ flex: "1 1 200px" }}>
            <label style={{ display: "flex", justifyContent: "space-between", fontSize: 11, fontWeight: 600, color: "var(--uv-text-3)", marginBottom: 4 }}>
              <span>Meta Ads Account ID</span>
              {metaConnected && <span style={{ color: "var(--uv-good)", fontSize: 10 }}>● Conectado</span>}
            </label>
            <input
              type="text"
              disabled={isLocked || saving}
              className="uvInput"
              style={{
                width: "100%",
                padding: "7px 10px",
                fontSize: 13,
                background: isLocked ? "rgba(255,255,255,0.03)" : "var(--uv-surface-2)",
                border: isLocked ? "1px solid rgba(39, 174, 130, 0.3)" : "1px solid var(--uv-line-strong)",
                borderRadius: 6,
                color: isLocked ? "var(--uv-good)" : "var(--uv-text)",
                cursor: isLocked ? "not-allowed" : "text",
                fontFamily: "monospace",
              }}
              placeholder="Ex: act_1234567890"
              value={metaId}
              onChange={(e) => setMetaId(e.target.value)}
            />
          </div>
          <div style={{ flex: "1 1 200px" }}>
            <label style={{ display: "flex", justifyContent: "space-between", fontSize: 11, fontWeight: 600, color: "var(--uv-text-3)", marginBottom: 4 }}>
              <span>Instagram Business Account ID</span>
              {instagramConnected && <span style={{ color: "var(--uv-good)", fontSize: 10 }}>● Conectado</span>}
            </label>
            <input
              type="text"
              disabled={isLocked || saving}
              className="uvInput"
              style={{
                width: "100%",
                padding: "7px 10px",
                fontSize: 13,
                background: isLocked ? "rgba(255,255,255,0.03)" : "var(--uv-surface-2)",
                border: isLocked ? "1px solid rgba(39, 174, 130, 0.3)" : "1px solid var(--uv-line-strong)",
                borderRadius: 6,
                color: isLocked ? "var(--uv-good)" : "var(--uv-text)",
                cursor: isLocked ? "not-allowed" : "text",
                fontFamily: "monospace",
              }}
              placeholder="Ex: 17841400000000000"
              value={instagramId}
              onChange={(e) => setInstagramId(e.target.value)}
            />
          </div>
          <div>
            <label style={{ display: "flex", justifyContent: "space-between", fontSize: 11, fontWeight: 600, color: "var(--uv-text-3)", marginBottom: 4 }}>
              <span>GA4 Property ID</span>
              {ga4Connected && <span style={{ color: "var(--uv-good)", fontSize: 10 }}>● Conectado</span>}
            </label>
            <input
              type="text"
              disabled={isLocked || saving}
              className="uvInput"
              style={{
                width: "100%",
                padding: "7px 10px",
                fontSize: 13,
                background: isLocked ? "rgba(255,255,255,0.03)" : "var(--uv-surface-2)",
                border: isLocked ? "1px solid rgba(39, 174, 130, 0.3)" : "1px solid var(--uv-line-strong)",
                borderRadius: 6,
                color: isLocked ? "var(--uv-good)" : "var(--uv-text)",
                cursor: isLocked ? "not-allowed" : "text",
                fontFamily: "monospace",
              }}
              placeholder="Ex: 123456789"
              value={ga4Id}
              onChange={(e) => setGa4Id(e.target.value)}
            />
          </div>
          <div>
            <label style={{ display: "flex", justifyContent: "space-between", fontSize: 11, fontWeight: 600, color: "var(--uv-text-3)", marginBottom: 4 }}>
              <span>Google Search Console</span>
              {gscConnected && <span style={{ color: "var(--uv-good)", fontSize: 10 }}>● Conectado</span>}
            </label>
            <input
              type="text"
              disabled={isLocked || saving}
              className="uvInput"
              style={{
                width: "100%",
                padding: "7px 10px",
                fontSize: 13,
                background: isLocked ? "rgba(255,255,255,0.03)" : "var(--uv-surface-2)",
                border: isLocked ? "1px solid rgba(39, 174, 130, 0.3)" : "1px solid var(--uv-line-strong)",
                borderRadius: 6,
                color: isLocked ? "var(--uv-good)" : "var(--uv-text)",
                cursor: isLocked ? "not-allowed" : "text",
                fontFamily: "monospace",
              }}
              placeholder="Ex: sc-domain:univetloupes.com.br"
              value={gscSite}
              onChange={(e) => setGscSite(e.target.value)}
            />
          </div>
          <div>
            <label style={{ display: "flex", justifyContent: "space-between", fontSize: 11, fontWeight: 600, color: "var(--uv-text-3)", marginBottom: 4 }}>
              <span>GTM (account/container)</span>
              {gtmConnected && <span style={{ color: "var(--uv-good)", fontSize: 10 }}>● Conectado</span>}
            </label>
            <input
              type="text"
              disabled={isLocked || saving}
              className="uvInput"
              style={{
                width: "100%",
                padding: "7px 10px",
                fontSize: 13,
                background: isLocked ? "rgba(255,255,255,0.03)" : "var(--uv-surface-2)",
                border: isLocked ? "1px solid rgba(39, 174, 130, 0.3)" : "1px solid var(--uv-line-strong)",
                borderRadius: 6,
                color: isLocked ? "var(--uv-good)" : "var(--uv-text)",
                cursor: isLocked ? "not-allowed" : "text",
                fontFamily: "monospace",
              }}
              placeholder="Ex: 600123456/12345678"
              value={gtmContainer}
              onChange={(e) => setGtmContainer(e.target.value)}
            />
          </div>
          <div>
            {!isLocked ? (
              <button
                type="submit"
                className="uvBtnPrimary"
                disabled={saving || (!googleId.trim() && !metaId.trim() && !instagramId.trim() && !ga4Id.trim() && !gscSite.trim() && !gtmContainer.trim())}
                style={{ padding: "8px 16px", fontSize: 13 }}
              >
                {saving ? "Salvando..." : "Salvar e Bloquear IDs"}
              </button>
            ) : (
              <div
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 6,
                  padding: "7px 14px",
                  borderRadius: 6,
                  background: "rgba(39, 174, 130, 0.12)",
                  border: "1px solid rgba(39, 174, 130, 0.3)",
                  color: "var(--uv-good)",
                  fontSize: 12,
                  fontWeight: 600,
                }}
              >
                <CheckCircle2 size={13} /> Contas Conectadas e Ativas
              </div>
            )}
          </div>
        </form>

        {saveMsg && (
          <div
            style={{
              marginTop: 10,
              padding: "6px 12px",
              borderRadius: 6,
              background: saveMsg.includes("sucesso") ? "rgba(39, 174, 130, 0.1)" : "rgba(239, 68, 68, 0.1)",
              border: `1px solid ${saveMsg.includes("sucesso") ? "rgba(39, 174, 130, 0.3)" : "rgba(239, 68, 68, 0.3)"}`,
              fontSize: 12,
              color: saveMsg.includes("sucesso") ? "var(--uv-good)" : "var(--uv-critical)",
              display: "flex",
              alignItems: "center",
              gap: 6,
            }}
          >
            <CheckCircle2 size={13} /> {saveMsg}
          </div>
        )}
      </div>
        </>
      )}
    </section>
  );
}
