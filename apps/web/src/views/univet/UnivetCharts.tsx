import React, { useEffect, useMemo, useRef, useState } from 'react';
import { BRAZIL_STATES, BRAZIL_VIEWBOX } from '../../data/univet/brazilStatesGeo';

// Gráficos do portal Univet em SVG puro: marcas finas, grade discreta, tooltip no hover
// e nenhuma cor de série em texto. As cores vêm dos tokens --uv-* de univet-portal.css.

function useMeasure<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    const observer = new ResizeObserver((entries) => setWidth(Math.round(entries[0].contentRect.width)));
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

function niceScale(max: number, targetTicks = 4) {
  if (max <= 0) return { max: 1, ticks: [0, 1] };
  const rough = max / targetTicks;
  const pow = Math.pow(10, Math.floor(Math.log10(rough)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * pow).find((s) => s >= rough) ?? rough;
  const top = Math.ceil(max / step) * step;
  const ticks: number[] = [];
  for (let v = 0; v <= top + step / 2; v += step) ticks.push(v);
  return { max: top, ticks };
}

interface TooltipState {
  x: number;
  y: number;
  content: React.ReactNode;
}

function ChartTooltip({ tip, containerWidth }: { tip: TooltipState | null; containerWidth: number }) {
  if (!tip) return null;
  const flip = tip.x > containerWidth * 0.62;
  return (
    <div
      className="uvTooltip"
      role="status"
      style={{ left: tip.x, top: tip.y, transform: `translate(${flip ? 'calc(-100% - 12px)' : '12px'}, -50%)` }}
    >
      {tip.content}
    </div>
  );
}

export interface SparklinePoint {
  label: string;
  value: number;
  meta?: string;
}

export function Sparkline({
  values,
  points,
  label,
  format,
}: {
  values?: number[];
  points?: SparklinePoint[];
  label: string;
  format?: (value: number) => string;
}) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const series: SparklinePoint[] = useMemo(() => {
    if (points && points.length >= 2) return points;
    return (values ?? []).map((v, i) => ({ label: `#${i + 1}`, value: v }));
  }, [points, values]);

  if (series.length < 2) return null;
  const nums = series.map((p) => p.value);
  const max = Math.max(...nums);
  const min = Math.min(...nums);
  const span = max - min || 1;
  const coords = series.map((p, i) => [(i / (series.length - 1)) * 100, 28 - ((p.value - min) / span) * 24] as const);
  const line = coords.map(([x, y], i) => `${i === 0 ? 'M' : 'L'}${x.toFixed(2)},${y.toFixed(2)}`).join('');
  const activeIdx = hoverIdx !== null && hoverIdx >= 0 && hoverIdx < series.length ? hoverIdx : null;
  const activePoint = activeIdx !== null ? series[activeIdx] : null;
  const activeCoord = activeIdx !== null ? coords[activeIdx] : null;
  const hasNamedPoints = Boolean(points && points.length >= 2);
  const fmt = format ?? ((v: number) => v.toLocaleString('pt-BR'));

  return (
    <div className="uvSparklineWrap">
      <svg
        className="uvSparkline"
        viewBox="0 0 100 32"
        preserveAspectRatio="none"
        role="img"
        aria-label={label}
        onMouseLeave={() => setHoverIdx(null)}
      >
        <path d={`${line}L100,32L0,32Z`} className="uvSparklineArea" />
        <path d={line} className="uvSparklineLine" vectorEffect="non-scaling-stroke" />
        {activeCoord && (
          <line
            x1={activeCoord[0]}
            x2={activeCoord[0]}
            y1={0}
            y2={32}
            className="uvSparklineGuide"
            vectorEffect="non-scaling-stroke"
          />
        )}
        {coords.map(([x], i) => {
          const prevX = i === 0 ? 0 : (coords[i - 1][0] + x) / 2;
          const nextX = i === coords.length - 1 ? 100 : (x + coords[i + 1][0]) / 2;
          return (
            <rect
              key={`${series[i].label}-${i}`}
              x={prevX}
              y={0}
              width={Math.max(0.5, nextX - prevX)}
              height={32}
              fill="transparent"
              onMouseEnter={() => setHoverIdx(i)}
            />
          );
        })}
      </svg>
      {activeCoord && (
        <span
          className="uvSparklineDot"
          style={{ left: `${activeCoord[0]}%`, top: `${(activeCoord[1] / 32) * 100}%` }}
          aria-hidden="true"
        />
      )}
      {hasNamedPoints && (
        <div className="uvSparklineMeta">
          {activePoint ? (
            <span className="uvSparklineHoverText">
              <strong>{activePoint.label}</strong> · {fmt(activePoint.value)}
              {activePoint.meta ? ` · ${activePoint.meta}` : ''}
            </span>
          ) : (
            <>
              <span>{series[0].label}</span>
              <span>passe o mouse para detalhar</span>
              <span>{series[series.length - 1].label}</span>
            </>
          )}
        </div>
      )}
    </div>
  );
}

