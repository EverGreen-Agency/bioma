import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, MapPin, X } from "lucide-react";
import {
  KommoDashboardBody,
  PeriodSegmented,
  SegmentId,
  SegmentSegmented,
  formatDateTime,
} from "../../components/KommoRealDashboard";
import { isEgAuthorized, portalApi } from "../../lib/portalApi";
import { useCurrentUser } from "../../hooks/api/auth";
import "./univet-portal.css";

const SLUG = "univet";

export const STORAGE_KEY_SHOW_PRESENTATION = "univet_show_presentation_tab";

export function isPresentationTabEnabled(): boolean {
  try {
    const urlParams = new URLSearchParams(window.location.search);
    if (urlParams.get("presentation") === "1") return true;
    if (urlParams.get("presentation") === "0") return false;
    return localStorage.getItem(STORAGE_KEY_SHOW_PRESENTATION) === "true";
  } catch {
    return false;
  }
}

export function setPresentationTabEnabled(enabled: boolean): void {
  try {
    localStorage.setItem(STORAGE_KEY_SHOW_PRESENTATION, enabled ? "true" : "false");
  } catch {
    // ignora erros de quota/localStorage
  }
}

const PORTALS = [
  { path: "/portal/univet", label: "Apresentação" },
  { path: "/portal/univet/v2", label: "Dados reais" },
  { path: "/portal/univet/eg", label: "Operação EG" },
];

/** Cabeçalho comum aos portais da Univet, com a navegação entre eles. */
export function UnivetPortalChrome({ subtitle, children, actions }: { subtitle: string; children: React.ReactNode; actions?: React.ReactNode }) {
  const { data: user } = useCurrentUser();
  const [authorized] = useState(() => isEgAuthorized());
  const canSeeEg = Boolean(user?.id || authorized);
  const [showPresentation, setShowPresentation] = useState(() => isPresentationTabEnabled());
  const [logoFailed, setLogoFailed] = useState(false);
  const current = window.location.pathname.replace(/\/$/, "");
  const normalizedCurrent = current.startsWith("/portal") ? current : `/portal${current}`;

  const togglePresentation = () => {
    const next = !showPresentation;
    setShowPresentation(next);
    setPresentationTabEnabled(next);
    if (!next && (normalizedCurrent === "/portal/univet" || normalizedCurrent === "/univet")) {
      window.location.href = "/portal/univet/v2";
    }
  };

  // Portais visíveis filtrados por permissão e pela flag de apresentação (mock)
  const portals = useMemo(() => {
    let list = PORTALS;
    if (!showPresentation) {
      list = list.filter((p) => p.path !== "/portal/univet");
    }
    if (!canSeeEg) {
      list = list.filter((p) => p.path !== "/portal/univet/eg");
    }
    return list;
  }, [showPresentation, canSeeEg]);

  // Destrava e garante scroll nativo livre da página inteira
  useEffect(() => {
    const root = document.getElementById("root");
    const previous = [document.documentElement.style.overflow, document.body.style.overflow, root?.style.overflow ?? ""];
    document.documentElement.style.overflow = "auto";
    document.body.style.overflow = "auto";
    if (root) root.style.overflow = "visible";
    return () => {
      document.documentElement.style.overflow = previous[0];
      document.body.style.overflow = previous[1];
      if (root) root.style.overflow = previous[2];
    };
  }, []);

  return (
    <div className="uvPortalWrapper">
      <header className="uvPortalHeader">
        <div className="uvBrand">
          <div className="uvMonogram" aria-hidden="true">
            {logoFailed ? (
              <span className="uvMonogramFallback" aria-hidden="true">U</span>
            ) : (
              <img
                src="/images/univet/univet-pictograma.webp"
                alt="Univet Loupes"
                className="uvBrandLogoIcon"
                onError={() => setLogoFailed(true)}
              />
            )}
          </div>
          <div>
            <h1 className="uvBrandTitle">Univet Loupes</h1>
            <span className="uvBrandSubtitle">{subtitle}</span>
          </div>
        </div>
        <div className="uvHeaderActions">
          <nav className="uvSegmented" aria-label="Portais da Univet">
            {portals.map((portal) => (
              <a key={portal.path} className="uvSegmentedBtn" href={portal.path} aria-current={normalizedCurrent === portal.path ? "page" : undefined}>
                {portal.label}
              </a>
            ))}
          </nav>
          {canSeeEg && (
            <button
              type="button"
              className="uvBtnGhost"
              onClick={togglePresentation}
              title={showPresentation ? "Ocultar aba de demonstração/mock" : "Exibir aba de demonstração/mock"}
              style={{ fontSize: 11, padding: "4px 8px", cursor: "pointer", border: "1px dashed var(--uv-border-subtle, rgba(255,255,255,0.2))" }}
            >
              {showPresentation ? "Apresentação: ON" : "Apresentação: OFF"}
            </button>
          )}
          {actions}
        </div>
      </header>
      <main className="uvPortalMain">{children}</main>
      <footer className="uvPortalFooter">
        <div>
          <strong>Univet Loupes Brasil</strong>
        </div>
        <div>EverGreen Consultoria e Tecnologia · 2026</div>
      </footer>
    </div>
  );
}

