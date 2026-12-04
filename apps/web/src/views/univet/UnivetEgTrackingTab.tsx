import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, CircleDashed, ExternalLink, RefreshCw } from "lucide-react";
import { useState } from "react";
import { formatDateTime } from "../../components/KommoRealDashboard";
import { fmtInt } from "../../data/univet/univetPortalData";
import { portalApi, type EgTrackingMethod, type EgTrackingTouch } from "../../lib/portalApi";
import { UnivetEgTrackingConversions } from "./UnivetEgTrackingConversions";

const METHOD_META: Record<EgTrackingMethod, { label: string; color: string; bg: string; border: string }> = {
  ref: {
    label: "Site → WhatsApp (código)",
    color: "var(--uv-accent-ink)",
    bg: "rgba(39, 174, 130, 0.12)",
    border: "rgba(39, 174, 130, 0.3)",
  },
  site_horario: {
    label: "Site → WhatsApp (por horário)",
    color: "#d9c27a",
    bg: "rgba(217, 194, 122, 0.1)",
    border: "rgba(217, 194, 122, 0.3)",
  },
  meta_ctwa: {
    label: "Meta Click-to-WhatsApp",
    color: "#8fb8ff",
    bg: "rgba(88, 140, 255, 0.12)",
    border: "rgba(88, 140, 255, 0.3)",
  },
  kommo_nativo: {
    label: "UTM já no Kommo",
    color: "var(--uv-text-2)",
    bg: "rgba(255, 255, 255, 0.04)",
    border: "var(--uv-line-strong)",
  },
  sem_sinal: {
    label: "Sem sinal de origem",
    color: "var(--uv-text-3)",
    bg: "transparent",
    border: "var(--uv-line)",
  },
};

function MethodPill({ method }: { method: EgTrackingMethod }) {
  const meta = METHOD_META[method] ?? METHOD_META.sem_sinal;
  return (
    <span
      className="uvChip"
      style={{ marginLeft: 0, color: meta.color, background: meta.bg, borderColor: meta.border, whiteSpace: "nowrap" }}
    >
      {meta.label}
    </span>
  );
}

function Tile({ label, value, caption }: { label: string; value: string; caption: string }) {
  return (
    <div className="uvTile">
      <div className="uvTileLabel">{label}</div>
      <div className="uvTileValue">{value}</div>
      <div className="uvTileFoot">
        <span>{caption}</span>
      </div>
    </div>
  );
}

function touchLabel(t: EgTrackingTouch): string {
  const platform = t.platform === "meta" ? "Meta" : t.platform === "google" ? "Google" : t.platform === "site" ? "Site direto" : t.platform === "ia" ? "IA" : "Outro";
  const campaign = t.campaign_name || t.utm?.campaign || t.campaign_id;
  return campaign ? `${platform} · ${campaign}` : platform;
}

function CoverageBar({ label, value, total, hint }: { label: string; value: number; total: number; hint: string }) {
  const pct = total > 0 ? Math.round((value / total) * 1000) / 10 : 0;
  return (
    <div style={{ display: "grid", gap: 5 }}>
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
        <span>{label}</span>
        <span style={{ fontVariantNumeric: "tabular-nums", color: "var(--uv-text-2)" }}>
          {fmtInt(value)} <span style={{ color: "var(--uv-text-3)" }}>({pct.toLocaleString("pt-BR")}%)</span>
        </span>
      </div>
      <div style={{ height: 6, borderRadius: 999, background: "var(--uv-surface-2)", overflow: "hidden" }}>
        <div
          style={{
            width: `${Math.min(100, pct)}%`,
            height: "100%",
            background: "var(--uv-accent)",
            borderRadius: 999,
            transition: "width 0.4s cubic-bezier(0.2, 0.8, 0.2, 1)",
          }}
        />
      </div>
      <span style={{ fontSize: 11.5, color: "var(--uv-text-3)" }}>{hint}</span>
    </div>
  );
}

function sourceLabel(attribution: Record<string, string>): string {
  const parts = [attribution.utm_source, attribution.utm_medium].filter(Boolean);
  if (parts.length) return parts.join(" / ");
  if (attribution.gclid) return "google / gclid";
  if (attribution.fbclid) return "meta / fbclid";
  return "direto";
}