export interface ColumnSeries {
  label: string;
  color: string;
}

export interface ColumnDatum {
  label: string;
  rangeLabel: string;
  values: number[];
}

interface StackedColumnsProps {
  data: ColumnDatum[];
  series: ColumnSeries[];
  height: number;
  format: (value: number) => string;
  axisFormat: (value: number) => string;
  hoverIndex: number | null;
  onHover: (index: number | null) => void;
  showXAxis?: boolean;
  milestone?: { position: number; label: string };
  highlightRange?: { from: number; to: number; label: string };
  ariaLabel: string;
}

export function StackedColumns({ data, series, height, format, axisFormat, hoverIndex, onHover, showXAxis = true, milestone, highlightRange, ariaLabel }: StackedColumnsProps) {
  const [ref, width] = useMeasure<HTMLDivElement>();
  const margin = { top: milestone || highlightRange ? 24 : 10, right: 4, bottom: showXAxis ? 24 : 6, left: 72 };
  const innerW = Math.max(0, width - margin.left - margin.right);
  const innerH = height - margin.top - margin.bottom;
  const totals = data.map((d) => d.values.reduce((sum, v) => sum + v, 0));
  const scale = niceScale(Math.max(...totals, 0), height < 120 ? 2 : 4);
  const band = data.length ? innerW / data.length : 0;
  const barW = Math.min(24, band * 0.6);
  const y = (v: number) => margin.top + innerH - (v / scale.max) * innerH;
  const labelEvery = Math.ceil(data.length / (innerW < 480 ? 4 : 8));
  const hovered = hoverIndex !== null ? data[hoverIndex] : null;

  return (
    <div className="uvChart" ref={ref} style={{ height }}>
      {width > 0 && (
        <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={ariaLabel}>
          {highlightRange && data.length > 0 && (() => {
            const fromClamped = Math.max(0, Math.min(data.length - 1, highlightRange.from));
            const toClamped = Math.max(fromClamped, Math.min(data.length - 1, highlightRange.to));
            const hx = margin.left + fromClamped * band;
            const hw = (toClamped - fromClamped + 1) * band;
            const centerX = hx + hw / 2;
            const boxW = Math.min(hw - 4, 185);
            return (
              <g pointerEvents="none">
                <rect
                  x={hx}
                  y={margin.top}
                  width={hw}
                  height={innerH}
                  rx={6}
                  fill="rgba(217, 119, 6, 0.08)"
                  stroke="rgba(217, 119, 6, 0.35)"
                  strokeWidth={1}
                  strokeDasharray="3 3"
                />
                {boxW > 70 && (
                  <text
                    x={centerX}
                    y={14}
                    textAnchor="middle"
                    fontSize="10"
                    fontWeight="700"
                    fill="#d97706"
                  >
                    {highlightRange.label}
                  </text>
                )}
              </g>
            );
          })()}
          {scale.ticks.map((tick) => (
            <g key={tick}>
              <line x1={margin.left} x2={width - margin.right} y1={y(tick)} y2={y(tick)} className={tick === 0 ? 'uvAxisBase' : 'uvGridLine'} />
              <text x={margin.left - 10} y={y(tick)} dy="0.32em" textAnchor="end" className="uvAxisText">
                {axisFormat(tick)}
              </text>
            </g>
          ))}
          {data.map((d, i) => {
            const cx = margin.left + band * i + band / 2;
            const lastFilled = d.values.reduce((last, v, s) => (v > 0 ? s : last), -1);
            let acc = 0;
            return (
              <g key={d.label + i}>
                {hoverIndex === i && <rect x={cx - band / 2} y={margin.top} width={band} height={innerH} className="uvHoverBand" />}
                {d.values.map((v, s) => {
                  if (v <= 0) return null;
                  const bottom = y(acc);
                  acc += v;
                  const top = y(acc);
                  // Vão de 2px na cor da superfície separa os segmentos empilhados
                  const h = Math.max(1, bottom - top - (s === lastFilled ? 0 : 2));
                  const yTop = bottom - h;
                  const r = s === lastFilled ? Math.min(4, h, barW / 2) : 0;
                  const x0 = cx - barW / 2;
                  return (
                    <path
                      key={series[s].label}
                      d={`M${x0},${yTop + h}V${yTop + r}Q${x0},${yTop} ${x0 + r},${yTop}H${x0 + barW - r}Q${x0 + barW},${yTop} ${x0 + barW},${yTop + r}V${yTop + h}Z`}
                      fill={series[s].color}
                      opacity={hoverIndex === null || hoverIndex === i ? 1 : 0.45}
                    />
                  );
                })}
                {showXAxis && i % labelEvery === 0 && (
                  <text x={cx} y={height - 6} textAnchor="middle" className="uvAxisText">
                    {d.label}
                  </text>
                )}
                <rect
                  x={cx - band / 2}
                  y={0}
                  width={band}
                  height={height}
                  fill="transparent"
                  onMouseEnter={() => onHover(i)}
                  onMouseLeave={() => onHover(null)}
                />
              </g>
            );
          })}
          {milestone && data.length > 0 && (() => {
            const clamped = Math.max(0, Math.min(data.length, milestone.position));
            const mx = margin.left + clamped * band;
            const anchor = clamped < 1.2 ? 'start' : clamped > data.length - 1.2 ? 'end' : 'middle';
            const tx = anchor === 'start' ? mx + 5 : anchor === 'end' ? mx - 5 : mx;
            return (
              <g pointerEvents="none">
                <line
                  x1={mx}
                  x2={mx}
                  y1={margin.top - 4}
                  y2={margin.top + innerH}
                  stroke="var(--uv-accent-ink, #27ae82)"
                  strokeWidth={1.75}
                  strokeDasharray="4 3"
                />
                <circle cx={mx} cy={margin.top - 4} r={3} fill="var(--uv-accent-ink, #27ae82)" />
                <text
                  x={tx}
                  y={12}
                  textAnchor={anchor}
                  fontSize="10.5"
                  fontWeight="700"
                  fill="var(--uv-accent-ink, #27ae82)"
                >
                  {milestone.label}
                </text>
              </g>
            );
          })()}
        </svg>
      )}
      <ChartTooltip
        containerWidth={width}
        tip={
          hovered && hoverIndex !== null
            ? {
                x: margin.left + band * hoverIndex + band / 2,
                y: margin.top + innerH / 2,
                content: (
                  <>
                    <div className="uvTooltipTitle">{hovered.rangeLabel}</div>
                    {series.map((s, idx) => (
                      <div className="uvTooltipRow" key={s.label}>
                        <span className="uvSwatch" style={{ background: s.color }} />
                        <span>{s.label}</span>
                        <strong>{format(hovered.values[idx])}</strong>
                      </div>
                    ))}
                    {series.length > 1 && (
                      <div className="uvTooltipRow uvTooltipTotal">
                        <span />
                        <span>Total</span>
                        <strong>{format(totals[hoverIndex])}</strong>
                      </div>
                    )}
                  </>
                ),
              }
            : null
        }
      />
    </div>
  );
}

