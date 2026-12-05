/**
 * The timelineviz JSON contract, version 1. See conformance/README.md.
 */

export const CONTRACT_VERSION = 1;
export const MS_PER_DAY = 86_400_000;

/** One event as a backend sends it. */
export interface TimelineEvent {
  /** ISO 8601. Without an offset it is UTC. */
  time: string;
  label: string;
  lane?: string | null;
}

/** The events document: `{version, title, events}`. */
export interface EventsDocument {
  version?: number;
  title?: string | null;
  events: TimelineEvent[];
}

/** An event after parsing: time in epoch milliseconds (UTC). */
export interface ParsedEvent {
  /** Position in the original input, before sorting. */
  source: number;
  ms: number;
  time: string;
  label: string;
  lane: string | null;
}

export type Align = "absolute" | "start";
export type Side = "above" | "below";

export interface LaneBox {
  name: string | null;
  top_pt: number;
  baseline_pt: number;
  above_pt: number;
  below_pt: number;
}

export interface PanelBox {
  x_lo: number;
  x_hi: number;
  left_pt: number;
  width_pt: number;
  events: number[];
}

export interface LayoutEvent {
  index: number;
  time: string;
  label: string;
  lane: string | null;
  x: number;
}

export interface LabelBox {
  event: number;
  lane: number;
  side: Side;
  level: number;
  box_lo: number;
  box_hi: number;
  offset_pt: number;
  width_pt: number;
  height_pt: number;
  fallback: boolean;
}

/** The layout document: the same shape as Python's `layout_to_json()`. */
export interface Layout {
  version: number;
  title: string | null;
  align: Align;
  units: { x: "ms"; size: "pt" };
  width_pt: number;
  gutter_pt: number;
  height_pt: number;
  threshold_ms: number | null;
  lanes: LaneBox[];
  panels: PanelBox[];
  breaks: { after_panel: number; gap_ms: number }[];
  events: LayoutEvent[];
  labels: LabelBox[];
}

export const LEVEL_ORDER = ["FATAL", "CRITICAL", "ERROR", "WARN", "WARNING", "INFO", "DEBUG", "TRACE"];

const ISO_RE =
  /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:[.,](\d+))?)?)?\s*(Z|[+-]\d{2}(?::?\d{2})?)?$/i;

/**
 * Parse an ISO 8601 time to epoch milliseconds (UTC), truncated to the
 * millisecond. A time without an offset is UTC, as in the Python package.
 * Returns `null` if it can't be parsed.
 */
export function parseTime(value: string): number | null {
  const m = ISO_RE.exec(String(value).trim());
  if (!m) return null;
  const [, y, mo, d, h = "0", mi = "0", s = "0", frac = "", tz] = m;
  const ms = Number((frac + "000").slice(0, 3));
  let t = Date.UTC(+y, +mo - 1, +d, +h, +mi, +s, ms);
  if (tz && tz.toUpperCase() !== "Z") {
    const sign = tz[0] === "-" ? -1 : 1;
    const digits = tz.slice(1).replace(":", "");
    const offset = (+digits.slice(0, 2) * 60 + +(digits.slice(2, 4) || "0")) * 60_000;
    t -= sign * offset;
  }
  const check = new Date(t);
  return Number.isNaN(check.getTime()) ? null : t;
}

/** ISO text in UTC with a `Z`, dropping `.000` (as Python's `timeline_to_json`). */
export function isoTime(ms: number): string {
  const text = new Date(ms).toISOString();
  return text.endsWith(".000Z") ? text.slice(0, -5) + "Z" : text;
}

/**
 * Validate and parse an events document (or a bare array of events), sorted by
 * time. The sort is stable, so events at the same time keep their input order.
 */
export function parseEvents(input: EventsDocument | TimelineEvent[]): {
  title: string | null;
  events: ParsedEvent[];
} {
  const doc: EventsDocument = Array.isArray(input) ? { events: input } : input;
  if (!doc || !Array.isArray(doc.events)) {
    throw new Error('events JSON must be an object with an "events" list, or a list');
  }
  const version = doc.version ?? CONTRACT_VERSION;
  if (version !== CONTRACT_VERSION) throw new Error(`unsupported events JSON version ${version}`);
  const events = doc.events.map((e, i): ParsedEvent => {
    if (!e || typeof e !== "object" || e.label == null || e.time == null) {
      throw new Error(`event ${i + 1} needs a "time" and a "label"`);
    }
    const ms = parseTime(e.time);
    if (ms == null) throw new Error(`event ${i + 1}: cannot parse time ${JSON.stringify(e.time)}`);
    return {
      source: i,
      ms,
      time: isoTime(ms),
      label: String(e.label),
      lane: e.lane == null ? null : String(e.lane),
    };
  });
  events.sort((a, b) => a.ms - b.ms);
  return { title: doc.title ?? null, events };
}

/**
 * Lanes top to bottom: severity order when every lane is a log level,
 * otherwise first appearance.
 */
export function defaultLaneOrder(lanes: (string | null)[]): (string | null)[] {
  const seen = [...new Set(lanes)];
  if (seen.length && seen.every((l) => typeof l === "string" && LEVEL_ORDER.includes(l.toUpperCase()))) {
    return [...seen].sort(
      (a, b) => LEVEL_ORDER.indexOf((a as string).toUpperCase()) - LEVEL_ORDER.indexOf((b as string).toUpperCase()),
    );
  }
  return seen;
}
