// Cliente dos portais sem login (/portal/<slug>). Não usa a sessão do Bioma:
// o painel é público e a operação EG vai com a chave do portal no cabeçalho.

import type { KommoDashboardResponse } from "./api";

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL ?? "";
const KEY_STORAGE = "bioma_portal_key";

export class PortalError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

/** Lê a chave de `?k=` uma única vez, guarda na sessão do navegador e limpa a URL. */
export function capturePortalKey(): string {
  const params = new URLSearchParams(window.location.search);
  const fromUrl = params.get("k");
  if (fromUrl) {
    sessionStorage.setItem(KEY_STORAGE, fromUrl);
    params.delete("k");
    const query = params.toString();
    window.history.replaceState(null, "", `${window.location.pathname}${query ? `?${query}` : ""}`);
  }
  return sessionStorage.getItem(KEY_STORAGE) ?? "";
}

export function savePortalKey(key: string) {
  sessionStorage.setItem(KEY_STORAGE, key.trim());
}

export function clearPortalKey() {
  sessionStorage.removeItem(KEY_STORAGE);
}

/** Verifica se há um usuário da EverGreen autenticado no Bioma (raiz). */
export function isBiomaUser(): boolean {
  try {
    const raw = localStorage.getItem("bioma_user_cache");
    if (!raw) return false;
    const user = JSON.parse(raw);
    return Boolean(user && (user.id || user.email));
  } catch {
    return false;
  }
}

/** Autoriza acesso à Operação EG se o usuário estiver logado no Bioma ou tiver a chave. */
export function isEgAuthorized(): boolean {
  return isBiomaUser() || Boolean(capturePortalKey());
}

async function portalRequest<T>(path: string, init: { method?: string; body?: unknown; key?: string } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  if (init.key) headers.Authorization = `Portal ${init.key}`;
  const response = await fetch(`${apiBaseUrl}${path}`, {
    method: init.method ?? "GET",
    headers,
    body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
  });
  if (!response.ok) {
    let detail = `Erro ${response.status}`;
    try {
      const payload = await response.json();
      if (typeof payload?.detail === "string") detail = payload.detail;
    } catch {
      // resposta sem corpo JSON: mantém a mensagem genérica
    }
    throw new PortalError(detail, response.status);
  }
  return (await response.json()) as T;
}

export type EgAdsConfig = {
  google_ads_id: string | null;
  meta_ads_id: string | null;
  instagram_id: string | null;
  ga4_property_id?: string | null;
  search_console_site?: string | null;
  gtm_container?: string | null;
  google_ads_status: string;
  meta_ads_status: string;
  instagram_status: string;
  ga4_status?: string;
  search_console_status?: string;
  gtm_status?: string;
  google_ads_last_synced_at?: string | null;
  meta_ads_last_synced_at?: string | null;
  instagram_last_synced_at?: string | null;
  ga4_last_synced_at?: string | null;
  search_console_last_synced_at?: string | null;
  gtm_last_synced_at?: string | null;
  google_ads_last_error?: string | null;
  meta_ads_last_error?: string | null;
  instagram_last_error?: string | null;
  ga4_last_error?: string | null;
  search_console_last_error?: string | null;
  gtm_last_error?: string | null;
};

export type EgStatus = {
  organization: string;
  kommo: { configured: boolean; subdomain: string | null; leads_count: number | null; fetched_at: string | null };
  nomus?: {
    configured: boolean;
    active?: boolean;
    representatives_count?: number;
    vendedores_count?: number;
    orders_count?: number;
    fetched_at?: number | null;
    error?: string;
  } | null;
  ads?: EgAdsConfig | null;
  dedup: {
    id: string;
    contacts_scanned: number;
    clusters_count: number;
    duplicates_count: number;
    leads_to_reassign: number;
    clusters_applied: number;
    created_at: string;
  } | null;
  classification: {
    total: number;
    simulated: number;
    classified: number;
    suggested?: number;
    written_leads?: number;
    waiting_customer?: number;
    without_conversation: number;
    errors: number;
    fields_written: number;
    last_at: string | null;
    engine: "modelo" | "regras";
    label: string;
  };
  webhook: { active: boolean; events?: string[]; events_received?: number; last_event_at?: string | null };
};

