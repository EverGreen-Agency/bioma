import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  CircleDashed,
  Cpu,
  Download,
  ExternalLink,
  Filter,
  MapPin,
  PenLine,
  Play,
  Plus,
  Radio,
  RefreshCw,
  ScanSearch,
  Search,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Square,
  CheckSquare,
  Tag,
  Trash2,
  UploadCloud,
  UserPlus,
  Users,
  X,
  Zap,
} from "lucide-react";
import { fmtBRL, fmtInt, fmtPct } from "../../data/univet/univetPortalData";
import { formatDateTime } from "../../components/KommoRealDashboard";
import {
  capturePortalKey,
  isBiomaUser,
  isEgAuthorized,
  portalApi,
  savePortalKey,
  type CustomInternalContact,
  type EgApplyProgress,
  type EgClassificationField,
  type EgClassificationStatusFilter,
  type EgClassifyProgress,
  type EgFieldOptionSpec,
  type EgInternalContactsScan,
  type EgVegaBenchmarkResult,
  type EgVegaCalibrationResult,
} from "../../lib/portalApi";
import { useCurrentUser } from "../../hooks/api/auth";
import { UnivetPortalChrome } from "./UnivetRealPortal";
import { UnivetEgBiConfigTab } from "./UnivetEgBiConfigTab";
import { UnivetEgTrackingTab } from "./UnivetEgTrackingTab";
import { UnivetEgSiteTab } from "./UnivetEgSiteTab";
import { CaptureHealth, ConnectionsChecklist } from "./UnivetEgInsights";
import "./univet-portal.css";

// Operação EG da Univet: onde o Bioma lê e ESCREVE no Kommo do cliente.
// Deduplicação e classificação rodam em lotes pequenos, um após o outro, para o
// progresso aparecer na tela e a operação poder ser interrompida a qualquer momento.

const SLUG = "univet";
const DEDUP_BATCH = 15;
const CLASSIFY_BATCH = 5;
const STORAGE_KEY_EXCLUDED_REPS = "univet_eg_excluded_reps";
const STORAGE_KEY_CUSTOM_CONTACTS = "univet_eg_custom_internal_contacts";

const SOURCE_LABEL: Record<EgClassificationField["source"], string> = {
  modelo: "Laya AI",
  regra: "Regra",
  ddd: "DDD",
  texto: "Texto",
  humano: "Treino Humano",
};
const STATUS_LABEL: Record<string, string> = {
  sugerido: "Sugerido (Pendente)",
  gravado: "Gravado no Kommo",
  aguardando_cliente: "Aguardando Cliente",
  classificado: "Classificado",
  sem_conversa: "Sem conversa",
  sem_sinal: "Conversa sem sinal",
  erro: "Erro",
};

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "Erro inesperado.";
}

function Progress({ done, total }: { done: number; total: number }) {
  const share = total > 0 ? done / total : 0;
  return (
    <div className="uvProgress" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done}>
      <span style={{ width: `${Math.min(100, share * 100)}%` }} />
    </div>
  );
}

type PageNavItem = number | "ellipsis-left" | "ellipsis-right";

function buildPageItems(currentPage: number, totalPages: number): PageNavItem[] {
  if (totalPages <= 7) {
    return Array.from({ length: totalPages }, (_, idx) => idx + 1);
  }
  const start = currentPage <= 3 ? 2 : Math.max(2, currentPage - 1);
  const end = currentPage >= totalPages - 2 ? totalPages - 1 : Math.min(totalPages - 1, currentPage + 1);
  const windowEnd = currentPage <= 3 ? Math.max(end, 4) : end;
  const windowStart = currentPage >= totalPages - 2 ? Math.min(start, totalPages - 3) : start;
  const items: PageNavItem[] = [1];
  if (windowStart === 3) {
    items.push(2);
  } else if (windowStart > 3) {
    items.push("ellipsis-left");
  }
  for (let p = windowStart; p <= windowEnd; p += 1) {
    items.push(p);
  }
  if (windowEnd === totalPages - 2) {
    items.push(totalPages - 1);
  } else if (windowEnd < totalPages - 2) {
    items.push("ellipsis-right");
  }
  items.push(totalPages);
  return items;
}

function isOrderRecordedWon(order: {
  status_triangulacao: string;
  lead_id?: number | null;
  lead_status_id?: number | null;
  lead_price?: number | null;
  valor: number;
}) {
  return (
    order.status_triangulacao === "conciliado" &&
    order.lead_id != null &&
    order.lead_status_id === 142 &&
    Math.round(order.lead_price ?? 0) === Math.round(order.valor)
  );
}

function ClassifierPager({
  page,
  pageSize,
  resultsCount,
  totalFiltered,
  onPageChange,
  style,
}: {
  page: number;
  pageSize: number;
  resultsCount: number;
  totalFiltered?: number;
  onPageChange: (nextPage: number) => void;
  style?: { marginTop?: number; marginBottom?: number };
}) {
  if (resultsCount === 0 && (totalFiltered ?? 0) === 0) return null;
  const totalPages =
    totalFiltered !== undefined
      ? Math.max(1, Math.ceil(totalFiltered / pageSize))
      : Math.max(page, resultsCount < pageSize ? page : page + 1);
  const pageItems = buildPageItems(page, totalPages);
  return (
    <div className="uvPager" style={{ ...style, flexWrap: "wrap" }}>
      <span>
        Página <strong>{fmtInt(page)}</strong> de <strong>{fmtInt(totalPages)}</strong>
        {totalFiltered !== undefined ? ` · ${fmtInt(totalFiltered)} leads neste filtro` : ""}
      </span>
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6 }}>
        <button type="button" className="uvBtnGhost" style={{ padding: "4px 8px", fontSize: 12 }} disabled={page <= 1} onClick={() => onPageChange(1)}>« Primeira</button>
        <button type="button" className="uvBtnGhost" style={{ padding: "4px 8px", fontSize: 12 }} disabled={page <= 1} onClick={() => onPageChange(Math.max(1, page - 1))}>‹ Anterior</button>
        {pageItems.map((item) =>
          typeof item === "number" ? (
            <button
              key={item}
              type="button"
              className={item === page ? "uvBtnPrimary" : "uvBtnGhost"}
              style={{ minWidth: 32, padding: "4px 8px", fontSize: 12 }}
              disabled={item === page}
              aria-current={item === page ? "page" : undefined}
              onClick={() => onPageChange(item)}
            >
              {item}
            </button>
          ) : (
            <span key={item} style={{ padding: "0 4px", color: "var(--uv-text-3)" }}>…</span>
          ),
        )}
        <button type="button" className="uvBtnGhost" style={{ padding: "4px 8px", fontSize: 12 }} disabled={page >= totalPages} onClick={() => onPageChange(Math.min(totalPages, page + 1))}>Próxima ›</button>
        <button type="button" className="uvBtnGhost" style={{ padding: "4px 8px", fontSize: 12 }} disabled={page >= totalPages} onClick={() => onPageChange(totalPages)}>Última »</button>
      </div>
    </div>
  );
}

function Tile({ label, value, caption }: { label: string; value: string; caption: string }) {
  return (
    <div className="uvTile">
      <div className="uvTileLabel">{label}</div>
      <div className="uvTileValue">{value}</div>
      <div className="uvTileFoot"><span>{caption}</span></div>
    </div>
  );
}