export function UnivetEgTrackingTab({ slug, portalKey }: { slug: string; portalKey: string }) {
  const queryClient = useQueryClient();
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);
  const overview = useQuery({
    queryKey: ["eg-tracking", slug, portalKey],
    queryFn: () => portalApi.trackingOverview(slug, portalKey),
  });

  const reprocess = useMutation({
    mutationFn: () => portalApi.trackingReprocess(slug, portalKey, 30),
    onSuccess: (res) => {
      const parts = Object.entries(res.by_method)
        .map(([method, total]) => `${METHOD_META[method as EgTrackingMethod]?.label ?? method}: ${total}`)
        .join(" · ");
      setFeedback({
        ok: true,
        text: `${fmtInt(res.processed)} leads lidos, ${fmtInt(res.fields_written)} campos gravados no Kommo.${parts ? ` ${parts}.` : ""}`,
      });
      void queryClient.invalidateQueries({ queryKey: ["eg-tracking", slug] });
    },
    onError: (err) => setFeedback({ ok: false, text: err instanceof Error ? err.message : "Falha ao reprocessar." }),
  });

  if (overview.isLoading) {
    return (
      <>
        <div className="uvSkeleton" style={{ height: 120 }} />
        <div className="uvSkeleton" style={{ height: 320 }} />
      </>
    );
  }

  if (overview.isError || !overview.data) {
    return (
      <div className="uvNotice uvNoticeError" role="alert">
        <h4>
          <AlertTriangle size={15} /> Não foi possível ler o rastreamento
        </h4>
        <p>{overview.error instanceof Error ? overview.error.message : "Erro desconhecido."}</p>
      </div>
    );
  }

  const data = overview.data;
  const c = data.counters;
  const missing = data.fields.filter((f) => !f.found && f.key !== "ctwa_clid" && f.key !== "gbraid" && f.key !== "wbraid");
  const kommoLead = (id: number) => (data.kommo_subdomain ? `https://${data.kommo_subdomain}.kommo.com/leads/detail/${id}` : null);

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
            <h3 className="uvCardTitle">Origem dos leads · UTMs no Kommo</h3>
            <p className="uvCardSubtitle">
              A cada mensagem nova o Bioma procura o código invisível que o site coloca na mensagem do WhatsApp, os
              campos de anúncio que o próprio Kommo preenche (Meta) ou, por último, o clique no site logo antes da
              conversa. Grava utm_*, gclid/fbclid e Origem do lead só nos campos vazios. Nada é sobrescrito.
            </p>
          </div>
          <div className="uvControlGroup">
            <button
              type="button"
              className="uvBtnPrimary"
              disabled={reprocess.isPending}
              onClick={() => {
                setFeedback(null);
                reprocess.mutate();
              }}
            >
              <RefreshCw size={14} className={reprocess.isPending ? "uvSpin" : undefined} />
              {reprocess.isPending ? "Lendo conversas..." : "Reprocessar últimos 30 leads"}
            </button>
          </div>
        </div>
        <div className="uvKpiRow">
          <Tile
            label="Cliques no WhatsApp do site"
            value={fmtInt(c.sessions_last_30d ?? 0)}
            caption={`últimos 30 dias · ${fmtInt(c.sessions_total ?? 0)} no total`}
          />
          <Tile
            label="Clique do site → lead"
            value={fmtInt(c.sessions_matched ?? 0)}
            caption={`${fmtInt(c.leads_ref ?? 0)} pelo código · ${fmtInt(c.leads_site_horario ?? 0)} por horário`}
          />
          <Tile
            label="Meta Click-to-WhatsApp"
            value={fmtInt(c.leads_meta_ctwa ?? 0)}
            caption="leads com anúncio identificado"
          />
          <Tile
            label="Sem sinal de origem"
            value={fmtInt(c.leads_sem_sinal ?? 0)}
            caption={`${fmtInt(c.leads_kommo_nativo ?? 0)} já tinham UTM no Kommo`}
          />
        </div>
      </section>

      <section className="uvCard">
        <div className="uvCardHeader">
          <div>
            <h3 className="uvCardTitle">O que os leads estão trazendo de origem</h3>
            <p className="uvCardSubtitle">
              Leitura dos {fmtInt(data.coverage.total)} leads externos da última sincronização
              {data.snapshot_synced_at ? ` (${formatDateTime(data.snapshot_synced_at)})` : ""}. Só leitura: nada é gravado
              no Kommo. Sincronize os leads na aba de Operação para atualizar.
            </p>
          </div>
        </div>
        <div style={{ display: "grid", gap: 16, gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))" }}>
          <CoverageBar label="Com qualquer dado de anúncio ou UTM" value={data.coverage.any} total={data.coverage.total} hint="UTM, ID de anúncio Meta ou clique Google/Meta" />
          <CoverageBar label="utm_campaign preenchida" value={data.coverage.utm_campaign} total={data.coverage.total} hint="Liga o lead à campanha no BI" />
          <CoverageBar label="Anúncio Meta (Kommo nativo)" value={data.coverage.meta_ad} total={data.coverage.total} hint="Meta Ads ad ID: anúncio direto para o WhatsApp" />
          <CoverageBar label="Campanha Meta (Kommo nativo)" value={data.coverage.meta_campaign} total={data.coverage.total} hint="Exige a autorização de dados de anúncio no Kommo" />
          <CoverageBar label="Clique Google (gclid)" value={data.coverage.gclid} total={data.coverage.total} hint="Permite devolver vendas ao Google Ads" />
          <CoverageBar label="Origem do lead preenchida" value={data.coverage.origem} total={data.coverage.total} hint="Campo de lista do Kommo" />
        </div>
      </section>

      <section className="uvCard">
        <div className="uvCardHeader">
          <div>
            <h3 className="uvCardTitle">Campos de tracking encontrados no Kommo</h3>
            <p className="uvCardSubtitle">
              {fmtInt(data.total_lead_fields)} campos de lead lidos (todas as páginas, incluindo o grupo Estatística).
              {missing.length > 0
                ? ` Faltam ${missing.length}: crie-os no Kommo (Configurações → Campos) ou o valor fica só no Bioma.`
                : " Todos os campos principais existem."}
            </p>
          </div>
        </div>
        {data.fields_error ? (
          <div className="uvNotice uvNoticeError" role="alert">
            <p>
              <AlertTriangle size={14} /> O Kommo recusou a leitura dos campos: {data.fields_error}
            </p>
          </div>
        ) : data.fields.length === 0 ? (
          <p className="uvEmpty">Kommo não conectado para este cliente.</p>
        ) : (
          <div className="uvTableWrap">
            <table className="uvTable">
              <thead>
                <tr>
                  <th>Dado</th>
                  <th>Campo no Kommo</th>
                  <th>Código / tipo</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {data.fields.map((f) => (
                  <tr key={f.key} className={f.found ? undefined : "uvRowMuted"}>
                    <td>{f.label}</td>
                    <td>
                      {f.field_name ?? "—"}
                      {f.options.length > 0 && (
                        <div style={{ fontSize: 11.5, color: "var(--uv-text-3)", marginTop: 3 }}>
                          opções: {f.options.join(", ")}
                        </div>
                      )}
                    </td>
                    <td style={{ fontFamily: "var(--uv-mono, ui-monospace, monospace)", fontSize: 12 }}>
                      {f.found ? [f.field_code, f.field_type].filter(Boolean).join(" · ") : "—"}
                    </td>
                    <td>
                      {f.found ? (
                        <span style={{ display: "inline-flex", alignItems: "center", gap: 5, color: "var(--uv-accent-ink)" }}>
                          <CheckCircle2 size={13} /> Encontrado
                        </span>
                      ) : (
                        <span style={{ display: "inline-flex", alignItems: "center", gap: 5, color: "var(--uv-text-3)" }}>
                          <CircleDashed size={13} /> Não existe
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="uvCard">
        <div className="uvCardHeader">
          <div>
            <h3 className="uvCardTitle">Leads lidos</h3>
            <p className="uvCardSubtitle">Origem descoberta por lead e quais campos o Bioma preencheu no Kommo.</p>
          </div>
        </div>
        {data.attributions.length === 0 ? (
          <p className="uvEmpty">
            Nenhum lead lido ainda. Os próximos leads entram sozinhos pelo webhook; use "Reprocessar" para ler os mais
            recentes agora.
          </p>
        ) : (
          <div className="uvTableWrap">
            <table className="uvTable">
              <thead>
                <tr>
                  <th>Lead</th>
                  <th>Origem</th>
                  <th>Fonte / campanha</th>
                  <th>Toques</th>
                  <th>Gravado no Kommo</th>
                  <th>Quando</th>
                </tr>
              </thead>
              <tbody>
                {data.attributions.map((a) => {
                  const href = kommoLead(a.lead_id);
                  return (
                    <tr key={a.lead_id}>
                      <td>
                        {href ? (
                          <a href={href} target="_blank" rel="noreferrer" style={{ display: "inline-flex", gap: 4, alignItems: "center" }}>
                            #{a.lead_id} <ExternalLink size={11} />
                          </a>
                        ) : (
                          `#${a.lead_id}`
                        )}
                        {a.ref_code && (
                          <div style={{ fontSize: 11.5, color: "var(--uv-text-3)", marginTop: 2 }}>{a.ref_code}</div>
                        )}
                      </td>
                      <td>
                        <MethodPill method={a.method} />
                        {a.method === "sem_sinal" && a.signals.length > 0 && (
                          <div style={{ fontSize: 11.5, color: "var(--uv-text-3)", marginTop: 3 }}>
                            sinais: {a.signals.join(", ")}
                          </div>
                        )}
                      </td>
                      <td>
                        <div>{sourceLabel(a.attribution)}</div>
                        {a.attribution.utm_campaign && (
                          <div style={{ fontSize: 12, color: "var(--uv-text-3)", marginTop: 2 }}>{a.attribution.utm_campaign}</div>
                        )}
                      </td>
                      <td style={{ fontSize: 12.5 }}>
                        {(a.touches ?? []).length === 0 ? (
                          <span style={{ color: "var(--uv-text-3)" }}>—</span>
                        ) : (a.touches ?? []).length === 1 ? (
                          touchLabel(a.touches![0])
                        ) : (
                          <div style={{ display: "grid", gap: 2 }}>
                            <span>1º: {touchLabel(a.touches![0])}</span>
                            <span>
                              Último: {touchLabel(a.touches![a.touches!.length - 1])}
                              <span style={{ color: "var(--uv-text-3)" }}> · {a.touches!.length} toques</span>
                            </span>
                          </div>
                        )}
                      </td>
                      <td>
                        {a.error ? (
                          <span style={{ color: "var(--uv-danger, #ff8a80)", fontSize: 12 }}>Erro: {a.error}</span>
                        ) : a.fields_written.length > 0 ? (
                          <div className="uvChipsRow" style={{ gap: 4 }}>
                            {a.fields_written.map((k) => (
                              <span key={k} className="uvChip" style={{ marginLeft: 0 }}>
                                {k}
                              </span>
                            ))}
                          </div>
                        ) : (
                          <span style={{ color: "var(--uv-text-3)", fontSize: 12 }}>nada a gravar</span>
                        )}
                      </td>
                      <td style={{ whiteSpace: "nowrap", fontSize: 12.5 }}>{formatDateTime(a.attributed_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="uvCard">
        <div className="uvCardHeader">
          <div>
            <h3 className="uvCardTitle">Cliques no WhatsApp do site</h3>
            <p className="uvCardSubtitle">
              Cada clique guarda as UTMs da visita e esconde um código na mensagem do WhatsApp (o cliente não vê). Se o
              código se perder, o Bioma liga pelo horário: clique até 30 min antes da primeira mensagem, sem
              ambiguidade.
            </p>
          </div>
        </div>
        {data.sessions.length === 0 ? (
          <p className="uvEmpty">
            Nenhum clique recebido ainda. Depois do deploy do site com BIOMA_API_URL configurada, os cliques aparecem aqui.
          </p>
        ) : (
          <div className="uvTableWrap">
            <table className="uvTable">
              <thead>
                <tr>
                  <th>Código</th>
                  <th>Fonte / campanha</th>
                  <th>Página · botão</th>
                  <th>Clique</th>
                  <th>Lead</th>
                </tr>
              </thead>
              <tbody>
                {data.sessions.map((s) => {
                  const href = s.matched_lead_id ? kommoLead(s.matched_lead_id) : null;
                  return (
                    <tr key={s.ref_code}>
                      <td style={{ fontFamily: "var(--uv-mono, ui-monospace, monospace)", fontSize: 12.5 }}>{s.ref_code}</td>
                      <td>
                        <div>{sourceLabel(s.attribution)}</div>
                        {s.attribution.utm_campaign && (
                          <div style={{ fontSize: 12, color: "var(--uv-text-3)", marginTop: 2 }}>{s.attribution.utm_campaign}</div>
                        )}
                      </td>
                      <td style={{ fontSize: 12.5 }}>
                        {s.landing_page ?? "—"}
                        {s.button && <span style={{ color: "var(--uv-text-3)" }}> · {s.button}</span>}
                      </td>
                      <td style={{ whiteSpace: "nowrap", fontSize: 12.5 }}>{formatDateTime(s.created_at)}</td>
                      <td>
                        {s.matched_lead_id ? (
                          href ? (
                            <a href={href} target="_blank" rel="noreferrer">
                              #{s.matched_lead_id}
                            </a>
                          ) : (
                            `#${s.matched_lead_id}`
                          )
                        ) : (
                          <span style={{ color: "var(--uv-text-3)", fontSize: 12 }}>aguardando mensagem</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <UnivetEgTrackingConversions slug={slug} portalKey={portalKey} data={data} />
    </>
  );
}
