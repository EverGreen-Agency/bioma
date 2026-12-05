import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Download, RefreshCw, Save } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { formatDateTime } from "../../components/KommoRealDashboard";
import { fmtInt } from "../../data/univet/univetPortalData";
import {
  portalApi,
  type EgConversionEvent,
  type EgGoogleConversionsConfig,
  type EgMetaConversionsConfig,
  type EgTrackingOverview,
  type EgTrackingSettingsInput,
} from "../../lib/portalApi";

const EMPTY_GOOGLE: EgGoogleConversionsConfig = {
  enabled: false,
  customer_id: "",
  login_customer_id: "",
  qualified_action_id: "",
  purchase_action_id: "",
  qualified_name: "",
  purchase_name: "",
};
const EMPTY_META: EgMetaConversionsConfig = {
  enabled: false,
  pixel_id: "",
  test_event_code: "",
  has_token: false,
  token_hint: null,
  access_token: "",
  clear_token: false,
};

const STATUS_META: Record<EgConversionEvent["status"], { label: string; color: string }> = {
  pendente: { label: "Na fila", color: "var(--uv-text-2)" },
  enviado: { label: "Enviado", color: "var(--uv-accent-ink)" },
  erro: { label: "Erro", color: "var(--uv-danger, #ff8a80)" },
  expirado: { label: "Fora do prazo", color: "var(--uv-text-3)" },
  ignorado: { label: "Ignorado", color: "var(--uv-text-3)" },
};

const inputStyle = {
  padding: "7px 10px",
  borderRadius: 8,
  background: "var(--uv-surface-2)",
  border: "1px solid var(--uv-line-strong)",
  color: "var(--uv-text)",
  fontSize: 13,
  width: "100%",
} as const;

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label style={{ display: "flex", flexDirection: "column", gap: 5, fontSize: 12.5, color: "var(--uv-text-2)" }}>
      <span>{label}</span>
      {children}
      {hint && <span style={{ fontSize: 11.5, color: "var(--uv-text-3)" }}>{hint}</span>}
    </label>
  );
}

function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: 13, cursor: "pointer" }}>
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        style={{ accentColor: "var(--uv-accent)", width: 15, height: 15 }}
      />
      {label}
    </label>
  );
}