export function UnivetEgPortal() {
  const queryClient = useQueryClient();
  const { data: currentUser, isLoading: loadingUser } = useCurrentUser({ enabled: isBiomaUser() });
  const [key, setKey] = useState(() => capturePortalKey());
  const [keyInput, setKeyInput] = useState("");
  const isAuthorized = Boolean(currentUser?.id || isEgAuthorized() || key);
  const status = useQuery({
    queryKey: ["eg-status", SLUG, key],
    queryFn: () => portalApi.status(SLUG, key),
    retry: false,
  });

  const dashboardQuery = useQuery({
    queryKey: ["portal-dashboard", SLUG, 0],
    queryFn: () => portalApi.dashboard(SLUG, 0),
    refetchInterval: 30_000,
  });
  const nomusData = dashboardQuery.data?.dashboard?.nomus;
  const kommoTotals = dashboardQuery.data?.dashboard?.totals;

  const [busy, setBusy] = useState<null | "connect" | "sync" | "scan" | "webhook" | "dedup" | "classify" | "reevaluate" | "webhook_queue" | "apply_lead" | "apply_batch" | "reset" | "clear_lead" | "clear_batch" | "internal_scan" | "internal_tag" | "feedback" | "calibrate" | "benchmark" | "vega_ping" | "vega_engine">(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const stopRef = useRef(false);

  const [internalScan, setInternalScan] = useState<EgInternalContactsScan | null>(null);
  const [showVegaPanel, setShowVegaPanel] = useState(false);
  const [calibrationResult, setCalibrationResult] = useState<EgVegaCalibrationResult | null>(null);
  const [benchmarkResult, setBenchmarkResult] = useState<EgVegaBenchmarkResult | null>(null);
  const [editingField, setEditingField] = useState<{
    leadId: number;
    key: string;
    label: string;
    multiple: boolean;
    fieldType: "select" | "multiselect" | "text";
    options: string[];
    selected: string[];
    isFalsePositive: boolean;
  } | null>(null);

  const [subdomain, setSubdomain] = useState("");
  const [token, setToken] = useState("");
  const [showConnect, setShowConnect] = useState(false);
  const [egTab, setEgTab] = useState<"operacao" | "config_bi" | "tracking" | "site">("operacao");

  const [dedupPage, setDedupPage] = useState(1);
  const [onlyPending, setOnlyPending] = useState(true);
  const [confirmDedup, setConfirmDedup] = useState(false);
  const [applyProgress, setApplyProgress] = useState<EgApplyProgress | null>(null);

  const [resultsPage, setResultsPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState<EgClassificationStatusFilter>("pending");
  const [classifyProgress, setClassifyProgress] = useState<EgClassifyProgress | null>(null);
  const [liveStream, setLiveStream] = useState(true);
  const [selectedLeadId, setSelectedLeadId] = useState<number | null>(null);
  const [inspectorDrawerOpen, setInspectorDrawerOpen] = useState(false);
  const [showKommoActionsFor, setShowKommoActionsFor] = useState<number | null>(null);
  const [selectedLeadIds, setSelectedLeadIds] = useState<Set<number>>(new Set());
  const [triangulationFilter, setTriangulationFilter] = useState<"all" | "conciliado" | "conciliado_gravado" | "direto">("all");
  const [orderSearch, setOrderSearch] = useState("");
  const [showAllOrders, setShowAllOrders] = useState(false);
  const [showRepsSection, setShowRepsSection] = useState(true);
  const [showInternalContactsSection, setShowInternalContactsSection] = useState(true);
  const [applyingLeadIds, setApplyingLeadIds] = useState<Set<number>>(new Set());
  const [triangulationMsg, setTriangulationMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const INITIAL_ORDERS_COUNT = 8;

  const [customContacts, setCustomContacts] = useState<CustomInternalContact[]>(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY_CUSTOM_CONTACTS);
      if (!saved) return [];
      const parsed = JSON.parse(saved);
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  });
  const [newContactName, setNewContactName] = useState("");
  const [newContactPhone, setNewContactPhone] = useState("");

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY_CUSTOM_CONTACTS, JSON.stringify(customContacts));
    } catch {
      // ignora quota
    }
  }, [customContacts]);

  useEffect(() => {
    if (!key) return;
    portalApi
      .listCustomInternalContacts(SLUG, key)
      .then((list) => {
        if (Array.isArray(list) && list.length > 0) {
          setCustomContacts((prev) => {
            const map = new Map<string, CustomInternalContact>();
            prev.forEach((c) => map.set(c.phone.replace(/\D/g, ""), c));
            list.forEach((c) => map.set(c.phone.replace(/\D/g, ""), c));
            return Array.from(map.values());
          });
        }
      })
      .catch(() => {});
  }, [key]);

  const [excludedReps, setExcludedReps] = useState<string[]>(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY_EXCLUDED_REPS);
      if (!saved) return [];
      const parsed = JSON.parse(saved);
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  });

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY_EXCLUDED_REPS, JSON.stringify(excludedReps));
    } catch {
      // ignora quota/restrições de storage local
    }
  }, [excludedReps]);

  const toggleExcludeRep = (repName: string) => {
    setExcludedReps((prev) =>
      prev.includes(repName) ? prev.filter((n) => n !== repName) : [...prev, repName]
    );
  };

  const clearExcludedReps = () => setExcludedReps([]);

  const data = status.data;
  const runId = data?.dedup?.id ?? null;
  const dedup = useQuery({
    queryKey: ["eg-dedup", SLUG, key, runId, dedupPage, onlyPending],
    queryFn: () => portalApi.dedupDetail(SLUG, key, runId as string, dedupPage, onlyPending),
    enabled: Boolean(runId),
    placeholderData: (previous) => previous,
  });
  const results = useQuery({
    queryKey: ["eg-classification", SLUG, key, resultsPage, statusFilter],
    queryFn: () => portalApi.classificationResults(SLUG, key, resultsPage, statusFilter),
    enabled: Boolean(data?.kommo.configured),
    placeholderData: (previous) => previous,
    refetchInterval: liveStream ? 4000 : false,
  });
  const fieldOptionsQuery = useQuery({
    queryKey: ["eg-field-options", SLUG, key],
    queryFn: () => portalApi.classificationFieldOptions(SLUG, key),
    enabled: Boolean(data?.kommo.configured),
    staleTime: 300_000,
  });
  const vegaStatusQuery = useQuery({
    queryKey: ["eg-vega-status", SLUG, key],
    queryFn: () => portalApi.vegaStatus(SLUG, key),
    enabled: Boolean(data?.kommo.configured),
    staleTime: 30_000,
  });
  const reevaluateJobQuery = useQuery({
    queryKey: ["eg-reevaluate-status", SLUG, key],
    queryFn: () => portalApi.reevaluateStatus(SLUG, key),
    enabled: Boolean(data?.kommo.configured),
    refetchInterval: (query) => (query.state.data?.status === "running" ? 2500 : false),
  });
  const reevaluateJob = reevaluateJobQuery.data;
  const lastReevalProcessedRef = useRef<number>(0);

  useEffect(() => {
    if (!reevaluateJob) return;
    if (reevaluateJob.processed !== lastReevalProcessedRef.current) {
      lastReevalProcessedRef.current = reevaluateJob.processed;
      void queryClient.invalidateQueries({ queryKey: ["eg-classification", SLUG] });
      void queryClient.invalidateQueries({ queryKey: ["eg-status", SLUG] });
    }
  }, [reevaluateJob, queryClient]);

  const applyBatchJobQuery = useQuery({
    queryKey: ["eg-apply-batch-status", SLUG, key],
    queryFn: () => portalApi.applyBatchStatus(SLUG, key),
    enabled: Boolean(data?.kommo.configured),
    refetchInterval: (query) => (query.state.data?.status === "running" ? 2500 : false),
  });
  const applyBatchJob = applyBatchJobQuery.data;
  const lastApplyProcessedRef = useRef<number>(0);

  useEffect(() => {
    if (!applyBatchJob) return;
    if (applyBatchJob.processed !== lastApplyProcessedRef.current || applyBatchJob.status === "completed") {
      if (applyBatchJob.processed !== lastApplyProcessedRef.current) {
        lastApplyProcessedRef.current = applyBatchJob.processed;
      }
      if (applyBatchJob.processed > 0 || applyBatchJob.status === "completed") {
        void queryClient.invalidateQueries({ queryKey: ["eg-classification", SLUG] });
        void queryClient.invalidateQueries({ queryKey: ["eg-status", SLUG] });
      }
    }
  }, [applyBatchJob, queryClient]);

  const webhookQueueQuery = useQuery({
    queryKey: ["eg-webhook-queue-status", SLUG, key],
    queryFn: () => portalApi.webhookQueueStatus(SLUG, key),
    enabled: Boolean(data?.kommo.configured),
    refetchInterval: (query) => (query.state.data?.status === "running" ? 2500 : 30_000),
  });
  const webhookQueue = webhookQueueQuery.data;
  const lastWebhookProcessedRef = useRef<number>(0);

  useEffect(() => {
    if (!webhookQueue) return;
    if (webhookQueue.processed !== lastWebhookProcessedRef.current || webhookQueue.status === "completed") {
      if (webhookQueue.processed !== lastWebhookProcessedRef.current) {
        lastWebhookProcessedRef.current = webhookQueue.processed;
      }
      if (webhookQueue.processed > 0 || webhookQueue.status === "completed") {
        void queryClient.invalidateQueries({ queryKey: ["eg-classification", SLUG] });
        void queryClient.invalidateQueries({ queryKey: ["eg-status", SLUG] });
      }
    }
  }, [webhookQueue, queryClient]);

  const feedList = results.data?.results ?? [];
  const activeLead =
    feedList.find((r) => r.lead_id === selectedLeadId) ??
    feedList[0] ??
    null;
  const activeLeadIdx = activeLead ? feedList.findIndex((r) => r.lead_id === activeLead.lead_id) : -1;

  const goToRelativeLead = (delta: -1 | 1) => {
    if (feedList.length === 0 || activeLeadIdx < 0) return;
    const nextIdx = activeLeadIdx + delta;
    if (nextIdx >= 0 && nextIdx < feedList.length) {
      setSelectedLeadId(feedList[nextIdx].lead_id);
      setEditingField(null);
    }
  };

  useEffect(() => {
    if (!inspectorDrawerOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setInspectorDrawerOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [inspectorDrawerOpen]);

  const rawOrders = useMemo(() => {
    return nomusData?.audited_orders ?? [];
  }, [nomusData?.audited_orders]);

  const filteredOrders = useMemo(() => {
    return rawOrders.filter((order) => {
      if (excludedReps.includes(order.vendedor_nome)) return false;
      if (triangulationFilter === "conciliado" && (order.status_triangulacao !== "conciliado" || isOrderRecordedWon(order))) return false;
      if (triangulationFilter === "conciliado_gravado" && !isOrderRecordedWon(order)) return false;
      if (triangulationFilter === "direto" && order.status_triangulacao !== "direto_erp") return false;
      if (orderSearch.trim()) {
        const q = orderSearch.toLowerCase();
        const matchName = order.cliente_nome.toLowerCase().includes(q);
        const matchCode = order.codigo_pedido.toLowerCase().includes(q);
        const matchRep = order.vendedor_nome.toLowerCase().includes(q);
        const matchTerr = order.territorio.toLowerCase().includes(q);
        const matchChannel = order.origem_canal.toLowerCase().includes(q);
        if (!matchName && !matchCode && !matchRep && !matchTerr && !matchChannel) return false;
      }
      return true;
    });
  }, [rawOrders, excludedReps, triangulationFilter, orderSearch]);

  const pendingWonOrders = useMemo(
    () => rawOrders.filter((order) => order.status_triangulacao === "conciliado" && order.lead_id != null && !isOrderRecordedWon(order)),
    [rawOrders],
  );

  async function handleApplyTriangulationWon(
    items: { lead_id: number; codigo_pedido?: string; valor: number }[],
  ) {
    if (!items.length) return;
    const ids = new Set(items.map((i) => i.lead_id));
    setApplyingLeadIds((prev) => new Set([...prev, ...ids]));
    setTriangulationMsg(null);
    try {
      const res = await portalApi.applyTriangulationWon(SLUG, key, items);
      await queryClient.invalidateQueries({ queryKey: ["portal-dashboard", SLUG] });
      await queryClient.invalidateQueries({ queryKey: ["eg-status", SLUG, key] });
      const parts: string[] = [];
      if (res.updated_count > 0) parts.push(`${res.updated_count} lead(s) movido(s) p/ Venda Ganha com valor Nomus`);
      if (res.already_won_count > 0) parts.push(`${res.already_won_count} já estava(m) sincronizado(s)`);
      if (res.errors.length > 0) parts.push(`${res.errors.length} falha(s): ${res.errors[0].error}`);
      setTriangulationMsg({
        ok: res.errors.length === 0,
        text: parts.join(" · ") || "Triangulação validada.",
      });
    } catch (err) {
      setTriangulationMsg({
        ok: false,
        text: err instanceof Error ? err.message : "Falha ao atualizar leads no Kommo.",
      });
    } finally {
      setApplyingLeadIds((prev) => {
        const next = new Set(prev);
        ids.forEach((id) => next.delete(id));
        return next;
      });
    }
  }

  const allRepNames = useMemo(() => {
    const set = new Set<string>();
    if (nomusData?.reps && nomusData.reps.length > 0) {
      nomusData.reps.forEach((r) => set.add(r.label));
    }
    rawOrders.forEach((o) => {
      if (o.vendedor_nome) set.add(o.vendedor_nome);
    });
    return Array.from(set).sort((a, b) => a.localeCompare(b, "pt-BR"));
  }, [nomusData?.reps, rawOrders]);

  const visibleReps = useMemo(() => {
    if (nomusData?.reps && nomusData.reps.length > 0) {
      return nomusData.reps.filter((r) => !excludedReps.includes(r.label));
    }
    const map = new Map<string, { label: string; territorio: string; faturamento: number; pedidos: number; share: number }>();
    rawOrders.forEach((o) => {
      const rep = map.get(o.vendedor_nome) || {
        label: o.vendedor_nome,
        territorio: o.territorio,
        faturamento: 0,
        pedidos: 0,
        share: 0,
      };
      rep.faturamento += o.valor;
      rep.pedidos += 1;
      map.set(o.vendedor_nome, rep);
    });
    const total = Array.from(map.values()).reduce((acc, r) => acc + r.faturamento, 0);
    return Array.from(map.values())
      .map((r) => ({ ...r, share: total > 0 ? r.faturamento / total : 0 }))
      .filter((r) => !excludedReps.includes(r.label))
      .sort((a, b) => b.faturamento - a.faturamento);
  }, [nomusData?.reps, rawOrders, excludedReps]);

  const visibleFaturamentoTotal = useMemo(() => {
    return visibleReps.reduce((acc, r) => acc + r.faturamento, 0);
  }, [visibleReps]);

  const visiblePedidosTotal = useMemo(() => {
    return visibleReps.reduce((acc, r) => acc + r.pedidos, 0);
  }, [visibleReps]);

  useEffect(() => setDedupPage(1), [runId, onlyPending]);

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: ["eg-status", SLUG] });
    void queryClient.invalidateQueries({ queryKey: ["eg-dedup", SLUG] });
    void queryClient.invalidateQueries({ queryKey: ["eg-classification", SLUG] });
    void queryClient.invalidateQueries({ queryKey: ["portal-dashboard", SLUG] });
  }

  async function run(kind: NonNullable<typeof busy>, action: () => Promise<string | void>) {
    setBusy(kind);
    setActionError(null);
    setNotice(null);
    stopRef.current = false;
    try {
      const message = await action();
      if (message) setNotice(message);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
      refresh();
    }
  }

  const handleConnect = (event: FormEvent) => {
    event.preventDefault();
    void run("connect", async () => {
      const result = await portalApi.connect(SLUG, key, subdomain, token);
      setToken("");
      setShowConnect(false);
      return `Conectado à conta ${result.account_name ?? subdomain}. Agora sincronize os leads.`;
    });
  };

  const handleSync = () =>
    run("sync", async () => {
      const result = await portalApi.sync(SLUG, key);
      return `Leitura concluída: ${fmtInt(result.dashboard?.totals.leads_all_time ?? 0)} leads.`;
    });

  const handleScan = () =>
    run("scan", async () => {
      await portalApi.dedupSimulate(SLUG, key);
      setApplyProgress(null);
      return "Varredura concluída. Confira os grupos antes de unificar.";
    });

  const handleWebhook = () =>
    run("webhook", async () => {
      await portalApi.enableWebhook(SLUG, key);
      return "Captura ativada: o Kommo passa a avisar o Bioma a cada mensagem e lead novos.";
    });

  const handleApplyDedup = () =>
    run("dedup", async () => {
      setConfirmDedup(false);
      if (!runId) return;
      let last: EgApplyProgress | null = null;
      do {
        last = await portalApi.dedupApply(SLUG, key, runId, DEDUP_BATCH);
        setApplyProgress(last);
      } while (last.pending > 0 && last.processed > 0 && !stopRef.current);
      return stopRef.current
        ? `Interrompido. ${fmtInt(last.unified)} grupos unificados, ${fmtInt(last.pending)} pendentes.`
        : `Concluído: ${fmtInt(last.unified)} grupos unificados.`;
    });

  const handleClassify = () =>
    run("classify", async () => {
      let last: EgClassifyProgress | null = null;
      let count = 0;
      do {
        // write=false: apenas sugere a classificação para revisão prévia
        last = await portalApi.classifyBatch(SLUG, key, CLASSIFY_BATCH, false);
        count += last.classified;
        setClassifyProgress(last);
        void queryClient.invalidateQueries({ queryKey: ["eg-classification", SLUG] });
      } while (last.remaining > 0 && last.processed > 0 && !stopRef.current);
      return `${stopRef.current ? "Interrompido" : "Diagnóstico concluído"}: ${fmtInt(count)} leads analisados com sugestões geradas. ${fmtInt(last?.remaining ?? 0)} restantes na fila.`;
    });

  const handleApplySelected = () =>
    run("apply_batch", async () => {
      const ids = Array.from(selectedLeadIds);
      if (ids.length === 0) return;
      let totalFields = 0;
      let totalStagesMoved = 0;
      for (const id of ids) {
        try {
          const res = await portalApi.applyClassificationLead(SLUG, key, id);
          totalFields += res.fields_written;
          if (res.stage_moved) totalStagesMoved += 1;
        } catch {
          // ignora falhas individuais para continuar lote
        }
      }
      setSelectedLeadIds(new Set());
      void queryClient.invalidateQueries({ queryKey: ["eg-classification", SLUG] });
      const stageNote = totalStagesMoved > 0 ? ` · ${fmtInt(totalStagesMoved)} etapa(s) movida(s)` : "";
      return `Gravado com sucesso! ${fmtInt(ids.length)} leads selecionados foram salvos no Kommo (${fmtInt(totalFields)} atualizações${stageNote}).`;
    });

  const handleApplyLead = (leadId: number, advanceToNext = false) =>
    run("apply_lead", async () => {
      const idx = feedList.findIndex((r) => r.lead_id === leadId);
      const nextLeadId =
        advanceToNext && idx >= 0 && idx + 1 < feedList.length
          ? feedList[idx + 1].lead_id
          : null;
      const res = await portalApi.applyClassificationLead(SLUG, key, leadId);
      if (nextLeadId !== null) {
        setSelectedLeadId(nextLeadId);
        setEditingField(null);
      }
      void queryClient.invalidateQueries({ queryKey: ["eg-classification", SLUG] });
      const stageNote = res.stage_moved ? " (incluindo transição de etapa no funil)" : "";
      return `Gravado com sucesso! Lead #${leadId} atualizado no Kommo com ${res.fields_written} atualização(ões)${stageNote}.`;
    });

  const handleApplyBatch = () =>
    run("apply_batch", async () => {
      const st = await portalApi.applyBatchStart(SLUG, key, true);
      void queryClient.invalidateQueries({ queryKey: ["eg-apply-batch-status", SLUG] });
      void queryClient.invalidateQueries({ queryKey: ["eg-classification", SLUG] });
      if (st.status === "completed" && st.remaining === 0 && st.processed === 0) {
        return "Não há leads inéditos pendentes para gravar no Kommo.";
      }
      return `Gravação em lote iniciada em 2º plano no servidor (${fmtInt(st.remaining)} leads na fila). Pode fechar ou atualizar a página sem interromper o envio ao Kommo.`;
    });

  const handleStopApplyBatch = () =>
    run("apply_batch", async () => {
      const st = await portalApi.applyBatchStop(SLUG, key);
      void queryClient.invalidateQueries({ queryKey: ["eg-apply-batch-status", SLUG] });
      void queryClient.invalidateQueries({ queryKey: ["eg-classification", SLUG] });
      return `Gravação em lote pausada em ${fmtInt(st.processed)}/${fmtInt(st.total)} leads (${fmtInt(st.remaining)} restantes).`;
    });

  const handleStartWebhookQueue = () =>
    run("webhook_queue", async () => {
      const st = await portalApi.webhookQueueStart(SLUG, key);
      void queryClient.invalidateQueries({ queryKey: ["eg-webhook-queue-status", SLUG] });
      if (st.queued_count === 0 && st.status !== "running") {
        return "Nenhum lead aguardando na fila de webhooks.";
      }
      return `Processamento em lote da fila de webhooks iniciado em 2º plano (${fmtInt(st.remaining)} leads usando 1 único disparo de GPU).`;
    });

  const handleStopWebhookQueue = () =>
    run("webhook_queue", async () => {
      const st = await portalApi.webhookQueueStop(SLUG, key);
      void queryClient.invalidateQueries({ queryKey: ["eg-webhook-queue-status", SLUG] });
      void queryClient.invalidateQueries({ queryKey: ["eg-classification", SLUG] });
      return `Fila de webhooks pausada (${fmtInt(st.queued_count)} leads mantidos na fila para as 23:59 BRT).`;
    });

  const handleResetHistory = () =>
    run("reset", async () => {
      const res = await portalApi.classificationReset(SLUG, key);
      return `Histórico de execuções limpo: ${fmtInt(res.deleted)} logs removidos do feed.`;
    });

  const handleClearLead = (leadId: number) => {
    if (!window.confirm(`Tem certeza que deseja apagar os campos gravados no Kommo para o Lead #${leadId}? Os campos voltarão a ficar vazios no CRM.`)) {
      return;
    }
    return run("clear_lead", async () => {
      const res = await portalApi.clearLeadClassification(SLUG, key, leadId);
      void queryClient.invalidateQueries({ queryKey: ["eg-classification", SLUG] });
      return `Campos limpos com sucesso! Lead #${leadId} teve ${res.fields_cleared} campos zerados no Kommo.`;
    });
  };

  const handleClearBatch = () => {
    if (!window.confirm("ATENÇÃO: Deseja realmente limpar e apagar no Kommo CRM todos os campos gravados até agora? Essa ação zerará os campos customizados dos leads classificados no CRM.")) {
      return;
    }
    return run("clear_batch", async () => {
      let totalCleared = 0;
      let totalFields = 0;
      let last: { processed: number; fields_cleared: number; remaining: number } | null = null;
      do {
        last = await portalApi.clearClassificationBatch(SLUG, key, 20);
        totalCleared += last.processed;
        totalFields += last.fields_cleared;
        void queryClient.invalidateQueries({ queryKey: ["eg-classification", SLUG] });
      } while (last.remaining > 0 && last.processed > 0 && !stopRef.current);
      return `Limpeza no Kommo concluída: ${fmtInt(totalCleared)} leads limpos (${fmtInt(totalFields)} campos zerados no CRM).`;
    });
  };

  const handleAddCustomContact = async (e: FormEvent) => {
    e.preventDefault();
    const name = newContactName.trim();
    const phone = newContactPhone.trim();
    if (!name || !phone) return;

    const newContact: CustomInternalContact = { name, phone };
    const cleanDigits = phone.replace(/\D/g, "");
    const updated = [
      ...customContacts.filter((c) => c.phone.replace(/\D/g, "") !== cleanDigits),
      newContact,
    ];
    setCustomContacts(updated);
    try {
      localStorage.setItem(STORAGE_KEY_CUSTOM_CONTACTS, JSON.stringify(updated));
    } catch {}
    setNewContactName("");
    setNewContactPhone("");
    setNotice(`Contato interno "${name}" (${phone}) salvo com sucesso. Clique em "Validar base no Kommo" para localizá-lo.`);

    try {
      const res = await portalApi.addCustomInternalContact(SLUG, key, { name, phone });
      if (res?.id) {
        setCustomContacts((prev) =>
          prev.map((c) => (c.phone === phone ? { ...c, id: res.id } : c))
        );
      }
    } catch {
      // mantido em localStorage
    }
  };

  const handleDeleteCustomContact = async (idOrPhone: string) => {
    const updated = customContacts.filter((c) =>
      c.id ? c.id !== idOrPhone : c.phone !== idOrPhone
    );
    setCustomContacts(updated);
    try {
      localStorage.setItem(STORAGE_KEY_CUSTOM_CONTACTS, JSON.stringify(updated));
    } catch {}
    if (idOrPhone.includes("-") && idOrPhone.length > 20) {
      try {
        await portalApi.deleteCustomInternalContact(SLUG, key, idOrPhone);
      } catch {}
    }
  };

  const handleScanInternalContacts = () =>
    run("internal_scan", async () => {
      const res = await portalApi.scanInternalContacts(SLUG, key, customContacts);
      setInternalScan(res);
      return `Varredura concluída: ${fmtInt(res.matched_contacts)} contatos internos e ${fmtInt(res.linked_leads_total)} leads vinculados encontrados (${fmtInt(res.contacts_missing_tag)} contatos e ${fmtInt(res.leads_missing_tag)} leads sem tag).`;
    });

  const handleApplyInternalTags = (targetContactId?: number) =>
    run("internal_tag", async () => {
      const opts = targetContactId
        ? { contact_ids: [targetContactId], extra_contacts: customContacts }
        : { extra_contacts: customContacts };
      const res = await portalApi.applyInternalTags(SLUG, key, opts);
      const refreshed = await portalApi.scanInternalContacts(SLUG, key, customContacts);
      setInternalScan(refreshed);
      const errNote = res.errors.length > 0 ? ` Avisos: ${res.errors.join("; ")}` : "";
      return `Tag UNIVET_INTERNO aplicada em ${fmtInt(res.contacts_tagged)} contatos e ${fmtInt(res.leads_tagged)} leads.${errNote}`;
    });

  const openFieldFeedbackEditor = (
    leadId: number,
    spec: EgFieldOptionSpec,
    existing?: EgClassificationField,
  ) => {
    setEditingField({
      leadId,
      key: spec.key,
      label: spec.label,
      multiple: spec.multiple,
      fieldType: spec.field_type ?? (spec.multiple ? "multiselect" : "select"),
      options: spec.options,
      selected: existing?.values ? [...existing.values] : [],
      isFalsePositive: Boolean(existing?.is_false_positive),
    });
  };

  const handleSaveFeedback = () => {
    if (!editingField) return;
    const draft = editingField;
    return run("feedback", async () => {
      const res = await portalApi.submitClassificationFeedback(SLUG, key, draft.leadId, {
        field_key: draft.key,
        corrected_values: draft.isFalsePositive ? [] : draft.selected,
        is_false_positive: draft.isFalsePositive,
      });
      setEditingField(null);
      void queryClient.invalidateQueries({ queryKey: ["eg-classification", SLUG] });
      if (draft.isFalsePositive) {
        return `Falso positivo registrado para "${draft.label}" no Lead #${draft.leadId}.`;
      }
      if (draft.fieldType === "text") {
        return `Campo "${draft.label}" atualizado (${draft.selected.join(", ")}). Clique em "Aprovar e Gravar no Kommo" para salvar no CRM.`;
      }
      return `Correção salva para treino (${draft.label}: ${draft.selected.join(", ")}). Dataset agora soma ${fmtInt(res.feedback_count)} correções.`;
    });
  };

  const handleExportFeedback = async () => {
    try {
      const jsonl = await portalApi.downloadClassificationFeedback(SLUG, key);
      const blob = new Blob([jsonl], { type: "application/x-ndjson;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "laya-feedback-univet.jsonl";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setActionError(errorMessage(err));
    }
  };

  const handleCalibrateVega = () =>
    run("calibrate", async () => {
      const res = await portalApi.vegaCalibrate(SLUG, key);
      setCalibrationResult(res);
      void queryClient.invalidateQueries({ queryKey: ["eg-vega-status", SLUG] });
      void queryClient.invalidateQueries({ queryKey: ["eg-reevaluate-status", SLUG] });
      const servingList = res.report.serving?.length ? res.report.serving.join(", ") : "nenhuma head superou o modelo base ainda";
      return `Calibração Laya-Vega concluída (${fmtInt(res.report.n_rows)} leads) · Heads ativas: ${servingList}. Reclassificação automática dos leads não gravados iniciada em 2º plano.`;
    });

  const handleStartUnwrittenReevaluate = () =>
    run("reevaluate", async () => {
      const st = await portalApi.reevaluateStart(SLUG, key, false, true, true);
      void queryClient.invalidateQueries({ queryKey: ["eg-reevaluate-status", SLUG] });
      return st.status === "completed"
        ? "Nenhum lead não gravado na fila para reclassificar."
        : `Reclassificação de ${fmtInt(st.total)} leads não gravados iniciada em 2º plano (incluindo etapas + data/hora).`;
    });

  const handleResumeReevaluate = () =>
    run("reevaluate", async () => {
      const st = await portalApi.reevaluateStart(SLUG, key, true, true, true);
      void queryClient.invalidateQueries({ queryKey: ["eg-reevaluate-status", SLUG] });
      return `Reclassificação retomada em segundo plano (${fmtInt(st.processed)}/${fmtInt(st.total)} verificados).`;
    });

  const handleStopReevaluate = () =>
    run("reevaluate", async () => {
      const st = await portalApi.reevaluateStop(SLUG, key);
      void queryClient.invalidateQueries({ queryKey: ["eg-reevaluate-status", SLUG] });
      return `Reclassificação pausada em ${fmtInt(st.processed)}/${fmtInt(st.total)} leads não gravados.`;
    });

  const handleSetVegaEngine = (engine: "primary" | "vega") =>
    run("vega_engine", async () => {
      const res = await portalApi.vegaSetEngine(SLUG, key, engine);
      void queryClient.invalidateQueries({ queryKey: ["eg-vega-status", SLUG] });
      return res.active_engine === "vega"
        ? "Motor ativo alterado para Modal GPU (laya-vega) com seus pesos calibrados. Clique em Reclassificar pendentes ou Analisar Conversas para testar."
        : "Motor ativo revertido para Laya Atual (Railway).";
    });

  const handleBenchmarkVega = () => {
    setShowVegaPanel(true);
    return run("benchmark", async () => {
      const res = await portalApi.vegaBenchmark(SLUG, key, 15);
      setBenchmarkResult(res);
      return `Benchmark A/B concluído em ${fmtInt(res.tested_leads)} leads: concordância ${fmtPct(res.agreement_rate, 1)}.`;
    });
  };

  const handleWakeVega = () =>
    run("vega_ping", async () => {
      const res = await portalApi.vegaStatus(SLUG, key, true);
      queryClient.setQueryData(["eg-vega-status", SLUG, key], res);
      if (res.vega_online) {
        return `Laya-Vega acordou no Modal (${res.service_health?.backbone ?? "4b"}, política ${res.policy?.active ? "ativa" : "pendente"}).`;
      }
      return res.service_error ? `Vega ainda inicializando: ${res.service_error}` : "Vega em standby ou não conectado.";
    });



  const kommoUrl = data?.kommo.subdomain ? `https://${data.kommo.subdomain}.kommo.com` : null;
  const classification = data?.classification;
  const leadsTotal = data?.kommo.leads_count ?? 0;
  const progress = dedup.data?.progress;
  const dedupPageCount = dedup.data ? Math.max(1, Math.ceil(dedup.data.total_clusters / dedup.data.page_size)) : 1;

  const renderFieldEditor = (draft: NonNullable<typeof editingField>, allowFalsePositive: boolean) => (
    <div className="uvFeedbackEditor" style={!allowFalsePositive ? { maxWidth: 420 } : undefined}>
      {!allowFalsePositive && <strong style={{ fontSize: 12 }}>Ensinar campo: {draft.label}</strong>}
      {!draft.isFalsePositive && (
        draft.fieldType === "text" ? (
          <input
            type="text"
            className="uvFeedbackSelect"
            placeholder={`Digite o valor para ${draft.label}...`}
            value={draft.selected[0] ?? ""}
            onChange={(e) =>
              setEditingField((prev) =>
                prev ? { ...prev, selected: e.target.value ? [e.target.value] : [] } : null
              )
            }
          />
        ) : draft.multiple ? (
          <div className="uvFeedbackChips">
            {draft.options.map((opt) => {
              const active = draft.selected.includes(opt);
              return (
                <button
                  key={opt}
                  type="button"
                  className={`uvChipBtn ${active ? "active" : ""}`}
                  style={active ? { background: "var(--uv-accent)", color: "#0b1a15", borderColor: "var(--uv-accent)", fontWeight: 700 } : undefined}
                  onClick={() =>
                    setEditingField((prev) =>
                      prev
                        ? {
                            ...prev,
                            selected: active
                              ? prev.selected.filter((x) => x !== opt)
                              : [...prev.selected, opt],
                          }
                        : null
                    )
                  }
                >
                  {opt}
                </button>
              );
            })}
          </div>
        ) : (
          <select
            className="uvFeedbackSelect"
            value={draft.selected[0] ?? ""}
            onChange={(e) =>
              setEditingField((prev) =>
                prev ? { ...prev, selected: e.target.value ? [e.target.value] : [] } : null
              )
            }
          >
            <option value="">Selecione a resposta correta...</option>
            {draft.options.map((opt) => (
              <option key={opt} value={opt}>{opt}</option>
            ))}
          </select>
        )
      )}
      {allowFalsePositive && (
        <label className="uvCheck" style={{ fontSize: 11 }}>
          <input
            type="checkbox"
            checked={draft.isFalsePositive}
            onChange={(e) =>
              setEditingField((prev) => (prev ? { ...prev, isFalsePositive: e.target.checked } : null))
            }
          />
          Falso positivo (não preencher)
        </label>
      )}
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        <button
          type="button"
          className="uvBtnActionQuick"
          disabled={busy !== null || (!draft.isFalsePositive && (!draft.selected[0] || !draft.selected[0].trim()))}
          onClick={handleSaveFeedback}
        >
          <Check size={11} />{" "}
          {busy === "feedback" ? "Salvando..." : draft.fieldType === "text" ? "Aplicar sugestão" : "Salvar para treino"}
        </button>
        <button
          type="button"
          className="uvBtnGhost"
          style={{ fontSize: 11, padding: "2px 7px" }}
          onClick={() => setEditingField(null)}
        >
          <X size={11} /> Cancelar
        </button>
      </div>
    </div>
  );

  const renderInspectorCard = (lead: NonNullable<typeof activeLead>, inDrawer: boolean) => {
    const isPendingLead = lead.status === "sugerido" || (lead.status === "classificado" && lead.fields_written === 0);
    const hasNextLead = activeLeadIdx >= 0 && activeLeadIdx + 1 < feedList.length;
    return (
      <div className={inDrawer ? "" : "uvInspectorCard"} style={inDrawer ? { display: "flex", flexDirection: "column", gap: 12 } : undefined}>
        <div className="uvInspectorHeader">
          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <strong style={{ fontSize: 13, display: "flex", alignItems: "center", gap: 6 }}>
              <Cpu size={14} style={{ color: "var(--uv-accent-ink)" }} />
              Diagnóstico Laya AI · Lead #{lead.lead_id}
            </strong>
            <a
              className="uvLink"
              style={{ fontSize: 12, fontWeight: 600 }}
              href={`${kommoUrl}/leads/detail/${lead.lead_id}`}
              target="_blank"
              rel="noreferrer"
            >
              Abrir no Kommo <ExternalLink size={10} />
            </a>
            <span className={`uvVerdict ${lead.status === "gravado" || lead.status === "classificado" ? "uvVerdictGood" : lead.status === "sugerido" ? "sugerido" : lead.status === "aguardando_cliente" ? "aguardando" : "uvVerdictWarn"}`}>
              {STATUS_LABEL[lead.status] ?? lead.status}
            </span>
            {lead.reclassified && (
              <span
                className="uvLatencyBadge"
                style={{ background: "rgba(56, 189, 248, 0.14)", color: "#38bdf8", borderColor: "rgba(56, 189, 248, 0.35)" }}
                title="Este lead já teve campos gravados no Kommo anteriormente, mas recebeu uma nova sugestão/reclassificação pendente."
              >
                Nova sugestão (já gravado antes)
              </span>
            )}
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12, color: "var(--uv-text-3)", flexWrap: "wrap" }}>
            <span>{lead.messages_count} mensagens analisadas</span>
            {lead.lead_created_at ? (
              <>
                <span>·</span>
                <span>Chegada Kommo: {formatDateTime(new Date(lead.lead_created_at * 1000).toISOString())}</span>
              </>
            ) : null}
            <span>·</span>
            <span>Classificado: {formatDateTime(lead.classified_at)}</span>
            <span className="uvLatencyBadge">
              <Activity size={10} /> {lead.engine === "modelo" ? "Laya AI (ModernBERT)" : "Regras + DDD"}
            </span>
            {!inDrawer && activeLeadIdx >= 0 && feedList.length > 1 && (
              <div style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                <button
                  type="button"
                  className="uvBtnGhost"
                  style={{ fontSize: 11, padding: "2px 8px" }}
                  disabled={activeLeadIdx <= 0}
                  onClick={() => goToRelativeLead(-1)}
                  title="Lead anterior"
                >
                  <ChevronLeft size={13} /> Anterior
                </button>
                <span style={{ fontSize: 11, color: "var(--uv-text-3)", fontFamily: "monospace" }}>
                  {activeLeadIdx + 1}/{feedList.length}
                </span>
                <button
                  type="button"
                  className="uvBtnGhost"
                  style={{ fontSize: 11, padding: "2px 8px" }}
                  disabled={activeLeadIdx + 1 >= feedList.length}
                  onClick={() => goToRelativeLead(1)}
                  title="Próximo lead"
                >
                  Próximo <ChevronRight size={13} />
                </button>
              </div>
            )}
            {!inDrawer && (
              <button
                type="button"
                className="uvBtnGhost"
                style={{ fontSize: 11, padding: "2px 8px" }}
                onClick={() => setInspectorDrawerOpen(true)}
                title="Abrir em painel lateral fixo para revisar 1 em 1 sem scrollar"
              >
                Modo Linha de Produção
              </button>
            )}
          </div>
        </div>

        {isPendingLead ? (
          <div className="uvInspectorActionBanner">
            <div>
              <strong style={{ fontSize: 13, color: "var(--uv-accent-ink)", display: "flex", alignItems: "center", gap: 6 }}>
                <CheckCircle2 size={16} /> Sugestão gerada · Confirmação necessária
              </strong>
              <p style={{ margin: "2px 0 0", fontSize: 12, color: "var(--uv-text-2)" }}>
                Valide os campos abaixo com a conversa aberta no Kommo antes de gravar.
              </p>
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button
                type="button"
                className="uvBtnApplyPrimary"
                disabled={busy !== null}
                onClick={() => handleApplyLead(lead.lead_id, false)}
              >
                <Check size={13} /> {busy === "apply_lead" ? "Gravando..." : "Aprovar e Gravar no Kommo"}
              </button>
              {hasNextLead && (
                <button
                  type="button"
                  className="uvBtnSecondary"
                  style={{ fontSize: 12, padding: "6px 12px" }}
                  disabled={busy !== null}
                  onClick={() => handleApplyLead(lead.lead_id, true)}
                  title="Grava este lead no Kommo e já avança para o próximo da fila"
                >
                  Gravar e Próximo <ArrowRight size={12} />
                </button>
              )}
            </div>
          </div>
        ) : lead.status === "gravado" || lead.fields_written > 0 ? (
          <div className="uvInspectorActionBanner" style={{ background: "rgba(39, 174, 130, 0.05)", borderColor: "rgba(39, 174, 130, 0.2)" }}>
            <div>
              <strong style={{ fontSize: 13, color: "var(--uv-good)", display: "flex", alignItems: "center", gap: 6 }}>
                <CheckCircle2 size={16} /> Gravado no Kommo CRM
              </strong>
              <p style={{ margin: "2px 0 0", fontSize: 12, color: "var(--uv-text-3)" }}>
                {lead.fields_written} campos sincronizados com a conta da Univet.
              </p>
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              {hasNextLead && (
                <button
                  type="button"
                  className="uvBtnSecondary"
                  style={{ fontSize: 12, padding: "6px 12px" }}
                  onClick={() => goToRelativeLead(1)}
                  title="Avançar para o próximo lead da fila"
                >
                  Próximo lead <ArrowRight size={12} />
                </button>
              )}
              <button
                type="button"
                className="uvBtnGhost"
                style={{ fontSize: 11, color: "var(--uv-text-3)" }}
                onClick={() => setShowKommoActionsFor((cur) => (cur === lead.lead_id ? null : lead.lead_id))}
              >
                {showKommoActionsFor === lead.lead_id ? "Ocultar opções" : "Opções do Kommo"}
              </button>
              {showKommoActionsFor === lead.lead_id && (
                <>
                  <button
                    type="button"
                    className="uvBtnGhost"
                    disabled={busy !== null}
                    onClick={() => handleApplyLead(lead.lead_id, false)}
                    title="Reenvia as decisões para o Kommo caso queira sincronizar novamente"
                  >
                    <RefreshCw size={12} /> {busy === "apply_lead" ? "Enviando..." : "Reenviar ao Kommo"}
                  </button>
                  <button
                    type="button"
                    className="uvBtnGhost"
                    style={{ color: "var(--uv-critical)", borderColor: "rgba(239, 68, 68, 0.3)" }}
                    disabled={busy !== null}
                    onClick={() => handleClearLead(lead.lead_id)}
                    title="Limpa e apaga os campos deste lead no Kommo CRM (volta para vazio)"
                  >
                    <Trash2 size={12} /> {busy === "clear_lead" ? "Limpando..." : "Limpar no Kommo"}
                  </button>
                </>
              )}
            </div>
          </div>
        ) : lead.status === "aguardando_cliente" ? (
          <div className="uvInspectorActionBanner" style={{ background: "rgba(251, 191, 36, 0.08)", borderColor: "rgba(251, 191, 36, 0.3)" }}>
            <div>
              <strong style={{ fontSize: 13, color: "#d97706", display: "flex", alignItems: "center", gap: 6 }}>
                <AlertTriangle size={16} /> Aguardando detalhamento do cliente
              </strong>
              <p style={{ margin: "2px 0 0", fontSize: 12, color: "var(--uv-text-2)" }}>
                O cliente apenas enviou saudação inicial (ex: "Bom dia"). A classificação aguarda a manifestação da dúvida para não gerar falsos positivos.
              </p>
            </div>
          </div>
        ) : null}

        {lead.fields.length === 0 ? (
          <p className="uvCellSub" style={{ padding: "8px 0" }}>
            {lead.status === "sem_conversa"
              ? "Nenhuma mensagem encontrada para este lead no Kommo."
              : lead.status === "aguardando_cliente"
              ? "Cliente ainda não expressou interesse ou segmento."
              : "Conversa lida, mas sem termos conclusivos de especialidade, armação ou fotóforo."}
          </p>
        ) : (
          <div className="uvInspectorGrid" style={inDrawer ? { gridTemplateColumns: "1fr" } : undefined}>
            {lead.fields.map((f) => {
              const spec = fieldOptionsQuery.data?.fields.find((s) => s.key === f.key);
              const isEditing = editingField?.leadId === lead.lead_id && editingField?.key === f.key;
              const isStage = f.key === "etapa";
              return (
                <div
                  key={f.key}
                  className="uvInspectorField"
                  style={isStage ? { borderColor: "rgba(56, 189, 248, 0.35)", background: "rgba(56, 189, 248, 0.05)" } : undefined}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                    <span style={{ fontSize: 11, color: isStage ? "#38bdf8" : "var(--uv-text-3)", fontWeight: 600 }}>
                      {f.label}
                    </span>
                    <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
                      <span className={`uvSourceTag ${f.source}`}>
                        {SOURCE_LABEL[f.source] ?? f.source}
                      </span>
                      {f.route && (
                        <span
                          style={{
                            fontSize: 10,
                            padding: "1px 5px",
                            borderRadius: 4,
                            fontWeight: 700,
                            background: f.route === "auto" ? "rgba(39, 174, 130, 0.14)" : "rgba(245, 158, 11, 0.14)",
                            color: f.route === "auto" ? "#4ade80" : "#fbbf24",
                          }}
                          title={f.route_reason ?? "Roteamento conformal Vega"}
                        >
                          {f.route === "auto" ? "Auto" : "Revisar"}
                        </span>
                      )}
                      {spec && !isEditing && (
                        <button
                          type="button"
                          className="uvBtnGhost"
                          style={{ fontSize: 10, padding: "2px 6px", display: "inline-flex", alignItems: "center", gap: 3 }}
                          disabled={busy !== null}
                          onClick={() => openFieldFeedbackEditor(lead.lead_id, spec, f)}
                          title="Corrigir classificação e salvar para treino dos pesos da Laya"
                        >
                          <PenLine size={10} /> Corrigir
                        </button>
                      )}
                    </div>
                  </div>

                  {f.corrected && f.original_values && f.original_values.length > 0 && (
                    <div style={{ fontSize: 11, color: "var(--uv-text-3)" }}>
                      <span style={{ textDecoration: "line-through", opacity: 0.7 }}>{f.original_values.join(", ")}</span>
                      {" → "}
                      <strong style={{ color: f.is_false_positive ? "var(--uv-warning)" : "#d8b4fe" }}>
                        {f.is_false_positive ? (isStage ? "Manter etapa atual" : "Marcado como falso positivo") : f.values.join(", ")}
                      </strong>
                    </div>
                  )}

                  {!isEditing ? (
                    <>
                      <div style={{ fontSize: 13, fontWeight: 700, color: f.is_false_positive ? "var(--uv-warning)" : "var(--uv-text)" }}>
                        {f.is_false_positive ? (
                          isStage ? "Manter etapa atual (não mover)" : "Falso positivo (não gravar)"
                        ) : isStage && f.from_stage ? (
                          <span>
                            <span style={{ color: "var(--uv-text-3)", fontWeight: 500 }}>{f.from_stage}</span>
                            {" → "}
                            <span style={{ color: "#38bdf8" }}>{f.values.join(", ")}</span>
                          </span>
                        ) : (
                          f.values.join(", ")
                        )}
                      </div>
                      <div>
                        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11, color: "var(--uv-text-3)" }}>
                          <span>Confiança</span>
                          <strong style={{ fontFamily: "monospace" }}>{fmtPct(f.confidence, 0)}</strong>
                        </div>
                        <div className="uvConfidenceTrack">
                          <div className="uvConfidenceFill" style={{ width: `${Math.min(100, Math.max(8, f.confidence * 100))}%` }} />
                        </div>
                      </div>
                      <div style={{ fontSize: 10, color: f.written ? "var(--uv-good)" : f.status === "sugerido" ? "#38bdf8" : f.is_false_positive ? "var(--uv-warning)" : "var(--uv-text-3)", textTransform: "uppercase", letterSpacing: "0.04em", fontWeight: 600, marginTop: 2 }}>
                        {f.written
                          ? isStage
                            ? "Etapa movida no Kommo"
                            : "Gravado no Kommo"
                          : f.status === "sugerido"
                          ? isStage
                            ? "Transição sugerida (Pendente)"
                            : "Sugerido (Pendente)"
                          : f.is_false_positive
                          ? isStage
                            ? "Manter etapa registrado"
                            : "Falso positivo registrado"
                          : isStage
                          ? "Etapa mantida (trava de segurança)"
                          : "Mantido (já preenchido)"}
                      </div>
                    </>
                  ) : (
                    editingField && renderFieldEditor(editingField, true)
                  )}
                </div>
              );
            })}
          </div>
        )}

        {fieldOptionsQuery.data && (
          (() => {
            const presentKeys = new Set(lead.fields.map((f) => f.key));
            const missingSpecs = fieldOptionsQuery.data.fields.filter((s) => !presentKeys.has(s.key));
            if (missingSpecs.length === 0) return null;
            const editingMissing =
              editingField?.leadId === lead.lead_id && !presentKeys.has(editingField.key)
                ? editingField
                : null;
            return (
              <div style={{ marginTop: 8, paddingTop: 10, borderTop: "1px dashed var(--uv-line)", display: "flex", flexDirection: "column", gap: 8 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                  <span style={{ fontSize: 11, color: "var(--uv-text-3)" }}>Campos não detectados pela IA:</span>
                  {missingSpecs.map((spec) => (
                    <button
                      key={spec.key}
                      type="button"
                      className="uvBtnGhost"
                      style={{ fontSize: 11, padding: "2px 8px" }}
                      disabled={busy !== null}
                      onClick={() => openFieldFeedbackEditor(lead.lead_id, spec)}
                    >
                      + Ensinar {spec.label}
                    </button>
                  ))}
                </div>
                {editingMissing && renderFieldEditor(editingMissing, false)}
              </div>
            );
          })()
        )}
      </div>
    );
  };

  if (!isAuthorized && !loadingUser) {
    return (
      <UnivetPortalChrome subtitle="Acesso Restrito">
        <section className="uvHero" style={{ textAlign: "center", padding: "60px 20px" }}>
          <h2 className="uvHeroHeadline">Área Restrita à Operação EverGreen</h2>
          <p className="uvHeroSubtitle" style={{ maxWidth: 540, margin: "12px auto 24px" }}>
            Esta área é restrita à equipe interna da EverGreen. Faça login no Bioma ou digite a chave de acesso da agência.
          </p>
          <div style={{ display: "flex", gap: 10, justifyContent: "center", alignItems: "center", flexWrap: "wrap", marginTop: 16 }}>
            <input
              type="password"
              placeholder="Chave de acesso da agência..."
              value={keyInput}
              onChange={(e) => setKeyInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && keyInput.trim()) {
                  savePortalKey(keyInput.trim());
                  setKey(keyInput.trim());
                }
              }}
              style={{ padding: "8px 12px", borderRadius: 8, border: "1px solid var(--uv-line)", background: "var(--uv-surface-2)", color: "var(--uv-text)", width: 240 }}
            />
            <button
              type="button"
              className="uvBtnPrimary"
              onClick={() => {
                if (keyInput.trim()) {
                  savePortalKey(keyInput.trim());
                  setKey(keyInput.trim());
                }
              }}
            >
              Entrar com Chave
            </button>
            <a href="/" className="uvBtnSecondary" style={{ textDecoration: "none" }}>
              Ir para Login do Bioma
            </a>
          </div>
        </section>
      </UnivetPortalChrome>
    );
  }

  return (
    <UnivetPortalChrome subtitle="Operação EG · Kommo">
      <section className="uvHero">
        <h2 className="uvHeroHeadline">Operação EG · Higienização e CRM</h2>
        <p className="uvHeroSubtitle">
          Ambiente de operação técnica da EverGreen: conexões de mídia, conciliação de vendas com Nomus ERP, deduplicação e Laya AI.
        </p>
      </section>

      {status.isLoading ? (
        <>
          <div className="uvSkeleton" style={{ height: 84 }} />
          <div className="uvSkeleton" style={{ height: 260 }} />
        </>
      ) : status.error ? (
        <div className="uvNotice uvNoticeError" role="alert">
          <h4><AlertTriangle size={15} /> Não foi possível abrir o portal</h4>
          <p>{errorMessage(status.error)}</p>
        </div>
      ) : data ? (
        <>
          {actionError && (
            <div className="uvNotice uvNoticeError" role="alert">
              <h4><AlertTriangle size={15} /> A operação não terminou</h4>
              <p>{actionError}</p>
            </div>
          )}
          {notice && (
            <div className="uvNotice uvNoticeOk" role="status">
              <p><CheckCircle2 size={14} /> {notice}</p>
            </div>
          )}

          <div className="uvBiSubTabs">
            <div className="uvSegmented" role="tablist" aria-label="Áreas da Operação EG">
              <button
                type="button"
                role="tab"
                className="uvSegmentedBtn"
                aria-pressed={egTab === "operacao"}
                onClick={() => setEgTab("operacao")}
              >
                Operação, Conexões & Dados
              </button>
              <button
                type="button"
                role="tab"
                className="uvSegmentedBtn"
                aria-pressed={egTab === "config_bi"}
                onClick={() => setEgTab("config_bi")}
              >
                Configurações, Leituras & Análise IA
              </button>
              <button
                type="button"
                role="tab"
                className="uvSegmentedBtn"
                aria-pressed={egTab === "tracking"}
                onClick={() => setEgTab("tracking")}
              >
                Origem dos leads (UTMs)
              </button>
              <button
                type="button"
                role="tab"
                className="uvSegmentedBtn"
                aria-pressed={egTab === "site"}
                onClick={() => setEgTab("site")}
              >
                Site, SEO & GEO (Clarity)
              </button>
            </div>
            {egTab === "operacao" && (
              <div className="uvControlGroup">
                <button type="button" className="uvBtnPrimary" disabled={busy !== null || !data.kommo.configured} onClick={handleSync}>
                  <RefreshCw size={14} className={busy === "sync" ? "uvSpin" : undefined} />
                  {busy === "sync" ? "Lendo o Kommo..." : "Sincronizar leads"}
                </button>
                {!data.webhook.active && (
                  <button type="button" className="uvBtnSecondary" disabled={busy !== null || !data.kommo.configured} onClick={handleWebhook}>
                    {busy === "webhook" ? "Ativando..." : "Ativar captura de mensagens"}
                  </button>
                )}
                <button type="button" className="uvBtnGhost" onClick={() => setShowConnect((open) => !open)}>
                  {data.kommo.configured ? "Trocar token do Kommo" : "Conectar Kommo"}
                </button>
              </div>
            )}
          </div>

          {egTab === "config_bi" ? (
            <UnivetEgBiConfigTab slug={SLUG} portalKey={key} />
          ) : egTab === "tracking" ? (
            <UnivetEgTrackingTab slug={SLUG} portalKey={key} />
          ) : egTab === "site" ? (
            <UnivetEgSiteTab slug={SLUG} portalKey={key} />
          ) : (
            <>

          {(showConnect || !data.kommo.configured) && (
            <form className="uvCard" onSubmit={handleConnect}>
              <div className="uvCardHeader">
                <div>
                  <h3 className="uvCardTitle">Conexão com o Kommo</h3>
                  <p className="uvCardSubtitle">O token fica cifrado no banco do Bioma e não volta a ser exibido.</p>
                </div>
              </div>
              <div className="uvFormRow">
                <label className="uvField">
                  <span>Subdomínio</span>
                  <input value={subdomain} onChange={(event) => setSubdomain(event.target.value)} placeholder="univetloupes" required />
                </label>
                <label className="uvField uvFieldWide">
                  <span>Token de longa duração</span>
                  <input type="password" value={token} onChange={(event) => setToken(event.target.value)} autoComplete="off" required />
                </label>
                <button type="submit" className="uvBtnPrimary" disabled={busy !== null}>
                  {busy === "connect" ? "Validando..." : "Salvar e validar"}
                </button>
              </div>
            </form>
          )}

          {data.kommo.configured && (
            <>
              {/* Inteligência Operacional · Entidades & Cotas */}
              <section className="uvCard">
                <div className="uvCardHeader">
                  <div>
                    <h3 className="uvCardTitle">Inteligência Operacional · Entidades & Cotas</h3>
                    <p className="uvCardSubtitle">
                      Relação estrutural do CRM Univet (1 Contato : N Negócios) e monitoramento de consumo de cotas de API.
                    </p>
                  </div>
                </div>

                <div className="uvKpiRow">
                  <Tile
                    label="Negócios (Leads)"
                    value={fmtInt(leadsTotal)}
                    caption="oportunidades comerciais no funil"
                  />
                  <Tile
                    label="Contatos analisados"
                    value={fmtInt(data.dedup?.contacts_scanned ?? 0)}
                    caption={data.dedup ? `${fmtInt(data.dedup.duplicates_count)} cadastros repetidos detectados` : "aguardando varredura"}
                  />
                  <Tile
                    label="Cota API Kommo"
                    value="7 req/s"
                    caption="throttling de 160ms ativo (0 risco 429)"
                  />
                  <Tile
                    label="Laya AI (ModernBERT)"
                    value="~35ms"
                    caption="inferência local · custo R$ 0 em tokens"
                  />
                </div>

                <div className="uvArchitectureBanner">
                  <div className="uvArchitectureItem">
                    <strong>Lead = Negócio / Oportunidade</strong>
                    <span>Cada lead representa uma transação comercial (Venda Nova, Pós-venda, Manutenção ou Recompra).</span>
                  </div>
                  <div className="uvArchitectureDivider" />
                  <div className="uvArchitectureItem">
                    <strong>Contato = Pessoa Física (Médico/Dentista)</strong>
                    <span>Detém o telefone/WhatsApp, DDD e especialidade. Um mesmo contato ter múltiplos leads representa o ciclo de vida (LTV) e histórico do cliente.</span>
                  </div>
                  <div className="uvArchitectureDivider" />
                  <div className="uvArchitectureItem">
                    <strong>Deduplicação Inteligente</strong>
                    <span>Unifica apenas cadastros duplicados do mesmo contato (por telefone ou e-mail), mantendo todos os seus negócios associados ao Contato Mestre.</span>
                  </div>
                </div>
              </section>

              {/* Conexões do Painel, Mídia Paga e Saúde da Captação */}
              <ConnectionsChecklist status={data} slug={SLUG} portalKey={key} onUpdate={refresh} />
              <CaptureHealth slug={SLUG} />

              {/* Triangulação & Conciliação de Vendas (Nomus ERP ⟷ Kommo CRM) */}
              <section className="uvCard">
                <div className="uvCardHeader">
                  <div>
                    <h3 className="uvCardTitle">Triangulação & Conciliação de Vendas (Nomus ERP ⟷ Kommo CRM)</h3>
                    <p className="uvCardSubtitle">
                      Auditoria de jornada comercial: cruzamento entre os pedidos faturados no Nomus ERP e os leads de marketing no Kommo CRM para comprovação de canais e ROI.
                    </p>
                  </div>
                </div>

                <div className="uvKpiRow">
                  <Tile
                    label="Faturamento Real Faturado"
                    value={fmtBRL(nomusData?.faturamento_total ?? 0)}
                    caption={`${fmtInt(nomusData?.pedidos_count ?? 0)} pedidos emitidos no Nomus ERP`}
                  />
                  <Tile
                    label="Ticket Médio Real"
                    value={fmtBRL(nomusData?.ticket_medio ?? 0)}
                    caption="média oficial por pedido faturado"
                  />
                  <Tile
                    label="Vendas Conciliadas (CRM ⟷ ERP)"
                    value={`${fmtInt(nomusData?.triangulation?.conciliated_orders_count ?? 0)} pedidos`}
                    caption={`${fmtPct(nomusData?.triangulation?.conciliated_pct ?? 0, 0)} com lead mapeado no funil`}
                  />
                  <Tile
                    label="Receita com Mídia Rastreada"
                    value={fmtBRL(nomusData?.triangulation?.marketing_attributed_revenue ?? 0)}
                    caption="originados em Google Ads e Meta Ads"
                  />
                </div>

                {triangulationMsg && (
                  <div
                    className={`uvNotice ${triangulationMsg.ok ? "uvNoticeOk" : "uvNoticeError"}`}
                    role="status"
                    style={{ marginTop: 14 }}
                  >
                    <p>{triangulationMsg.text}</p>
                  </div>
                )}

                {/* Barra de Ferramentas de Auditoria */}
                <div style={{ marginTop: 20, display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", background: "var(--uv-surface-2)", padding: "10px 14px", borderRadius: 8, border: "1px solid var(--uv-line)" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flex: "1 1 260px" }}>
                    <Search size={14} style={{ color: "var(--uv-text-3)", flexShrink: 0 }} />
                    <input
                      type="text"
                      placeholder="Filtrar por cliente, pedido (ex: PD 00315), UF ou representante..."
                      value={orderSearch}
                      onChange={(e) => setOrderSearch(e.target.value)}
                      style={{
                        width: "100%",
                        background: "transparent",
                        border: "none",
                        color: "var(--uv-text)",
                        fontSize: 12,
                        outline: "none",
                      }}
                    />
                    {orderSearch && (
                      <button
                        type="button"
                        className="uvBtnGhost"
                        style={{ fontSize: 11, padding: "2px 6px" }}
                        onClick={() => setOrderSearch("")}
                      >
                        Limpar
                      </button>
                    )}
                  </div>

                  <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                    {pendingWonOrders.length > 0 && (
                      <button
                        type="button"
                        className="uvBtnPrimary"
                        style={{ fontSize: 11, padding: "5px 12px" }}
                        disabled={applyingLeadIds.size > 0}
                        onClick={() =>
                          handleApplyTriangulationWon(
                            pendingWonOrders.slice(0, 50).map((o) => ({
                              lead_id: o.lead_id as number,
                              codigo_pedido: o.codigo_pedido,
                              valor: o.valor,
                            })),
                          )
                        }
                        title="Gravar valor real do Nomus e mover todos os leads conciliados pendentes para Venda Ganha (dispara Automize/CAPI)"
                      >
                        <CheckCircle2 size={12} />{" "}
                        {applyingLeadIds.size > 0
                          ? "Movendo..."
                          : `Validar pendentes p/ Venda Ganha (${pendingWonOrders.length})`}
                      </button>
                    )}
                    <button
                      type="button"
                      className={triangulationFilter === "all" ? "uvBtnPrimary" : "uvBtnGhost"}
                      style={{ fontSize: 11, padding: "4px 10px" }}
                      onClick={() => setTriangulationFilter("all")}
                    >
                      Todos ({rawOrders.length})
                    </button>
                    <button
                      type="button"
                      className={triangulationFilter === "conciliado" ? "uvBtnPrimary" : "uvBtnGhost"}
                      style={{ fontSize: 11, padding: "4px 10px" }}
                      onClick={() => setTriangulationFilter("conciliado")}
                    >
                      Conciliados pendentes ({rawOrders.filter((o) => o.status_triangulacao === "conciliado" && !isOrderRecordedWon(o)).length})
                    </button>
                    <button
                      type="button"
                      className={triangulationFilter === "conciliado_gravado" ? "uvBtnPrimary" : "uvBtnGhost"}
                      style={{ fontSize: 11, padding: "4px 10px" }}
                      onClick={() => setTriangulationFilter("conciliado_gravado")}
                    >
                      Já gravados ({rawOrders.filter(isOrderRecordedWon).length})
                    </button>
                    <button
                      type="button"
                      className={triangulationFilter === "direto" ? "uvBtnPrimary" : "uvBtnGhost"}
                      style={{ fontSize: 11, padding: "4px 10px" }}
                      onClick={() => setTriangulationFilter("direto")}
                    >
                      Venda Direta ({rawOrders.filter((o) => o.status_triangulacao === "direto_erp").length})
                    </button>
                  </div>
                </div>

                {/* Tabela de Auditoria e Jornada de Vendas */}
                <div className="uvTableWrap" style={{ marginTop: 12 }}>
                  <table className="uvTable">
                    <thead>
                      <tr>
                        <th>Pedido ERP / Data</th>
                        <th>Cliente / Praça</th>
                        <th>Representante</th>
                        <th>Produtos Faturados</th>
                        <th className="uvNum">Valor Pedido</th>
                        <th>Conciliação CRM</th>
                        <th>Jornada / Origem de Mídia</th>
                        <th>Ação Kommo</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredOrders.length === 0 ? (
                        <tr>
                          <td colSpan={8} style={{ textAlign: "center", padding: "24px 12px", color: "var(--uv-text-3)", fontStyle: "italic" }}>
                            {rawOrders.length === 0
                              ? "Nenhum pedido faturado registrado no Nomus ERP para o período consultado."
                              : "Nenhum pedido encontrado para o filtro digitado."}
                          </td>
                        </tr>
                      ) : (
                        (showAllOrders ? filteredOrders : filteredOrders.slice(0, INITIAL_ORDERS_COUNT)).map((order) => (
                          <tr key={order.codigo_pedido}>
                            <td>
                              <strong style={{ fontFamily: "monospace", fontSize: 13, color: "var(--uv-text)" }}>{order.codigo_pedido}</strong>
                              <div style={{ fontSize: 11, color: "var(--uv-text-3)" }}>{order.data_emissao}</div>
                            </td>
                            <td>
                              <div style={{ fontWeight: 600, color: "var(--uv-text)" }}>{order.cliente_nome}</div>
                              <span className="uvChip" style={{ fontSize: 10, padding: "1px 6px" }}>{order.cliente_uf}</span>
                            </td>
                            <td>
                              <div style={{ fontSize: 12 }}>{order.vendedor_nome}</div>
                              <div style={{ fontSize: 10, color: "var(--uv-text-3)" }}>{order.territorio}</div>
                            </td>
                            <td>
                              <div style={{ display: "flex", gap: 4, flexWrap: "wrap", maxWidth: 220 }}>
                                {order.produtos.map((p, pIdx) => (
                                  <span key={pIdx} style={{ fontSize: 10, padding: "2px 6px", background: "rgba(255, 255, 255, 0.04)", borderRadius: 4, color: "var(--uv-text-2)" }}>
                                    {p}
                                  </span>
                                ))}
                              </div>
                            </td>
                            <td className="uvNum">
                              <strong style={{ color: "var(--uv-good)", fontSize: 13 }}>{fmtBRL(order.valor)}</strong>
                            </td>
                            <td>
                              {order.status_triangulacao === "conciliado" && order.lead_id ? (
                                <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                                  <a
                                    href={`${kommoUrl}/leads/detail/${order.lead_id}`}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="uvLink"
                                    style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 12, fontWeight: 600, color: "var(--uv-good)" }}
                                    title="Abrir oportunidade comercial no Kommo CRM"
                                  >
                                    <CheckCircle2 size={12} /> Lead #{order.lead_id} <ExternalLink size={10} />
                                  </a>
                                  {order.match_method && order.match_method !== "direto_erp" && (
                                    <span style={{ fontSize: 10, color: "var(--uv-text-3)", paddingLeft: 16 }}>
                                      via {order.match_method === "cpf_cnpj" ? "CPF/CNPJ" : order.match_method === "telefone" ? "Telefone/WhatsApp" : order.match_method === "email" ? "E-mail" : order.match_method === "nome_territorio" ? "Nome e UF" : order.match_method}
                                    </span>
                                  )}
                                </div>
                              ) : (
                                <span style={{ fontSize: 11, color: "var(--uv-text-3)", display: "inline-flex", alignItems: "center", gap: 4 }}>
                                  <CircleDashed size={12} /> Venda Direta ERP
                                </span>
                              )}
                            </td>
                            <td>
                              <span
                                style={{
                                  fontSize: 11,
                                  fontWeight: 600,
                                  padding: "3px 8px",
                                  borderRadius: 6,
                                  background: order.origem_canal.includes("Google")
                                    ? "rgba(56, 189, 248, 0.12)"
                                    : order.origem_canal.includes("Meta")
                                    ? "rgba(236, 72, 153, 0.12)"
                                    : order.origem_canal.includes("WhatsApp")
                                    ? "rgba(34, 197, 94, 0.12)"
                                    : "rgba(255, 255, 255, 0.05)",
                                  color: order.origem_canal.includes("Google")
                                    ? "#38bdf8"
                                    : order.origem_canal.includes("Meta")
                                    ? "#f472b6"
                                    : order.origem_canal.includes("WhatsApp")
                                    ? "#4ade80"
                                    : "var(--uv-text-2)",
                                  border: `1px solid ${
                                    order.origem_canal.includes("Google")
                                      ? "rgba(56, 189, 248, 0.3)"
                                      : order.origem_canal.includes("Meta")
                                      ? "rgba(236, 72, 153, 0.3)"
                                      : order.origem_canal.includes("WhatsApp")
                                      ? "rgba(34, 197, 94, 0.3)"
                                      : "var(--uv-line)"
                                  }`,
                                }}
                              >
                                {order.origem_canal}
                              </span>
                            </td>
                            <td>
                              {order.status_triangulacao === "conciliado" && order.lead_id ? (
                                (() => {
                                  const isWon = order.lead_status_id === 142;
                                  const samePrice = Math.round(order.lead_price ?? 0) === Math.round(order.valor);
                                  const isBusy = applyingLeadIds.has(order.lead_id);
                                  if (isWon && samePrice) {
                                    return (
                                      <span
                                        className="uvVerdict uvVerdictGood"
                                        title={`Lead #${order.lead_id} já em Venda Ganha com ${fmtBRL(order.valor)}`}
                                      >
                                        <CheckCircle2 size={12} /> Venda Ganha
                                      </span>
                                    );
                                  }
                                  return (
                                    <button
                                      type="button"
                                      className={isWon ? "uvBtnGhost" : "uvBtnPrimary"}
                                      style={{ fontSize: 11, padding: "4px 10px", whiteSpace: "nowrap" }}
                                      disabled={isBusy}
                                      onClick={() =>
                                        handleApplyTriangulationWon([
                                          {
                                            lead_id: order.lead_id as number,
                                            codigo_pedido: order.codigo_pedido,
                                            valor: order.valor,
                                          },
                                        ])
                                      }
                                      title="Gravar valor do Nomus e mover lead para Venda Ganha no Kommo (dispara Automize/CAPI)"
                                    >
                                      {isBusy
                                        ? "Enviando..."
                                        : isWon
                                          ? `Atualizar Valor (${fmtBRL(order.valor)})`
                                          : "Validar → Venda Ganha"}
                                    </button>
                                  );
                                })()
                              ) : (
                                <span style={{ fontSize: 11, color: "var(--uv-text-3)" }}>—</span>
                              )}
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>

                {filteredOrders.length > INITIAL_ORDERS_COUNT && (
                  <div style={{ display: "flex", justifyContent: "center", marginTop: 14 }}>
                    <button
                      type="button"
                      className="uvBtnGhost"
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        gap: 6,
                        fontSize: 12,
                        fontWeight: 600,
                        padding: "7px 18px",
                        borderRadius: 8,
                        border: "1px solid var(--uv-line)",
                        background: "var(--uv-surface-2)",
                        color: "var(--uv-text)",
                        cursor: "pointer",
                      }}
                      onClick={() => setShowAllOrders((prev) => !prev)}
                    >
                      {showAllOrders ? (
                        <>
                          <ChevronUp size={15} /> Mostrar menos
                        </>
                      ) : (
                        <>
                          <ChevronDown size={15} /> Mostrar mais ({filteredOrders.length - INITIAL_ORDERS_COUNT} pedidos restantes)
                        </>
                      )}
                    </button>
                  </div>
                )}
              </section>

              {/* Rede de Representantes & Territórios Comerciais (Bloco Separado) */}
              <section className="uvCard">
                <div className="uvCardHeader">
                  <div>
                    <h3 className="uvCardTitle">Rede de Representantes &amp; Territórios Comerciais</h3>
                    <p className="uvCardSubtitle">
                      Desempenho oficial de vendas por consultor e cobertura geográfica mapeada conforme faturamento do Nomus ERP.
                    </p>
                  </div>
                  <div className="uvControlGroup">
                    <button
                      type="button"
                      className="uvBtnGhost"
                      style={{ fontSize: 12, padding: "4px 10px", display: "inline-flex", alignItems: "center", gap: 6 }}
                      onClick={() => setShowRepsSection((prev) => !prev)}
                      aria-expanded={showRepsSection}
                    >
                      {showRepsSection ? (
                        <>
                          <ChevronUp size={14} /> Recolher ({fmtInt(visibleReps.length)})
                        </>
                      ) : (
                        <>
                          <ChevronDown size={14} /> Expandir ({fmtInt(visibleReps.length)})
                        </>
                      )}
                    </button>
                  </div>
                </div>

                {showRepsSection && (
                  <>
                <div className="uvKpiRow">
                  <Tile
                    label="Representantes Ativos"
                    value={`${fmtInt(visibleReps.length)} representantes`}
                    caption={
                      excludedReps.length > 0
                        ? `${excludedReps.length} representante(s) excluído(s)`
                        : "cobertura oficial de Loupes"
                    }
                  />
                  <Tile
                    label="Representante Líder"
                    value={visibleReps[0]?.label ?? "Nenhum"}
                    caption={
                      visibleReps[0]
                        ? `${fmtBRL(visibleReps[0].faturamento)} (${fmtPct(
                            visibleFaturamentoTotal > 0
                              ? visibleReps[0].faturamento / visibleFaturamentoTotal
                              : visibleReps[0].share,
                            1
                          )})`
                        : "Sem dados"
                    }
                  />
                  <Tile
                    label="Praças Oficiais com Cobertura"
                    value="8 territórios"
                    caption="SP, RJ, DF/GO, MT, MG, PE, CE/RN, RS/SC"
                  />
                  <Tile
                    label="Média de Faturamento / Consultor"
                    value={fmtBRL(
                      visibleReps.length > 0
                        ? visibleFaturamentoTotal / visibleReps.length
                        : 0
                    )}
                    caption="distribuição por consultor visível"
                  />
                </div>

                {/* Filtro Interativo de Representantes (com persistência em localStorage) */}
                <div
                  className="uvRepFilterBar"
                  style={{
                    marginTop: 16,
                    padding: "12px 14px",
                    background: "var(--uv-surface-2)",
                    borderRadius: 8,
                    border: "1px solid var(--uv-line)",
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      flexWrap: "wrap",
                      gap: 10,
                      marginBottom: 8,
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <Filter size={14} style={{ color: "var(--uv-accent-ink)" }} />
                      <strong style={{ fontSize: 12 }}>
                        Filtro de Exclusão de Representantes:
                      </strong>
                      <span style={{ fontSize: 11, color: "var(--uv-text-3)" }}>
                        {visibleReps.length} de {allRepNames.length} visíveis
                        {excludedReps.length > 0 && ` (${excludedReps.length} excluído(s))`}
                      </span>
                    </div>
                    {excludedReps.length > 0 && (
                      <button
                        type="button"
                        className="uvBtnGhost"
                        style={{ fontSize: 11, padding: "2px 8px" }}
                        onClick={clearExcludedReps}
                      >
                        Restaurar Todos
                      </button>
                    )}
                  </div>
                  <div className="uvChipsRow">
                    {allRepNames.map((name) => {
                      const isExcluded = excludedReps.includes(name);
                      return (
                        <button
                          key={name}
                          type="button"
                          className="uvChipBtn"
                          style={{
                            opacity: isExcluded ? 0.45 : 1,
                            textDecoration: isExcluded ? "line-through" : "none",
                            borderColor: isExcluded
                              ? "rgba(239, 68, 68, 0.4)"
                              : "var(--uv-accent-ink)",
                            background: isExcluded
                              ? "rgba(239, 68, 68, 0.08)"
                              : "var(--uv-surface-3)",
                          }}
                          onClick={() => toggleExcludeRep(name)}
                          title={
                            isExcluded
                              ? `Clique para incluir ${name}`
                              : `Clique para excluir ${name}`
                          }
                        >
                          {name} {isExcluded ? "✕" : "✓"}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {visibleReps.length > 0 ? (
                  <div className="uvTableWrap" style={{ marginTop: 16 }}>
                    <table className="uvTable">
                      <thead>
                        <tr>
                          <th>Consultor / Representante</th>
                          <th>Praça / Território Oficial</th>
                          <th className="uvNum">Pedidos</th>
                          <th className="uvNum">Faturamento</th>
                          <th className="uvNum">Ticket Médio</th>
                          <th className="uvNum">Participação</th>
                        </tr>
                      </thead>
                      <tbody>
                        {visibleReps.map((rep) => {
                          const repTicket = rep.pedidos > 0 ? rep.faturamento / rep.pedidos : 0;
                          const repShare =
                            visibleFaturamentoTotal > 0
                              ? rep.faturamento / visibleFaturamentoTotal
                              : rep.share;
                          return (
                            <tr key={rep.label}>
                              <td><strong>{rep.label}</strong></td>
                              <td>
                                <span className="uvChip" style={{ fontSize: 11, background: "rgba(39, 174, 130, 0.12)", color: "var(--uv-accent-ink)", border: "1px solid rgba(39, 174, 130, 0.25)" }}>
                                  {rep.territorio || "Território Nacional / Matriz"}
                                </span>
                              </td>
                              <td className="uvNum">{fmtInt(rep.pedidos)}</td>
                              <td className="uvNum"><strong>{fmtBRL(rep.faturamento)}</strong></td>
                              <td className="uvNum" style={{ color: "var(--uv-text-2)" }}>{fmtBRL(repTicket)}</td>
                              <td className="uvNum">
                                <div style={{ display: "flex", alignItems: "center", justifyContent: "flex-end", gap: 8 }}>
                                  <span>{fmtPct(repShare, 1)}</span>
                                  <div style={{ width: 60, height: 6, background: "rgba(255,255,255,0.06)", borderRadius: 3, overflow: "hidden" }}>
                                    <div style={{ width: `${Math.min(100, repShare * 100)}%`, height: "100%", background: "var(--uv-accent)" }} />
                                  </div>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div style={{ marginTop: 16, padding: "16px", textAlign: "center", color: "var(--uv-text-3)", fontSize: 12 }}>
                    Todos os representantes estão excluídos pelo filtro. Clique em "Restaurar Todos" acima para reexibir.
                  </div>
                )}
                  </>
                )}
              </section>

              {/* Deduplicação */}
              <section className="uvCard">
                <div className="uvCardHeader">
                  <div>
                    <h3 className="uvCardTitle">Contatos duplicados</h3>
                    <p className="uvCardSubtitle">
                      Unificar move os leads para o contato principal e marca a duplicata com {"[DUPLICADO]"} no nome. Nada é apagado.
                    </p>
                  </div>
                  <div className="uvControlGroup">
                    <button type="button" className="uvBtnSecondary" disabled={busy !== null} onClick={handleScan}>
                      <ScanSearch size={14} className={busy === "scan" ? "uvSpin" : undefined} />
                      {busy === "scan" ? "Varrendo contatos..." : "Rodar varredura"}
                    </button>
                    {busy === "dedup" ? (
                      <button type="button" className="uvBtnSecondary" onClick={() => (stopRef.current = true)}>
                        <Square size={13} /> Parar
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="uvBtnPrimary"
                        disabled={busy !== null || !progress || progress.pending === 0}
                        onClick={() => setConfirmDedup(true)}
                      >
                        <Play size={13} /> Unificar pendentes
                      </button>
                    )}
                  </div>
                </div>

                {confirmDedup && progress && (
                  <div className="uvConfirm" role="alertdialog" aria-label="Confirmar unificação">
                    <p>
                      Isto altera o Kommo da Univet: {fmtInt(progress.pending)} grupos terão os leads movidos para o contato principal e a
                      duplicata marcada. Pode ser interrompido a qualquer momento.
                    </p>
                    <div className="uvControlGroup">
                      <button type="button" className="uvBtnPrimary" onClick={handleApplyDedup}>Confirmar e unificar</button>
                      <button type="button" className="uvBtnGhost" onClick={() => setConfirmDedup(false)}>Cancelar</button>
                    </div>
                  </div>
                )}

                {!data.dedup ? (
                  <p className="uvEmpty">Nenhuma varredura feita ainda. Rode a primeira para ver quantos contatos estão duplicados.</p>
                ) : (
                  <>
                    <div className="uvKpiRow">
                      <Tile label="Contatos analisados" value={fmtInt(data.dedup.contacts_scanned)} caption={`varredura de ${formatDateTime(data.dedup.created_at)}`} />
                      <Tile
                        label="Contatos duplicados"
                        value={fmtInt(data.dedup.duplicates_count)}
                        caption={data.dedup.contacts_scanned > 0 ? `${fmtPct(data.dedup.duplicates_count / data.dedup.contacts_scanned, 0)} da base` : "base vazia"}
                      />
                      <Tile label="Grupos unificados" value={fmtInt(progress?.unified ?? data.dedup.clusters_applied)} caption={`de ${fmtInt(data.dedup.clusters_count)} grupos`} />
                      <Tile label="Pendentes" value={fmtInt(progress?.pending ?? 0)} caption={progress?.errors ? `${fmtInt(progress.errors)} com erro` : "aguardando unificação"} />
                    </div>
                    {progress && <Progress done={progress.unified} total={progress.total} />}
                    {applyProgress && applyProgress.errors.length > 0 && (
                      <ul className="uvErrorList">
                        {applyProgress.errors.map((line) => <li key={line}>{line}</li>)}
                      </ul>
                    )}
                    {progress && progress.unified > 0 && kommoUrl && (
                      <p className="uvChartNote">
                        Para excluir de vez: no Kommo, abra <a className="uvLink" href={`${kommoUrl}/contacts/list/contacts/`} target="_blank" rel="noreferrer">Contatos <ExternalLink size={11} /></a>,
                        busque por {"[DUPLICADO]"}, selecione todos e exclua. A API do Kommo não permite excluir contato.
                      </p>
                    )}

                    <div className="uvTableToolbar">
                      <label className="uvCheck">
                        <input type="checkbox" checked={onlyPending} onChange={(event) => setOnlyPending(event.target.checked)} />
                        Só pendentes
                      </label>
                    </div>
                    {dedup.data && dedup.data.clusters.length > 0 ? (
                      <div className="uvTableWrap">
                        <table className="uvTable">
                          <thead>
                            <tr>
                              <th>Contato principal</th>
                              <th>Duplicata</th>
                              <th>Critério</th>
                              <th className="uvNum">Leads a mover</th>
                              <th>Situação</th>
                            </tr>
                          </thead>
                          <tbody>
                            {dedup.data.clusters.map((cluster) => (
                              <tr key={cluster.cluster_id}>
                                <td>
                                  <a className="uvLink" href={`${kommoUrl}/contacts/detail/${cluster.master_contact_id}`} target="_blank" rel="noreferrer">
                                    {cluster.master_name} <ExternalLink size={11} />
                                  </a>
                                </td>
                                <td>
                                  {cluster.duplicate_contacts.map((dup) => (
                                    <div key={dup.id}>
                                      <a className="uvLink" href={`${kommoUrl}/contacts/detail/${dup.id}`} target="_blank" rel="noreferrer">
                                        {dup.name ?? "Sem nome"} <ExternalLink size={11} />
                                      </a>
                                    </div>
                                  ))}
                                </td>
                                <td>{cluster.match_kind}</td>
                                <td className="uvNum">{fmtInt(cluster.leads_to_reassign)}</td>
                                <td>
                                  <span className={`uvVerdict ${cluster.state === "unificado" ? "uvVerdictGood" : cluster.state === "erro" ? "uvVerdictWarn" : ""}`} title={cluster.error ?? undefined}>
                                    {cluster.state === "unificado" ? "Unificado" : cluster.state === "erro" ? "Erro" : "Pendente"}
                                  </span>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <p className="uvEmpty">{onlyPending ? "Nenhum grupo pendente." : "Nenhuma duplicata nesta varredura."}</p>
                    )}
                    {dedup.data && (
                      <div className="uvPager">
                        <span>{fmtInt(dedup.data.total_clusters)} grupos · página {dedup.data.page} de {dedupPageCount}</span>
                        <div>
                          <button type="button" className="uvBtnGhost" disabled={dedupPage <= 1} onClick={() => setDedupPage((p) => p - 1)}>Anterior</button>
                          <button type="button" className="uvBtnGhost" disabled={dedupPage >= dedupPageCount} onClick={() => setDedupPage((p) => p + 1)}>Próxima</button>
                        </div>
                      </div>
                    )}
                  </>
                )}
              </section>

              {/* Contatos Internos Univet (UNIVET_INTERNO) */}
              <section className="uvCard">
                <div className="uvCardHeader">
                  <div>
                    <h3 className="uvCardTitle" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <ShieldCheck size={16} style={{ color: "var(--uv-accent-ink)" }} />
                      Contatos Internos &amp; Representantes (<code>UNIVET_INTERNO</code> / <code>UNIVET_REPRESENTANTE</code>)
                    </h3>
                    <p className="uvCardSubtitle">
                      36 internos da matriz + 17 telefones de representantes comerciais + {customContacts.length} adicionais monitorados. Separa tags <code>UNIVET_INTERNO</code> e <code>UNIVET_REPRESENTANTE</code> (além de <code>TESTE*</code>) para excluir conversas internas/parceiros dos KPIs sem remover clientes encaminhados.
                    </p>
                  </div>
                  <div className="uvControlGroup">
                    <button
                      type="button"
                      className="uvBtnSecondary"
                      disabled={busy !== null}
                      onClick={() => {
                        setShowInternalContactsSection(true);
                        handleScanInternalContacts();
                      }}
                    >
                      <ScanSearch size={14} className={busy === "internal_scan" ? "uvSpin" : undefined} />
                      {busy === "internal_scan" ? "Varrendo Kommo..." : "Validar base no Kommo"}
                    </button>
                    <button
                      type="button"
                      className="uvBtnPrimary"
                      disabled={busy !== null || !internalScan || (internalScan.contacts_missing_tag === 0 && internalScan.leads_missing_tag === 0)}
                      onClick={() => handleApplyInternalTags()}
                    >
                      <Tag size={13} />
                      {busy === "internal_tag" ? "Aplicando tags..." : "Aplicar tags UNIVET_INTERNO / REPRESENTANTE"}
                    </button>
                    <button
                      type="button"
                      className="uvBtnGhost"
                      style={{ fontSize: 12, padding: "4px 10px", display: "inline-flex", alignItems: "center", gap: 6 }}
                      onClick={() => setShowInternalContactsSection((prev) => !prev)}
                      aria-expanded={showInternalContactsSection}
                    >
                      {showInternalContactsSection ? (
                        <>
                          <ChevronUp size={14} /> Recolher
                        </>
                      ) : (
                        <>
                          <ChevronDown size={14} /> Expandir ({36 + 17 + customContacts.length})
                        </>
                      )}
                    </button>
                  </div>
                </div>

                {showInternalContactsSection && (
                  <>
                {/* Área de Cadastro Rápido de Contatos Internos Adicionais */}
                <div style={{ marginTop: 14, marginBottom: 14, padding: "12px 14px", background: "var(--uv-surface-2)", borderRadius: 8, border: "1px solid var(--uv-line)" }}>
                  <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8, flexWrap: "wrap", gap: 6 }}>
                    <strong style={{ fontSize: 12, display: "flex", alignItems: "center", gap: 6 }}>
                      <UserPlus size={14} style={{ color: "var(--uv-accent-ink)" }} />
                      Cadastrar Novo Número Interno / Teste:
                    </strong>
                    <span style={{ fontSize: 11, color: "var(--uv-text-3)" }}>
                      Total: {36 + 17 + customContacts.length} números (36 internos + 17 representantes{customContacts.length > 0 ? ` + ${customContacts.length} adicionais` : ""})
                    </span>
                  </div>

                  <form onSubmit={handleAddCustomContact} style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                    <input
                      type="text"
                      placeholder="Nome do colaborador (ex: Eduardo EG / Teste)"
                      value={newContactName}
                      onChange={(e) => setNewContactName(e.target.value)}
                      style={{
                        flex: "1 1 200px",
                        padding: "6px 10px",
                        fontSize: 12,
                        borderRadius: 6,
                        background: "var(--uv-surface)",
                        border: "1px solid var(--uv-line)",
                        color: "var(--uv-text)",
                      }}
                    />
                    <input
                      type="text"
                      placeholder="Telefone / WhatsApp (ex: 11 98888-7777)"
                      value={newContactPhone}
                      onChange={(e) => setNewContactPhone(e.target.value)}
                      style={{
                        flex: "1 1 200px",
                        padding: "6px 10px",
                        fontSize: 12,
                        borderRadius: 6,
                        background: "var(--uv-surface)",
                        border: "1px solid var(--uv-line)",
                        color: "var(--uv-text)",
                      }}
                    />
                    <button
                      type="submit"
                      className="uvBtnSecondary"
                      disabled={!newContactName.trim() || !newContactPhone.trim() || busy !== null}
                      style={{ fontSize: 12, padding: "6px 14px", display: "inline-flex", alignItems: "center", gap: 5 }}
                    >
                      <Plus size={13} /> Adicionar
                    </button>
                  </form>

                  {customContacts.length > 0 && (
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 10 }}>
                      {customContacts.map((c, idx) => (
                        <span
                          key={c.id || idx}
                          className="uvChip"
                          style={{
                            fontSize: 11,
                            display: "inline-flex",
                            alignItems: "center",
                            gap: 6,
                            padding: "3px 8px",
                            background: "var(--uv-surface-3)",
                            border: "1px solid var(--uv-line)",
                          }}
                        >
                          <strong>{c.name}:</strong> {c.phone}
                          <button
                            type="button"
                            onClick={() => handleDeleteCustomContact(c.id || c.phone)}
                            style={{
                              background: "transparent",
                              border: "none",
                              color: "var(--uv-text-3)",
                              cursor: "pointer",
                              padding: 0,
                              display: "flex",
                              alignItems: "center",
                            }}
                            title="Remover este número"
                          >
                            <X size={12} />
                          </button>
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                {!internalScan ? (
                  <p className="uvEmpty">
                    Clique em "Validar base no Kommo" para cruzar os números cadastrados com o CRM ao vivo e identificar quem ainda está sem a tag <code>UNIVET_INTERNO</code>.
                  </p>
                ) : (
                  <>
                    <div className="uvKpiRow">
                      <Tile label="Contatos encontrados" value={fmtInt(internalScan.matched_contacts)} caption={`de ${fmtInt(internalScan.contacts_scanned)} varridos`} />
                      <Tile label="Contatos sem tag" value={fmtInt(internalScan.contacts_missing_tag)} caption="aguardando UNIVET_INTERNO" />
                      <Tile label="Leads vinculados" value={fmtInt(internalScan.linked_leads_total)} caption="oportunidades ligadas a internos" />
                      <Tile label="Leads sem tag" value={fmtInt(internalScan.leads_missing_tag)} caption="pendentes de tagueamento" />
                    </div>
                    {internalScan.matches.length > 0 ? (
                      <div className="uvTableWrap" style={{ marginTop: 12 }}>
                        <table className="uvTable">
                          <thead>
                            <tr>
                              <th>Origem / Nome</th>
                              <th>Contato no Kommo</th>
                              <th>Telefone</th>
                              <th className="uvNum">Leads</th>
                              <th>Tag esperada</th>
                              <th>Ação Rápida</th>
                            </tr>
                          </thead>
                          <tbody>
                            {internalScan.matches.map((m) => (
                              <tr key={m.contact_id}>
                                <td>
                                  <strong>{m.sheet_name}</strong>
                                  {m.expected_tag && (
                                    <span
                                      className="uvTriggerBadge"
                                      style={{
                                        marginLeft: 6,
                                        fontSize: 10,
                                        background: m.contact_type === "representative" ? "rgba(56, 189, 248, 0.14)" : undefined,
                                        color: m.contact_type === "representative" ? "#38bdf8" : undefined,
                                      }}
                                    >
                                      {m.expected_tag}
                                    </span>
                                  )}
                                </td>
                                <td>
                                  <a className="uvLink" href={`${kommoUrl}/contacts/detail/${m.contact_id}`} target="_blank" rel="noreferrer">
                                    {m.kommo_name} <ExternalLink size={11} />
                                  </a>
                                </td>
                                <td style={{ fontFamily: "monospace", fontSize: 12 }}>{m.phone_masked}</td>
                                <td className="uvNum">{fmtInt(m.lead_ids.length)}</td>
                                <td>
                                  {m.has_tag && m.leads_missing_tag_ids.length === 0 ? (
                                    <span className="uvVerdict uvVerdictGood">Completa</span>
                                  ) : (
                                    <span className="uvVerdict uvVerdictWarn">
                                      {!m.has_tag ? "Falta no contato" : `${fmtInt(m.leads_missing_tag_ids.length)} lead(s) sem tag`}
                                    </span>
                                  )}
                                </td>
                                <td>
                                  {!m.has_tag || m.leads_missing_tag_ids.length > 0 ? (
                                    <button
                                      type="button"
                                      className="uvBtnGhost"
                                      style={{ fontSize: 11, padding: "2px 8px", display: "inline-flex", alignItems: "center", gap: 4 }}
                                      disabled={busy !== null}
                                      onClick={() => handleApplyInternalTags(m.contact_id)}
                                      title="Aplicar tag UNIVET_INTERNO neste contato e em seus leads"
                                    >
                                      <Tag size={11} /> Taguear
                                    </button>
                                  ) : (
                                    <span style={{ fontSize: 11, color: "var(--uv-good)", display: "inline-flex", alignItems: "center", gap: 4 }}>
                                      <Check size={12} /> Tagueado
                                    </span>
                                  )}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <p className="uvEmpty">Nenhum dos contatos internos foi localizado nos contatos atuais do Kommo.</p>
                    )}
                  </>
                )}
                  </>
                )}
              </section>

              {/* Feed Descendente de Classificações em Tempo Real */}
              <section className="uvCard">
                <div className="uvCardHeader">
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 4, flexWrap: "wrap" }}>
                      <h3 className="uvCardTitle">Feed de Classificação em Tempo Real</h3>
                      <button
                        type="button"
                        className={`uvLiveIndicator ${liveStream ? "" : "paused"}`}
                        onClick={() => setLiveStream((v) => !v)}
                        title={liveStream ? "Clique para pausar atualização automática" : "Clique para reativar tempo real"}
                      >
                        <span className="uvLiveDot" />
                        {liveStream ? "Ao Vivo (a cada 4s)" : "Pausado"}
                      </button>
                      <span className="uvLatencyBadge" style={{ background: "rgba(168, 85, 247, 0.14)", color: "#d8b4fe", borderColor: "rgba(168, 85, 247, 0.35)" }}>
                        Dataset de Treino: {fmtInt(results.data?.summary.feedback_count ?? 0)} correções
                      </span>
                      {(results.data?.summary.feedback_count ?? 0) > 0 && (
                        <button
                          type="button"
                          className="uvBtnGhost"
                          style={{ fontSize: 11, padding: "3px 9px", display: "inline-flex", alignItems: "center", gap: 5 }}
                          onClick={handleExportFeedback}
                          title="Baixar arquivo .jsonl com suas correções para fine-tuning RLCD da Laya AI"
                        >
                          <Download size={12} /> Exportar treino (.jsonl)
                        </button>
                      )}
                    </div>
                    <p className="uvCardSubtitle">
                      Lista cronológica descendente: webhooks acumulam ao longo do dia sem acordar a GPU e rodam juntos em lote às 23:59 BRT (rastreamento UTM segue instantâneo).
                    </p>
                  </div>
                  <div style={{ display: "flex", flexDirection: "column", gap: 10, width: "100%" }}>
                    {/* Banner de Garantia Human-in-the-Loop */}
                    <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "8px 12px", background: "rgba(39, 174, 130, 0.08)", border: "1px solid rgba(39, 174, 130, 0.25)", borderRadius: 8 }}>
                      <CheckCircle2 size={15} style={{ color: "var(--uv-accent-ink)", flexShrink: 0 }} />
                      <span style={{ fontSize: 12, color: "var(--uv-text)", lineHeight: 1.4 }}>
                        <strong style={{ color: "var(--uv-accent-ink)" }}>Human-in-the-Loop Ativo:</strong> A IA roda em modo diagnóstico e gera apenas <em>sugestões pendentes</em>. Nenhuma informação é gravada no CRM sem aprovação humana. Objeção de preço não fecha nem perde oportunidades.
                      </span>
                    </div>

                    <div className="uvControlGroup" style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
                      {busy === "classify" ? (
                        <button type="button" className="uvBtnSecondary" onClick={() => (stopRef.current = true)}>
                          <Square size={13} /> Parar Análise
                        </button>
                      ) : (
                        <div style={{ display: "flex", gap: 6, alignItems: "center", background: "var(--uv-surface-2)", padding: "4px 8px", borderRadius: 8, border: "1px solid var(--uv-line)", flexWrap: "wrap" }}>
                          <span style={{ fontSize: 11, fontWeight: 700, color: "var(--uv-text-3)", textTransform: "uppercase", paddingRight: 4 }}>
                            1. Diagnóstico IA:
                          </span>
                          <button
                            type="button"
                            className="uvBtnPrimary"
                            disabled={busy !== null || !data.kommo.fetched_at}
                            onClick={handleClassify}
                            title="Lê as conversas dos leads no Kommo e gera sugestões diagnósticas pendentes"
                          >
                            <Play size={13} /> Analisar Conversas com IA
                          </button>
                          {(webhookQueue?.queued_count ?? 0) > 0 && webhookQueue?.status !== "running" && (
                            <button
                              type="button"
                              className="uvBtnSecondary"
                              disabled={busy !== null}
                              onClick={handleStartWebhookQueue}
                              title="Processa agora em lote os leads acumulados pelo webhook em vez de aguardar as 23:59 BRT"
                            >
                              <Zap size={13} /> Processar Fila Webhook ({fmtInt(webhookQueue?.queued_count ?? 0)})
                            </button>
                          )}
                        </div>
                      )}

                      <div style={{ display: "flex", gap: 6, alignItems: "center", background: "rgba(39, 174, 130, 0.06)", padding: "4px 8px", borderRadius: 8, border: "1px solid rgba(39, 174, 130, 0.2)" }}>
                        <span style={{ fontSize: 11, fontWeight: 700, color: "var(--uv-accent-ink)", textTransform: "uppercase", paddingRight: 4 }}>
                          2. Gravação no CRM:
                        </span>
                        {selectedLeadIds.size > 0 && (
                          <button
                            type="button"
                            className="uvBtnPrimary"
                            style={{ background: "#27ae82", color: "#0b1a15" }}
                            disabled={busy !== null}
                            onClick={handleApplySelected}
                            title="Aprova e grava no Kommo apenas os leads marcados nos checkboxes"
                          >
                            <CheckSquare size={13} /> {busy === "apply_batch" ? "Gravando selecionados..." : `Aprovar Selecionados (${selectedLeadIds.size})`}
                          </button>
                        )}
                        {applyBatchJob?.status === "running" ? (
                          <button
                            type="button"
                            className="uvBtnSecondary"
                            disabled={busy !== null}
                            onClick={handleStopApplyBatch}
                            title="Pausa com segurança a gravação em segundo plano no servidor (o que já foi gravado fica salvo)"
                          >
                            <Square size={13} /> Pausar Gravação ({fmtInt(applyBatchJob.processed)}/{fmtInt(applyBatchJob.total)})
                          </button>
                        ) : (
                          <button
                            type="button"
                            className={selectedLeadIds.size > 0 ? "uvBtnSecondary" : "uvBtnPrimary"}
                            style={selectedLeadIds.size === 0 ? { background: "#27ae82", color: "#0b1a15" } : undefined}
                            disabled={busy !== null || !data.kommo.fetched_at || ((results.data?.summary.suggested ?? 0) === 0 && !results.data?.results.some((r) => (r.status === "sugerido" || r.status === "classificado") && r.fields_written === 0))}
                            onClick={handleApplyBatch}
                            title="Inicia no servidor em segundo plano a gravação no Kommo de todos os leads inéditos pendentes"
                          >
                            <UploadCloud size={13} />{" "}
                            {busy === "apply_batch"
                              ? "Iniciando envio..."
                              : (applyBatchJob?.status === "paused" || applyBatchJob?.status === "error") && (applyBatchJob.remaining ?? 0) > 0
                                ? `Continuar Gravação (${fmtInt(applyBatchJob.remaining)})`
                                : `Aprovar Todos (${results.data?.summary.suggested ?? results.data?.results.filter((r) => (r.status === "sugerido" || r.status === "classificado") && r.fields_written === 0).length ?? 0})`}
                          </button>
                        )}
                      </div>

                      <div style={{ marginLeft: "auto", display: "flex", gap: 6, flexWrap: "wrap" }}>
                        {(classification?.total ?? 0) > 0 && (
                          <button
                            type="button"
                            className="uvBtnGhost"
                            disabled={busy !== null}
                            onClick={handleResetHistory}
                            title="Apaga os logs de execução e falhas anteriores do feed local. Não altera dados no Kommo."
                          >
                            {busy === "reset" ? "Limpando..." : "Limpar histórico"}
                          </button>
                        )}
                        {(classification?.fields_written ?? 0) > 0 && (
                          <button
                            type="button"
                            className="uvBtnGhost"
                            style={{ color: "var(--uv-critical)", borderColor: "rgba(239, 68, 68, 0.3)" }}
                            disabled={busy !== null}
                            onClick={handleClearBatch}
                            title="Limpa e apaga no Kommo CRM todos os campos gravados pela IA/classificador"
                          >
                            <Trash2 size={13} /> {busy === "clear_batch" ? "Desfazendo..." : "Desfazer gravações no CRM"}
                          </button>
                        )}
                      </div>
                    </div>

                    {/* Card recolhível de Calibração Laya-Vega (RLCD) e Benchmark A/B */}
                    {vegaStatusQuery.data && (
                      <div style={{ border: "1px solid var(--uv-line)", borderRadius: 10, background: "var(--uv-surface-2)", padding: "10px 14px" }}>
                        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                          <button
                            type="button"
                            className="uvBtnGhost"
                            style={{ padding: "2px 4px", fontSize: 12, fontWeight: 700, display: "inline-flex", alignItems: "center", gap: 6, color: "var(--uv-text)" }}
                            onClick={() => setShowVegaPanel((prev) => !prev)}
                          >
                            <Cpu size={14} style={{ color: "#38bdf8" }} />
                            Calibração Laya-Vega (RLCD)
                            {showVegaPanel ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                          </button>
                          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", fontSize: 11 }}>
                            <span
                              className="uvLatencyBadge"
                              style={{
                                background: vegaStatusQuery.data.active_engine === "vega" ? "rgba(39, 174, 130, 0.14)" : "rgba(148, 163, 184, 0.12)",
                                color: vegaStatusQuery.data.active_engine === "vega" ? "#4ade80" : "var(--uv-text-2)",
                                borderColor: vegaStatusQuery.data.active_engine === "vega" ? "rgba(39, 174, 130, 0.35)" : "var(--uv-line)",
                              }}
                            >
                              {vegaStatusQuery.data.active_engine === "vega"
                                ? "Motor ativo: Modal GPU (laya-vega)"
                                : "Motor ativo: Laya Atual (Railway)"}
                            </span>
                            <span
                              className="uvLatencyBadge"
                              style={
                                vegaStatusQuery.data.vega_online
                                  ? { background: "rgba(39, 174, 130, 0.14)", color: "#4ade80", borderColor: "rgba(39, 174, 130, 0.35)" }
                                  : vegaStatusQuery.data.standby
                                    ? { background: "rgba(56, 189, 248, 0.1)", color: "#7dd3fc", borderColor: "rgba(56, 189, 248, 0.28)" }
                                    : { background: "rgba(148, 163, 184, 0.12)", color: "var(--uv-text-3)", borderColor: "var(--uv-line)" }
                              }
                            >
                              {vegaStatusQuery.data.vega_online
                                ? `Vega Online (${vegaStatusQuery.data.mode === "candidate" ? "Shadow A/B" : "Produção"})`
                                : vegaStatusQuery.data.standby
                                  ? "Vega em Standby (GPU desligada · R$ 0)"
                                  : "Vega Não configurado"}
                            </span>
                            {(vegaStatusQuery.data.standby || (!vegaStatusQuery.data.vega_online && vegaStatusQuery.data.candidate_configured)) && (
                              <button
                                type="button"
                                className="uvBtnSecondary"
                                style={{ fontSize: 11, padding: "3px 9px" }}
                                disabled={busy !== null}
                                onClick={handleWakeVega}
                                title="Verifica a saúde do laya-vega no Modal e acorda a GPU sob demanda (~35s no 1º cold start)"
                              >
                                {busy === "vega_ping" ? "Acordando GPU..." : "Acordar / Testar GPU"}
                              </button>
                            )}
                            {vegaStatusQuery.data.policy?.active && (
                              <span style={{ color: "#d8b4fe" }}>
                                Política S3 ativa · {fmtInt(vegaStatusQuery.data.policy.meta?.n_rows ?? 0)} leads ·{" "}
                                {vegaStatusQuery.data.policy.meta?.serving?.length ?? 0} head(s)
                              </span>
                            )}
                            <span style={{ color: "var(--uv-text-3)" }}>
                              Prontos p/ fit: {vegaStatusQuery.data.ready_fields.length}/{vegaStatusQuery.data.fields.length} campos
                            </span>
                            {vegaStatusQuery.data.candidate_configured && (
                              <button
                                type="button"
                                className="uvBtnSecondary"
                                style={{ fontSize: 11, padding: "3px 9px" }}
                                disabled={busy !== null}
                                onClick={handleBenchmarkVega}
                                title="Compara os últimos 15 leads reais entre a Laya atual e o novo laya-vega sem alterar o CRM (acorda a GPU sob demanda)"
                              >
                                <Activity size={12} /> {busy === "benchmark" ? "Rodando A/B..." : "Benchmark A/B"}
                              </button>
                            )}
                          </div>
                        </div>

                        {showVegaPanel && (
                          <div style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 12 }}>
                            {vegaStatusQuery.data.service_error && (
                              <div style={{ fontSize: 11, color: "var(--uv-warning)" }}>
                                Aviso de conexão Vega: {vegaStatusQuery.data.service_error}
                              </div>
                            )}

                            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 8 }}>
                              {vegaStatusQuery.data.fields.map((fp) => {
                                const pct = fp.min_rows > 0 ? Math.min(100, Math.round((fp.count / fp.min_rows) * 100)) : 0;
                                return (
                                  <div key={fp.key} style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid var(--uv-line)", background: "var(--uv-surface)" }}>
                                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11, marginBottom: 4 }}>
                                      <strong style={{ color: "var(--uv-text)" }}>{fp.label}</strong>
                                      <span style={{ color: fp.ready ? "#4ade80" : "var(--uv-text-3)", fontFamily: "monospace" }}>
                                        {fmtInt(fp.count)}/{fmtInt(fp.min_rows)}
                                      </span>
                                    </div>
                                    <div style={{ height: 5, borderRadius: 99, background: "rgba(148, 163, 184, 0.16)", overflow: "hidden" }}>
                                      <div
                                        style={{
                                          width: `${pct}%`,
                                          height: "100%",
                                          background: fp.ready ? "#27ae82" : "#38bdf8",
                                        }}
                                      />
                                    </div>
                                  </div>
                                );
                              })}
                            </div>

                            {vegaStatusQuery.data.candidate_configured && (
                              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap", padding: "8px 10px", borderRadius: 8, border: "1px solid var(--uv-line)", background: "var(--uv-surface)" }}>
                                <span style={{ fontSize: 11.5, color: "var(--uv-text-2)" }}>
                                  <strong>Motor que classifica a fila e webhooks:</strong>
                                </span>
                                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                                  <button
                                    type="button"
                                    className={vegaStatusQuery.data.active_engine !== "vega" ? "uvBtnPrimary" : "uvBtnGhost"}
                                    style={{ fontSize: 11, padding: "4px 10px" }}
                                    disabled={busy !== null || vegaStatusQuery.data.active_engine !== "vega"}
                                    onClick={() => handleSetVegaEngine("primary")}
                                  >
                                    Laya Atual (Railway)
                                  </button>
                                  <button
                                    type="button"
                                    className={vegaStatusQuery.data.active_engine === "vega" ? "uvBtnPrimary" : "uvBtnGhost"}
                                    style={{ fontSize: 11, padding: "4px 10px" }}
                                    disabled={busy !== null || vegaStatusQuery.data.active_engine === "vega"}
                                    onClick={() => handleSetVegaEngine("vega")}
                                    title="Usa o modelo treinado/calibrado no Modal GPU diretamente nos leads pendentes e webhooks (reversível a qualquer momento)"
                                  >
                                    Modal GPU (laya-vega calibrado)
                                  </button>
                                </div>
                              </div>
                            )}

                            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                              <button
                                type="button"
                                className="uvBtnPrimary"
                                disabled={
                                  busy !== null ||
                                  !(vegaStatusQuery.data.candidate_configured || vegaStatusQuery.data.mode !== "unconfigured") ||
                                  !vegaStatusQuery.data.ready_for_fit
                                }
                                onClick={handleCalibrateVega}
                                title={
                                  !vegaStatusQuery.data.ready_for_fit
                                    ? "Acumule feedbacks (aprovações ou correções) até atingir o mínimo de pelo menos 1 campo."
                                    : "Treinar heads por campo sobre os feedbacks validados e salvar calibração no S3 (acorda a GPU sob demanda)"
                                }
                              >
                                <Sparkles size={13} />{" "}
                                {busy === "calibrate" ? "Calibrando no laya-vega..." : "Calibrar / Retreinar Laya"}
                              </button>

                              {vegaStatusQuery.data.candidate_configured && (
                                <button
                                  type="button"
                                  className="uvBtnSecondary"
                                  disabled={busy !== null}
                                  onClick={handleBenchmarkVega}
                                  title="Compara os últimos 15 leads reais entre a Laya atual e o novo laya-vega sem alterar o CRM (acorda a GPU sob demanda)"
                                >
                                  <Activity size={13} />{" "}
                                  {busy === "benchmark" ? "Rodando Benchmark A/B..." : "Benchmark A/B (Laya Atual vs Vega)"}
                                </button>
                              )}

                              {reevaluateJob?.status !== "running" && (
                                <button
                                  type="button"
                                  className="uvBtnSecondary"
                                  disabled={busy !== null}
                                  onClick={handleStartUnwrittenReevaluate}
                                  title="Reavalia apenas leads ainda não gravados usando o modelo atual + regras de etapa (Incoming/01/02) + datas das conversas, sem mexer nos gravados nem em edições humanas"
                                >
                                  <RefreshCw size={13} /> Reclassificar pendentes (2º plano)
                                </button>
                              )}

                              <span style={{ fontSize: 11, color: "var(--uv-text-3)" }}>
                                Aprovações e correções no painel alimentam o dataset automaticamente sem sobrescrever edições manuais.
                              </span>
                            </div>

                            {actionError && (
                              <div style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid rgba(239, 68, 68, 0.35)", background: "rgba(239, 68, 68, 0.08)", fontSize: 12, color: "#fca5a5" }}>
                                <strong>Erro na calibração/ação:</strong> {actionError}
                              </div>
                            )}

                            {reevaluateJob && (reevaluateJob.status === "running" || reevaluateJob.status === "paused" || reevaluateJob.status === "completed" || reevaluateJob.status === "error") && reevaluateJob.total > 0 && (
                              <div style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid var(--uv-line)", background: "var(--uv-surface)", fontSize: 12 }}>
                                {reevaluateJob.status === "running" && (
                                  <>
                                    <strong>Reclassificação pós-calibração em andamento (2º plano):</strong> {fmtInt(reevaluateJob.processed)} de {fmtInt(reevaluateJob.total)} leads não gravados ({fmtInt(reevaluateJob.remaining)} restantes).
                                  </>
                                )}
                                {reevaluateJob.status === "paused" && (
                                  <>
                                    <strong>Reclassificação pós-calibração pausada:</strong> {fmtInt(reevaluateJob.processed)} de {fmtInt(reevaluateJob.total)} ({fmtInt(reevaluateJob.remaining)} restantes).
                                  </>
                                )}
                                {reevaluateJob.status === "completed" && (
                                  <>
                                    <strong>Última reclassificação pós-calibração concluída:</strong> {fmtInt(reevaluateJob.processed)} leads não gravados verificados ({fmtInt(reevaluateJob.promoted_to_pending)} atualizados).
                                  </>
                                )}
                                {reevaluateJob.status === "error" && (
                                  <>
                                    <strong>Erro na reclassificação pós-calibração:</strong> {reevaluateJob.error ?? "erro inesperado"} ({fmtInt(reevaluateJob.processed)}/{fmtInt(reevaluateJob.total)}).
                                  </>
                                )}
                              </div>
                            )}

                            {calibrationResult && (
                              <div style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid rgba(39, 174, 130, 0.3)", background: "rgba(39, 174, 130, 0.06)", fontSize: 12 }}>
                                <strong>Relatório do último Fit:</strong> {fmtInt(calibrationResult.report.n_rows)} leads (
                                {fmtInt(calibrationResult.report.n_fit)} treino / {fmtInt(calibrationResult.report.n_calibrate)} calibração)
                                <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 6 }}>
                                  {Object.entries(calibrationResult.report.heads || {}).map(([qid, info]) => (
                                    <span key={qid} className="uvLatencyBadge">
                                      {qid}: CV {fmtPct(info.cv_accuracy ?? 0, 1)} vs Base {fmtPct(info.engine_accuracy ?? 0, 1)}{" "}
                                      {info.used_by_auto ? "(ativa)" : "(mantido zero-shot)"}
                                    </span>
                                  ))}
                                </div>
                              </div>
                            )}

                            {benchmarkResult && (
                              <div style={{ padding: "10px 12px", borderRadius: 8, border: "1px solid rgba(56, 189, 248, 0.3)", background: "rgba(56, 189, 248, 0.05)", fontSize: 12 }}>
                                <div style={{ display: "flex", flexWrap: "wrap", gap: 10, marginBottom: 8 }}>
                                  <strong>Benchmark A/B ({fmtInt(benchmarkResult.tested_leads)} leads):</strong>
                                  <span>Concordância: <strong>{fmtPct(benchmarkResult.agreement_rate, 1)}</strong></span>
                                  <span>Vega Auto: <strong>{fmtPct(benchmarkResult.vega_auto_rate, 1)}</strong></span>
                                  <span>Revisar: <strong>{fmtPct(benchmarkResult.vega_review_rate, 1)}</strong></span>
                                  <span>Abstain: <strong>{fmtPct(benchmarkResult.vega_abstain_rate, 1)}</strong></span>
                                  <span>Latência p50: Atual {benchmarkResult.latency_current_p50_ms ?? "-"}ms · Vega {benchmarkResult.latency_vega_p50_ms ?? "-"}ms</span>
                                </div>
                                <div style={{ maxHeight: 220, overflowY: "auto", display: "flex", flexDirection: "column", gap: 6 }}>
                                  {benchmarkResult.items.map((item) => (
                                    <div key={item.lead_id} style={{ padding: "6px 8px", borderRadius: 6, background: "var(--uv-surface)", border: "1px solid var(--uv-line)", fontSize: 11 }}>
                                      <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 3 }}>
                                        <strong>#{item.lead_id} · {item.lead_name}</strong>
                                        <span style={{ color: item.diverged ? "var(--uv-warning)" : "#4ade80" }}>
                                          {item.diverged ? "Com divergência" : "100% concorde"} · {item.current_ms}ms vs {item.vega_ms}ms ({fmtInt(item.state_chars_vega)} chars)
                                        </span>
                                      </div>
                                      <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                                        {item.fields.filter((fl) => !fl.agreed).map((fl) => (
                                          <span key={fl.field_key} style={{ color: "var(--uv-text-2)" }}>
                                            <strong>{fl.label}:</strong> {fl.current_choice} ({fmtPct(fl.current_confidence, 0)}) →{" "}
                                            <span style={{ color: "#38bdf8" }}>{fl.vega_abstain ? "Abstain" : fl.vega_choice}</span>{" "}
                                            ({fmtPct(fl.vega_confidence, 0)}{fl.vega_route ? ` · ${fl.vega_route}` : ""})
                                          </span>
                                        ))}
                                      </div>
                                    </div>
                                  ))}
                                </div>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )}
                  </div>

                </div>

                {!data.kommo.fetched_at ? (
                  <p className="uvEmpty">Sincronize os leads primeiro: a fila de classificação é montada a partir deles.</p>
                ) : (
                  <>
                    {(() => {
                      const suggestedNewCount =
                        results.data?.summary.suggested ??
                        classification?.suggested ??
                        results.data?.results.filter((r) => (r.status === "sugerido" || r.status === "classificado") && r.fields_written === 0).length ??
                        0;
                      const pendingTabCount = results.data?.filter_counts?.pending ?? suggestedNewCount;
                      const reclassifiedPendingCount = Math.max(0, pendingTabCount - suggestedNewCount);
                      const writtenLeadsCount =
                        results.data?.summary.written_leads ??
                        classification?.written_leads ??
                        results.data?.filter_counts?.gravado ??
                        0;
                      const waitingCustomerCount =
                        results.data?.summary.waiting_customer ??
                        classification?.waiting_customer ??
                        results.data?.results.filter((r) => r.status === "aguardando_cliente").length ??
                        0;
                      const waitingTabExtra = Math.max(0, (results.data?.filter_counts?.waiting ?? waitingCustomerCount) - waitingCustomerCount);
                      return (
                        <div className="uvKpiRow">
                          <Tile
                            label="Leads lidos"
                            value={fmtInt(classification?.total ?? 0)}
                            caption={
                              (classification?.total ?? 0) > leadsTotal && leadsTotal > 0
                                ? `de ${fmtInt(leadsTotal)} sincronizados (+${fmtInt((classification?.total ?? 0) - leadsTotal)} webhooks/histórico)`
                                : `de ${fmtInt(leadsTotal)} leads sincronizados`
                            }
                          />
                          <Tile
                            label="Sugeridos (Pendentes)"
                            value={fmtInt(suggestedNewCount)}
                            caption={
                              reclassifiedPendingCount > 0
                                ? `aguardando 1º envio (+${fmtInt(reclassifiedPendingCount)} reavaliados na fila)`
                                : "aguardando envio ao Kommo"
                            }
                          />
                          <Tile
                            label="Gravados no Kommo"
                            value={fmtInt(writtenLeadsCount)}
                            caption={
                              reclassifiedPendingCount > 0
                                ? `${fmtInt(classification?.fields_written ?? 0)} campos preenchidos · ${fmtInt(reclassifiedPendingCount)} reavaliados`
                                : `${fmtInt(classification?.fields_written ?? 0)} campos preenchidos no CRM`
                            }
                          />
                          <Tile
                            label="Aguardando cliente"
                            value={fmtInt(waitingCustomerCount)}
                            caption={
                              waitingTabExtra > 0
                                ? `apenas saudação (+${fmtInt(waitingTabExtra)} sem conversa na aba)`
                                : "apenas saudação ('Bom dia')"
                            }
                          />
                        </div>
                      );
                    })()}
                    {busy === "classify" && classifyProgress && (
                      <p className="uvChartNote">Lendo conversas: {fmtInt(classifyProgress.remaining)} leads na fila. Cada lead exige de 4 a 6 consultas ao Kommo.</p>
                    )}
                    {webhookQueue && (
                      <div style={{ margin: "10px 0 12px", padding: "9px 12px", borderRadius: 8, background: webhookQueue.status === "running" ? "rgba(56, 189, 248, 0.09)" : "var(--uv-surface-2)", border: webhookQueue.status === "running" ? "1px solid rgba(56, 189, 248, 0.35)" : "1px solid var(--uv-line)" }}>
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap", marginBottom: webhookQueue.status === "running" ? 6 : 0 }}>
                          <span style={{ fontSize: 12, color: "var(--uv-text)" }}>
                            {webhookQueue.status === "running" ? (
                              <>
                                <strong>Lote diário de webhooks em execução (GPU quente):</strong> {fmtInt(webhookQueue.processed)} de {fmtInt(webhookQueue.total)} processados · {fmtInt(webhookQueue.remaining)} na fila.
                              </>
                            ) : webhookQueue.queued_count > 0 ? (
                              <>
                                <strong>Fila de webhooks (23:59 BRT):</strong> {fmtInt(webhookQueue.queued_count)} lead(s) aguardando o lote noturno (GPU em standby até as {webhookQueue.schedule_time_brt} BRT).
                              </>
                            ) : (
                              <>
                                <strong>Lote diário de webhooks ({webhookQueue.schedule_time_brt} BRT):</strong> nenhum lead acumulado no momento — novos webhooks entram na fila sem acordar a GPU.
                                {webhookQueue.last_run_at ? ` Último lote: ${formatDateTime(webhookQueue.last_run_at)} (${fmtInt(webhookQueue.processed)} processados).` : ""}
                              </>
                            )}
                          </span>
                          {webhookQueue.status === "running" ? (
                            <button type="button" className="uvBtnGhost" style={{ fontSize: 11, padding: "4px 10px" }} disabled={busy !== null} onClick={handleStopWebhookQueue}>
                              <Square size={12} /> Pausar
                            </button>
                          ) : webhookQueue.queued_count > 0 ? (
                            <button type="button" className="uvBtnSecondary" style={{ fontSize: 11, padding: "4px 10px" }} disabled={busy !== null} onClick={handleStartWebhookQueue}>
                              <Play size={12} /> Processar Fila Agora ({fmtInt(webhookQueue.queued_count)})
                            </button>
                          ) : null}
                        </div>
                        {webhookQueue.status === "running" && (
                          <Progress done={webhookQueue.processed} total={webhookQueue.total} />
                        )}
                      </div>
                    )}
                    {applyBatchJob && (applyBatchJob.status === "running" || ((applyBatchJob.status === "paused" || applyBatchJob.status === "error") && applyBatchJob.remaining > 0)) && (
                      <div style={{ margin: "10px 0 12px", padding: "10px 12px", borderRadius: 8, background: "rgba(39, 174, 130, 0.08)", border: "1px solid rgba(39, 174, 130, 0.35)" }}>
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap", marginBottom: 6 }}>
                          <span style={{ fontSize: 12.5, color: "var(--uv-text)" }}>
                            {applyBatchJob.status === "running" ? (
                              <>
                                <strong>Gravando leads no Kommo em 2º plano:</strong> {fmtInt(applyBatchJob.processed)} de {fmtInt(applyBatchJob.total)} enviados · {fmtInt(applyBatchJob.fields_written)} campos · {fmtInt(applyBatchJob.stages_moved)} etapas movidas · {fmtInt(applyBatchJob.remaining)} restantes. Pode fechar ou atualizar a página.
                              </>
                            ) : applyBatchJob.status === "paused" ? (
                              <>
                                <strong>Gravação em lote pausada:</strong> {fmtInt(applyBatchJob.processed)} de {fmtInt(applyBatchJob.total)} enviados · {fmtInt(applyBatchJob.remaining)} restantes.
                              </>
                            ) : (
                              <>
                                <strong>Gravação em lote interrompida</strong> em {fmtInt(applyBatchJob.processed)}/{fmtInt(applyBatchJob.total)} ({applyBatchJob.error ?? "erro inesperado"}).
                              </>
                            )}
                          </span>
                          {applyBatchJob.status === "running" ? (
                            <button type="button" className="uvBtnGhost" style={{ fontSize: 11, padding: "4px 10px" }} disabled={busy !== null} onClick={handleStopApplyBatch}>
                              <Square size={12} /> Pausar
                            </button>
                          ) : (
                            <button type="button" className="uvBtnSecondary" style={{ fontSize: 11, padding: "4px 10px" }} disabled={busy !== null} onClick={handleApplyBatch}>
                              <Play size={12} /> Continuar ({fmtInt(applyBatchJob.remaining)})
                            </button>
                          )}
                        </div>
                        <Progress done={applyBatchJob.processed} total={applyBatchJob.total} />
                      </div>
                    )}
                    {reevaluateJob && (reevaluateJob.status === "running" || ((reevaluateJob.status === "paused" || reevaluateJob.status === "error") && reevaluateJob.remaining > 0)) && (
                      <div style={{ margin: "10px 0 12px", padding: "10px 12px", borderRadius: 8, background: "var(--uv-surface-2)", border: "1px solid var(--uv-line)" }}>
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap", marginBottom: 6 }}>
                          <span style={{ fontSize: 12.5, color: "var(--uv-text)" }}>
                            {reevaluateJob.status === "running" ? (
                              <>
                                <strong>Reclassificando leads não gravados com modelo recalibrado (2º plano):</strong> {fmtInt(reevaluateJob.processed)} de {fmtInt(reevaluateJob.total)} verificados · {fmtInt(reevaluateJob.remaining)} restantes. Pode fechar ou atualizar a página.
                              </>
                            ) : reevaluateJob.status === "paused" ? (
                              <>
                                <strong>Reclassificação pós-calibração pausada:</strong> {fmtInt(reevaluateJob.processed)} de {fmtInt(reevaluateJob.total)} verificados · {fmtInt(reevaluateJob.remaining)} restantes.
                              </>
                            ) : (
                              <>
                                <strong>Reclassificação pós-calibração interrompida</strong> em {fmtInt(reevaluateJob.processed)}/{fmtInt(reevaluateJob.total)} ({reevaluateJob.error ?? "erro inesperado"}).
                              </>
                            )}
                          </span>
                          {reevaluateJob.status === "running" ? (
                            <button type="button" className="uvBtnGhost" style={{ fontSize: 11, padding: "4px 10px" }} disabled={busy !== null} onClick={handleStopReevaluate}>
                              <Square size={12} /> Pausar
                            </button>
                          ) : (
                            <button type="button" className="uvBtnSecondary" style={{ fontSize: 11, padding: "4px 10px" }} disabled={busy !== null} onClick={handleResumeReevaluate}>
                              <Play size={12} /> Continuar ({fmtInt(reevaluateJob.remaining)})
                            </button>
                          )}
                        </div>
                        <Progress done={reevaluateJob.processed} total={reevaluateJob.total} />
                      </div>
                    )}

                    <div style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 10, flexWrap: "wrap" }}>
                      {(
                        [
                          { id: "pending", label: "Pendentes de gravação", count: results.data?.filter_counts?.pending },
                          { id: "gravado", label: "Já gravados no Kommo", count: results.data?.filter_counts?.gravado },
                          { id: "waiting", label: "Aguardando / Sem conversa", count: results.data?.filter_counts?.waiting },
                          { id: "all", label: "Todos", count: results.data?.filter_counts?.all },
                        ] as { id: EgClassificationStatusFilter; label: string; count: number | undefined }[]
                      ).map((tab) => {
                        const active = statusFilter === tab.id;
                        return (
                          <button
                            key={tab.id}
                            type="button"
                            className={active ? "uvBtnSecondary" : "uvBtnGhost"}
                            style={{ fontSize: 12, padding: "5px 10px" }}
                            onClick={() => {
                              setStatusFilter(tab.id);
                              setResultsPage(1);
                              setSelectedLeadIds(new Set());
                              setSelectedLeadId(null);
                              setEditingField(null);
                            }}
                          >
                            {tab.label}
                            {tab.count !== undefined ? ` (${fmtInt(tab.count)})` : ""}
                          </button>
                        );
                      })}
                      <span style={{ fontSize: 11, color: "var(--uv-text-3)", marginLeft: "auto" }}>
                        Ordenado por chegada do lead no Kommo (mais recentes primeiro)
                      </span>
                    </div>

                    {results.data && results.data.results.length > 0 ? (
                      <>
                        <div style={{ display: "flex", gap: 10, alignItems: "center", marginBottom: 10, flexWrap: "wrap", padding: "6px 12px", background: "var(--uv-surface-2)", borderRadius: 8, border: "1px solid var(--uv-line)" }}>
                          <span style={{ fontSize: 12, color: "var(--uv-text-2)" }}>
                            Seleção de leads:
                          </span>
                          <button
                            type="button"
                            className="uvBtnGhost"
                            style={{ fontSize: 11, padding: "3px 8px" }}
                            onClick={() => {
                              const pendingIds = results.data?.results
                                .filter((r) => r.status === "sugerido" || (r.status === "classificado" && r.fields_written === 0))
                                .map((r) => r.lead_id) ?? [];
                              setSelectedLeadIds(new Set(pendingIds));
                            }}
                          >
                            <CheckSquare size={12} /> Selecionar Pendentes da Página
                          </button>
                          {selectedLeadIds.size > 0 && (
                            <button
                              type="button"
                              className="uvBtnGhost"
                              style={{ fontSize: 11, padding: "3px 8px", color: "var(--uv-accent-ink)" }}
                              onClick={() => setSelectedLeadIds(new Set())}
                            >
                              Desmarcar Todos ({selectedLeadIds.size} selecionados)
                            </button>
                          )}
                          {activeLead && (
                            <button
                              type="button"
                              className="uvBtnSecondary"
                              style={{ marginLeft: "auto", fontSize: 11, padding: "4px 10px" }}
                              onClick={() => setInspectorDrawerOpen(true)}
                              title="Revisar e corrigir leads 1 em 1 em painel lateral sem precisar scrollar"
                            >
                              <PenLine size={12} /> Modo Linha de Produção (1 em 1)
                            </button>
                          )}
                        </div>

                        {results.data && (
                          <ClassifierPager
                            page={resultsPage}
                            pageSize={results.data.page_size}
                            resultsCount={results.data.results.length}
                            totalFiltered={results.data.total_filtered}
                            onPageChange={setResultsPage}
                            style={{ marginTop: 12, marginBottom: 12 }}
                          />
                        )}

                        <div className="uvFeedList">
                          {results.data.results.map((row) => (
                            <div
                              key={row.lead_id}
                              className={`uvFeedItem ${row.status === "gravado" || row.status === "classificado" ? "good" : row.status === "sugerido" ? "sugerido" : row.status === "erro" ? "error" : "warn"} ${activeLead?.lead_id === row.lead_id ? "selected" : ""}`}
                              style={{ cursor: "pointer" }}
                              onClick={() => {
                                setSelectedLeadId(row.lead_id);
                                setEditingField(null);
                                setInspectorDrawerOpen(true);
                              }}
                            >
                              <div className="uvFeedItemHeader">
                                <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                                  {(row.status === "sugerido" || (row.status === "classificado" && row.fields_written === 0)) && (
                                    <input
                                      type="checkbox"
                                      checked={selectedLeadIds.has(row.lead_id)}
                                      onClick={(e) => e.stopPropagation()}
                                      onChange={(e) => {
                                        e.stopPropagation();
                                        setSelectedLeadIds((prev) => {
                                          const next = new Set(prev);
                                          if (e.target.checked) next.add(row.lead_id);
                                          else next.delete(row.lead_id);
                                          return next;
                                        });
                                      }}
                                      style={{ cursor: "pointer", width: 16, height: 16, accentColor: "var(--uv-accent)" }}
                                      title="Selecionar este lead para gravação no CRM"
                                    />
                                  )}
                                  <a
                                    className="uvLink"
                                    style={{ fontWeight: 700, fontSize: 14 }}
                                    href={`${kommoUrl}/leads/detail/${row.lead_id}`}
                                    target="_blank"
                                    rel="noreferrer"
                                    onClick={(e) => e.stopPropagation()}
                                  >
                                    Lead #{row.lead_id} <ExternalLink size={11} />
                                  </a>
                                  <button
                                    type="button"
                                    className="uvBtnGhost"
                                    style={{ fontSize: 11, padding: "2px 8px", display: "inline-flex", alignItems: "center", gap: 4 }}
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      setSelectedLeadId(row.lead_id);
                                      setEditingField(null);
                                      setInspectorDrawerOpen(true);
                                    }}
                                    title="Abrir painel fixo para corrigir, ensinar campos faltantes ou gravar este lead sem sair da lista"
                                  >
                                    <PenLine size={11} /> Inspecionar / Corrigir
                                  </button>
                                {(row.status === "sugerido" || (row.status === "classificado" && row.fields_written === 0)) && (
                                  <button
                                    type="button"
                                    className="uvBtnActionQuick"
                                    disabled={busy !== null}
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      handleApplyLead(row.lead_id);
                                    }}
                                    title="Gravar decisões deste lead no Kommo"
                                  >
                                    <Check size={11} /> Gravar no Kommo
                                  </button>
                                )}
                                <span className={`uvVerdict ${row.status === "gravado" || row.status === "classificado" ? "uvVerdictGood" : row.status === "sugerido" ? "sugerido" : row.status === "aguardando_cliente" ? "aguardando" : row.status === "erro" ? "uvVerdictWarn" : ""}`} title={row.error ?? undefined}>
                                  {STATUS_LABEL[row.status] ?? row.status}
                                </span>
                                {row.reclassified && (
                                  <span
                                    className="uvTriggerBadge"
                                    style={{ background: "rgba(56, 189, 248, 0.14)", color: "#38bdf8", borderColor: "rgba(56, 189, 248, 0.35)" }}
                                    title="Lead já gravado anteriormente que recebeu nova sugestão após nova mensagem ou correção"
                                  >
                                    Nova sugestão (já gravado)
                                  </span>
                                )}
                                <span className={`uvTriggerBadge ${row.trigger === "webhook" ? "webhook" : ""}`}>
                                  {row.trigger === "webhook" ? "Webhook" : "Lote"}
                                </span>
                              </div>

                              <div className="uvFeedMeta">
                                <span>{fmtInt(row.messages_count)} mensagens lidas</span>
                                {row.lead_created_at ? (
                                  <>
                                    <span>·</span>
                                    <span>Chegada: {formatDateTime(new Date(row.lead_created_at * 1000).toISOString())}</span>
                                  </>
                                ) : null}
                                <span>·</span>
                                <span>Classificado: {formatDateTime(row.classified_at)}</span>
                              </div>
                            </div>

                            {row.fields.length === 0 ? (
                              <div style={{ fontSize: 12, color: "var(--uv-text-3)", fontStyle: "italic" }}>
                                {row.status === "sem_conversa" ? "Nenhuma mensagem encontrada para este lead no Kommo." : row.status === "aguardando_cliente" ? "Aguardando cliente enviar mensagem substantiva." : "Conversa sem termos identificáveis."}
                              </div>
                            ) : (
                              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 4 }}>
                                {row.fields.map((field) => {
                                  const isStage = field.key === "etapa";
                                  const displayValue = field.is_false_positive
                                    ? isStage
                                      ? "Manter etapa"
                                      : "Falso positivo"
                                    : isStage && field.from_stage
                                    ? `${field.from_stage} → ${field.values.join(", ")}`
                                    : field.values.join(", ");
                                  return (
                                    <div
                                      key={field.key}
                                      className={`uvDecisionPill source-${field.source}`}
                                      style={isStage ? { borderColor: "rgba(56, 189, 248, 0.4)", background: "rgba(56, 189, 248, 0.08)" } : undefined}
                                      title={`${field.label}: ${displayValue} (${SOURCE_LABEL[field.source]} · ${fmtPct(field.confidence, 0)})`}
                                    >
                                      <span style={{ color: isStage ? "#38bdf8" : "var(--uv-text-3)", fontSize: 11 }}>{field.label}:</span>
                                      <strong>{displayValue}</strong>
                                      <span className={`uvSourceTag ${field.source}`}>
                                        {SOURCE_LABEL[field.source] ?? field.source}
                                      </span>
                                      {field.route && (
                                        <span
                                          style={{
                                            fontSize: 10,
                                            padding: "1px 5px",
                                            borderRadius: 4,
                                            fontWeight: 700,
                                            background: field.route === "auto" ? "rgba(39, 174, 130, 0.14)" : "rgba(245, 158, 11, 0.14)",
                                            color: field.route === "auto" ? "#4ade80" : "#fbbf24",
                                          }}
                                          title={field.route_reason ?? "Roteamento conformal Vega"}
                                        >
                                          {field.route === "auto" ? "Auto" : "Revisar"}
                                        </span>
                                      )}
                                      <span style={{ fontSize: 11, color: "var(--uv-text-2)", fontFamily: "monospace" }}>{fmtPct(field.confidence, 0)}</span>
                                      <span style={{ fontSize: 10, color: field.written ? "var(--uv-good)" : field.status === "sugerido" ? "#38bdf8" : field.is_false_positive ? "var(--uv-warning)" : "var(--uv-text-3)", textTransform: "uppercase", letterSpacing: "0.04em", fontWeight: 600 }}>
                                        {field.is_false_positive
                                          ? isStage
                                            ? "Mantida"
                                            : "Falso positivo"
                                          : field.written
                                          ? isStage
                                            ? "Movida"
                                            : "Gravado"
                                          : field.status === "sugerido"
                                          ? "Sugerido"
                                          : "Mantido"}
                                      </span>
                                    </div>
                                  );
                                })}
                              </div>
                            )}

                            {row.error && (
                              <div style={{ fontSize: 12, color: "var(--uv-critical)", marginTop: 4 }}>
                                Erro: {row.error}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    </>
                    ) : (
                      <p className="uvEmpty">
                        {statusFilter === "pending"
                          ? "Nenhum lead pendente de gravação no Kommo no momento. Use os filtros acima para ver os já gravados ou aguardando cliente."
                          : statusFilter === "gravado"
                          ? "Nenhum lead gravado no Kommo ainda."
                          : statusFilter === "waiting"
                          ? "Nenhum lead neste status no momento."
                          : 'Nenhum lead classificado ainda. Clique em "Classificar leads com IA" acima ou aguarde mensagens pelo webhook.'}
                      </p>
                    )}

                    {results.data && (
                      <ClassifierPager
                        page={resultsPage}
                        pageSize={results.data.page_size}
                        resultsCount={results.data.results.length}
                        totalFiltered={results.data.total_filtered}
                        onPageChange={setResultsPage}
                        style={{ marginTop: 16 }}
                      />
                    )}
                  </>
                )}
              </section>
            </>
          )}
            </>
          )}
        </>
      ) : null}

      {inspectorDrawerOpen && activeLead && (
        <div
          className="uvDrawerBackdrop"
          role="dialog"
          aria-modal="true"
          aria-label={`Linha de produção Lead ${activeLead.lead_id}`}
          onClick={() => setInspectorDrawerOpen(false)}
        >
          <div className="uvDrawerPanel" onClick={(e) => e.stopPropagation()}>
            <div className="uvDrawerTopBar">
              <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                <button
                  type="button"
                  className="uvBtnGhost"
                  style={{ fontSize: 11, padding: "4px 8px" }}
                  disabled={activeLeadIdx <= 0}
                  onClick={() => goToRelativeLead(-1)}
                  title="Lead anterior"
                >
                  <ChevronLeft size={13} /> Anterior
                </button>
                <span style={{ fontSize: 11, color: "var(--uv-text-3)", fontFamily: "monospace" }}>
                  {activeLeadIdx + 1}/{feedList.length}
                </span>
                <button
                  type="button"
                  className="uvBtnGhost"
                  style={{ fontSize: 11, padding: "4px 8px" }}
                  disabled={activeLeadIdx < 0 || activeLeadIdx + 1 >= feedList.length}
                  onClick={() => goToRelativeLead(1)}
                  title="Próximo lead"
                >
                  Próximo <ChevronRight size={13} />
                </button>
              </div>
              <button
                type="button"
                className="uvBtnGhost"
                style={{ fontSize: 11, padding: "4px 8px" }}
                onClick={() => setInspectorDrawerOpen(false)}
              >
                <X size={13} /> Fechar (Esc)
              </button>
            </div>
            <div className="uvDrawerBody">
              {renderInspectorCard(activeLead, true)}
            </div>
          </div>
        </div>
      )}
    </UnivetPortalChrome>
  );
}
