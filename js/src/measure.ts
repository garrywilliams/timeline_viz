/** `measure(line) -> width in points` for one line of label text. */
export type Measure = (line: string) => number;

/** Character width used by the conformance cases. */
export const FIXED_CHAR_PT = 5.4;

/** Font-free measure: every character (code point) is `charWidthPt` wide. */
export function fixedMeasure(charWidthPt: number = FIXED_CHAR_PT): Measure {
  return (line) => [...line].length * charWidthPt;
}

/**
 * Measure with the browser's canvas text metrics. `font` is a CSS font
 * shorthand at the size the labels are drawn in *points of the layout*, for
 * example `"500 9px Inter, sans-serif"` when one layout point is drawn as one
 * CSS pixel. Falls back to {@link fixedMeasure} where there is no canvas
 * (server-side rendering, tests).
 */
export function canvasMeasure(font = "500 9px system-ui, sans-serif"): Measure {
  const ctx =
    typeof document !== "undefined" ? document.createElement("canvas").getContext("2d") : null;
  if (!ctx) return fixedMeasure();
  const cache = new Map<string, number>();
  return (line) => {
    let w = cache.get(line);
    if (w === undefined) {
      ctx.font = font;
      w = ctx.measureText(line).width;
      cache.set(line, w);
    }
    return w;
  };
}