export type EgDedupCluster = {
  cluster_id: string;
  state: "pendente" | "unificado" | "erro";
  error: string | null;
  match_kind: string;
  master_contact_id: number;
  master_name: string;
  duplicate_contacts: { id: number; name: string | null; leads_count: number }[];
  leads_to_reassign: number;
};

export type EgDedupDetail = {
  run: { id: string; subdomain: string; contacts_scanned: number; duplicates_count: number; created_at: string };
  progress: { total: number; unified: number; errors: number; pending: number };
  total_clusters: number;
  page: number;
  page_size: number;
  clusters: EgDedupCluster[];
};

export type EgApplyProgress = {
  processed: number;
  leads_moved: number;
  errors: string[];
  unified: number;
  pending: number;
  total: number;
};

export type EgClassifyProgress = {
  processed: number;
  classified: number;
  fields_written: number;
  remaining: number;
  total: number;
};

export type EgReevaluateProgress = {
  total: number;
  processed: number;
  remaining: number;
  last_lead_id: number | null;
  promoted_to_pending: number;
  kept_written: number;
  removed_internal: number;
  errors: number;
};

export type EgReevaluateJobStatus = EgReevaluateProgress & {
  status: "idle" | "running" | "paused" | "completed" | "error";
  started_at?: string | null;
  updated_at?: string | null;
  finished_at?: string | null;
  error?: string | null;
};

export type EgApplyBatchJobStatus = {
  status: "idle" | "running" | "paused" | "completed" | "error";
  total: number;
  processed: number;
  fields_written: number;
  stages_moved: number;
  remaining: number;
  started_at?: string | null;
  updated_at?: string | null;
  finished_at?: string | null;
  error?: string | null;
};

export type EgWebhookQueueStatus = {
  status: "idle" | "running" | "paused" | "completed" | "error";
  mode: "batch_daily";
  schedule_time_brt: string;
  queued_count: number;
  total: number;
  processed: number;
  remaining: number;
  classified: number;
  errors: number;
  last_queued_at?: string | null;
  last_run_at?: string | null;
  last_run_date_brt?: string | null;
  next_run_at?: string | null;
  started_at?: string | null;
  updated_at?: string | null;
  finished_at?: string | null;
  error?: string | null;
};

export type EgClassificationField = {
  key: string;
  label: string;
  values: string[];
  confidence: number;
  source: "modelo" | "regra" | "ddd" | "texto" | "humano";
  already_filled: boolean;
  written: boolean;
  corrected?: boolean;
  is_false_positive?: boolean;
  original_values?: string[];
  from_stage?: string;
  from_status_id?: number;
  status_id?: number;
  pipeline_id?: number;
  route?: "auto" | "review" | null;
  route_reason?: string | null;
  abstain?: boolean | null;
  calibrated?: boolean | null;
  status?: "sugerido" | "gravado" | "mantido" | "corrigido_falso_positivo";
};

export type EgVegaFieldProgress = {
  key: string;
  label: string;
  count: number;
  min_rows: number;
  options_count: number;
  ready: boolean;
};

export type EgVegaStatus = {
  mode: "candidate" | "primary" | "unconfigured";
  active_engine?: "primary" | "vega";
  candidate_configured: boolean;
  vega_online: boolean;
  standby?: boolean;
  service_health: {
    status?: string;
    engine?: string;
    backbone?: string;
    context_tokens?: number;
    storage?: string;
  } | null;
  service_error: string | null;
  policy: {
    active: boolean;
    policy_id: string;
    meta?: {
      n_rows?: number;
      n_fit?: number;
      n_calibrate?: number;
      serving?: string[];
      kept?: string[];
      updated_at?: string;
      storage?: string;
    } | null;
  } | null;
  total_grouped_leads: number;
  ready_for_fit: boolean;
  ready_fields: string[];
  fields: EgVegaFieldProgress[];
};