const SEGMENT_LABEL: Record<SegmentId, string> = {
  todos: "Brasil",
  odonto: "Brasil · Odontologia",
  medicina: "Brasil · Medicina",
};

const PERIOD_LABEL: Record<number, string> = {
  30: "últimos 30 dias",
  90: "últimos 90 dias",
  180: "últimos 6 meses",
  0: "todo o histórico",
};

export function UnivetRealPortal() {
  const [days, setDays] = useState(0);
  const [segment, setSegment] = useState<SegmentId>("todos");
  const [selectedUf, setSelectedUf] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ["portal-dashboard", SLUG, days, segment],
    queryFn: () => portalApi.dashboard(SLUG, days, segment),
  });
  const response = query.data;

  const actions = response?.dashboard ? (
    <>
      {selectedUf && (
        <button
          type="button"
          className="uvFilterChip"
          onClick={() => setSelectedUf(null)}
          aria-label={`Remover filtro de estado ${selectedUf}`}
        >
          <MapPin size={13} />
          {selectedUf}
          <X size={13} />
        </button>
      )}
      <SegmentSegmented value={segment} onChange={setSegment} />
      <PeriodSegmented value={days} onChange={setDays} />
      <button type="button" className="uvBtnSecondary" onClick={() => window.print()} title="Exportar o painel em PDF">
        <Download size={14} />
        <span>PDF</span>
      </button>
    </>
  ) : undefined;

  return (
    <UnivetPortalChrome subtitle="Painel executivo · Dados reais" actions={actions}>
      <section className="uvHero">
        <h2 className="uvHeroHeadline">Da campanha ao pedido faturado</h2>
        <p className="uvHeroSubtitle">
          {SEGMENT_LABEL[segment]}, {PERIOD_LABEL[days] ?? "recorte selecionado"}.{" "}
          {response?.fetched_at
            ? `Lido em ${formatDateTime(response.fetched_at)}. Dados 100% reais de Mídia (Google Ads e Meta Ads), Kommo CRM e Nomus ERP — métricas sem origem aparecem como n/d.`
            : "Números reais lidos diretamente de Mídia, Kommo CRM e Nomus ERP, sem dados simulados."}
        </p>
      </section>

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
      ) : !response?.dashboard ? (
        <div className="uvNotice">
          <h4>{response?.configured ? "Conectado, falta a primeira leitura" : "Kommo ainda não conectado"}</h4>
          <p>
            A conexão e a sincronização são feitas pela EverGreen. Assim que a primeira leitura terminar, os números aparecem aqui.
          </p>
        </div>
      ) : (
        <KommoDashboardBody
          data={response.dashboard}
          subdomain={response.subdomain}
          selectedUf={selectedUf}
          onSelectUf={setSelectedUf}
        />
      )}
    </UnivetPortalChrome>
  );
}
