import { useEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import type { PanelBox } from "../contract";
import { formatDuration, formatGap, panelTicks } from "../format";
import { LABEL_FONTSIZE, MARGIN_X_IN } from "../layout";
import { canvasMeasure, type Measure } from "../measure";
import { formatValue, layoutPromtest, stepPath, stripRange, valueChanges, type PromtestCheck, type PromtestModel } from "../promtest";
import { panelAt, rangeFromDrag, type TimeRange } from "./Timeline";

const SERIES_HEAD = 17; // pt: series name row
const STRIP_H = 66; // pt
const FLAT_STRIP_H = 27; // pt: a series that never changes
const STRIP_GAP = 9; // pt
const AXIS = 34; // pt below the lanes: ticks and break labels
const LANE_NAME_FONTSIZE = 10; // pt
const GUTTER_MIN = 40; // pt: room for a series' value range
const GUTTER_MAX = 172; // pt
const MIN_DRAG_PX = 8;

const PASS = "#0f8a52";
const FAIL = "#d03b3b";
const NO_ALERT = "#8a8985";
const EXPR = "#3d3d3a";
const GUIDE = "#9a9a96";

const css = (name: string, fallback: string) => `var(--tlv-${name}, ${fallback})`;

export interface PromtestTimelineProps {
  /** One test group, from Python's `promtest_model()` (or `timelineviz --format html`). */
  model: PromtestModel;
  /** Fixed width in CSS pixels. Default: fill the container and re-layout on resize. */
  width?: number;
  /** Label size in CSS pixels. Default 12. */
  fontSize?: number;
  fontFamily?: string;
  /** Drag across the chart to zoom into that span; double-click or "Reset zoom" to zoom out. Default `true`. */
  zoomable?: boolean;
  /** The visible range in ms since the test started, for a controlled zoom. `null`: everything. */
  range?: TimeRange | null;
  defaultRange?: TimeRange | null;
  onRangeChange?: (range: TimeRange | null) => void;
  /** Show the title, subtitle and promtool verdict above the chart. Default `true`. */
  showTitle?: boolean;
  className?: string;
  style?: CSSProperties;
  /** Override text measurement (tests, custom fonts). Must return points at a 9pt font. */
  measure?: Measure;
}

/** The style of a check's box and point: by promtool's verdict when it ran, else by what it expects. */
export function checkStyle(c: Pick<PromtestCheck, "kind" | "status">): { edge: string; face: string; point: string; strong: boolean } {
  if (c.status) {
    const edge = c.status === "pass" ? PASS : FAIL;
    return c.kind === "none"
      ? { edge, face: "#ffffff", point: NO_ALERT, strong: c.status === "fail" }
      : { edge, face: EXPR, point: EXPR, strong: c.status === "fail" };
  }
  if (c.kind === "firing") return { edge: FAIL, face: FAIL, point: FAIL, strong: true };
  if (c.kind === "none") return { edge: NO_ALERT, face: "#ffffff", point: NO_ALERT, strong: false };
  return { edge: EXPR, face: EXPR, point: EXPR, strong: false };
}

const shorten = (text: string, n: number) => (text.length > n ? text.slice(0, n - 1) + "…" : text);
const offset = (ms: number) => (Math.abs(ms) < 500 ? "0" : formatDuration(ms).replace(" ", ""));

/**
 * A promtool unit-test group drawn as series strips over collision-free check
 * lanes, with drag-to-zoom: the zoomed span is laid out again at full width.
 */
export function PromtestTimeline(props: PromtestTimelineProps) {
  const { model, fontSize = 12, fontFamily = "system-ui, -apple-system, Segoe UI, sans-serif", showTitle = true } = props;
  const wrapRef = useRef<HTMLDivElement>(null);
  const [measuredWidth, setMeasuredWidth] = useState<number | null>(null);
  const [ownRange, setOwnRange] = useState<TimeRange | null>(props.defaultRange ?? null);
  const [drag, setDrag] = useState<{ panel: number; from: number; to: number } | null>(null);
  const [hover, setHover] = useState<{ index: number; x: number; y: number } | null>(null);
  const controlled = props.range !== undefined;
  const range = controlled ? (props.range ?? null) : ownRange;
  const zoomable = props.zoomable ?? true;
  const changeRange = (next: TimeRange | null) => {
    if (!controlled) setOwnRange(next);
    props.onRangeChange?.(next);
  };

  useEffect(() => {
    if (props.width != null || !wrapRef.current || typeof ResizeObserver === "undefined") return;
    const el = wrapRef.current;
    const ro = new ResizeObserver(() => setMeasuredWidth(el.clientWidth));
    ro.observe(el);
    setMeasuredWidth(el.clientWidth);
    return () => ro.disconnect();
  }, [props.width]);

  const widthPx = props.width ?? measuredWidth;
  const scale = fontSize / LABEL_FONTSIZE;
  const measure = useMemo(() => props.measure ?? canvasMeasure(`500 ${LABEL_FONTSIZE}px ${fontFamily}`), [props.measure, fontFamily]);
  const gutterPt = useMemo(() => {
    const widest = Math.max(0, ...model.lanes.map((n) => (measure(shorten(n, 28)) * LANE_NAME_FONTSIZE) / LABEL_FONTSIZE));
    return Math.min(Math.max(widest ? widest + 22 : 0, GUTTER_MIN), GUTTER_MAX);
  }, [model.lanes, measure]);
  const layout = useMemo(
    () => (widthPx ? layoutPromtest(model, { widthPt: widthPx / scale, gutterPt, measure, xRange: range }) : null),
    [model, widthPx, scale, gutterPt, measure, range],
  );
  const strips = useMemo(() => model.series.map((_, k) => stripRange(model, k)), [model]);
  const clipId = useClipId();

  const wrapStyle: CSSProperties = { position: "relative", width: props.width ?? "100%", fontFamily, ...props.style };
  const header = showTitle ? <Header model={model} fontFamily={fontFamily} /> : null;
  if (!layout) {
    return (
      <div ref={wrapRef} className={props.className} style={wrapStyle}>
        {header}
      </div>
    );
  }

  // Vertical bands, top to bottom: series strips, check lanes, axis.
  const stripTops: number[] = [];
  let y = 4;
  strips.forEach((s) => {
    stripTops.push(y + SERIES_HEAD);
    y += SERIES_HEAD + (s.flat ? FLAT_STRIP_H : STRIP_H) + STRIP_GAP;
  });
  const lanesTop = y;
  const lanesBottom = lanesTop + layout.height_pt;
  const axisY = lanesBottom + 2;
  const totalPt = axisY + AXIS;
  const chartTop = model.series.length ? stripTops[0] : lanesTop;

  const xPt = (panel: PanelBox, x: number) => panel.left_pt + ((x - panel.x_lo) / (panel.x_hi - panel.x_lo)) * panel.width_pt;
  const panelOfCheck = new Map<number, PanelBox>();
  for (const p of layout.panels) for (const i of p.events) panelOfCheck.set(i, p);
  // layout.events are in time order; map them back to the model's checks.
  const order = model.checks.map((_, i) => i).sort((a, b) => model.checks[a].t_ms - model.checks[b].t_ms || a - b);
  const checkAt = (i: number) => model.checks[order[i]];
  const first = layout.panels[0];
  const last = layout.panels[layout.panels.length - 1];

  const toPt = (e: { clientX: number }, svg: SVGSVGElement) => (e.clientX - svg.getBoundingClientRect().left) / scale;
  const onEvent = (e: { target: EventTarget }) => (e.target as Element).closest?.("[data-tlv-event]") != null;
  const zoomHandlers = zoomable
    ? {
        onPointerDown: (e: ReactPointerEvent<SVGSVGElement>) => {
          if (e.button !== 0 || onEvent(e)) return;
          const pt = toPt(e, e.currentTarget);
          const panel = panelAt(layout.panels, pt, MARGIN_X_IN * 72);
          if (panel < 0) return;
          e.currentTarget.setPointerCapture?.(e.pointerId);
          setHover(null);
          setDrag({ panel, from: pt, to: pt });
        },
        onPointerMove: (e: ReactPointerEvent<SVGSVGElement>) => {
          if (drag) setDrag({ ...drag, to: toPt(e, e.currentTarget) });
        },
        onPointerUp: (e: ReactPointerEvent<SVGSVGElement>) => {
          if (!drag) return;
          const next = rangeFromDrag(layout.panels[drag.panel], drag.from, toPt(e, e.currentTarget), MIN_DRAG_PX / scale);
          setDrag(null);
          if (next) changeRange(next);
        },
        onPointerCancel: () => setDrag(null),
        onDoubleClick: (e: { target: EventTarget }) => {
          if (range && !onEvent(e)) changeRange(null);
        },
      }
    : {};
  const selection = drag
    ? (() => {
        const p = layout.panels[drag.panel];
        const c = (v: number) => Math.max(p.left_pt, Math.min(p.left_pt + p.width_pt, v));
        return [Math.min(c(drag.from), c(drag.to)), Math.max(c(drag.from), c(drag.to))];
      })()
    : null;
  const hovered = hover ? checkAt(hover.index) : null;

  return (
    <div ref={wrapRef} className={props.className} style={wrapStyle}>
      {header}
      {range ? (
        <button
          type="button"
          onClick={() => changeRange(null)}
          style={{
            position: "absolute",
            top: 0,
            right: 0,
            font: `500 12px/1 ${fontFamily}`,
            padding: "6px 10px",
            borderRadius: 6,
            border: `1px solid ${css("rule", "rgba(127,127,127,0.3)")}`,
            background: css("box", "#ffffff"),
            color: css("ink", "#1f1f1d"),
            cursor: "pointer",
            zIndex: 1,
          }}
        >
          Reset zoom
        </button>
      ) : null}
      <div style={{ position: "relative" }}>
        <svg
          role="img"
          aria-label={`${model.title}: ${model.subtitle}${model.verdict ? `. ${model.verdict.text}` : ""}`}
          width={widthPx as number}
          height={totalPt * scale}
          viewBox={`0 0 ${layout.width_pt} ${totalPt}`}
          style={{
            display: "block",
            overflow: "visible",
            ...(zoomable ? { touchAction: "pan-y", userSelect: "none", WebkitUserSelect: "none", cursor: drag ? "col-resize" : "crosshair" } : {}),
          }}
          {...zoomHandlers}
        >
          <defs>
            {layout.panels.map((p, i) => (
              <clipPath key={i} id={`${clipId}-${i}`}>
                <rect x={p.left_pt} y={0} width={p.width_pt} height={totalPt} />
              </clipPath>
            ))}
          </defs>

          {/* Check lanes: alternate bands and baselines. */}
          {layout.lanes.map((lane, k) => {
            const base = lanesTop + lane.baseline_pt;
            return (
              <g key={`lane${k}`}>
                {layout.lanes.length > 1 && k % 2 === 0
                  ? layout.panels.map((p, i) => (
                      <rect key={i} x={p.left_pt} y={lanesTop + lane.top_pt} width={p.width_pt} height={lane.above_pt + lane.below_pt} fill={css("band", "#f4f4f2")} />
                    ))
                  : null}
                <text x={8} y={base + 3.5} fontSize={LANE_NAME_FONTSIZE} fontWeight={700} fill={css("ink", "#1f1f1d")}>
                  {shorten(String(lane.name ?? ""), 28)}
                </text>
                {layout.panels.map((p, i) => (
                  <line key={i} x1={p.left_pt} x2={p.left_pt + p.width_pt} y1={base} y2={base} stroke={css("rule-strong", "#b9b8b4")} strokeWidth={1.4} />
                ))}
              </g>
            );
          })}

          {/* Guides from each check up through the series strips. */}
          <g aria-hidden="true">
            {layout.labels.map((label) => {
              const panel = panelOfCheck.get(label.event) as PanelBox;
              const x = xPt(panel, layout.events[label.event].x);
              return <line key={label.event} x1={x} x2={x} y1={chartTop} y2={lanesTop + layout.lanes[label.lane].baseline_pt} stroke={GUIDE} strokeWidth={0.9} strokeDasharray="1.5 2" />;
            })}
          </g>

          {/* Series strips. */}
          {model.series.map((s, k) => {
            const top = stripTops[k];
            const st = strips[k];
            const h = st.flat ? FLAT_STRIP_H : STRIP_H;
            const yv = (v: number) => top + h - ((v - st.lo) / (st.hi - st.lo)) * h;
            const changes = new Set(valueChanges(s.points));
            const values = s.points.map((p) => p.v).filter((v): v is number => v != null);
            const expected = model.checks.flatMap((c) => c.expected.filter((e) => e.series === k).map((e) => ({ t: c.t_ms, v: e.value })));
            return (
              <g key={`series${k}`}>
                <text x={first.left_pt} y={top - 5} fontSize={9} fontWeight={700} fill={css("ink", "#1f1f1d")}>
                  {shorten(s.name, 70)}
                </text>
                {s.values_text ? (
                  <text x={last.left_pt + last.width_pt} y={top - 5} fontSize={7.5} textAnchor="end" fill={css("muted", "#6b6a66")} fontFamily="ui-monospace, Menlo, monospace">
                    values: {shorten(s.values_text, 60)}
                  </text>
                ) : null}
                {values.length
                  ? [...new Set([Math.min(...values), Math.max(...values)])].map((v) => (
                      <text key={v} x={first.left_pt - 8} y={yv(v) + 3} fontSize={7.5} textAnchor="end" fill={css("muted", "#6b6a66")}>
                        {formatValue(v)}
                      </text>
                    ))
                  : null}
                {layout.panels.map((p, i) => {
                  const x = (t: number) => xPt(p, t);
                  const inPanel = (t: number) => t >= p.x_lo && t <= p.x_hi;
                  return (
                    <g key={i} clipPath={`url(#${clipId}-${i})`}>
                      <rect x={p.left_pt} y={top} width={p.width_pt} height={h} fill={css("strip", "#f7f7f5")} />
                      <path d={stepPath(s.points, p, x, yv)} fill="none" stroke={s.color} strokeWidth={1.8} strokeLinejoin="round" />
                      {s.points.map((pt, j) =>
                        pt.v != null && inPanel(pt.t_ms) ? (
                          <g key={j}>
                            <circle cx={x(pt.t_ms)} cy={yv(pt.v)} r={2.3} fill={s.color} />
                            {changes.has(j) ? (
                              <text
                                x={x(pt.t_ms)}
                                y={j > 0 && s.points[j - 1].v != null && pt.v < (s.points[j - 1].v as number) ? yv(pt.v) + 11 : yv(pt.v) - 5}
                                fontSize={7.5}
                                textAnchor="middle"
                                fill={css("ink", "#1f1f1d")}
                              >
                                {formatValue(pt.v)}
                              </text>
                            ) : null}
                          </g>
                        ) : pt.stale && inPanel(pt.t_ms) ? (
                          <text key={j} x={x(pt.t_ms)} y={top + h - 3} fontSize={8} textAnchor="middle" fill={css("muted", "#6b6a66")}>
                            ×
                          </text>
                        ) : pt.note && inPanel(pt.t_ms) ? (
                          // NaN / ±Inf: a tick at each sample, a label at the start of each run.
                          <g key={j}>
                            <line x1={x(pt.t_ms)} x2={x(pt.t_ms)} y1={top + h - 8} y2={top + h - 2} stroke={css("muted", "#6b6a66")} strokeWidth={1.1} />
                            {j === 0 || s.points[j - 1].note !== pt.note || !inPanel(s.points[j - 1].t_ms) ? (
                              <text x={x(pt.t_ms) + 2} y={top + h - 10} fontSize={7.5} fill={css("muted", "#6b6a66")} fontFamily="ui-monospace, Menlo, monospace">
                                {pt.note}
                              </text>
                            ) : null}
                          </g>
                        ) : null,
                      )}
                      {expected.map((e, j) =>
                        inPanel(e.t) ? (
                          <rect key={`exp${j}`} x={x(e.t) - 3.6} y={yv(e.v) - 3.6} width={7.2} height={7.2} transform={`rotate(45 ${x(e.t)} ${yv(e.v)})`} fill="#ffffff" stroke={css("ink", "#1f1f1d")} strokeWidth={1.4} />
                        ) : null,
                      )}
                    </g>
                  );
                })}
              </g>
            );
          })}

          {/* Axis ticks. */}
          {layout.panels.map((p, i) =>
            panelTicks(p, "start", { minSpacingPt: 70 / scale }).map((t) => (
              <text key={`tick${i}-${t.x}`} x={xPt(p, t.x)} y={axisY + 12} fontSize={8.5} textAnchor="middle" fill={css("muted", "#6b6a66")}>
                {t.label.replace(/^\+/, "").replace(" ", "")}
              </text>
            )),
          )}
          {layout.panels.map((p, i) => (
            <line key={`axis${i}`} x1={p.left_pt} x2={p.left_pt + p.width_pt} y1={axisY} y2={axisY} stroke={css("rule-strong", "#b9b8b4")} strokeWidth={1} />
          ))}

          {/* Breaks. */}
          {layout.breaks.map((b) => {
            const prev = layout.panels[b.after_panel];
            const next = layout.panels[b.after_panel + 1];
            const cx = (prev.left_pt + prev.width_pt + next.left_pt) / 2;
            return (
              <g key={`break${b.after_panel}`}>
                <line x1={cx} x2={cx} y1={chartTop - 14} y2={axisY + 2} stroke={GUIDE} strokeWidth={1} strokeDasharray="4 3" />
                <text x={cx} y={axisY + 26} fontSize={8.5} fontWeight={700} textAnchor="middle" fill={css("ink", "#1f1f1d")}>
                  +{formatGap(b.gap_ms)}
                </text>
              </g>
            );
          })}

          {/* Check connectors, then boxes and points. */}
          <g aria-hidden="true">
            {layout.labels.map((label) => {
              const panel = panelOfCheck.get(label.event) as PanelBox;
              const base = lanesTop + layout.lanes[label.lane].baseline_pt;
              const x = xPt(panel, layout.events[label.event].x);
              const near = label.side === "above" ? base - label.offset_pt : base + label.offset_pt;
              return <line key={label.event} x1={x} x2={x} y1={base} y2={near} stroke={checkStyle(checkAt(label.event)).edge} strokeOpacity={0.85} strokeWidth={1.1} />;
            })}
          </g>
          {layout.labels.map((label) => {
            const c = checkAt(label.event);
            const st = checkStyle(c);
            const panel = panelOfCheck.get(label.event) as PanelBox;
            const base = lanesTop + layout.lanes[label.lane].baseline_pt;
            const x = xPt(panel, layout.events[label.event].x);
            const near = label.side === "above" ? base - label.offset_pt : base + label.offset_pt;
            const top = label.side === "above" ? near - label.height_pt : near;
            const left = xPt(panel, label.box_lo);
            const lines = c.label.split("\n");
            const hot = hover?.index === label.event;
            return (
              <g
                key={`check${label.event}`}
                data-tlv-event={label.event}
                tabIndex={0}
                role="note"
                aria-label={`${c.lane}: ${c.label.replace(/\n/g, ", ")}`}
                style={{ outline: "none" }}
                onPointerEnter={(e) => setHover({ index: label.event, ...local(e, wrapRef.current) })}
                onPointerMove={(e) => setHover({ index: label.event, ...local(e, wrapRef.current) })}
                onPointerLeave={() => setHover(null)}
                onFocus={() => setHover({ index: label.event, x: x * scale, y: base * scale })}
                onBlur={() => setHover(null)}
              >
                <rect
                  x={left}
                  y={top}
                  width={label.width_pt}
                  height={label.height_pt}
                  rx={4}
                  fill={css("box", "#ffffff")}
                  stroke={st.edge}
                  strokeWidth={st.strong || hot ? 1.8 : 1}
                  strokeDasharray={label.fallback ? "2.5 1.5" : undefined}
                />
                {lines.map((line, k) => (
                  <text
                    key={k}
                    x={left + label.width_pt / 2}
                    y={top + 4.5 + LABEL_FONTSIZE * 1.2 * k + 8.3}
                    fontSize={LABEL_FONTSIZE}
                    textAnchor="middle"
                    fill={css("ink", "#1f1f1d")}
                  >
                    {line}
                  </text>
                ))}
                <circle cx={x} cy={base} r={4.2} fill={st.face} stroke={st.point} strokeWidth={1.5} />
              </g>
            );
          })}
          {range && !layout.labels.length && !model.series.length ? (
            <text x={first.left_pt + first.width_pt / 2} y={lanesTop + 14} fontSize={10} textAnchor="middle" fill={css("muted", "#6b6a66")}>
              Nothing in this range
            </text>
          ) : null}
          {selection ? (
            <rect
              aria-hidden="true"
              x={selection[0]}
              y={chartTop}
              width={selection[1] - selection[0]}
              height={lanesBottom - chartTop}
              fill={css("zoom", "#b8f5d0")}
              fillOpacity={0.45}
              stroke={css("zoom-edge", "#1baf7a")}
              strokeWidth={0.6}
              pointerEvents="none"
            />
          ) : null}
        </svg>
        {hovered && hover ? (
          <div
            role="tooltip"
            style={{
              position: "absolute",
              left: Math.max(4, Math.min((widthPx as number) - 284, hover.x + 12)),
              top: Math.max(4, hover.y - 72),
              maxWidth: 280,
              pointerEvents: "none",
              background: css("tooltip-bg", "#0b0b0b"),
              color: css("tooltip-ink", "#ffffff"),
              font: `13px/1.4 ${fontFamily}`,
              padding: "7px 10px",
              borderRadius: 8,
              whiteSpace: "pre-line",
              zIndex: 2,
            }}
          >
            <strong style={{ display: "block", fontWeight: 600 }}>
              {hovered.lane} @{offset(hovered.t_ms)}
            </strong>
            {hovered.label}
            {hovered.status ? <div style={{ marginTop: 4, fontWeight: 600 }}>{hovered.status === "pass" ? "✓ promtool agrees" : `✗ promtool got ${hovered.got}`}</div> : null}
          </div>
        ) : null}
      </div>
      <Legend model={model} />
    </div>
  );
}

function Header({ model, fontFamily }: { model: PromtestModel; fontFamily: string }) {
  return (
    <div style={{ marginBottom: 6, fontFamily }}>
      <div style={{ font: `700 20px/1.25 ${fontFamily}`, color: css("ink", "#1f1f1d") }}>{model.title}</div>
      <div style={{ font: `12px/1.5 ${fontFamily}`, color: css("muted", "#6b6a66"), display: "flex", flexWrap: "wrap", columnGap: 14 }}>
        <span>{model.subtitle}</span>
        {model.verdict ? <strong style={{ color: model.verdict.status === "pass" ? PASS : FAIL }}>{model.verdict.text}</strong> : null}
      </div>
    </div>
  );
}

function Legend({ model }: { model: PromtestModel }) {
  const judged = model.checks.some((c) => c.status);
  const items: [ReactNode, string][] = [];
  const dot = (fill: string, stroke = fill) => (
    <svg width="12" height="12" aria-hidden="true">
      <circle cx="6" cy="6" r="4.2" fill={fill} stroke={stroke} strokeWidth="1.5" />
    </svg>
  );
  if (model.series.length)
    items.push([
      <svg width="18" height="12" aria-hidden="true">
        <line x1="1" x2="17" y1="6" y2="6" stroke={model.series[0].color} strokeWidth="2" />
      </svg>,
      "value, held until the next sample",
    ]);
  if (model.checks.some((c) => c.expected.length))
    items.push([
      <svg width="12" height="12" aria-hidden="true">
        <rect x="3" y="3" width="6" height="6" transform="rotate(45 6 6)" fill="#fff" stroke="#1f1f1d" strokeWidth="1.4" />
      </svg>,
      "expected sample",
    ]);
  if (model.checks.some((c) => c.kind === "firing")) items.push([dot(judged ? EXPR : FAIL), "alert expected to fire"]);
  if (model.checks.some((c) => c.kind === "none")) items.push([dot("#fff", NO_ALERT), "no alert expected"]);
  if (model.series.some((s) => s.points.some((p) => p.stale))) items.push([<span aria-hidden="true">×</span>, "stale"]);
  for (const [status, color, text] of [
    ["pass", PASS, "✓ passed (promtool)"],
    ["fail", FAIL, "✗ failed (promtool)"],
  ] as const)
    if (model.checks.some((c) => c.status === status))
      items.push([
        <svg width="14" height="12" aria-hidden="true">
          <rect x="1.5" y="1.5" width="11" height="9" rx="2" fill="#fff" stroke={color} strokeWidth="1.6" />
        </svg>,
        text,
      ]);
  if (!items.length) return null;
  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: "4px 18px", marginTop: 6, font: "12px/1.4 inherit", color: css("ink", "#1f1f1d") }}>
      {items.map(([icon, text]) => (
        <span key={text} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          {icon}
          {text}
        </span>
      ))}
    </div>
  );
}

let clipCounter = 0;
function useClipId(): string {
  const ref = useRef<string | null>(null);
  if (ref.current == null) ref.current = `tlv-pt-${++clipCounter}`;
  return ref.current;
}

function local(e: { clientX: number; clientY: number }, el: HTMLElement | null) {
  const r = el?.getBoundingClientRect();
  return { x: e.clientX - (r?.left ?? 0), y: e.clientY - (r?.top ?? 0) };
}