export type EgVegaCalibrationResult = {
  status: string;
  policy_id: string;
  report: {
    n_rows: number;
    n_fit: number;
    n_calibrate: number;
    serving: string[];
    kept: string[];
    heads: Record<string, { fitted?: boolean; used_by_auto?: boolean; cv_accuracy?: number; engine_accuracy?: number }>;
  };
  meta: {
    updated_at?: string;
    storage?: string;
  };
};

export type EgBiInsightItem = {
  id: string;
  tone: "oportunidade" | "risco" | "destaque";
  title: string;
  body: string;
  metric: string;
  metric_label: string;
  enabled: boolean;
};

export type EgBiAiReport = {
  generated_at: string;
  period_days: number;
  segment: string;
  model: string;
  executive_summary: string;
  markdown_report: string;
  suggested_insights: EgBiInsightItem[];
};

export type EgBiSettings = {
  available_pipelines: { id: number; name: string; leads: number; won: number; lost: number }[];
  hidden_pipeline_ids: number[];
  insights_mode: "hybrid" | "manual_only" | "auto_only";
  manual_insights: EgBiInsightItem[];
  latest_ai_report: EgBiAiReport | null;
  updated_at?: string | null;
};

export type EgVegaBenchmarkResult = {
  tested_leads: number;
  agreement_rate: number;
  vega_auto_rate: number;
  vega_review_rate: number;
  vega_abstain_rate: number;
  latency_current_p50_ms: number | null;
  latency_current_p95_ms: number | null;
  latency_vega_p50_ms: number | null;
  latency_vega_p95_ms: number | null;
  items: {
    lead_id: number;
    lead_name: string;
    current_ms: number;
    vega_ms: number;
    state_chars_current: number;
    state_chars_vega: number;
    diverged: boolean;
    fields: {
      field_key: string;
      label: string;
      current_choice: string;
      current_confidence: number;
      vega_choice: string;
      vega_confidence: number;
      vega_route?: "auto" | "review" | null;
      vega_abstain?: boolean;
      agreed: boolean;
    }[];
  }[];
};

export type EgFieldOptionSpec = {
  key: string;
  label: string;
  multiple: boolean;
  options: string[];
  field_type?: "select" | "multiselect" | "text";
  entity?: "lead" | "contato" | "empresa";
};

export type CustomInternalContact = {
  id?: string;
  name: string;
  phone: string;
  created_at?: string;
};

export type EgInternalContactMatch = {
  contact_id: number;
  kommo_name: string;
  sheet_name: string;
  contact_type?: "internal" | "representative";
  expected_tag?: string;
  phone_masked: string;
  has_tag: boolean;
  lead_ids: number[];
  leads_missing_tag_ids: number[];
};

export type EgInternalContactsScan = {
  internal_list_size: number;
  contacts_scanned: number;
  matched_contacts: number;
  contacts_missing_tag: number;
  linked_leads_total: number;
  leads_missing_tag: number;
  matches: EgInternalContactMatch[];
};

export type EgClassificationStatusFilter = "all" | "pending" | "gravado" | "waiting";

export type EgClassificationResults = {
  subdomain: string | null;
  summary: EgStatus["classification"] & {
    suggested?: number;
    written_leads?: number;
    waiting_customer?: number;
    feedback_count?: number;
  };
  page: number;
  page_size: number;
  total_filtered?: number;
  status_filter?: EgClassificationStatusFilter;
  filter_counts?: {
    all: number;
    pending: number;
    gravado: number;
    waiting: number;
  };
  results: {
    lead_id: number;
    status: "classificado" | "sugerido" | "gravado" | "aguardando_cliente" | "sem_conversa" | "sem_sinal" | "erro";
    engine: string;
    trigger: "historico" | "webhook" | "simulacao";
    messages_count: number;
    fields_written: number;
    error: string | null;
    classified_at: string;
    lead_created_at?: number | null;
    reclassified?: boolean;
    fields: EgClassificationField[];
  }[];
};