export interface ScatterPoint {
  id: string;
  label: string;
  x: number;
  y: number;
  size: number;
  color: string;
  tooltip: React.ReactNode;
}

interface ScatterProps {
  points: ScatterPoint[];
  height: number;
  xLabel: string;
  yLabel: string;
  xFormat: (v: number) => string;
  yFormat: (v: number) => string;
  xRef: number | null;
  yRef: number | null;
  ariaLabel: string;
}

export function ScatterPlot({ points, height, xLabel, yLabel, xFormat, yFormat, xRef, yRef, ariaLabel }: ScatterProps) {
  const [ref, width] = useMeasure<HTMLDivElement>();
  const [hoverId, setHoverId] = useState<string | null>(null);
  const margin = { top: 14, right: 16, bottom: 58, left: 52 };
  const innerW = Math.max(0, width - margin.left - margin.right);
  const innerH = height - margin.top - margin.bottom;
  const xs = niceScale(Math.max(...points.map((p) => p.x), 0) * 1.08);
  const ys = niceScale(Math.max(...points.map((p) => p.y), 0) * 1.12);
  const maxSize = Math.max(...points.map((p) => p.size), 1);
  const px = (v: number) => margin.left + (v / xs.max) * innerW;
  const py = (v: number) => margin.top + innerH - (v / ys.max) * innerH;
  const radius = (size: number) => 5 + Math.sqrt(size / maxSize) * 11;
  const hovered = points.find((p) => p.id === hoverId) ?? null;
  // Rótulo direto só nos extremos da história: melhor conversão e maior verba
  const labeled = useMemo(() => {
    const ids = new Set<string>();
    const byY = [...points].sort((a, b) => b.y - a.y)[0];
    const bySize = [...points].sort((a, b) => b.size - a.size)[0];
    if (byY) ids.add(byY.id);
    if (bySize) ids.add(bySize.id);
    return ids;
  }, [points]);

  return (
    <div className="uvChart" ref={ref} style={{ height }}>
      {width > 0 && (
        <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={ariaLabel}>
          {ys.ticks.map((tick) => (
            <g key={`y${tick}`}>
              <line x1={margin.left} x2={width - margin.right} y1={py(tick)} y2={py(tick)} className={tick === 0 ? 'uvAxisBase' : 'uvGridLine'} />
              <text x={margin.left - 10} y={py(tick)} dy="0.32em" textAnchor="end" className="uvAxisText">
                {yFormat(tick)}
              </text>
            </g>
          ))}
          {xs.ticks.map((tick) => (
            <text key={`x${tick}`} x={px(tick)} y={height - margin.bottom + 34} textAnchor="middle" className="uvAxisText">
              {xFormat(tick)}
            </text>
          ))}
          {xRef !== null && <line x1={px(xRef)} x2={px(xRef)} y1={margin.top} y2={margin.top + innerH} className="uvRefLine" />}
          {yRef !== null && <line x1={margin.left} x2={width - margin.right} y1={py(yRef)} y2={py(yRef)} className="uvRefLine" />}
          <text x={margin.left + innerW / 2} y={height - 4} textAnchor="middle" className="uvAxisTitle">
            {xLabel}
          </text>
          <text x={margin.left} y={margin.top - 3} className="uvAxisTitle">
            {yLabel}
          </text>
          {[...points]
            .sort((a, b) => b.size - a.size)
            .map((p) => (
              <g key={p.id}>
                <circle
                  cx={px(p.x)}
                  cy={py(p.y)}
                  r={radius(p.size)}
                  fill={p.color}
                  className="uvScatterDot"
                  opacity={hoverId === null || hoverId === p.id ? 0.92 : 0.35}
                  tabIndex={0}
                  aria-label={p.label}
                  onMouseEnter={() => setHoverId(p.id)}
                  onMouseLeave={() => setHoverId(null)}
                  onFocus={() => setHoverId(p.id)}
                  onBlur={() => setHoverId(null)}
                />
                {labeled.has(p.id) && hoverId === null && (
                  <text
                    x={px(p.x) + (px(p.x) > width * 0.6 ? -radius(p.size) - 6 : radius(p.size) + 6)}
                    y={py(p.y)}
                    dy="0.32em"
                    textAnchor={px(p.x) > width * 0.6 ? 'end' : 'start'}
                    className="uvDirectLabel"
                  >
                    {p.label}
                  </text>
                )}
              </g>
            ))}
        </svg>
      )}
      <ChartTooltip containerWidth={width} tip={hovered ? { x: px(hovered.x), y: py(hovered.y), content: hovered.tooltip } : null} />
    </div>
  );
}

