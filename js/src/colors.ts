import { LEVEL_ORDER } from "./contract";

/** Categorical lane colours, in fixed order (as the Python renderer). */
export const LANE_PALETTE = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"];
/** Lanes past the eighth: the lane name, not the colour, identifies them. */
export const OVERFLOW_LANE_COLOR = "#8a8985";
/** Status colours for log-level lanes. */
export const LEVEL_COLORS: Record<string, string> = {
  FATAL: "#d03b3b",
  CRITICAL: "#d03b3b",
  ERROR: "#d03b3b",
  WARN: "#fab219",
  WARNING: "#fab219",
  INFO: "#2a78d6",
  DEBUG: "#8a8985",
  TRACE: "#8a8985",
};

/** Default colour per lane: status colours for log levels, else the palette in order. */
export function laneColors(order: (string | null)[]): Map<string | null, string> {
  const levels = order.length > 0 && order.every((l) => typeof l === "string" && LEVEL_ORDER.includes(l.toUpperCase()));
  return new Map(
    order.map((lane, i) => [
      lane,
      levels ? LEVEL_COLORS[(lane as string).toUpperCase()] : (LANE_PALETTE[i] ?? OVERFLOW_LANE_COLOR),
    ]),
  );
}