export type EgClassifyTestResult = {
  status: "classificado" | "sem_sinal";
  engine: "modelo" | "regras";
  model_name: string;
  latency_ms: number | null;
  model_error: string | null;
  text: string;
  phone: string | null;
  fields: {
    key: string;
    label: string;
    values: string[];
    confidence: number;
    source: "modelo" | "regra" | "ddd";
  }[];
  raw_answers?: Record<string, { choice: string; confidence: number }>;
};

export const portalApi = {
  dashboard: (slug: string, days: number, segment = "todos", since?: string | null) => {
    const params = new URLSearchParams({
      days: String(days),
      segment,
    });
    if (since) params.set("since", since);
    return portalRequest<KommoDashboardResponse>(`/portal-api/${slug}/kommo/dashboard?${params.toString()}`);
  },

  status: (slug: string, key: string) => portalRequest<EgStatus>(`/portal-api/${slug}/eg/status`, { key }),
  connect: (slug: string, key: string, subdomain: string, accessToken: string) =>
    portalRequest<{ status: string; account_name: string | null }>(`/portal-api/${slug}/eg/kommo/connect`, {
      method: "POST",
      key,
      body: { subdomain, access_token: accessToken },
    }),
  sync: (slug: string, key: string) =>
    portalRequest<KommoDashboardResponse>(`/portal-api/${slug}/eg/kommo/sync`, { method: "POST", key }),

  dedupSimulate: (slug: string, key: string) =>
    portalRequest<{ id: string }>(`/portal-api/${slug}/eg/dedup/runs`, { method: "POST", key }),
  dedupDetail: (slug: string, key: string, runId: string, page: number, onlyPending: boolean) =>
    portalRequest<EgDedupDetail>(
      `/portal-api/${slug}/eg/dedup/runs/${runId}?page=${page}&page_size=15&only_pending=${onlyPending}`,
      { key },
    ),
  dedupApply: (slug: string, key: string, runId: string, limit: number) =>
    portalRequest<EgApplyProgress>(`/portal-api/${slug}/eg/dedup/runs/${runId}/apply`, { method: "POST", key, body: { limit } }),

  classifyBatch: (slug: string, key: string, limit: number, write: boolean) =>
    portalRequest<EgClassifyProgress>(`/portal-api/${slug}/eg/classification/batch`, {
      method: "POST",
      key,
      body: { limit, write },
    }),
  reevaluateClassification: (slug: string, key: string, limit: number, afterLeadId: number | null) =>
    portalRequest<EgReevaluateProgress>(`/portal-api/${slug}/eg/classification/reevaluate`, {
      method: "POST",
      key,
      body: { limit, after_lead_id: afterLeadId },
    }),
  reevaluateStatus: (slug: string, key: string) =>
    portalRequest<EgReevaluateJobStatus>(`/portal-api/${slug}/eg/classification/reevaluate/status`, { key }),
  reevaluateStart: (
    slug: string,
    key: string,
    resume = true,
    onlyUnwritten = true,
    forceModelRecheck = true,
  ) =>
    portalRequest<EgReevaluateJobStatus>(`/portal-api/${slug}/eg/classification/reevaluate/start`, {
      method: "POST",
      key,
      body: { resume, only_unwritten: onlyUnwritten, force_model_recheck: forceModelRecheck },
    }),
  reevaluateStop: (slug: string, key: string) =>
    portalRequest<EgReevaluateJobStatus>(`/portal-api/${slug}/eg/classification/reevaluate/stop`, {
      method: "POST",
      key,
    }),
  webhookQueueStatus: (slug: string, key: string) =>
    portalRequest<EgWebhookQueueStatus>(`/portal-api/${slug}/eg/classification/webhook-queue/status`, { key }),
  webhookQueueStart: (slug: string, key: string) =>
    portalRequest<EgWebhookQueueStatus>(`/portal-api/${slug}/eg/classification/webhook-queue/start`, {
      method: "POST",
      key,
    }),
  webhookQueueStop: (slug: string, key: string) =>
    portalRequest<EgWebhookQueueStatus>(`/portal-api/${slug}/eg/classification/webhook-queue/stop`, {
      method: "POST",
      key,
    }),
  classificationResults: (
    slug: string,
    key: string,
    page: number,
    statusFilter: EgClassificationStatusFilter = "pending",
  ) =>
    portalRequest<EgClassificationResults>(
      `/portal-api/${slug}/eg/classification/results?page=${page}&page_size=15&status_filter=${statusFilter}`,
      { key },
    ),

  classificationReset: (slug: string, key: string) =>
    portalRequest<{ status: string; deleted: number }>(`/portal-api/${slug}/eg/classification/reset`, { method: "POST", key }),


  applyClassificationLead: (slug: string, key: string, leadId: number) =>
    portalRequest<{ status: string; lead_id: number; fields_written: number; stage_moved?: boolean; fields: Record<string, EgClassificationField> }>(
      `/portal-api/${slug}/eg/classification/leads/${leadId}/apply`,
      { method: "POST", key },
    ),

  applyClassificationBatch: (slug: string, key: string, limit: number) =>
    portalRequest<{ processed: number; fields_written: number; stages_moved?: number; remaining: number }>(
      `/portal-api/${slug}/eg/classification/apply-batch`,
      { method: "POST", key, body: { limit } },
    ),

  applyBatchStatus: (slug: string, key: string) =>
    portalRequest<EgApplyBatchJobStatus>(`/portal-api/${slug}/eg/classification/apply-batch/status`, { key }),

  applyBatchStart: (slug: string, key: string, resume = true) =>
    portalRequest<EgApplyBatchJobStatus>(`/portal-api/${slug}/eg/classification/apply-batch/start`, {
      method: "POST",
      key,
      body: { resume },
    }),

  applyBatchStop: (slug: string, key: string) =>
    portalRequest<EgApplyBatchJobStatus>(`/portal-api/${slug}/eg/classification/apply-batch/stop`, {
      method: "POST",
      key,
    }),

  clearLeadClassification: (slug: string, key: string, leadId: number) =>
    portalRequest<{ status: string; lead_id: number; fields_cleared: number }>(
      `/portal-api/${slug}/eg/classification/leads/${leadId}/clear`,
      { method: "POST", key },
    ),

  clearClassificationBatch: (slug: string, key: string, limit: number) =>
    portalRequest<{ processed: number; fields_cleared: number; remaining: number }>(
      `/portal-api/${slug}/eg/classification/clear-batch`,
      { method: "POST", key, body: { limit } },
    ),

  classifyTest: (slug: string, key: string, text: string, phone?: string) =>
    portalRequest<EgClassifyTestResult>(`/portal-api/${slug}/eg/classification/test`, {
      method: "POST",
      key,
      body: { text, phone: phone || undefined },
    }),

  enableWebhook: (slug: string, key: string) =>
    portalRequest<{ active: boolean; events: string[] }>(`/portal-api/${slug}/eg/webhook`, { method: "POST", key }),

  getAdsConfig: (slug: string, key: string) =>
    portalRequest<EgAdsConfig>(
      `/portal-api/${slug}/eg/ads-config`,
      { key }
    ),

  saveAdsConfig: (
    slug: string,
    key: string,
    payload: {
      google_ads_id?: string;
      meta_ads_id?: string;
      instagram_id?: string;
      ga4_property_id?: string;
      search_console_site?: string;
      gtm_container?: string;
    },
  ) =>
    portalRequest<{ status: string; config: EgAdsConfig; sync_run_id?: string | null }>(
      `/portal-api/${slug}/eg/ads-config`,
      { method: "POST", key, body: payload }
    ),

  syncAds: (slug: string, key: string) =>
    portalRequest<{ status: string; sync_run_id?: string | null }>(
      `/portal-api/${slug}/eg/ads-sync`,
      { method: "POST", key }
    ),

  applyTriangulationWon: (
    slug: string,
    key: string,
    items: { lead_id: number; codigo_pedido?: string | null; valor: number }[],
  ) =>
    portalRequest<{
      status: string;
      updated: { lead_id: number; price: number; orders: string[] }[];
      already_won: { lead_id: number; price: number; orders: string[] }[];
      errors: { lead_id: number; orders: string[]; error: string }[];
      updated_count: number;
      already_won_count: number;
    }>(`/portal-api/${slug}/eg/triangulation/apply-won`, {
      method: "POST",
      key,
      body: { items },
    }),

  classificationFieldOptions: (slug: string, key: string) =>
    portalRequest<{ fields: EgFieldOptionSpec[] }>(`/portal-api/${slug}/eg/classification/field-options`, { key }),

  submitClassificationFeedback: (
    slug: string,
    key: string,
    leadId: number,
    payload: { field_key: string; corrected_values: string[]; is_false_positive?: boolean; note?: string },
  ) =>
    portalRequest<{ status: string; lead_id: number; field_key: string; feedback_count: number; fields: EgClassificationField[] }>(
      `/portal-api/${slug}/eg/classification/leads/${leadId}/feedback`,
      { method: "POST", key, body: payload },
    ),

  downloadClassificationFeedback: async (slug: string, key: string) => {
    const headers: Record<string, string> = {};
    if (key) headers.Authorization = `Portal ${key}`;
    const res = await fetch(`${apiBaseUrl}/portal-api/${slug}/eg/classification/feedback/export`, { headers });
    if (!res.ok) throw new PortalError(`Erro ${res.status}`, res.status);
    return res.text();
  },

  listCustomInternalContacts: (slug: string, key: string) =>
    portalRequest<CustomInternalContact[]>(`/portal-api/${slug}/eg/internal-contacts`, { key }),

  addCustomInternalContact: (slug: string, key: string, contact: { name: string; phone: string }) =>
    portalRequest<CustomInternalContact>(`/portal-api/${slug}/eg/internal-contacts`, {
      method: "POST",
      key,
      body: contact,
    }),

  deleteCustomInternalContact: (slug: string, key: string, contactId: string) =>
    portalRequest<{ deleted: boolean }>(`/portal-api/${slug}/eg/internal-contacts/${contactId}`, {
      method: "DELETE",
      key,
    }),

  scanInternalContacts: (slug: string, key: string, extraContacts?: CustomInternalContact[]) =>
    portalRequest<EgInternalContactsScan>(`/portal-api/${slug}/eg/internal-contacts/scan`, {
      method: "POST",
      key,
      body: extraContacts && extraContacts.length > 0 ? { extra_contacts: extraContacts } : undefined,
    }),

  applyInternalTags: (slug: string, key: string, options?: { contact_ids?: number[]; extra_contacts?: CustomInternalContact[] }) =>
    portalRequest<{ status: string; contacts_tagged: number; leads_tagged: number; errors: string[] }>(
      `/portal-api/${slug}/eg/internal-contacts/apply-tags`,
      {
        method: "POST",
        key,
        body: options,
      },
    ),

  vegaStatus: (slug: string, key: string, ping = false) =>
    portalRequest<EgVegaStatus>(
      `/portal-api/${slug}/eg/classification/vega/status${ping ? "?ping=true" : ""}`,
      { key },
    ),

  vegaCalibrate: (slug: string, key: string) =>
    portalRequest<EgVegaCalibrationResult>(`/portal-api/${slug}/eg/classification/vega/calibrate`, {
      method: "POST",
      key,
    }),

  vegaBenchmark: (slug: string, key: string, limit = 15) =>
    portalRequest<EgVegaBenchmarkResult>(`/portal-api/${slug}/eg/classification/vega/benchmark`, {
      method: "POST",
      key,
      body: { limit },
    }),

  vegaSetEngine: (slug: string, key: string, engine: "primary" | "vega") =>
    portalRequest<{ active_engine: "primary" | "vega"; updated_at?: string }>(`/portal-api/${slug}/eg/classification/vega/engine`, {
      method: "POST",
      key,
      body: { engine },
    }),

  biSettings: (slug: string, key: string) =>
    portalRequest<EgBiSettings>(`/portal-api/${slug}/eg/bi-settings`, { key }),

  saveBiSettings: (
    slug: string,
    key: string,
    payload: {
      hidden_pipeline_ids: number[];
      insights_mode: "hybrid" | "manual_only" | "auto_only";
      manual_insights: EgBiInsightItem[];
    },
  ) =>
    portalRequest<EgBiSettings>(`/portal-api/${slug}/eg/bi-settings`, {
      method: "PUT",
      key,
      body: payload,
    }),

  generateBiAiAnalysis: (slug: string, key: string, payload: { days: number; segment: string }) =>
    portalRequest<EgBiAiReport>(`/portal-api/${slug}/eg/bi-ai-analysis`, {
      method: "POST",
      key,
      body: payload,
    }),

  trackingOverview: (slug: string, key: string) =>
    portalRequest<EgTrackingOverview>(`/portal-api/${slug}/eg/tracking`, { key }),

  trackingReprocess: (slug: string, key: string, limit = 30) =>
    portalRequest<EgTrackingReprocessResult>(`/portal-api/${slug}/eg/tracking/reprocess`, {
      method: "POST",
      key,
      body: { limit },
    }),

  saveTrackingSettings: (slug: string, key: string, payload: EgTrackingSettingsInput) =>
    portalRequest<EgTrackingSettings>(`/portal-api/${slug}/eg/tracking/settings`, {
      method: "PUT",
      key,
      body: payload,
    }),

  backfillConversions: (slug: string, key: string, days = 30) =>
    portalRequest<{ candidates: number; with_click_id: number; enqueued: number }>(
      `/portal-api/${slug}/eg/tracking/conversions/backfill`,
      { method: "POST", key, body: { days } },
    ),

  siteBehavior: (slug: string, key: string, days = 30) =>
    portalRequest<EgSiteBehavior>(`/portal-api/${slug}/eg/clarity?days=${days}`, { key }),

  saveClarityConfig: (slug: string, key: string, payload: { project_id: string; api_token?: string }) =>
    portalRequest<EgClarityConfig & { sync_run_id: string | null }>(`/portal-api/${slug}/eg/clarity/config`, {
      method: "PUT",
      key,
      body: payload,
    }),

  /** Baixa o CSV de importação manual de conversões do Google Ads (mesma autenticação do portal). */
  downloadGoogleConversionsCsv: async (slug: string, key: string): Promise<Blob> => {
    const headers: Record<string, string> = {};
    if (key) headers.Authorization = `Portal ${key}`;
    const response = await fetch(`${apiBaseUrl}/portal-api/${slug}/eg/tracking/conversions/google.csv`, { headers });
    if (!response.ok) {
      let detail = `Erro ${response.status}`;
      try {
        const payload = await response.json();
        if (typeof payload?.detail === "string") detail = payload.detail;
      } catch {
        // sem corpo JSON
      }
      throw new PortalError(detail, response.status);
    }
    return response.blob();
  },
};

