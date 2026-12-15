import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, MapPin, X } from "lucide-react";
import {
  KommoDashboardBody,
  formatDateTime,
} from "../../components/KommoRealDashboard";
import { isBiomaUser, isEgAuthorized, portalApi } from "../../lib/portalApi";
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
  { path: "/portal/univet", label: "BI" },
  { path: "/portal/univet/relatorio", label: "Relatório" },
  { path: "/portal/univet/eg", label: "Operação EG" },
];

/** Cabeçalho comum aos portais da Univet, com a navegação entre eles. */
export function UnivetPortalChrome({ subtitle, children, actions }: { subtitle: string; children: React.ReactNode; actions?: React.ReactNode }) {
  const { data: user } = useCurrentUser({ enabled: isBiomaUser() });
  const [authorized] = useState(() => isEgAuthorized());
  const canSeeEg = Boolean(user?.id || authorized);
  const [logoFailed, setLogoFailed] = useState(false);
  const current = window.location.pathname.replace(/\/$/, "");
  const normalizedCurrent = current.startsWith("/portal") ? current : `/portal${current}`;
  // Mantém /portal/univet/v2 destacando a aba BI para compatibilidade com links antigos
  const activeTabPath = normalizedCurrent === "/portal/univet/v2" ? "/portal/univet" : normalizedCurrent;

  const portals = useMemo(() => {
    if (!canSeeEg) {
      return PORTALS.filter((p) => p.path !== "/portal/univet/eg");
    }
    return PORTALS;
  }, [canSeeEg]);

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
              <a key={portal.path} className="uvSegmentedBtn" href={portal.path} aria-current={activeTabPath === portal.path ? "page" : undefined}>
                {portal.label}
              </a>
            ))}
          </nav>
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

const EG_OPERATION_SINCE = "2026-09-28";

type PortalWindowKey = "eg" | "30" | "90" | "180" | "0";

const BI_WINDOWS: { id: PortalWindowKey; label: string; days: number; since?: string; heroText: string }[] = [
  { id: "eg", label: "Desde 28/09 (EG)", days: 0, since: EG_OPERATION_SINCE, heroText: "desde 28/09/2026 (operação EverGreen)" },
  { id: "30", label: "30 dias", days: 30, heroText: "últimos 30 dias" },
  { id: "90", label: "90 dias", days: 90, heroText: "últimos 90 dias" },
  { id: "180", label: "6 meses", days: 180, heroText: "últimos 6 meses" },
  { id: "0", label: "Tudo", days: 0, heroText: "todo o histórico" },
];

export function UnivetRealPortal() {
  const [windowKey, setWindowKey] = useState<PortalWindowKey>("eg");
  const [selectedUf, setSelectedUf] = useState<string | null>(null);
  const currentWin = BI_WINDOWS.find((w) => w.id === windowKey) ?? BI_WINDOWS[0];
  const query = useQuery({
    queryKey: ["portal-dashboard", SLUG, currentWin.days, "todos", currentWin.since ?? null],
    queryFn: () => portalApi.dashboard(SLUG, currentWin.days, "todos", currentWin.since ?? null),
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
      <div className="uvSegmented" role="group" aria-label="Período">
        {BI_WINDOWS.map((win) => (
          <button
            key={win.id}
            type="button"
            className="uvSegmentedBtn"
            aria-pressed={windowKey === win.id}
            onClick={() => setWindowKey(win.id)}
          >
            {win.label}
          </button>
        ))}
      </div>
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
          Brasil, {currentWin.heroText}.{" "}
          {response?.fetched_at
            ? `Lido em ${formatDateTime(response.fetched_at)}. Dados 100% reais de Mídia (Google Ads e Meta Ads), Kommo CRM e Nomus ERP — linha Loupes.`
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
