/**
 * A port of timelineviz/layout.py: clusters, panel geometry and label packing.
 *
 * Keep this in step with the Python reference. Arithmetic is written in the
 * same order as there, so the packer's comparisons agree exactly and the
 * conformance cases (conformance/cases/*.json) match.
 */

import {
  CONTRACT_VERSION,
  MS_PER_DAY,
  defaultLaneOrder,
  parseEvents,
  type Align,
  type EventsDocument,
  type Layout,
  type TimelineEvent,
} from "./contract";
import { fixedMeasure, type Measure } from "./measure";

// Style constants (points unless noted), as layout.py
export const LABEL_FONTSIZE = 9.0;
export const LINE_SPACING = 1.2;
export const BOX_PAD = 0.5 * LABEL_FONTSIZE;
export const FIRST_LEVEL_GAP = 26.0;
export const LEVEL_GAP = 8.0;
export const BOX_H_GAP = 6.0;
export const VARYING_HEIGHT_CYCLE = 4;
// Figure furniture (inches)
export const MARGIN_X_IN = 0.3;
export const BREAK_GAP_IN = 0.7;
export const MIN_PANEL_IN = 0.8;

const ABOVE = 1;

export interface LayoutOptions {
  /** `"absolute"` (default): shared clock. `"start"`: time since each lane began. */
  align?: Align;
  /** Gaps longer than this split the timeline into panels. `null`/omitted: no breaks. */
  thresholdMs?: number | null;
  /** Total width in points, including the gutter. Default 1080 (15in). */
  widthPt?: number;
  /** Left margin in points kept for lane names. Default 0. */
  gutterPt?: number;
  /** Stagger labels across several tracks. */
  varyingHeight?: boolean;
  /** Lanes top to bottom. Defaults to severity order for log levels, else first seen. */
  laneOrder?: (string | null)[];
  /** `measure(line) -> width in points`. Default: 5.4pt per character. */
  measure?: Measure;
  /**
   * Zoom: lay out only the events whose `x` falls in `[lo, hi]` (the layout's
   * x units: epoch ms, or ms since lane start with `align: "start"`), with the
   * first panel starting at `lo` and the last ending at `hi`. Every event stays
   * in `events` with its index; panels and labels cover the visible ones only.
   * With no visible events there is one empty panel spanning the range.
   * Not part of the Python contract. Default: everything.
   */
  xRange?: readonly [number, number] | null;
  /**
   * Positions in x units (as `xRange`) that must stay visible but have no
   * label, such as the times a plotted value changes. They take part in
   * splitting the timeline into panels and in each panel's x range; a panel
   * may hold only anchors. Panel `events` list events only.
   */
  anchorsMs?: readonly number[] | null;
}

interface Placement {
  index: number;
  x: number;
  box_lo: number;
  box_hi: number;
  side: number;
  level: number;
  y: number;
  width_pt: number;
  height_pt: number;
  fallback: boolean;
  lane: number;
}

export function labelBoxSize(text: string, measure: Measure): [number, number] {
  const lines = text.split("\n");
  const width = Math.max(...lines.map((l) => measure(l))) + 2 * BOX_PAD;
  const height = lines.length * LABEL_FONTSIZE * LINE_SPACING + 2 * BOX_PAD;
  return [width, height];
}

/** Split sorted day positions wherever the gap exceeds `thresholdDays`. Returns index lists. */
/** Relative tolerance on the break threshold, so float rounding never decides a split. */
export const GAP_TOLERANCE = 1e-9;

export function findClusters(sortedDays: number[], thresholdDays: number): number[][] {
  if (!sortedDays.length) return [];
  const out: number[][] = [[0]];
  const limit = thresholdDays * (1 + GAP_TOLERANCE);
  for (let k = 1; k < sortedDays.length; k++) {
    if (sortedDays[k] - sortedDays[k - 1] > limit) out.push([]);
    out[out.length - 1].push(k);
  }
  return out;
}

function panelXRange(cluster: number[]): [number, number] {
  const lo = Math.min(...cluster);
  const hi = Math.max(...cluster);
  const span = hi - lo;
  const pad = span === 0 ? 1.0 / 24.0 : span * 0.06;
  return [lo - pad, hi + pad];
}