export interface EgClarityConfig {
  configured: boolean;
  project_id: string | null;
  has_token: boolean;
  status: string | null;
  last_synced_at: string | null;
  last_error: string | null;
}

export interface EgClarityMetrics {
  sessions?: number;
  days?: number;
  scroll_depth?: number;
  engagement_active?: number;
  engagement_total?: number;
  quickback_pct?: number;
  rage_clicks_pct?: number;
  dead_clicks_pct?: number;
  pages_per_session?: number;
}

export interface EgClarityPage extends EgClarityMetrics {
  path: string;
  whatsapp_clicks: number;
  leads: number;
  search?: { clicks: number; impressions: number; position: number | null };
}

export interface EgSiteBehavior {
  config: EgClarityConfig;
  period_days: number;
  captured_days: number;
  first_capture: string | null;
  last_capture: string | null;
  totals: EgClarityMetrics & { whatsapp_clicks: number; leads: number };
  pages: EgClarityPage[];
  channels: { channel: string; sessions: number; top_sources: { source: string; sessions: number }[] }[];
  devices: (EgClarityMetrics & { device: string })[];
  geo: { platform: string; sessions: number; whatsapp_clicks: number; leads: number }[];
  opportunities: { path: string; kind: "seo" | "conteudo" | "usabilidade" | "conversao"; text: string }[];
  raw_fields_sample: Record<string, number>;
  clarity_url: string | null;
}

