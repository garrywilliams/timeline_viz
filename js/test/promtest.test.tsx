import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { fixedMeasure, formatValue, layoutPromtest, stepPath, stripRange, valueChanges, type PromtestModel } from "../src";
import { PromtestTimeline, checkStyle } from "../src/react";

const MIN = 60_000;
const points = (values: (number | null)[]) => values.map((v, i) => ({ t_ms: i * MIN, v }));

// The shape Python's promtest_model() writes (a failing group, judged by promtool).
const model: PromtestModel = {
  version: 1,
  kind: "promtest",
  title: "failing group",
  subtitle: "interval 1m · 1 series · 1 expression check · 2 alert checks",
  verdict: { text: "promtool: 1 passed, 2 failed", status: "fail" },
  interval_ms: MIN,
  threshold_ms: 10 * MIN,
  lanes: ["PromQL", "HighErrors"],
  series: [{ name: 'errors{job="api"}', values_text: "0x4 5x30", color: "#2a78d6", points: points([0, 0, 0, 0, 0, ...Array(30).fill(5)]) }],
  checks: [
    { t_ms: 2 * MIN, lane: "PromQL", label: "✗ errors > 1\n@2m → 5\ngot nothing", kind: "expr", status: "fail", got: "nothing", expected: [{ series: 0, value: 5 }] },
    { t_ms: 5 * MIN, lane: "HighErrors", label: "✗ @5m firing\ngot no alerts", kind: "firing", status: "fail", got: "no alerts", expected: [] },
    { t_ms: 9 * MIN, lane: "HighErrors", label: "✓ @9m firing", kind: "firing", status: "pass", got: null, expected: [] },
  ],
  anchors_ms: [0, MIN, 4 * MIN, 5 * MIN, 6 * MIN, 8 * MIN, 10 * MIN, 33 * MIN, 34 * MIN],
};

describe("promtest geometry", () => {
  it("lays checks out in their lanes and folds the quiet stretch", () => {
    const layout = layoutPromtest(model, { widthPt: 900, gutterPt: 80, measure: fixedMeasure() });
    expect(layout.lanes.map((l) => l.name)).toEqual(["PromQL", "HighErrors"]);
    expect(layout.panels).toHaveLength(2);
    expect(layout.breaks[0].gap_ms).toBe(23 * MIN);
    expect(layout.labels).toHaveLength(3);
  });

  it("zooms to a range", () => {
    const layout = layoutPromtest(model, { widthPt: 900, gutterPt: 80, measure: fixedMeasure(), xRange: [4 * MIN, 7 * MIN] });
    expect(layout.panels).toHaveLength(1);
    expect([layout.panels[0].x_lo, layout.panels[0].x_hi]).toEqual([4 * MIN, 7 * MIN]);
    expect(layout.labels.map((l) => layout.events[l.event].label)).toEqual([model.checks[1].label]);
  });

  it("draws a group with no checks from its anchors alone", () => {
    const bare = { ...model, lanes: [], checks: [], anchors_ms: [] };
    const layout = layoutPromtest(bare, { widthPt: 600, gutterPt: 40 });
    expect(layout.lanes).toEqual([]);
    expect(layout.panels).toHaveLength(1);
  });

  it("sizes strips around values and expectations", () => {
    const r = stripRange(model, 0);
    expect(r.flat).toBe(false);
    expect(r.lo).toBeLessThan(0);
    expect(r.hi).toBeGreaterThan(5);
    const flat = stripRange({ ...model, checks: [], series: [{ ...model.series[0], points: points([1, 1, 1]) }] }, 0);
    expect(flat.flat).toBe(true);
  });

  it("holds each value until the next sample and breaks at gaps", () => {
    const panel = { x_lo: 0, x_hi: 4 * MIN, left_pt: 0, width_pt: 4, events: [] };
    const d = stepPath(points([1, 2, null, 3]), panel, (t) => t / MIN, (v) => v);
    expect(d).toBe("M0 1L1 1L1 2L2 2M3 3");
    expect(valueChanges(points([1, 1, 2, null, 2]))).toEqual([0, 2, 4]);
    expect([formatValue(5), formatValue(0.25), formatValue(1234567.8)]).toEqual(["5", "0.25", "1235000"]);
  });

  it("styles checks by verdict, else by expectation", () => {
    expect(checkStyle({ kind: "firing", status: null }).edge).toBe("#d03b3b");
    expect(checkStyle({ kind: "none", status: null }).face).toBe("#ffffff");
    expect(checkStyle({ kind: "firing", status: "pass" }).edge).toBe("#0f8a52");
    expect(checkStyle({ kind: "none", status: "fail" })).toMatchObject({ edge: "#d03b3b", face: "#ffffff", strong: true });
  });
});

describe("<PromtestTimeline>", () => {
  it("renders the header before it knows its width (SSR)", () => {
    const html = renderToStaticMarkup(<PromtestTimeline model={model} />);
    expect(html).toContain("failing group");
    expect(html).not.toContain("<svg role");
  });

  it("draws strips, lanes, checks, the break and the legend", () => {
    const html = renderToStaticMarkup(<PromtestTimeline model={model} width={1000} measure={fixedMeasure()} />);
    expect(html).toContain("promtool: 1 passed, 2 failed");
    expect(html).toContain(">HighErrors</text>");
    expect(html).toContain(">got no alerts</text>");
    expect(html.match(/data-tlv-event=/g)).toHaveLength(3);
    expect(html).toContain(">+23m</text>");
    expect(html).toContain(">values: 0x4 5x30</text>");
    expect(html).toContain("✗ failed (promtool)");
    expect(html).toContain("expected sample");
    expect(html).not.toContain("Reset zoom");
  });

  it("shows a zoomed range with a reset button", () => {
    const html = renderToStaticMarkup(<PromtestTimeline model={model} width={1000} measure={fixedMeasure()} range={[4 * MIN, 7 * MIN]} showTitle={false} />);
    expect(html).toContain("Reset zoom");
    expect(html.match(/data-tlv-event=/g)).toHaveLength(1);
    expect(html).not.toContain("failing group</div>");
  });
});

describe("edge cases", () => {
  it("never splits on a gap equal to the threshold up to rounding", async () => {
    const { findClusters } = await import("../src");
    expect(findClusters([0, 0.1 + 0.2], 0.3)).toEqual([[0, 1]]);
    expect(findClusters([0, 0.3001], 0.3)).toEqual([[0], [1]]);
  });

  it("labels each run of NaN / ±Inf once, with a tick per sample", () => {
    const odd: PromtestModel = {
      ...model,
      checks: [],
      lanes: [],
      verdict: null,
      series: [
        {
          ...model.series[0],
          points: [
            { t_ms: 0, v: 1 },
            { t_ms: MIN, v: null, note: "NaN" },
            { t_ms: 2 * MIN, v: null, note: "NaN" },
            { t_ms: 3 * MIN, v: null, note: "+Inf" },
            { t_ms: 4 * MIN, v: 2 },
          ],
        },
      ],
      anchors_ms: [0, 4 * MIN],
    };
    const html = renderToStaticMarkup(<PromtestTimeline model={odd} width={800} measure={fixedMeasure()} />);
    expect(html.match(/>NaN<\/text>/g)).toHaveLength(1);
    expect(html.match(/>\+Inf<\/text>/g)).toHaveLength(1);
    expect(stripRange(odd, 0)).toMatchObject({ flat: false });
  });
});
