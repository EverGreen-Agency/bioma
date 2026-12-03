import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Plus, Save, Sparkles, Trash2 } from "lucide-react";
import { fmtInt } from "../../data/univet/univetPortalData";
import { formatDateTime } from "../../components/KommoRealDashboard";
import { portalApi, type EgBiInsightItem } from "../../lib/portalApi";

const TONE_OPTIONS: { id: EgBiInsightItem["tone"]; label: string }[] = [
  { id: "destaque", label: "Destaque" },
  { id: "oportunidade", label: "Oportunidade" },
  { id: "risco", label: "Atenção" },
];

const MODE_OPTIONS: { id: "hybrid" | "manual_only" | "auto_only"; label: string }[] = [
  { id: "hybrid", label: "Híbrido (manuais + automáticas)" },
  { id: "manual_only", label: "Só manuais" },
  { id: "auto_only", label: "Só automáticas" },
];

const PERIOD_OPTIONS = [
  { id: 0, label: "Todo o histórico" },
  { id: 30, label: "Últimos 30 dias" },
  { id: 90, label: "Últimos 90 dias" },
  { id: 180, label: "Últimos 6 meses" },
];

function RenderAiMarkdown({ markdown }: { markdown: string }) {
  const lines = markdown.split(/\r?\n/);
  return (
    <div className="uvReportBox">
      {lines.map((raw, idx) => {
        const line = raw.trim();
        if (!line) return null;
        if (line.startsWith("### ") || line.startsWith("## ")) {
          return <h3 key={idx}>{line.replace(/^#{2,3}\s+/, "")}</h3>;
        }
        if (line.startsWith("- ") || line.startsWith("* ")) {
          return (
            <div key={idx} style={{ paddingLeft: 12 }}>
              • {line.slice(2).replace(/\*\*(.+?)\*\*/g, "$1")}
            </div>
          );
        }
        return <p key={idx}>{line.replace(/\*\*(.+?)\*\*/g, "$1")}</p>;
      })}
    </div>
  );
}

export function UnivetEgBiConfigTab({ slug, portalKey }: { slug: string; portalKey: string }) {
  const queryClient = useQueryClient();
  const settingsQuery = useQuery({
    queryKey: ["eg-bi-settings", slug, portalKey],
    queryFn: () => portalApi.biSettings(slug, portalKey),
  });

  const [hiddenIds, setHiddenIds] = useState<number[]>([]);
  const [insightsMode, setInsightsMode] = useState<"hybrid" | "manual_only" | "auto_only">("hybrid");
  const [manualInsights, setManualInsights] = useState<EgBiInsightItem[]>([]);
  const [analysisDays, setAnalysisDays] = useState(0);
  const [analysisSegment, setAnalysisSegment] = useState<"todos" | "odonto" | "medicina">("todos");
  const [feedbackMsg, setFeedbackMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [hydrated, setHydrated] = useState(false);

  useEffect(() => {
    if (settingsQuery.data && !hydrated) {
      setHiddenIds(settingsQuery.data.hidden_pipeline_ids ?? []);
      setInsightsMode(settingsQuery.data.insights_mode ?? "hybrid");
      setManualInsights(settingsQuery.data.manual_insights ?? []);
      setHydrated(true);
    }
  }, [settingsQuery.data, hydrated]);

  const saveMutation = useMutation({
    mutationFn: (payload: {
      hidden_pipeline_ids: number[];
      insights_mode: "hybrid" | "manual_only" | "auto_only";
      manual_insights: EgBiInsightItem[];
    }) => portalApi.saveBiSettings(slug, portalKey, payload),
    onSuccess: (updated) => {
      setHiddenIds(updated.hidden_pipeline_ids);
      setInsightsMode(updated.insights_mode);
      setManualInsights(updated.manual_insights);
      void queryClient.invalidateQueries({ queryKey: ["eg-bi-settings", slug] });
      void queryClient.invalidateQueries({ queryKey: ["portal-dashboard", slug] });
      setFeedbackMsg({ ok: true, text: "Configurações salvas e aplicadas ao painel Dados Reais." });
    },
    onError: (err) => {
      setFeedbackMsg({ ok: false, text: err instanceof Error ? err.message : "Erro ao salvar configurações." });
    },
  });

  const aiMutation = useMutation({
    mutationFn: () =>
      portalApi.generateBiAiAnalysis(slug, portalKey, { days: analysisDays, segment: analysisSegment }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["eg-bi-settings", slug] });
      setFeedbackMsg({ ok: true, text: "Análise executiva completa gerada com os dados atuais do painel." });
    },
    onError: (err) => {
      setFeedbackMsg({ ok: false, text: err instanceof Error ? err.message : "Falha ao gerar análise com IA." });
    },
  });

  const togglePipeline = (pipelineId: number) => {
    setHiddenIds((prev) =>
      prev.includes(pipelineId) ? prev.filter((id) => id !== pipelineId) : [...prev, pipelineId],
    );
  };

  const addManualInsight = () => {
    setManualInsights((prev) => [
      ...prev,
      {
        id: `manual-${Date.now()}`,
        tone: "destaque",
        title: "",
        body: "",
        metric: "",
        metric_label: "",
        enabled: true,
      },
    ]);
  };

  const updateManualInsight = (index: number, patch: Partial<EgBiInsightItem>) => {
    setManualInsights((prev) => prev.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  };

  const removeManualInsight = (index: number) => {
    setManualInsights((prev) => prev.filter((_, i) => i !== index));
  };

  const handleSave = () => {
    setFeedbackMsg(null);
    saveMutation.mutate({
      hidden_pipeline_ids: hiddenIds,
      insights_mode: insightsMode,
      manual_insights: manualInsights.filter((m) => m.title.trim() && m.body.trim()),
    });
  };

  const handleApplyAiInsights = () => {
    const suggested = latestReport?.suggested_insights ?? [];
    if (suggested.length === 0) return;
    setManualInsights(suggested);
    setInsightsMode("manual_only");
    saveMutation.mutate({
      hidden_pipeline_ids: hiddenIds,
      insights_mode: "manual_only",
      manual_insights: suggested,
    });
  };

  const availablePipelines = settingsQuery.data?.available_pipelines ?? [];
  const latestReport = aiMutation.data ?? settingsQuery.data?.latest_ai_report ?? null;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 22 }}>
      {feedbackMsg && (
        <div className={`uvNotice ${feedbackMsg.ok ? "uvNoticeOk" : "uvNoticeError"}`} role="status">
          <p>
            {feedbackMsg.ok ? <CheckCircle2 size={14} /> : <AlertTriangle size={14} />} {feedbackMsg.text}
          </p>
        </div>
      )}

      {/* 1. Funis visíveis no BI Executivo */}
      <section className="uvCard">
        <div className="uvCardHeader">
          <div>
            <h3 className="uvCardTitle">Funis do Kommo exibidos em "Dados Reais"</h3>
            <p className="uvCardSubtitle">
              Escolha quais pipelines aparecem na seção de etapas para os executivos (ex.: desmarcar funis de teste como LAB — Maia ou Pós Venda).
            </p>
          </div>
          <button
            type="button"
            className="uvBtnPrimary"
            disabled={saveMutation.isPending || settingsQuery.isLoading}
            onClick={handleSave}
          >
            <Save size={14} />
            {saveMutation.isPending ? "Salvando..." : "Salvar configurações"}
          </button>
        </div>

        {availablePipelines.length > 0 ? (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 12 }}>
            {availablePipelines.map((pipe) => {
              const visible = !hiddenIds.includes(pipe.id);
              return (
                <label
                  key={pipe.id}
                  style={{
                    display: "flex",
                    alignItems: "flex-start",
                    gap: 10,
                    padding: "12px 14px",
                    borderRadius: 10,
                    cursor: "pointer",
                    background: visible ? "var(--uv-surface-2)" : "rgba(255,255,255,0.02)",
                    border: visible ? "1px solid rgba(39, 174, 130, 0.38)" : "1px solid var(--uv-line)",
                    opacity: visible ? 1 : 0.68,
                  }}
                >
                  <input
                    type="checkbox"
                    checked={visible}
                    onChange={() => togglePipeline(pipe.id)}
                    style={{ marginTop: 3, accentColor: "var(--uv-accent)", width: 15, height: 15 }}
                  />
                  <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                    <strong style={{ fontSize: 13.5 }}>{pipe.name}</strong>
                    <span style={{ fontSize: 12, color: "var(--uv-text-3)" }}>
                      {fmtInt(pipe.leads)} leads · {fmtInt(pipe.won)} ganhos · {fmtInt(pipe.lost)} perdidos
                    </span>
                  </div>
                </label>
              );
            })}
          </div>
        ) : (
          <p className="uvEmpty">Carregando funis do Kommo...</p>
        )}
      </section>

      {/* 2. Curadoria de Leituras do Período (Demonstrativo) */}
      <section className="uvCard">
        <div className="uvCardHeader">
          <div>
            <h3 className="uvCardTitle">Demonstrativo · Configurar "Leituras do período"</h3>
            <p className="uvCardSubtitle">
              Ajuste o modo de exibição e redija leituras executivas que dependem de contexto humano (ou gere rascunhos pela IA abaixo).
            </p>
          </div>
          <div className="uvControlGroup">
            <select
              className="uvInput"
              value={insightsMode}
              onChange={(e) => setInsightsMode(e.target.value as "hybrid" | "manual_only" | "auto_only")}
              style={{
                padding: "6px 10px",
                borderRadius: 8,
                background: "var(--uv-surface-2)",
                border: "1px solid var(--uv-line-strong)",
                color: "var(--uv-text)",
                fontSize: 12.5,
              }}
            >
              {MODE_OPTIONS.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
            <button type="button" className="uvBtnSecondary" onClick={addManualInsight}>
              <Plus size={14} /> Nova leitura
            </button>
          </div>
        </div>

        {manualInsights.length === 0 ? (
          <div className="uvEmpty">
            Nenhuma leitura manual cadastrada. No modo atual, o painel exibe as leituras automáticas calculadas sobre Kommo, Nomus e Mídia.
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            {manualInsights.map((item, idx) => (
              <div
                key={item.id || idx}
                style={{
                  padding: 14,
                  borderRadius: 10,
                  background: "var(--uv-surface-2)",
                  border: "1px solid var(--uv-line)",
                  display: "flex",
                  flexDirection: "column",
                  gap: 10,
                }}
              >
                <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
                  <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, color: "var(--uv-text-2)" }}>
                    <input
                      type="checkbox"
                      checked={item.enabled}
                      onChange={(e) => updateManualInsight(idx, { enabled: e.target.checked })}
                      style={{ accentColor: "var(--uv-accent)" }}
                    />
                    Ativa
                  </label>
                  <select
                    value={item.tone}
                    onChange={(e) => updateManualInsight(idx, { tone: e.target.value as EgBiInsightItem["tone"] })}
                    style={{
                      padding: "5px 8px",
                      borderRadius: 6,
                      background: "var(--uv-surface-3)",
                      border: "1px solid var(--uv-line-strong)",
                      color: "var(--uv-text)",
                      fontSize: 12,
                    }}
                  >
                    {TONE_OPTIONS.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.label}
                      </option>
                    ))}
                  </select>
                  <input
                    type="text"
                    placeholder="Título curto (ex.: Prioridade da semana em Meta Ads)"
                    value={item.title}
                    onChange={(e) => updateManualInsight(idx, { title: e.target.value })}
                    style={{
                      flex: "1 1 240px",
                      padding: "6px 10px",
                      borderRadius: 6,
                      background: "var(--uv-surface)",
                      border: "1px solid var(--uv-line-strong)",
                      color: "var(--uv-text)",
                      fontSize: 13,
                    }}
                  />
                  <input
                    type="text"
                    placeholder="Métrica (ex.: R$ 622)"
                    value={item.metric}
                    onChange={(e) => updateManualInsight(idx, { metric: e.target.value })}
                    style={{
                      width: 110,
                      padding: "6px 10px",
                      borderRadius: 6,
                      background: "var(--uv-surface)",
                      border: "1px solid var(--uv-line-strong)",
                      color: "var(--uv-text)",
                      fontSize: 12.5,
                    }}
                  />
                  <input
                    type="text"
                    placeholder="Rótulo (ex.: sem lead)"
                    value={item.metric_label}
                    onChange={(e) => updateManualInsight(idx, { metric_label: e.target.value })}
                    style={{
                      width: 150,
                      padding: "6px 10px",
                      borderRadius: 6,
                      background: "var(--uv-surface)",
                      border: "1px solid var(--uv-line-strong)",
                      color: "var(--uv-text)",
                      fontSize: 12.5,
                    }}
                  />
                  <button
                    type="button"
                    className="uvBtnGhost"
                    onClick={() => removeManualInsight(idx)}
                    title="Remover leitura"
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
                <textarea
                  rows={2}
                  placeholder="Descrição executiva objetiva (1 a 2 frases)..."
                  value={item.body}
                  onChange={(e) => updateManualInsight(idx, { body: e.target.value })}
                  style={{
                    width: "100%",
                    padding: "8px 10px",
                    borderRadius: 6,
                    background: "var(--uv-surface)",
                    border: "1px solid var(--uv-line-strong)",
                    color: "var(--uv-text)",
                    fontSize: 12.5,
                    resize: "vertical",
                  }}
                />
              </div>
            ))}
          </div>
        )}
      </section>

      {/* 3. Análise Completa com IA de Todos os Dados do Painel */}
      <section className="uvCard">
        <div className="uvCardHeader">
          <div>
            <h3 className="uvCardTitle">Análise Executiva com IA · Todos os Dados Integrados</h3>
            <p className="uvCardSubtitle">
              Lê Kommo CRM, Nomus ERP, Google Ads, Meta Ads, Criativos, Instagram Orgânico, Search Console e GA4 juntos e gera um parecer executivo.
            </p>
          </div>
          <div className="uvControlGroup">
            <select
              value={analysisSegment}
              onChange={(e) => setAnalysisSegment(e.target.value as "todos" | "odonto" | "medicina")}
              style={{
                padding: "6px 10px",
                borderRadius: 8,
                background: "var(--uv-surface-2)",
                border: "1px solid var(--uv-line-strong)",
                color: "var(--uv-text)",
                fontSize: 12.5,
              }}
            >
              <option value="todos">Geral</option>
              <option value="odonto">Odonto</option>
              <option value="medicina">Medicina</option>
            </select>
            <select
              value={analysisDays}
              onChange={(e) => setAnalysisDays(Number(e.target.value))}
              style={{
                padding: "6px 10px",
                borderRadius: 8,
                background: "var(--uv-surface-2)",
                border: "1px solid var(--uv-line-strong)",
                color: "var(--uv-text)",
                fontSize: 12.5,
              }}
            >
              {PERIOD_OPTIONS.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="uvBtnPrimary"
              disabled={aiMutation.isPending}
              onClick={() => aiMutation.mutate()}
            >
              <Sparkles size={14} />
              {aiMutation.isPending ? "Analisando painel..." : "Gerar Análise com IA"}
            </button>
          </div>
        </div>

        {latestReport ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
              <span style={{ fontSize: 12, color: "var(--uv-text-3)" }}>
                Gerado em {formatDateTime(latestReport.generated_at)} · Modelo: <code>{latestReport.model}</code>
              </span>
              {(latestReport.suggested_insights?.length ?? 0) > 0 && (
                <button
                  type="button"
                  className="uvBtnSecondary"
                  disabled={saveMutation.isPending}
                  onClick={handleApplyAiInsights}
                >
                  <Sparkles size={13} /> Aplicar leituras sugeridas em "Dados Reais"
                </button>
              )}
            </div>

            {latestReport.markdown_report && <RenderAiMarkdown markdown={latestReport.markdown_report} />}
          </div>
        ) : (
          <div className="uvEmpty">
            Nenhuma análise gerada ainda. Clique em <strong>Gerar Análise com IA</strong> para cruzar todos os blocos reais do painel.
          </div>
        )}
      </section>
    </div>
  );
}