export type EgAttributionModel = "first_touch" | "last_touch";

export interface EgGoogleConversionsConfig {
  enabled: boolean;
  customer_id: string;
  login_customer_id: string;
  qualified_action_id: string;
  purchase_action_id: string;
  qualified_name: string;
  purchase_name: string;
}

export interface EgMetaConversionsConfig {
  enabled: boolean;
  pixel_id: string;
  test_event_code: string;
  has_token?: boolean;
  token_hint?: string | null;
  access_token?: string;
  clear_token?: boolean;
}

export interface EgTrackingSettingsInput {
  attribution_model: EgAttributionModel;
  qualified_status_ids: number[];
  google_conversions: EgGoogleConversionsConfig;
  meta_conversions: EgMetaConversionsConfig;
}

export interface EgTrackingSettings {
  attribution_model: EgAttributionModel;
  qualified_status_ids: number[];
  google_conversions: Partial<EgGoogleConversionsConfig>;
  meta_conversions: Partial<EgMetaConversionsConfig>;
  updated_at: string | null;
}

export interface EgTrackingTouch {
  platform: string;
  source: string;
  campaign_id: string | null;
  campaign_name: string | null;
  ad_id: string | null;
  utm: Record<string, string>;
  observed_at: string;
}

export interface EgConversionEvent {
  id: string;
  lead_id: number;
  platform: "google_ads" | "meta_ads";
  event_name: "qualified_lead" | "purchase";
  transaction_id: string;
  event_time: string;
  value: number | null;
  currency: string;
  click_ids: Record<string, string>;
  status: "pendente" | "enviado" | "erro" | "expirado" | "ignorado";
  attempts: number;
  last_error: string | null;
  sent_at: string | null;
  created_at: string;
}

