import { useEffect, useMemo, useRef, useState, type CSSProperties, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { defaultLaneOrder, parseEvents, type Align, type EventsDocument, type LayoutEvent, type PanelBox, type TimelineEvent } from "../contract";
import { laneColors as defaultLaneColors } from "../colors";
import { formatDuration, formatGap, formatTime, panelTicks } from "../format";
import { LABEL_FONTSIZE, MARGIN_X_IN, computeLayout } from "../layout";
import { canvasMeasure, type Measure } from "../measure";

const TOP = 8; // pt above the first lane
const AXIS = 40; // pt below the last lane: ticks and break labels
const NAME_FONTSIZE = 10; // pt
const POINT_R = 4; // pt
const MIN_DRAG_PX = 8; // a shorter drag is a click, not a zoom

/** A visible x range `[lo, hi]` in the layout's units (see `TimelineProps.range`). */
export type TimeRange = readonly [number, number];

export interface TooltipInfo {
  /** Time since the event's lane started, in ms. */
  sinceLaneStart: number;
  /** Time since the previous event in the same lane, in ms (null for the first). */
  sincePrevious: number | null;
  timeZone: "UTC" | "local";
}

export interface TimelineProps {
  /** An events document or a bare array of `{time, label, lane?}`. */
  events: EventsDocument | TimelineEvent[];
  /** `"absolute"` (default): shared clock. `"start"`: each lane starts at 0. */
  align?: Align;
  /** Gaps longer than this become labelled breaks. Default: none. */
  thresholdMs?: number | null;
  laneOrder?: (string | null)[];
  /** Lane name → colour. Defaults: status colours for log levels, else a fixed palette. */
  laneColors?: Record<string, string>;
  /** Zone for axis ticks and tooltip times. Default `"UTC"`, matching the data contract. */
  timeZone?: "UTC" | "local";
  /** Label size in CSS pixels. Default 12. */
  fontSize?: number;
  fontFamily?: string;
  /** Fixed width in CSS pixels. Default: fill the container and re-layout on resize. */
  width?: number;
  varyingHeight?: boolean;
  /** Index (in time order) of an event to highlight. */
  selected?: number | null;
  onEventClick?: (event: LayoutEvent) => void;
  /** Replace the tooltip body. */
  renderTooltip?: (event: LayoutEvent, info: TooltipInfo) => ReactNode;
  /** Accessible name for the chart. Defaults to the document title. */
  ariaLabel?: string;
  className?: string;
  style?: CSSProperties;
  /** Override text measurement (tests, custom fonts). Must return points at a 9pt font. */
  measure?: Measure;
  /**
   * Drag across the chart to zoom into that span; double-click the chart or
   * press the reset button to zoom out. Default `false`.
   */
  zoomable?: boolean;
  /**
   * The visible x range, for a controlled zoom: epoch ms with
   * `align="absolute"`, ms since each lane's start with `align="start"`.
   * `null` shows everything. Pair with `onRangeChange`. Works without
   * `zoomable` too, e.g. to zoom from your own controls.
   */
  range?: TimeRange | null;
  /** The initial range for an uncontrolled zoom. Default: everything. */
  defaultRange?: TimeRange | null;
  /** Called with the new range after a drag, or `null` on reset. */
  onRangeChange?: (range: TimeRange | null) => void;
}

const css = (name: string, fallback: string) => `var(--tlv-${name}, ${fallback})`;

/**
 * A collision-free event timeline or swimlane chart, laid out by the
 * timelineviz engine and drawn as SVG.
 */
export function Timeline(props: TimelineProps) {
  const {
    events,
    align = "absolute",
    thresholdMs = null,
    fontSize = 12,
    fontFamily = "system-ui, -apple-system, Segoe UI, sans-serif",
    timeZone = "UTC",
    selected = null,
  } = props;
  const wrapRef = useRef<HTMLDivElement>(null);
  const [measuredWidth, setMeasuredWidth] = useState<number | null>(null);
  const [hover, setHover] = useState<{ index: number; x: number; y: number } | null>(null);
  const [ownRange, setOwnRange] = useState<TimeRange | null>(props.defaultRange ?? null);
  const [drag, setDrag] = useState<{ panel: number; from: number; to: number } | null>(null);
  const controlled = props.range !== undefined;
  const range = controlled ? (props.range ?? null) : ownRange;
  const zoomable = props.zoomable ?? false;

  // x means something else under the other alignment: an uncontrolled zoom resets.
  const lastAlign = useRef(align);
  useEffect(() => {
    if (lastAlign.current !== align && !controlled) setOwnRange(null);
    lastAlign.current = align;
  }, [align, controlled]);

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
  const scale = fontSize / LABEL_FONTSIZE; // CSS px per layout point
  const measure = useMemo(
    () => props.measure ?? canvasMeasure(`500 ${LABEL_FONTSIZE}px ${fontFamily}`),
    [props.measure, fontFamily],
  );

  const parsed = useMemo(() => parseEvents(events), [events]);
  const order = useMemo(
    () => props.laneOrder ?? defaultLaneOrder(parsed.events.map((e) => e.lane)),
    [props.laneOrder, parsed],
  );
  const multi = order.length > 1;

  const layout = useMemo(() => {
    if (!widthPx || !parsed.events.length) return null;
    const gutterPt = multi
      ? Math.max(...order.map((n) => (measure(String(n ?? "")) * NAME_FONTSIZE) / LABEL_FONTSIZE)) + 24
      : 0;
    return computeLayout(events, {
      align,
      thresholdMs,
      widthPt: widthPx / scale,
      gutterPt,
      varyingHeight: props.varyingHeight,
      laneOrder: order,
      measure,
      xRange: range,
    });
  }, [events, parsed, widthPx, scale, align, thresholdMs, order, multi, measure, props.varyingHeight, range]);

  const colors = useMemo(() => {
    const base = defaultLaneColors(order);
    for (const [k, v] of Object.entries(props.laneColors ?? {})) base.set(k, v);
    return base;
  }, [order, props.laneColors]);

  const info = useMemo(() => {
    if (!layout) return [];
    const start = new Map<string | null, number>();
    const prev = new Map<string | null, number>();
    const ms = parsed.events.map((e) => e.ms);
    return layout.events.map((e, i) => {
      if (!start.has(e.lane)) start.set(e.lane, ms[i]);
      const p = prev.get(e.lane);
      prev.set(e.lane, ms[i]);
      return { sinceLaneStart: ms[i] - (start.get(e.lane) as number), sincePrevious: p == null ? null : ms[i] - p, timeZone };
    });
  }, [layout, parsed, timeZone]);

  const wrapStyle: CSSProperties = { position: "relative", width: props.width ?? "100%", ...props.style };
  if (!layout) return <div ref={wrapRef} className={props.className} style={wrapStyle} />;

  const totalPt = TOP + layout.height_pt + AXIS;
  const xPx = (panel: (typeof layout.panels)[number], x: number) =>
    panel.left_pt + ((x - panel.x_lo) / (panel.x_hi - panel.x_lo)) * panel.width_pt;
  const panelOf = new Map<number, (typeof layout.panels)[number]>();
  for (const p of layout.panels) for (const i of p.events) panelOf.set(i, p);
  const axisY = TOP + layout.height_pt + 2;
  const hovered = hover ? layout.events[hover.index] : null;

  const activate = (e: LayoutEvent) => props.onEventClick?.(e);
  const panelsInView = layout.panels;
  const toPt = (e: { clientX: number }, svg: SVGSVGElement) => (e.clientX - svg.getBoundingClientRect().left) / scale;
  // Drags start on the chart background, never on an event.
  const onEvent = (e: ReactPointerEvent) => (e.target as Element).closest?.("[data-tlv-event]") != null;
  const zoomHandlers = zoomable
    ? {
        onPointerDown: (e: ReactPointerEvent<SVGSVGElement>) => {
          if (e.button !== 0 || onEvent(e)) return;
          const pt = toPt(e, e.currentTarget);
          const panel = panelAt(panelsInView, pt, MARGIN_X_IN * 72);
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
          const next = rangeFromDrag(panelsInView[drag.panel], drag.from, toPt(e, e.currentTarget), MIN_DRAG_PX / scale);
          setDrag(null);
          if (next) changeRange(next);
        },
        onPointerCancel: () => setDrag(null),
        onDoubleClick: (e: ReactMouseEvent<SVGSVGElement>) => {
          if (range && !(e.target as Element).closest?.("[data-tlv-event]")) changeRange(null);
        },
      }
    : {};
  const selection = drag ? clampToPanel(panelsInView[drag.panel], drag.from, drag.to) : null;

  return (
    <div ref={wrapRef} className={props.className} style={wrapStyle}>
      <svg
        role="group"
        aria-label={props.ariaLabel ?? layout.title ?? "Timeline"}
        width={widthPx as number}
        height={totalPt * scale}
        viewBox={`0 0 ${layout.width_pt} ${totalPt}`}
        style={{
          display: "block",
          fontFamily,
          overflow: "visible",
          ...(zoomable ? { touchAction: "pan-y", userSelect: "none", WebkitUserSelect: "none", cursor: drag ? "col-resize" : "crosshair" } : {}),
        }}
        {...zoomHandlers}
      >
        {layout.lanes.map((lane, k) =>
          k % 2 ? (
            <rect key={`band${k}`} x={0} y={TOP + lane.top_pt} width={layout.width_pt} height={lane.above_pt + lane.below_pt} fill={css("band", "rgba(127,127,127,0.07)")} />
          ) : null,
        )}
        {layout.panels.map((p, i) =>
          panelTicks(p, align, { timeZone, minSpacingPt: 80 / scale }).map((t) => {
            const x = xPx(p, t.x);
            return (
              <g key={`tick${i}-${t.x}`}>
                <line x1={x} x2={x} y1={TOP} y2={axisY} stroke={css("rule", "rgba(127,127,127,0.3)")} strokeDasharray="1.5 3" strokeWidth={0.6} />
                <text x={x} y={axisY + 12} fontSize={8.5} textAnchor="middle" fill={css("muted", "#6b6a66")}>
                  {t.label}
                </text>
              </g>
            );
          }),
        )}
        {layout.lanes.map((lane, k) => {
          const color = colors.get(lane.name) ?? "#2a78d6";
          const y = TOP + lane.baseline_pt;
          return (
            <g key={`lane${k}`}>
              {multi ? (
                <>
                  <circle cx={10} cy={y} r={3.5} fill={color} />
                  <text x={19} y={y + 3.5} fontSize={NAME_FONTSIZE} fontWeight={600} fill={css("ink", "currentColor")}>
                    {String(lane.name ?? "")}
                  </text>
                </>
              ) : null}
              {layout.panels.map((p, i) => (
                <line key={i} x1={p.left_pt} x2={p.left_pt + p.width_pt} y1={y} y2={y} stroke={color} strokeWidth={1.6} strokeLinecap="round" />
              ))}
            </g>
          );
        })}
        {layout.breaks.map((b) => {
          const next = layout.panels[b.after_panel + 1];
          const prev = layout.panels[b.after_panel];
          const cx = (prev.left_pt + prev.width_pt + next.left_pt) / 2;
          return (
            <g key={`break${b.after_panel}`}>
              {layout.lanes.map((lane, k) =>
                [-3, 3].map((dx) => (
                  <line key={`${k}${dx}`} x1={cx + dx - 3} x2={cx + dx + 3} y1={TOP + lane.baseline_pt + 5} y2={TOP + lane.baseline_pt - 5} stroke={css("muted", "#6b6a66")} strokeWidth={1.1} />
                )),
              )}
              <text x={cx} y={axisY + 28} fontSize={8.5} fontWeight={600} textAnchor="middle" fill={css("ink", "currentColor")}>
                +{formatGap(b.gap_ms)}
              </text>
            </g>
          );
        })}
        {/* All connectors first, so a box always hides any connector it overlaps
            (a fallback label's connector may have to pass behind a lower box). */}
        <g aria-hidden="true">
          {layout.labels.map((label) => {
            const ev = layout.events[label.event];
            const panel = panelOf.get(label.event) as (typeof layout.panels)[number];
            const base = TOP + layout.lanes[label.lane].baseline_pt;
            const x = xPx(panel, ev.x);
            const near = label.side === "above" ? base - label.offset_pt : base + label.offset_pt;
            return (
              <line key={label.event} x1={x} x2={x} y1={base} y2={near} stroke={colors.get(ev.lane) ?? "#2a78d6"} strokeOpacity={0.7} strokeWidth={0.8} />
            );
          })}
        </g>
        {layout.labels.map((label) => {
          const ev = layout.events[label.event];
          const lane = layout.lanes[label.lane];
          const panel = panelOf.get(label.event) as (typeof layout.panels)[number];
          const color = colors.get(ev.lane) ?? "#2a78d6";
          const base = TOP + lane.baseline_pt;
          const x = xPx(panel, ev.x);
          const near = label.side === "above" ? base - label.offset_pt : base + label.offset_pt;
          const top = label.side === "above" ? near - label.height_pt : near;
          const left = xPx(panel, label.box_lo);
          const lines = ev.label.split("\n");
          const isSel = selected === label.event;
          const isHot = hover?.index === label.event;
          return (
            <g
              key={`ev${label.event}`}
              data-tlv-event={label.event}
              tabIndex={0}
              role="button"
              aria-label={`${ev.label}, ${formatTime(Date.parse(ev.time), timeZone)}${multi ? `, ${ev.lane}` : ""}`}
              aria-pressed={isSel}
              style={{ cursor: props.onEventClick ? "pointer" : "default", outline: "none" }}
              onPointerEnter={(e) => setHover({ index: label.event, ...local(e, wrapRef.current) })}
              onPointerMove={(e) => setHover({ index: label.event, ...local(e, wrapRef.current) })}
              onPointerLeave={() => setHover(null)}
              onFocus={() => setHover({ index: label.event, x: x * scale, y: base * scale })}
              onBlur={() => setHover(null)}
              onClick={() => activate(ev)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  activate(ev);
                }
              }}
            >
              <rect
                x={left}
                y={top}
                width={label.width_pt}
                height={label.height_pt}
                rx={4}
                fill={isSel ? css("selected", "#b8f5d0") : css("box", "#ffffff")}
                stroke={color}
                strokeWidth={isHot || isSel ? 1.8 : 1}
                strokeDasharray={label.fallback ? "2.5 1.5" : undefined}
              />
              {lines.map((line, k) => (
                <text key={k} x={left + 4.5} y={top + 4.5 + LABEL_FONTSIZE * 1.2 * k + 8.3} fontSize={LABEL_FONTSIZE} fontWeight={500} fill={isSel ? "#0b0b0b" : css("ink", "currentColor")}>
                  {line}
                </text>
              ))}
              <circle cx={x} cy={base} r={POINT_R} fill={color} stroke={css("bg", "#ffffff")} strokeWidth={1.5} />
            </g>
          );
        })}
        {range && !layout.labels.length ? (
          <text x={layout.panels[0].left_pt + layout.panels[0].width_pt / 2} y={TOP + layout.height_pt / 2 + 3} fontSize={10} textAnchor="middle" fill={css("muted", "#6b6a66")}>
            No events in this range
          </text>
        ) : null}
        {selection ? (
          <rect
            aria-hidden="true"
            x={selection[0]}
            y={TOP}
            width={selection[1] - selection[0]}
            height={layout.height_pt}
            fill={css("zoom", "#b8f5d0")}
            fillOpacity={0.45}
            stroke={css("zoom-edge", "#1baf7a")}
            strokeWidth={0.6}
            pointerEvents="none"
          />
        ) : null}
      </svg>
      {range && (zoomable || props.onRangeChange) ? (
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
            color: css("ink", "currentColor"),
            cursor: "pointer",
            zIndex: 1,
          }}
        >
          Reset zoom
        </button>
      ) : null}
      {hovered && hover ? (
        <div
          role="tooltip"
          style={{
            position: "absolute",
            left: Math.max(4, Math.min((widthPx as number) - 264, hover.x + 12)),
            top: Math.max(4, hover.y - 64),
            maxWidth: 260,
            pointerEvents: "none",
            background: css("tooltip-bg", "#0b0b0b"),
            color: css("tooltip-ink", "#ffffff"),
            font: `13px/1.4 ${fontFamily}`,
            padding: "7px 10px",
            borderRadius: 8,
            zIndex: 2,
          }}
        >
          {props.renderTooltip ? (
            props.renderTooltip(hovered, info[hover.index])
          ) : (
            <>
              <strong style={{ display: "block", fontWeight: 600 }}>{hovered.label}</strong>
              {formatTime(Date.parse(hovered.time), timeZone)}
              {info[hover.index].sincePrevious != null ? (
                <>
                  <br />+{formatDuration(info[hover.index].sinceLaneStart)} since {multi ? "lane start" : "first event"}
                </>
              ) : null}
            </>
          )}
        </div>
      ) : null}
    </div>
  );
}

