/**
 * Promtest diagrams: the model Python's `promtest_model()` writes, and the
 * geometry `<PromtestTimeline>` draws from it.
 *
 * Python parses the promtool test (series notation, checks, promtool's
 * verdicts); this module only lays it out. Checks are laid out by
 * {@link computeLayout} with times from the Unix epoch, so `x` in the layout is
 * milliseconds since the test started.
 */

import { isoTime, type Layout, type PanelBox } from "./contract";
import { computeLayout } from "./layout";
import type { Measure } from "./measure";

export interface PromtestPoint {
  t_ms: number;
  /** A finite value, or null for a missing, stale, NaN or ±Inf sample. */
  v: number | null;
  stale?: boolean;
  /** `"NaN"`, `"+inf"` or `"-inf"` for a sample JSON can't hold. */
  note?: string;
}

export interface PromtestSeries {
  name: string;
  values_text: string;
  color: string;
  points: PromtestPoint[];
}

export type PromtestCheckKind = "expr" | "firing" | "none";

export interface PromtestCheck {
  t_ms: number;
  lane: string;
  label: string;
  kind: PromtestCheckKind;
  /** promtool's verdict, when it ran. */
  status: "pass" | "fail" | null;
  /** What promtool got, for a failure. */
  got: string | null;
  /** Expected samples on input series (index into `series`). */
  expected: { series: number; value: number }[];
}

/** One promtool test group, as `timelineviz.promtest_timeline.promtest_model()` writes it. */
export interface PromtestModel {
  version: 1;
  kind: "promtest";
  title: string;
  subtitle: string;
  verdict: { text: string; status: "pass" | "fail" } | null;
  interval_ms: number;
  /** Gaps longer than this with nothing happening fold into breaks; null: never. */
  threshold_ms: number | null;
  /** Check lanes, top to bottom. */
  lanes: string[];
  series: PromtestSeries[];
  checks: PromtestCheck[];
  /** Times that must stay visible: series ends, value changes, around checks. */
  anchors_ms: number[];
}

export interface PromtestLayoutOptions {
  widthPt: number;
  gutterPt: number;
  measure?: Measure;
  /** Zoom: `[lo, hi]` in ms since the test started. */
  xRange?: readonly [number, number] | null;
}

/** Lay out the checks (and the anchors) of a promtest model. */
export function layoutPromtest(model: PromtestModel, options: PromtestLayoutOptions): Layout {
  const events = model.checks.map((c) => ({ time: isoTime(c.t_ms), label: c.label, lane: c.lane }));
  let anchors = model.anchors_ms;
  if (!events.length && !anchors.length) anchors = [0, model.interval_ms || 60_000];
  return computeLayout(
    { title: model.title, events },
    {
      thresholdMs: model.threshold_ms,
      widthPt: options.widthPt,
      gutterPt: options.gutterPt,
      laneOrder: model.lanes,
      measure: options.measure,
      xRange: options.xRange ?? null,
      anchorsMs: anchors,
    },
  );
}

/** The y range a series strip shows, with room for value labels. */
export function stripRange(model: PromtestModel, k: number): { lo: number; hi: number; flat: boolean; falls: boolean } {
  const values = model.series[k].points.map((p) => p.v);
  const present = values.filter((v): v is number => v != null);
  const expected = model.checks.flatMap((c) => c.expected.filter((e) => e.series === k).map((e) => e.value));
  const all = [...present, ...expected];
  const lo = all.length ? Math.min(...all) : 0;
  const hi = all.length ? Math.max(...all) : 1;
  const flat = new Set(present).size <= 1 && expected.every((v) => v === present[0]);
  const falls = values.some((v, i) => i > 0 && v != null && values[i - 1] != null && v < (values[i - 1] as number));
  const pad = hi > lo ? (hi - lo) * 0.18 : Math.max(Math.abs(hi) * 0.5, 1);
  return { lo: lo - pad * (falls ? 2.2 : 1), hi: hi + pad * (flat ? 1 : 1.9), flat, falls };
}

/**
 * The step line of a series in one panel, as SVG path data: each value holds
 * until the next sample, and a missing sample breaks the line. `x` and `y`
 * map milliseconds and values to points; clip the path to the panel.
 */
export function stepPath(points: PromtestPoint[], panel: PanelBox, x: (ms: number) => number, y: (v: number) => number): string {
  const out: string[] = [];
  let open = false;
  let at = "";
  const to = (cmd: "M" | "L", px: number, py: number) => {
    const xy = `${r(px)} ${r(py)}`;
    if (cmd === "L" && xy === at) return; // no zero-length steps
    out.push(cmd + xy);
    at = xy;
  };
  for (let i = 0; i < points.length; i++) {
    const p = points[i];
    const next = points[i + 1];
    if (p.v == null) {
      open = false;
      continue;
    }
    const end = next ? next.t_ms : p.t_ms;
    // Skip segments wholly outside the panel (the clip handles the edges).
    if (end < panel.x_lo || p.t_ms > panel.x_hi) {
      open = false;
      continue;
    }
    to(open ? "L" : "M", x(p.t_ms), y(p.v));
    to("L", x(end), y(p.v));
    open = next != null && next.v != null;
  }
  return out.join("");
}

/** Indices of samples whose value differs from the previous one (and the first). */
export function valueChanges(points: PromtestPoint[]): number[] {
  const out: number[] = [];
  let last: number | null | undefined;
  points.forEach((p, i) => {
    if (p.v != null && p.v !== last) out.push(i);
    last = p.v;
  });
  return out;
}

/** A value as the diagram labels it: `5`, `0.25`, `1.5e+06`. */
export function formatValue(v: number): string {
  if (Number.isInteger(v) && Math.abs(v) < 1e15) return String(v);
  return String(Number(v.toPrecision(4)));
}

const r = (n: number) => Math.round(n * 100) / 100;