function normaliseRange([a, b]: readonly [number, number]): [number, number] {
  if (!Number.isFinite(a) || !Number.isFinite(b)) throw new Error("xRange must be two finite numbers");
  const lo = Math.min(a, b);
  const hi = Math.max(a, b);
  // A zero-width range would divide by zero when mapping x to points.
  return hi > lo ? [lo, hi] : [lo - 0.5, hi + 0.5];
}

function sum(values: number[]): number {
  let total = 0;
  for (const v of values) total += v;
  return total;
}

function panelWidths(needsPt: number[], availableIn: number, minIn: number = MIN_PANEL_IN): number[] {
  const total = sum(needsPt) || 1.0;
  const widths = needsPt.map((n) => Math.max((availableIn * n) / total, minIn));
  const scale = availableIn / sum(widths);
  return widths.map((w) => w * scale);
}

function boxCandidates(
  x: number,
  w: number,
  lo: number,
  hi: number,
  margin: number,
  outerLo: number | null = null,
  outerHi: number | null = null,
  limitLo: number | null = null,
  limitHi: number | null = null,
): [number, number][] {
  if (outerLo !== null && outerHi !== null && w > hi - lo) {
    [lo, hi] = [outerLo, outerHi];
    if (limitLo !== null && limitHi !== null && w > hi - lo) [lo, hi] = [limitLo, limitHi];
  }
  const raw: [number, number][] = [
    [x - w / 2, x + w / 2],
    [x + margin - w, x + margin],
    [x - margin, x - margin + w],
  ];
  const out: [number, number][] = [];
  for (let [bLo, bHi] of raw) {
    if (w <= hi - lo) {
      if (bLo < lo) [bLo, bHi] = [lo, lo + w];
      else if (bHi > hi) [bLo, bHi] = [hi - w, hi];
    }
    if (bLo <= x && x <= bHi && !out.some(([a, b]) => a === bLo && b === bHi)) out.push([bLo, bHi]);
  }
  return out;
}

function fits(placed: Placement[], side: number, level: number, bLo: number, bHi: number, x: number, gap: number) {
  for (const p of placed) {
    if (p.side !== side) continue;
    if (p.level === level && bLo < p.box_hi + gap && p.box_lo < bHi + gap) return false; // rule 1
    if (p.level < level && p.box_lo <= x && x <= p.box_hi) return false; // rule 2
    if (p.level > level && bLo <= p.x && p.x <= bHi) return false; // rule 3
  }
  return true;
}

/** Place label boxes for one panel and lane (layout.py `pack_labels`). */
export function packLabels(
  xs: number[],
  sizesPt: [number, number][],
  xLo: number,
  xHi: number,
  dataPerPt: number,
  varyingHeight = false,
  outerLo: number | null = null,
  outerHi: number | null = null,
  limitLo: number | null = null,
  limitHi: number | null = null,
): Placement[] {
  const room = outerLo === null || outerHi === null ? xHi - xLo : outerHi - outerLo;
  const placed: Placement[] = [];
  const levelH = (sizesPt.length ? Math.max(...sizesPt.map(([, h]) => h)) : 0.0) + LEVEL_GAP;
  const gap = BOX_H_GAP * dataPerPt;
  const margin = 2 * BOX_PAD * dataPerPt;
  let preferred = ABOVE;

  xs.forEach((x, j) => {
    const [wPt, hPt] = sizesPt[j];
    const w = wPt * dataPerPt;
    const minLevel = varyingHeight ? Math.floor(j / 2) % VARYING_HEIGHT_CYCLE : 0;
    const sides = [preferred, -preferred];
    const cands = boxCandidates(x, w, xLo, xHi, margin, outerLo, outerHi, limitLo, limitHi);
    const maxLevel = (placed.length ? Math.max(...placed.map((p) => p.level)) : -1) + 2;

    let best: [number, number, number, number] | null = null;
    search: for (let level = minLevel; level <= maxLevel; level++) {
      for (const side of sides) {
        for (const [bLo, bHi] of cands) {
          if (fits(placed, side, level, bLo, bHi, x, gap)) {
            best = [side, level, bLo, bHi];
            break search;
          }
        }
      }
    }

    let fallback = best === null;
    if (best === null) {
      const side = preferred;
      const onSide = placed.filter((p) => p.side === side).map((p) => p.level);
      const level = Math.max((onSide.length ? Math.max(...onSide) : -1) + 1, minLevel);
      best = [side, level, cands[0][0], cands[0][1]];
    }

    fallback = fallback || w > room; // wider than the space it may use
    const [side, level, bLo, bHi] = best;
    placed.push({
      index: j,
      x,
      box_lo: bLo,
      box_hi: bHi,
      side,
      level,
      y: side * (FIRST_LEVEL_GAP + level * levelH),
      width_pt: wPt,
      height_pt: hPt,
      fallback,
      lane: 0,
    });
    preferred = -side;
  });
  return placed;
}