/**
 * Index of the panel containing `pt` (points from the chart's left edge), else
 * of the nearest panel within `slackPt` (a drag that starts in a margin or a
 * break), else -1.
 */
export function panelAt(panels: readonly PanelBox[], pt: number, slackPt = 0): number {
  let best = -1;
  let bestDist = Infinity;
  panels.forEach((p, i) => {
    const dist = Math.max(p.left_pt - pt, pt - (p.left_pt + p.width_pt), 0);
    if (dist < bestDist) [best, bestDist] = [i, dist];
  });
  return bestDist <= slackPt ? best : -1;
}

function clampToPanel(panel: PanelBox, a: number, b: number): [number, number] {
  const clamp = (v: number) => Math.max(panel.left_pt, Math.min(panel.left_pt + panel.width_pt, v));
  const [lo, hi] = [clamp(a), clamp(b)];
  return lo <= hi ? [lo, hi] : [hi, lo];
}

/**
 * The x range a drag from `fromPt` to `toPt` selects in `panel`, clamped to the
 * panel; `null` when the drag is shorter than `minPt` (a click).
 */
export function rangeFromDrag(panel: PanelBox, fromPt: number, toPt: number, minPt = 0): TimeRange | null {
  const [lo, hi] = clampToPanel(panel, fromPt, toPt);
  if (hi - lo < Math.max(minPt, 1e-9)) return null;
  const x = (pt: number) => panel.x_lo + ((pt - panel.left_pt) / panel.width_pt) * (panel.x_hi - panel.x_lo);
  return [x(lo), x(hi)];
}

function local(e: { clientX: number; clientY: number }, el: HTMLElement | null) {
  const r = el?.getBoundingClientRect();
  return { x: e.clientX - (r?.left ?? 0), y: e.clientY - (r?.top ?? 0) };
}