// Rampa sequencial de um único matiz (esmeralda), do mais próximo da superfície ao mais claro.
const MAP_RAMP = ['#143a30', '#17604a', '#1b8765', '#27ae82', '#63d6ae'];
const MAP_LABELED = new Set(['AM', 'PA', 'MT', 'MS', 'GO', 'MG', 'SP', 'PR', 'SC', 'RS', 'BA', 'TO', 'MA', 'PI', 'CE', 'RO', 'AC', 'RR', 'AP']);

interface BrazilMapProps {
  values: Map<string, number>;
  selected: string | null;
  onSelect: (uf: string | null) => void;
  renderTooltip: (uf: string) => React.ReactNode;
  legendFormat: (value: number) => string;
  ariaLabel: string;
  /** Modo território: cada UF pintada com a cor do seu dono (representante), em vez da escala de valor. */
  territories?: { colorOf: Map<string, string>; legend: { label: string; color: string }[] };
}

/** Cores categóricas para territórios, distinguíveis entre si sobre o fundo escuro. */
export const TERRITORY_COLORS = ['#3987e5', '#d95926', '#199e70', '#8a6be0', '#c9a227', '#d1508f', '#2fa7b8', '#7d8b3a'];

const plainText = (text: string) => text.normalize('NFKD').replace(/\p{M}/gu, '').trim().toLowerCase();
// Nome mais longo primeiro: "Paraná" e "Paraíba" não podem cair em "Pará".
const STATES_BY_NAME = [...BRAZIL_STATES].sort((a, b) => b.name.length - a.name.length).map((s) => ({ uf: s.uf, name: plainText(s.name) }));

