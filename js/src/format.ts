import type { Align, PanelBox } from "./contract";

const UNITS: [number, string][] = [
  [86_400_000, "d"],
  [3_600_000, "h"],
  [60_000, "m"],
  [1_000, "s"],
];

/**
 * A duration in its two most significant units, rounded: `1d 2h`, `4h 27m`,
 * `37s` (as the Python facts output).
 */
/** Break labels from a week up show whole days only. */
export const GAP_WHOLE_DAYS_MS = 7 * 86_400_000;

/** Label for a folded gap: `"27d"` from a week up, else as {@link formatDuration} (`"3d 21h"`). */
export function formatGap(ms: number): string {
  if (Math.abs(ms) >= GAP_WHOLE_DAYS_MS) return `${Math.floor(Math.abs(ms) / 86_400_000 + 0.5)}d`;
  return formatDuration(ms);
}

export function formatDuration(ms: number): string {
  const total = Math.abs(ms);
  if (total < 500) return "0s";
  let lead = UNITS.findIndex(([size]) => total >= size);
  if (lead < 0) lead = UNITS.length - 1;
  const step = UNITS[Math.min(lead + 1, UNITS.length - 1)][0];
  let rem = Math.floor(total / step + 0.5) * step;
  const parts: [number, string][] = [];
  for (const [size, unit] of UNITS) {
    const v = Math.floor(rem / size);
    rem -= v * size;
    if (v || parts.length) parts.push([v, unit]);
  }
  return parts
    .slice(0, 2)
    .filter(([v]) => v)
    .map(([v, u]) => `${v}${u}`)
    .join(" ");
}

const STEPS = [
  1e3, 5e3, 15e3, 3e4, 6e4, 3e5, 9e5, 18e5, 36e5, 108e5, 216e5, 432e5, 864e5, 1728e5, 6048e5, 2592e6,
];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const p2 = (n: number) => String(n).padStart(2, "0");

export interface Tick {
  x: number;
  label: string;
}

/** Wall-clock parts of an epoch-ms time, in UTC or the viewer's local zone. */
function parts(ms: number, utc: boolean) {
  const d = new Date(ms);
  return utc
    ? { y: d.getUTCFullYear(), mo: d.getUTCMonth(), d: d.getUTCDate(), wd: d.getUTCDay(), h: d.getUTCHours(), mi: d.getUTCMinutes(), s: d.getUTCSeconds(), ms: d.getUTCMilliseconds() }
    : { y: d.getFullYear(), mo: d.getMonth(), d: d.getDate(), wd: d.getDay(), h: d.getHours(), mi: d.getMinutes(), s: d.getSeconds(), ms: d.getMilliseconds() };
}

/** `Fri 7 Mar 2025, 16:20:12` (milliseconds shown when not zero). */
export function formatTime(ms: number, timeZone: "UTC" | "local" = "UTC"): string {
  const t = parts(ms, timeZone === "UTC");
  const frac = t.ms ? "." + String(t.ms).padStart(3, "0") : "";
  return `${WEEKDAYS[t.wd]} ${t.d} ${MONTHS[t.mo]} ${t.y}, ${p2(t.h)}:${p2(t.mi)}:${p2(t.s)}${frac}`;
}

/**
 * Axis ticks for one panel: round clock times for `"absolute"`, elapsed time
 * (`0`, `+1d`, ...) for `"start"`. Spaced at least `minSpacingPt` apart.
 */
export function panelTicks(
  panel: PanelBox,
  align: Align,
  { minSpacingPt = 72, timeZone = "UTC" as "UTC" | "local" } = {},
): Tick[] {
  const span = panel.x_hi - panel.x_lo;
  const max = Math.max(2, Math.floor(panel.width_pt / minSpacingPt));
  const step = STEPS.find((s) => span / s <= max) ?? STEPS[STEPS.length - 1];
  const utc = timeZone === "UTC";
  let base = 0;
  if (align === "absolute") {
    const p = parts(panel.x_lo, utc);
    base = utc ? Date.UTC(p.y, p.mo, p.d) : new Date(p.y, p.mo, p.d).getTime();
  }
  const out: Tick[] = [];
  for (let x = base + Math.ceil((panel.x_lo - base) / step) * step; x <= panel.x_hi; x += step) {
    if (align === "start") {
      if (x < 0) continue;
      out.push({ x, label: x === 0 ? "0" : "+" + formatDuration(x) });
    } else {
      const t = parts(x, utc);
      const label =
        step >= 864e5
          ? `${t.d} ${MONTHS[t.mo]}`
          : step >= 6e4
            ? `${p2(t.h)}:${p2(t.mi)}`
            : `${p2(t.h)}:${p2(t.mi)}:${p2(t.s)}`;
      out.push({ x, label });
    }
  }
  return out;
}