/**
 * Lay out a timeline. Returns the layout document, the same shape as Python's
 * `layout_to_json()` (unrounded).
 */
export function computeLayout(input: EventsDocument | TimelineEvent[], options: LayoutOptions = {}): Layout {
  const align = options.align ?? "absolute";
  if (align !== "absolute" && align !== "start") throw new Error(`align must be "absolute" or "start"`);
  const { title, events } = parseEvents(input);
  if (!events.length && !options.anchorsMs?.length) throw new Error("timeline has no events (or anchors)");
  const measure = options.measure ?? fixedMeasure();
  const widthPt = options.widthPt ?? 1080;
  const gutterPt = options.gutterPt ?? 0;
  const figWidthIn = widthPt / 72;
  const gutterIn = gutterPt / 72;
  const thresholdMs = options.thresholdMs ?? null;
  const thresholdDays = thresholdMs == null ? Infinity : thresholdMs / MS_PER_DAY;
  const laneKeys = events.map((e) => e.lane);
  const order = options.laneOrder ?? defaultLaneOrder(laneKeys);
  const laneIndex = new Map(order.map((k, i) => [k, i]));
  const missing = [...new Set(laneKeys)].filter((k) => !laneIndex.has(k));
  if (missing.length) throw new Error(`laneOrder is missing lanes: ${missing.join(", ")}`);

  let ms = events.map((e) => e.ms);
  if (align === "start") {
    const start = new Map<string | null, number>();
    laneKeys.forEach((lane, i) => start.set(lane, Math.min(start.get(lane) ?? Infinity, ms[i])));
    ms = ms.map((t, i) => t - (start.get(laneKeys[i]) as number));
  }
  const dates = ms.map((t) => t / MS_PER_DAY);
  const n = events.length;
  const range = options.xRange ? normaliseRange(options.xRange) : null;
  // Anchors join the clustering as positions n, n + 1, ...
  const anchorDays = (options.anchorsMs ?? []).map((t) => t / MS_PER_DAY);
  const positions = [...dates, ...anchorDays];
  const visible = [...Array(positions.length).keys()].filter(
    (i) => !range || (positions[i] * MS_PER_DAY >= range[0] && positions[i] * MS_PER_DAY <= range[1]),
  );

  // Stable sort, so ties keep events before anchors (as Python's sorted()).
  const byTime = visible.sort((a, b) => positions[a] - positions[b] || a - b);
  const sortedDates = byTime.map((i) => positions[i]);
  const sortedIdx = findClusters(sortedDates, thresholdDays);
  const clusters = sortedIdx.map((idx) => idx.map((k) => sortedDates[k]));
  const clusterIndices = sortedIdx.map((idx) => idx.map((k) => byTime[k]).filter((i) => i < n));
  const emptyView = range != null && !clusters.length;
  if (emptyView) {
    // Nothing in view: one empty panel over the whole range.
    clusters.push([range[0] / MS_PER_DAY, range[1] / MS_PER_DAY]);
    clusterIndices.push([]);
  }
  const sizes = events.map((e) => labelBoxSize(e.label, measure));

  const nPanels = clusters.length;
  const left0 = MARGIN_X_IN + gutterIn;
  const available = figWidthIn - left0 - MARGIN_X_IN - (nPanels - 1) * BREAK_GAP_IN;
  const needs = clusterIndices.map((idx) => {
    const perLane = new Map<string | null, number[]>();
    for (const i of idx) {
      if (!perLane.has(laneKeys[i])) perLane.set(laneKeys[i], []);
      (perLane.get(laneKeys[i]) as number[]).push(sizes[i][0]);
    }
    if (!perLane.size) return 0;
    return Math.max(...[...perLane.values()].map((w) => Math.max(sum(w) / 2.0, Math.max(...w))));
  });
  // Panels never exceed the requested width: when the minimum panel width does
  // not fit, the minimum shrinks to an equal share.
  const minIn = available > 0 ? Math.min(MIN_PANEL_IN, available / nPanels) : MIN_PANEL_IN;
  const widthsIn = panelWidths(needs, Math.max(available, minIn * nPanels), minIn);

  const panels: { indices: number[]; x_lo: number; x_hi: number; left_in: number; width_in: number }[] = [];
  const labels: Placement[] = [];
  let left = left0;
  clusters.forEach((cluster, c) => {
    const idx = clusterIndices[c];
    const wIn = widthsIn[c];
    let [xLo, xHi] = emptyView ? [cluster[0], cluster[1]] : panelXRange(cluster);
    if (range && c === 0) xLo = range[0] / MS_PER_DAY;
    if (range && c === nPanels - 1) xHi = range[1] / MS_PER_DAY;
    panels.push({ indices: idx, x_lo: xLo, x_hi: xHi, left_in: left, width_in: wIn });
    const dataPerPt = (xHi - xLo) / (wIn * 72.0);
    // Labels wider than the panel may use its share of the space around it:
    // the outer margin at either end, half the break gap between panels.
    const leftRoom = c === 0 ? MARGIN_X_IN : BREAK_GAP_IN / 2;
    const rightRoom = c === nPanels - 1 ? MARGIN_X_IN : BREAK_GAP_IN / 2;
    const outerLo = xLo - leftRoom * 72.0 * dataPerPt;
    const outerHi = xHi + rightRoom * 72.0 * dataPerPt;
    const limitLo = xLo - (left - gutterIn) * 72.0 * dataPerPt;
    const limitHi = xHi + (figWidthIn - left - wIn) * 72.0 * dataPerPt;
    for (const key of order) {
      const members = idx.filter((i) => laneKeys[i] === key);
      if (!members.length) continue;
      const placed = packLabels(
        members.map((i) => dates[i]),
        members.map((i) => sizes[i]),
        xLo,
        xHi,
        dataPerPt,
        options.varyingHeight ?? false,
        outerLo,
        outerHi,
        limitLo,
        limitHi,
      );
      placed.forEach((p, k) => {
        p.index = members[k];
        p.lane = laneIndex.get(key) as number;
        labels.push(p);
      });
    }
    left += wIn + BREAK_GAP_IN;
  });

  const extent = (laneNo: number, side: number) => {
    const sizesOnSide = labels.filter((p) => p.lane === laneNo && p.side === side).map((p) => Math.abs(p.y) + p.height_pt);
    return (sizesOnSide.length ? Math.max(...sizesOnSide) : FIRST_LEVEL_GAP) + 6.0;
  };
  const lanes = order.map((name, k) => ({ name, above: extent(k, 1), below: extent(k, -1), baseline: 0 }));
  const total = sum(lanes.map((l) => l.above + l.below));
  let y = total;
  for (const lane of lanes) {
    lane.baseline = y - lane.above;
    y -= lane.above + lane.below;
  }
  const gaps = clusters.slice(0, -1).map((cl, i) => clusters[i + 1][0] - cl[cl.length - 1]);

  return {
    version: CONTRACT_VERSION,
    title,
    align,
    units: { x: "ms", size: "pt" },
    width_pt: figWidthIn * 72,
    gutter_pt: gutterIn * 72,
    height_pt: total,
    threshold_ms: thresholdMs == null ? null : thresholdDays * MS_PER_DAY,
    lanes: lanes.map((l) => ({
      name: l.name,
      top_pt: total - l.baseline - l.above,
      baseline_pt: total - l.baseline,
      above_pt: l.above,
      below_pt: l.below,
    })),
    panels: panels.map((p) => ({
      x_lo: p.x_lo * MS_PER_DAY,
      x_hi: p.x_hi * MS_PER_DAY,
      left_pt: p.left_in * 72,
      width_pt: p.width_in * 72,
      events: [...p.indices].sort((a, b) => a - b),
    })),
    breaks: gaps.map((g, i) => ({ after_panel: i, gap_ms: g * MS_PER_DAY })),
    events: events.map((e, i) => ({ index: i, time: e.time, label: e.label, lane: e.lane, x: ms[i] })),
    labels: [...labels]
      .sort((a, b) => a.index - b.index)
      .map((p) => ({
        event: p.index,
        lane: p.lane,
        side: p.side === ABOVE ? "above" : "below",
        level: p.level,
        box_lo: p.box_lo * MS_PER_DAY,
        box_hi: p.box_hi * MS_PER_DAY,
        offset_pt: Math.abs(p.y),
        width_pt: p.width_pt,
        height_pt: p.height_pt,
        fallback: p.fallback,
      })),
  };
}