/** Converte o valor do campo UF do Kommo ("SP", "sp", "São Paulo", "SP - Interior") na sigla do mapa. */
export function toUfCode(value: string): string | null {
  const plain = plainText(value);
  const byName = STATES_BY_NAME.find((s) => plain === s.name || plain.startsWith(`${s.name} `) || plain.startsWith(`${s.name}-`));
  if (byName) return byName.uf;
  const sigla = /^([a-z]{2})\b/.exec(plain)?.[1].toUpperCase();
  return sigla && BRAZIL_STATES.some((s) => s.uf === sigla) ? sigla : null;
}

export function BrazilMap({ values, selected, onSelect, renderTooltip, legendFormat, ariaLabel, territories }: BrazilMapProps) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const [tip, setTip] = useState<{ uf: string; x: number; y: number } | null>(null);

  // Classes por quantil: São Paulo concentra demanda e achataria uma escala linear
  const { classOf, max, min } = useMemo(() => {
    const positive = Array.from(values.values()).filter((v) => v > 0).sort((a, b) => a - b);
    const cuts = [0.2, 0.4, 0.6, 0.8].map((q) => positive[Math.min(positive.length - 1, Math.floor(q * positive.length))] ?? 0);
    return {
      classOf: (v: number) => (v <= 0 ? -1 : cuts.filter((c) => v > c).length),
      max: positive[positive.length - 1] ?? 0,
      min: positive[0] ?? 0,
    };
  }, [values]);

  const place = (uf: string, event: React.MouseEvent | React.FocusEvent<SVGPathElement>) => {
    const wrap = wrapRef.current;
    if (!wrap) return;
    const box = wrap.getBoundingClientRect();
    if ('clientX' in event) setTip({ uf, x: event.clientX - box.left, y: event.clientY - box.top });
    else {
      const target = event.currentTarget.getBoundingClientRect();
      setTip({ uf, x: target.left + target.width / 2 - box.left, y: target.top + target.height / 2 - box.top });
    }
  };

  const ordered = useMemo(
    () => [...BRAZIL_STATES].sort((a, b) => Number(a.uf === selected) - Number(b.uf === selected)),
    [selected],
  );

  return (
    <div className="uvMap" ref={wrapRef}>
      <svg viewBox={`0 0 ${BRAZIL_VIEWBOX.width} ${BRAZIL_VIEWBOX.height}`} role="group" aria-label={ariaLabel}>
        {ordered.map((state) => {
          const cls = classOf(values.get(state.uf) ?? 0);
          const fill = territories
            ? territories.colorOf.get(state.uf) ?? 'var(--uv-surface-3)'
            : cls < 0 ? 'var(--uv-surface-3)' : MAP_RAMP[cls];
          return (
            <path
              key={state.uf}
              d={state.d}
              fill={fill}
              className={`uvMapState ${selected === state.uf ? 'uvMapStateSelected' : ''}`}
              tabIndex={0}
              role="button"
              aria-pressed={selected === state.uf}
              aria-label={state.name}
              onClick={() => onSelect(selected === state.uf ? null : state.uf)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault();
                  onSelect(selected === state.uf ? null : state.uf);
                }
              }}
              onMouseMove={(event) => place(state.uf, event)}
              onMouseLeave={() => setTip(null)}
              onFocus={(event) => place(state.uf, event)}
              onBlur={() => setTip(null)}
            />
          );
        })}
        {BRAZIL_STATES.filter((s) => MAP_LABELED.has(s.uf)).map((state) => {
          const cls = classOf(values.get(state.uf) ?? 0);
          const tone = territories
            ? territories.colorOf.has(state.uf) ? '' : 'uvMapLabelEmpty'
            : cls >= 3 ? 'uvMapLabelDark' : cls < 0 ? 'uvMapLabelEmpty' : '';
          return (
            <text key={state.uf} x={state.cx} y={state.cy} dy="0.35em" textAnchor="middle" className={`uvMapLabel ${tone}`}>
              {state.uf}
            </text>
          );
        })}
      </svg>
      {territories ? (
        <ul className="uvMapLegend uvMapLegendKeys">
          {territories.legend.map((item) => (
            <li key={item.label}>
              <i style={{ background: item.color }} aria-hidden="true" />
              {item.label}
            </li>
          ))}
        </ul>
      ) : (
        <div className="uvMapLegend" aria-hidden="true">
          <span>{max > 0 ? legendFormat(min) : 'Sem dados'}</span>
          <span className="uvMapLegendRamp">
            {MAP_RAMP.map((color) => (
              <i key={color} style={{ background: color }} />
            ))}
          </span>
          <span>{max > 0 ? legendFormat(max) : ''}</span>
        </div>
      )}
      <ChartTooltip
        containerWidth={wrapRef.current?.clientWidth ?? 0}
        tip={tip ? { x: tip.x, y: tip.y, content: renderTooltip(tip.uf) } : null}
      />
    </div>
  );
}
