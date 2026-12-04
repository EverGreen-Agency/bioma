import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, ExternalLink, KeyRound, Save } from "lucide-react";
import { useState } from "react";
import { formatDateTime } from "../../components/KommoRealDashboard";
import { fmtInt } from "../../data/univet/univetPortalData";
import { portalApi, type EgSiteBehavior } from "../../lib/portalApi";

const PERIODS = [
  { id: 7, label: "7 dias" },
  { id: 30, label: "30 dias" },
  { id: 90, label: "90 dias" },
];

const KIND_LABEL: Record<EgSiteBehavior["opportunities"][number]["kind"], string> = {
  seo: "SEO",
  conteudo: "Conteúdo",
  usabilidade: "Usabilidade",
  conversao: "Conversão",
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

function pct(value?: number | null) {
  return value == null ? "—" : `${value.toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%`;
}

function seconds(value?: number | null) {
  if (value == null) return "—";
  const s = Math.round(value);
  return s >= 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s}s`;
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

function ClarityConfigCard({ slug, portalKey, data }: { slug: string; portalKey: string; data?: EgSiteBehavior }) {
  const queryClient = useQueryClient();
  const config = data?.config;
  const [open, setOpen] = useState(false);
  const [projectId, setProjectId] = useState("");
  const [token, setToken] = useState("");
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);
  const showForm = open || !config?.configured || !config?.has_token;

  const save = useMutation({
    mutationFn: () =>
      portalApi.saveClarityConfig(slug, portalKey, {
        project_id: projectId || config?.project_id || "",
        api_token: token || undefined,
      }),
    onSuccess: () => {
      setToken("");
      setOpen(false);
      setFeedback({ ok: true, text: "Clarity conectado. A primeira coleta roda no próximo ciclo do worker (até 1 hora)." });
      void queryClient.invalidateQueries({ queryKey: ["eg-site", slug] });
    },
    onError: (err) => setFeedback({ ok: false, text: err instanceof Error ? err.message : "Falha ao salvar." }),
  });

  return (
    <section className="uvCard">
      <div className="uvCardHeader">
        <div>
          <h3 className="uvCardTitle">Microsoft Clarity · conexão</h3>
          <p className="uvCardSubtitle">
            {config?.configured
              ? `Projeto ${config.project_id} · ${config.status === "error" ? "com erro" : "ativo"}${
                  config.last_synced_at ? ` · última coleta ${formatDateTime(config.last_synced_at)}` : " · aguardando a primeira coleta"
                }`
              : "Conecte o projeto do Clarity do site da Univet para trazer mapa de calor, rolagem e engajamento por página."}
          </p>
        </div>
        <div className="uvControlGroup">
          {data?.clarity_url && (
            <a className="uvBtnGhost" href={data.clarity_url} target="_blank" rel="noreferrer">
              <ExternalLink size={14} /> Abrir no Clarity
            </a>
          )}
          {config?.configured && config.has_token && (
            <button type="button" className="uvBtnGhost" onClick={() => setOpen((v) => !v)}>
              <KeyRound size={14} /> {open ? "Cancelar" : "Trocar token"}
            </button>
          )}
        </div>
      </div>
      {config?.last_error && (
        <div className="uvNotice uvNoticeError" role="alert">
          <p>
            <AlertTriangle size={14} /> {config.last_error}
          </p>
        </div>
      )}
      {feedback && (
        <div className={`uvNotice ${feedback.ok ? "uvNoticeOk" : "uvNoticeError"}`} role="status">
          <p>
            {feedback.ok ? <CheckCircle2 size={14} /> : <AlertTriangle size={14} />} {feedback.text}
          </p>
        </div>
      )}
      {showForm && (
        <form
          style={{ display: "grid", gap: 12, gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", alignItems: "end" }}
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <label style={{ display: "grid", gap: 5, fontSize: 12.5, color: "var(--uv-text-2)" }}>
            ID do projeto
            <input
              style={inputStyle}
              placeholder={config?.project_id ?? "ex.: k3x9abcd12"}
              value={projectId}
              onChange={(e) => setProjectId(e.target.value)}
            />
            <span style={{ fontSize: 11.5, color: "var(--uv-text-3)" }}>Aparece na URL do Clarity: /projects/view/&lt;ID&gt;</span>
          </label>
          <label style={{ display: "grid", gap: 5, fontSize: 12.5, color: "var(--uv-text-2)" }}>
            Token da API
            <input style={inputStyle} type="password" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" />
            <span style={{ fontSize: 11.5, color: "var(--uv-text-3)" }}>Clarity → Configurações → Exportação de dados → Gerar token (admin)</span>
          </label>
          <button type="submit" className="uvBtnPrimary" disabled={save.isPending || (!projectId && !config?.project_id)}>
            <Save size={14} /> {save.isPending ? "Salvando..." : "Salvar e coletar"}
          </button>
        </form>
      )}
    </section>
  );
}

export function UnivetEgSiteTab({ slug, portalKey }: { slug: string; portalKey: string }) {
  const [days, setDays] = useState(30);
  const query = useQuery({
    queryKey: ["eg-site", slug, portalKey, days],
    queryFn: () => portalApi.siteBehavior(slug, portalKey, days),
  });

  if (query.isLoading) {
    return (
      <>
        <div className="uvSkeleton" style={{ height: 110 }} />
        <div className="uvSkeleton" style={{ height: 340 }} />
      </>
    );
  }
  if (query.isError || !query.data) {
    return (
      <div className="uvNotice uvNoticeError" role="alert">
        <h4>
          <AlertTriangle size={15} /> Não foi possível ler o comportamento do site
        </h4>
        <p>{query.error instanceof Error ? query.error.message : "Erro desconhecido."}</p>
      </div>
    );
  }

  const data = query.data;
  const t = data.totals;
  const hasClarity = data.captured_days > 0;

  return (
    <>
      <ClarityConfigCard slug={slug} portalKey={portalKey} data={data} />

      <section className="uvCard">
        <div className="uvCardHeader">
          <div>
            <h3 className="uvCardTitle">Comportamento no site · SEO e conversão</h3>
            <p className="uvCardSubtitle">
              {hasClarity
                ? `${data.captured_days} dia(s) de Clarity (${data.first_capture} a ${data.last_capture}) cruzados com cliques no WhatsApp, leads e Search Console.`
                : "Sem retratos do Clarity ainda. A API do Clarity só guarda os últimos 3 dias: o histórico começa no dia da conexão e cresce um dia por vez."}
            </p>
          </div>
          <div className="uvSegmented" role="tablist" aria-label="Período">
            {PERIODS.map((p) => (
              <button key={p.id} type="button" className="uvSegmentedBtn" aria-pressed={days === p.id} onClick={() => setDays(p.id)}>
                {p.label}
              </button>
            ))}
          </div>
        </div>
        <div className="uvKpiRow">
          <Tile label="Sessões (Clarity)" value={hasClarity ? fmtInt(t.sessions ?? 0) : "—"} caption="visitas registradas no período" />
          <Tile label="Rolagem média" value={pct(t.scroll_depth)} caption="quanto da página é visto" />
          <Tile label="Tempo ativo" value={seconds(t.engagement_active)} caption="engajamento médio por sessão" />
          <Tile label="Voltas rápidas" value={pct(t.quickback_pct)} caption="saíram logo após entrar" />
          <Tile label="Cliques no WhatsApp" value={fmtInt(t.whatsapp_clicks)} caption={`${fmtInt(t.leads)} viraram lead no Kommo`} />
        </div>
      </section>

      {data.opportunities.length > 0 && (
        <section className="uvCard">
          <div className="uvCardHeader">
            <div>
              <h3 className="uvCardTitle">O que ajustar no site</h3>
              <p className="uvCardSubtitle">Leituras automáticas por página: busca do Google, engajamento e conversão.</p>
            </div>
          </div>
          <div style={{ display: "grid", gap: 8 }}>
            {data.opportunities.map((o, i) => (
              <div key={`${o.path}-${o.kind}-${i}`} style={{ display: "flex", gap: 10, alignItems: "baseline", fontSize: 13.5 }}>
                <span className="uvChip" style={{ marginLeft: 0, minWidth: 86, textAlign: "center" }}>
                  {KIND_LABEL[o.kind]}
                </span>
                <strong style={{ whiteSpace: "nowrap" }}>{o.path}</strong>
                <span style={{ color: "var(--uv-text-2)" }}>{o.text}</span>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="uvCard">
        <div className="uvCardHeader">
          <div>
            <h3 className="uvCardTitle">Páginas: comportamento, WhatsApp e Google</h3>
            <p className="uvCardSubtitle">
              WhatsApp e leads contam a página onde o clique aconteceu. Busca = cliques, impressões e posição média no
              Search Console.
            </p>
          </div>
        </div>
        {data.pages.length === 0 ? (
          <p className="uvEmpty">Nenhuma página com dados no período.</p>
        ) : (
          <div className="uvTableWrap">
            <table className="uvTable">
              <thead>
                <tr>
                  <th>Página</th>
                  <th className="uvNum">Sessões</th>
                  <th className="uvNum">Rolagem</th>
                  <th className="uvNum">Tempo ativo</th>
                  <th className="uvNum">Voltas rápidas</th>
                  <th className="uvNum">Raiva</th>
                  <th className="uvNum">WhatsApp</th>
                  <th className="uvNum">Leads</th>
                  <th className="uvNum">Busca (cliq. / impr. / pos.)</th>
                </tr>
              </thead>
              <tbody>
                {data.pages.map((p) => (
                  <tr key={p.path}>
                    <td>{p.path}</td>
                    <td className="uvNum">{p.sessions ? fmtInt(p.sessions) : "—"}</td>
                    <td className="uvNum">{pct(p.scroll_depth)}</td>
                    <td className="uvNum">{seconds(p.engagement_active)}</td>
                    <td className="uvNum">{pct(p.quickback_pct)}</td>
                    <td className="uvNum">{pct(p.rage_clicks_pct)}</td>
                    <td className="uvNum">{fmtInt(p.whatsapp_clicks)}</td>
                    <td className="uvNum">{fmtInt(p.leads)}</td>
                    <td className="uvNum" style={{ whiteSpace: "nowrap" }}>
                      {p.search ? `${fmtInt(p.search.clicks)} / ${fmtInt(p.search.impressions)} / ${p.search.position ?? "—"}` : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div style={{ display: "grid", gap: 16, gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))" }}>
        <section className="uvCard">
          <div className="uvCardHeader">
            <div>
              <h3 className="uvCardTitle">GEO · visitas vindas de IA</h3>
              <p className="uvCardSubtitle">ChatGPT, Perplexity, Gemini, Copilot e Claude citando o site e mandando visitas.</p>
            </div>
          </div>
          {data.geo.length === 0 ? (
            <p className="uvEmpty">
              Nenhuma visita de assistente de IA registrada ainda. O site passa a marcar essas visitas (etiqueta
              ia_origem) a partir do próximo deploy.
            </p>
          ) : (
            <table className="uvTable">
              <thead>
                <tr>
                  <th>Assistente</th>
                  <th className="uvNum">Sessões</th>
                  <th className="uvNum">WhatsApp</th>
                  <th className="uvNum">Leads</th>
                </tr>
              </thead>
              <tbody>
                {data.geo.map((g) => (
                  <tr key={g.platform}>
                    <td>{g.platform}</td>
                    <td className="uvNum">{fmtInt(g.sessions)}</td>
                    <td className="uvNum">{fmtInt(g.whatsapp_clicks)}</td>
                    <td className="uvNum">{fmtInt(g.leads)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>

        <section className="uvCard">
          <div className="uvCardHeader">
            <div>
              <h3 className="uvCardTitle">Canais (Clarity)</h3>
              <p className="uvCardSubtitle">De onde vêm as sessões e as principais origens de cada canal.</p>
            </div>
          </div>
          {data.channels.length === 0 ? (
            <p className="uvEmpty">Sem retratos de canal no período.</p>
          ) : (
            <div style={{ display: "grid", gap: 10 }}>
              {data.channels.map((c) => (
                <div key={c.channel} style={{ display: "grid", gap: 3 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13.5 }}>
                    <strong>{c.channel}</strong>
                    <span style={{ fontVariantNumeric: "tabular-nums" }}>{fmtInt(c.sessions)}</span>
                  </div>
                  {c.top_sources.length > 0 && (
                    <span style={{ fontSize: 12, color: "var(--uv-text-3)" }}>
                      {c.top_sources.map((s) => `${s.source} (${fmtInt(s.sessions)})`).join(" · ")}
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <section className="uvCard">
        <div className="uvCardHeader">
          <div>
            <h3 className="uvCardTitle">Filtrar mapas de calor e gravações no Clarity</h3>
            <p className="uvCardSubtitle">
              O site marca cada visita com etiquetas. No Clarity: Filtros → Etiquetas personalizadas.
            </p>
          </div>
        </div>
        <div className="uvTableWrap">
          <table className="uvTable">
            <tbody>
              {[
                ["canal", "google_ads, meta_ads, instagram_organico, ia, busca_organica, referencia, direto"],
                ["pagina / especialidade", "dental, medical, lupas, fotoforos, lp_especialidade + slug, blog_artigo"],
                ["entrada", "primeira página da visita"],
                ["utm_campaign", "campanha do anúncio (Meta pelo nome, Google pelo ID)"],
                ["ia_origem", "chatgpt, perplexity, gemini, copilot, claude"],
                ["wa_ref", "código do clique no WhatsApp: o mesmo do lead na aba Origem dos leads"],
              ].map(([tag, desc]) => (
                <tr key={tag}>
                  <td style={{ fontFamily: "var(--uv-mono, ui-monospace, monospace)", fontSize: 12.5 }}>{tag}</td>
                  <td>{desc}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {Object.keys(data.raw_fields_sample).length > 0 && (
          <details style={{ marginTop: 12, fontSize: 12.5, color: "var(--uv-text-3)" }}>
            <summary style={{ cursor: "pointer" }}>Campos recebidos do Clarity (conferência)</summary>
            <pre style={{ whiteSpace: "pre-wrap", marginTop: 8 }}>{JSON.stringify(data.raw_fields_sample, null, 2)}</pre>
          </details>
        )}
      </section>
    </>
  );
}