export function UnivetEgTrackingConversions({
  slug,
  portalKey,
  data,
}: {
  slug: string;
  portalKey: string;
  data: EgTrackingOverview;
}) {
  const queryClient = useQueryClient();
  const [form, setForm] = useState<EgTrackingSettingsInput>({
    attribution_model: "first_touch",
    qualified_status_ids: [],
    google_conversions: EMPTY_GOOGLE,
    meta_conversions: EMPTY_META,
  });
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    const s = data.settings;
    setForm({
      attribution_model: s.attribution_model ?? "first_touch",
      qualified_status_ids: s.qualified_status_ids ?? [],
      google_conversions: { ...EMPTY_GOOGLE, ...(s.google_conversions ?? {}) },
      meta_conversions: {
        ...EMPTY_META,
        ...(s.meta_conversions ?? {}),
        access_token: "",
        clear_token: false,
      },
    });
  }, [data.settings]);

  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["eg-tracking", slug] });

  const save = useMutation({
    mutationFn: () => portalApi.saveTrackingSettings(slug, portalKey, form),
    onSuccess: () => {
      setFeedback({ ok: true, text: "Configuração salva. O BI e a fila de conversões já usam os novos valores." });
      refresh();
      void queryClient.invalidateQueries({ queryKey: ["portal-dashboard", slug] });
    },
    onError: (err) => setFeedback({ ok: false, text: err instanceof Error ? err.message : "Falha ao salvar." }),
  });

  const backfill = useMutation({
    mutationFn: () => portalApi.backfillConversions(slug, portalKey, 30),
    onSuccess: (res) => {
      setFeedback({
        ok: true,
        text: `${fmtInt(res.candidates)} leads ganhos/qualificados em 30 dias · ${fmtInt(res.with_click_id)} com identificador de clique · ${fmtInt(res.enqueued)} novos na fila.`,
      });
      refresh();
    },
    onError: (err) => setFeedback({ ok: false, text: err instanceof Error ? err.message : "Falha ao gerar a fila." }),
  });

  const download = useMutation({
    mutationFn: () => portalApi.downloadGoogleConversionsCsv(slug, portalKey),
    onSuccess: (blob) => {
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `conversoes-google-${slug}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    },
    onError: (err) => setFeedback({ ok: false, text: err instanceof Error ? err.message : "Falha ao exportar." }),
  });

  const totals = useMemo(() => {
    const out = { pendente: 0, enviado: 0, erro: 0, expirado: 0 };
    for (const bucket of Object.values(data.conversions.counters)) {
      for (const [st, n] of Object.entries(bucket)) {
        if (st in out) out[st as keyof typeof out] += n;
      }
    }
    return out;
  }, [data.conversions.counters]);

  const toggleStage = (id: number) =>
    setForm((f) => ({
      ...f,
      qualified_status_ids: f.qualified_status_ids.includes(id)
        ? f.qualified_status_ids.filter((x) => x !== id)
        : [...f.qualified_status_ids, id],
    }));
  const setGoogle = (patch: Partial<EgGoogleConversionsConfig>) =>
    setForm((f) => ({ ...f, google_conversions: { ...f.google_conversions, ...patch } }));
  const setMeta = (patch: Partial<EgMetaConversionsConfig>) =>
    setForm((f) => ({ ...f, meta_conversions: { ...f.meta_conversions, ...patch } }));

  return (
    <>
      {feedback && (
        <div className={`uvNotice ${feedback.ok ? "uvNoticeOk" : "uvNoticeError"}`} role="status">
          <p>
            {feedback.ok ? <CheckCircle2 size={14} /> : <AlertTriangle size={14} />} {feedback.text}
          </p>
        </div>
      )}

      <section className="uvCard">
        <div className="uvCardHeader">
          <div>
            <h3 className="uvCardTitle">Atribuição e conversões · configuração</h3>
            <p className="uvCardSubtitle">
              Qual anúncio recebe o crédito no BI, quais etapas contam como lead qualificado e para onde devolver as
              conversões.
            </p>
          </div>
          <div className="uvControlGroup">
            <button type="button" className="uvBtnPrimary" disabled={save.isPending} onClick={() => save.mutate()}>
              <Save size={14} /> {save.isPending ? "Salvando..." : "Salvar configuração"}
            </button>
          </div>
        </div>

        <div style={{ display: "grid", gap: 18 }}>
          <div style={{ display: "grid", gap: 8 }}>
            <strong style={{ fontSize: 13.5 }}>Modelo de atribuição do BI</strong>
            <div className="uvSegmented" role="radiogroup" aria-label="Modelo de atribuição">
              {(
                [
                  ["first_touch", "Primeiro toque · quem trouxe o cliente"],
                  ["last_touch", "Último toque · o que fez voltar"],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  role="radio"
                  className="uvSegmentedBtn"
                  aria-pressed={form.attribution_model === id}
                  onClick={() => setForm((f) => ({ ...f, attribution_model: id }))}
                >
                  {label}
                </button>
              ))}
            </div>
            <span style={{ fontSize: 12, color: "var(--uv-text-3)" }}>
              Define a campanha que recebe leads, pedidos e receita na tabela de campanhas. O histórico completo fica
              guardado; trocar o modelo recalcula o painel sem perder nada.
            </span>
          </div>

          <div style={{ display: "grid", gap: 8 }}>
            <strong style={{ fontSize: 13.5 }}>Etapas que contam como "lead qualificado"</strong>
            {data.pipelines.length === 0 ? (
              <span className="uvEmpty">Sincronize os leads do Kommo para listar as etapas.</span>
            ) : (
              <div style={{ display: "grid", gap: 10, gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))" }}>
                {data.pipelines.map((p) => (
                  <div key={p.id} style={{ display: "grid", gap: 6 }}>
                    <span style={{ fontSize: 12, color: "var(--uv-text-3)" }}>{p.name}</span>
                    {p.statuses.map((st) => (
                      <Toggle
                        key={st.id}
                        checked={form.qualified_status_ids.includes(st.id)}
                        onChange={() => toggleStage(st.id)}
                        label={st.name}
                      />
                    ))}
                  </div>
                ))}
              </div>
            )}
            <span style={{ fontSize: 12, color: "var(--uv-text-3)" }}>
              "Venda ganha" sempre gera a conversão de compra, com o valor do lead.
            </span>
          </div>

          <div style={{ display: "grid", gap: 10, gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))" }}>
            <div style={{ display: "grid", gap: 10, padding: 14, borderRadius: 10, border: "1px solid var(--uv-line)" }}>
              <Toggle
                checked={form.google_conversions.enabled}
                onChange={(v) => setGoogle({ enabled: v })}
                label="Devolver conversões ao Google Ads (leads com gclid)"
              />
              <Field label="ID da conta Google Ads" hint="10 dígitos, sem traços">
                <input style={inputStyle} value={form.google_conversions.customer_id} onChange={(e) => setGoogle({ customer_id: e.target.value })} />
              </Field>
              <Field label="ID da conta administradora (MCC)" hint="Opcional: só se o acesso for por MCC">
                <input style={inputStyle} value={form.google_conversions.login_customer_id} onChange={(e) => setGoogle({ login_customer_id: e.target.value })} />
              </Field>
              <Field label="ID da ação de conversão · lead qualificado" hint="Ação do tipo “Importação de cliques”">
                <input style={inputStyle} value={form.google_conversions.qualified_action_id} onChange={(e) => setGoogle({ qualified_action_id: e.target.value })} />
              </Field>
              <Field label="ID da ação de conversão · venda">
                <input style={inputStyle} value={form.google_conversions.purchase_action_id} onChange={(e) => setGoogle({ purchase_action_id: e.target.value })} />
              </Field>
              <Field label="Nome exato das ações (para o CSV)" hint="Qualificado / Venda — como aparecem no Google Ads">
                <div style={{ display: "grid", gap: 6, gridTemplateColumns: "1fr 1fr" }}>
                  <input style={inputStyle} placeholder="Lead qualificado Kommo" value={form.google_conversions.qualified_name} onChange={(e) => setGoogle({ qualified_name: e.target.value })} />
                  <input style={inputStyle} placeholder="Venda Kommo" value={form.google_conversions.purchase_name} onChange={(e) => setGoogle({ purchase_name: e.target.value })} />
                </div>
              </Field>
            </div>

            <div style={{ display: "grid", gap: 10, padding: 14, borderRadius: 10, border: "1px solid var(--uv-line)", alignContent: "start" }}>
              <Toggle
                checked={form.meta_conversions.enabled}
                onChange={(v) => setMeta({ enabled: v })}
                label="Devolver conversões à Meta (leads que vieram pelo site)"
              />
              <Field label="ID do pixel / conjunto de dados" hint="O mesmo pixel do site">
                <input style={inputStyle} value={form.meta_conversions.pixel_id} onChange={(e) => setMeta({ pixel_id: e.target.value })} />
              </Field>
              <Field
                label="Token da Conversions API (deste cliente)"
                hint={
                  form.meta_conversions.has_token
                    ? `Token próprio salvo (${form.meta_conversions.token_hint ?? "cifrado"}). Preencha só para substituir.`
                    : "Opcional: fica criptografado para este cliente. Se vazio, usa o System User da agência."
                }
              >
                <input
                  type="password"
                  autoComplete="off"
                  style={inputStyle}
                  placeholder={form.meta_conversions.has_token ? "Deixe em branco para manter o salvo" : "EAA..."}
                  value={form.meta_conversions.access_token ?? ""}
                  onChange={(e) => setMeta({ access_token: e.target.value, clear_token: false })}
                />
              </Field>
              {form.meta_conversions.has_token && (
                <Toggle
                  checked={Boolean(form.meta_conversions.clear_token)}
                  onChange={(v) => setMeta({ clear_token: v, access_token: v ? "" : form.meta_conversions.access_token })}
                  label="Remover token próprio ao salvar (voltar para o da agência)"
                />
              )}
              <Field label="Código de teste (opcional)" hint="Do Gerenciador de Eventos → Testar eventos. Apague depois de validar.">
                <input style={inputStyle} value={form.meta_conversions.test_event_code} onChange={(e) => setMeta({ test_event_code: e.target.value })} />
              </Field>
              <p style={{ fontSize: 12, color: "var(--uv-text-3)", margin: 0 }}>
                Leads de anúncio direto para o WhatsApp não entram aqui: a CAPI nativa do Kommo envia esses, e mandar
                pelos dois lados duplicaria a conversão.
              </p>
            </div>
          </div>
        </div>
      </section>

      <section className="uvCard">
        <div className="uvCardHeader">
          <div>
            <h3 className="uvCardTitle">Conversões devolvidas às plataformas</h3>
            <p className="uvCardSubtitle">
              Lead qualificado e venda ganha no Kommo viram conversão no Google Ads e na Meta (telefone vai
              criptografado). O worker envia a cada ciclo; o CSV serve para importar manualmente no Google Ads.
            </p>
          </div>
          <div className="uvControlGroup">
            <button type="button" className="uvBtnSecondary" disabled={backfill.isPending} onClick={() => backfill.mutate()}>
              <RefreshCw size={14} className={backfill.isPending ? "uvSpin" : undefined} />
              {backfill.isPending ? "Gerando..." : "Gerar fila dos últimos 30 dias"}
            </button>
            <button type="button" className="uvBtnGhost" disabled={download.isPending} onClick={() => download.mutate()}>
              <Download size={14} /> CSV Google Ads
            </button>
          </div>
        </div>
        <div className="uvKpiRow">
          {(
            [
              ["Na fila", totals.pendente, "aguardando o próximo ciclo"],
              ["Enviadas", totals.enviado, "aceitas pela plataforma"],
              ["Com erro", totals.erro, "o motivo aparece na lista"],
              ["Fora do prazo", totals.expirado, "Meta só aceita até 7 dias"],
            ] as const
          ).map(([label, value, caption]) => (
            <div key={label} className="uvTile">
              <div className="uvTileLabel">{label}</div>
              <div className="uvTileValue">{fmtInt(value)}</div>
              <div className="uvTileFoot">
                <span>{caption}</span>
              </div>
            </div>
          ))}
        </div>
        {data.conversions.recent.length === 0 ? (
          <p className="uvEmpty">
            Nenhuma conversão na fila. Ative Google e/ou Meta acima, marque as etapas de lead qualificado e use "Gerar
            fila" para o histórico; daqui em diante o webhook do Kommo alimenta sozinho.
          </p>
        ) : (
          <div className="uvTableWrap">
            <table className="uvTable">
              <thead>
                <tr>
                  <th>Lead</th>
                  <th>Plataforma</th>
                  <th>Evento</th>
                  <th className="uvNum">Valor</th>
                  <th>Status</th>
                  <th>Quando</th>
                </tr>
              </thead>
              <tbody>
                {data.conversions.recent.map((ev) => (
                  <tr key={ev.id}>
                    <td>#{ev.lead_id}</td>
                    <td>{ev.platform === "google_ads" ? "Google Ads" : "Meta"}</td>
                    <td>{ev.event_name === "purchase" ? "Venda" : "Lead qualificado"}</td>
                    <td className="uvNum">{ev.value != null ? ev.value.toLocaleString("pt-BR", { style: "currency", currency: ev.currency || "BRL" }) : "—"}</td>
                    <td>
                      <span style={{ color: STATUS_META[ev.status]?.color }}>{STATUS_META[ev.status]?.label ?? ev.status}</span>
                      {ev.last_error && (
                        <div style={{ fontSize: 11.5, color: "var(--uv-text-3)", marginTop: 2, maxWidth: 360 }}>{ev.last_error}</div>
                      )}
                    </td>
                    <td style={{ whiteSpace: "nowrap", fontSize: 12.5 }}>{formatDateTime(ev.sent_at ?? ev.event_time)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
