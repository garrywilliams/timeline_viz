import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { computeLayout, fixedMeasure, type Layout } from "../src";

const CASES = join(__dirname, "..", "..", "conformance", "cases");
const files = readdirSync(CASES).filter((f) => f.endsWith(".json")).sort();

const PT = 0.01; // points
const MS = 1; // milliseconds

function close(actual: number, expected: number, tol: number, where: string) {
  if (Math.abs(actual - expected) > tol) {
    throw new Error(`${where}: ${actual} != ${expected} (tolerance ${tol})`);
  }
}

function compare(a: Layout, e: Layout) {
  expect(a.version).toBe(e.version);
  expect(a.title).toBe(e.title);
  expect(a.align).toBe(e.align);
  close(a.width_pt, e.width_pt, PT, "width_pt");
  close(a.gutter_pt, e.gutter_pt, PT, "gutter_pt");
  close(a.height_pt, e.height_pt, PT, "height_pt");
  if (e.threshold_ms == null) expect(a.threshold_ms).toBeNull();
  else close(a.threshold_ms as number, e.threshold_ms, MS, "threshold_ms");

  expect(a.lanes.map((l) => l.name)).toEqual(e.lanes.map((l) => l.name));
  a.lanes.forEach((l, i) => {
    for (const k of ["top_pt", "baseline_pt", "above_pt", "below_pt"] as const) close(l[k], e.lanes[i][k], PT, `lanes[${i}].${k}`);
  });

  expect(a.panels.map((p) => p.events)).toEqual(e.panels.map((p) => p.events));
  a.panels.forEach((p, i) => {
    close(p.x_lo, e.panels[i].x_lo, MS, `panels[${i}].x_lo`);
    close(p.x_hi, e.panels[i].x_hi, MS, `panels[${i}].x_hi`);
    close(p.left_pt, e.panels[i].left_pt, PT, `panels[${i}].left_pt`);
    close(p.width_pt, e.panels[i].width_pt, PT, `panels[${i}].width_pt`);
  });

  expect(a.breaks.map((b) => b.after_panel)).toEqual(e.breaks.map((b) => b.after_panel));
  a.breaks.forEach((b, i) => close(b.gap_ms, e.breaks[i].gap_ms, MS, `breaks[${i}]`));

  expect(a.events).toEqual(e.events);

  expect(a.labels.length).toBe(e.labels.length);
  a.labels.forEach((l, i) => {
    const x = e.labels[i];
    expect({ event: l.event, lane: l.lane, side: l.side, level: l.level, fallback: l.fallback }).toEqual({
      event: x.event,
      lane: x.lane,
      side: x.side,
      level: x.level,
      fallback: x.fallback,
    });
    close(l.box_lo, x.box_lo, MS, `labels[${i}].box_lo`);
    close(l.box_hi, x.box_hi, MS, `labels[${i}].box_hi`);
    for (const k of ["offset_pt", "width_pt", "height_pt"] as const) close(l[k], x[k], PT, `labels[${i}].${k}`);
  });
}

describe("conformance cases", () => {
  it("finds the cases", () => {
    expect(files.length).toBeGreaterThanOrEqual(13);
  });

  for (const file of files) {
    it(file.replace(/\.json$/, ""), () => {
      const c = JSON.parse(readFileSync(join(CASES, file), "utf8"));
      expect(c.measure.kind).toBe("fixed");
      const o = c.options;
      const layout = computeLayout(c.events, {
        align: o.align,
        thresholdMs: o.threshold_ms,
        widthPt: o.width_pt,
        gutterPt: o.gutter_pt,
        varyingHeight: o.varying_height,
        anchorsMs: o.anchors_ms ?? null,
        measure: fixedMeasure(c.measure.char_width_pt),
      });
      compare(layout, c.expected);
    });
  }
});