export type EgTrackingMethod = "ref" | "site_horario" | "meta_ctwa" | "kommo_nativo" | "sem_sinal";

export interface EgTrackingField {
  key: string;
  label: string;
  found: boolean;
  field_id: number | null;
  field_name: string | null;
  field_code: string | null;
  field_type: string | null;
  group_id: string | null;
  options: string[];
}

export interface EgTrackingAttribution {
  lead_id: number;
  method: EgTrackingMethod;
  ref_code: string | null;
  attribution: Record<string, string>;
  fields_written: string[];
  signals: string[];
  attempts: number;
  error: string | null;
  attributed_at: string;
  touches?: EgTrackingTouch[];
}

export interface EgTrackingSession {
  ref_code: string;
  attribution: Record<string, string>;
  landing_page: string | null;
  button: string | null;
  created_at: string;
  matched_lead_id: number | null;
  matched_at: string | null;
}

export interface EgTrackingOverview {
  kommo_subdomain: string | null;
  total_lead_fields: number;
  fields: EgTrackingField[];
  fields_error: string | null;
  counters: Record<string, number>;
  attributions: EgTrackingAttribution[];
  sessions: EgTrackingSession[];
  coverage: Record<"total" | "utm_campaign" | "utm_source" | "meta_ad" | "meta_campaign" | "gclid" | "fbclid" | "origem" | "any", number>;
  snapshot_synced_at: string | null;
  settings: EgTrackingSettings;
  pipelines: { id: number; name: string; statuses: { id: number; name: string }[] }[];
  conversions: { counters: Record<string, Record<string, number>>; recent: EgConversionEvent[] };
  utm_standard: Record<string, string>;
}

export interface EgTrackingReprocessResult {
  processed: number;
  fields_written: number;
  by_method: Partial<Record<EgTrackingMethod, number>>;
}
