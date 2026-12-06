import { describe, expect, it } from "vitest";
import {
  computeLayout,
  defaultLaneOrder,
  findClusters,
  fixedMeasure,
  formatDuration,
  formatGap,
  formatTime,
  isoTime,
  laneColors,
  panelTicks,
  parseEvents,
  parseTime,
} from "../src";

describe("parseTime", () => {
  it("treats offset-less times as UTC and converts offsets", () => {
    expect(parseTime("2024-01-01T10:00:00")).toBe(Date.UTC(2024, 0, 1, 10));
    expect(parseTime("2024-01-01 10:00:00Z")).toBe(Date.UTC(2024, 0, 1, 10));
    expect(parseTime("2024-01-01T12:00:00+02:00")).toBe(Date.UTC(2024, 0, 1, 10));
    expect(parseTime("2024-01-01T05:30:00-0430")).toBe(Date.UTC(2024, 0, 1, 10));
    expect(parseTime("2024-01-01")).toBe(Date.UTC(2024, 0, 1));
    expect(parseTime("2024-01-01T10:00")).toBe(Date.UTC(2024, 0, 1, 10));
  });
  it("truncates to the millisecond and accepts a comma", () => {
    expect(parseTime("2024-01-01T10:00:00.1239")).toBe(Date.UTC(2024, 0, 1, 10, 0, 0, 123));
    expect(parseTime("2024-01-01 10:00:00,5")).toBe(Date.UTC(2024, 0, 1, 10, 0, 0, 500));
  });
  it("rejects junk", () => {
    expect(parseTime("yesterday")).toBeNull();
    expect(parseTime("2024-13-45")).not.toBeNull(); // Date.UTC rolls over, as JavaScript does
  });
});

describe("parseEvents", () => {
  it("sorts stably and normalises", () => {
    const { title, events } = parseEvents({
      title: "T",
      events: [
        { time: "2024-01-01T10:00:00Z", label: "b", lane: "x" },
        { time: "2024-01-01T09:00:00", label: "a" },
        { time: "2024-01-01T10:00:00Z", label: "c", lane: "x" },
      ],
    });
    expect(title).toBe("T");
    expect(events.map((e) => e.label)).toEqual(["a", "b", "c"]);
    expect(events[0]).toMatchObject({ lane: null, source: 1, time: "2024-01-01T09:00:00Z" });
    expect(parseEvents([{ time: "2024-01-01", label: "x" }]).title).toBeNull();
  });
  it("reports bad input", () => {
    expect(() => parseEvents({ events: [{ label: "x" } as never] })).toThrow(/needs a/);
    expect(() => parseEvents({ events: [{ time: "nope", label: "x" }] })).toThrow(/cannot parse/);
    expect(() => parseEvents({ version: 2, events: [] })).toThrow(/unsupported/);
    expect(() => parseEvents({} as never)).toThrow(/events/);
  });
});

describe("helpers", () => {
  it("isoTime drops .000", () => {
    expect(isoTime(Date.UTC(2024, 0, 1))).toBe("2024-01-01T00:00:00Z");
    expect(isoTime(Date.UTC(2024, 0, 1, 0, 0, 0, 250))).toBe("2024-01-01T00:00:00.250Z");
  });
  it("orders log levels by severity, other lanes by first appearance", () => {
    expect(defaultLaneOrder(["INFO", "error", "WARN", "INFO"])).toEqual(["error", "WARN", "INFO"]);
    expect(defaultLaneOrder(["b", "a", null])).toEqual(["b", "a", null]);
  });
  it("clusters on gaps", () => {
    expect(findClusters([0, 1, 5, 6], 2)).toEqual([[0, 1], [2, 3]]);
    expect(findClusters([], 1)).toEqual([]);
  });
  it("formats durations like the Python facts", () => {
    expect(formatDuration(0)).toBe("0s");
    expect(formatDuration(37_000)).toBe("37s");
    expect(formatDuration(92_000)).toBe("1m 32s");
    expect(formatDuration((86400 + 3600 + 3561) * 1000)).toBe("1d 2h");
    expect(formatDuration(86_370_000)).toBe("1d");
  });
  it("shows whole days for gaps from a week up", () => {
    const day = 86_400_000;
    expect(formatGap(27 * day + 11 * 3_600_000)).toBe("27d");
    expect(formatGap(27.5 * day)).toBe("28d");
    expect(formatGap(7 * day)).toBe("7d");
    expect(formatGap(6 * day + 23 * 3_600_000)).toBe("6d 23h");
    expect(formatGap(4 * 3_600_000 + 42 * 60_000)).toBe("4h 42m");
  });
  it("formats times in UTC by default", () => {
    expect(formatTime(Date.UTC(2025, 2, 7, 16, 20, 12))).toBe("Fri 7 Mar 2025, 16:20:12");
    expect(formatTime(Date.UTC(2025, 2, 7, 16, 20, 12, 5))).toBe("Fri 7 Mar 2025, 16:20:12.005");
    expect(formatTime(0, "local")).toMatch(/1970|1969/);
  });
  it("colours lanes by status or palette", () => {
    expect(laneColors(["ERROR", "INFO"]).get("ERROR")).toBe("#d03b3b");
    const c = laneColors([..."abcdefghi"]);
    expect(c.get("a")).toBe("#2a78d6");
    expect(c.get("i")).toBe("#8a8985");
  });
});

describe("computeLayout", () => {
  const events = [
    { time: "2024-01-01T09:00:00Z", label: "a", lane: "x" },
    { time: "2024-01-01T09:30:00Z", label: "b", lane: "x" },
    { time: "2024-06-01T12:00:00Z", label: "c", lane: "y" },
  ];
  it("aligns lanes to their start", () => {
    const l = computeLayout(events, { align: "start" });
    expect(l.events.map((e) => e.x)).toEqual([0, 1_800_000, 0]);
    expect(l.panels).toHaveLength(1);
    expect(l.threshold_ms).toBeNull();
  });
  it("breaks on gaps and validates options", () => {
    const l = computeLayout(events, { thresholdMs: 86_400_000, measure: fixedMeasure(6) });
    expect(l.panels).toHaveLength(2);
    expect(l.breaks[0].after_panel).toBe(0);
    expect(() => computeLayout(events, { align: "local" as never })).toThrow(/align/);
    expect(() => computeLayout([])).toThrow(/no events/);
    expect(() => computeLayout(events, { laneOrder: ["x"] })).toThrow(/missing/);
  });
  it("supports staggered tracks", () => {
    const many = Array.from({ length: 8 }, (_, i) => ({ time: `2024-01-01T09:0${i}:00Z`, label: `event ${i}` }));
    const l = computeLayout(many, { varyingHeight: true, widthPt: 2000 });
    expect(Math.max(...l.labels.map((x) => x.level))).toBeGreaterThan(0);
  });
});

describe("panelTicks", () => {
  const panel = { x_lo: Date.UTC(2024, 0, 1, 8, 55), x_hi: Date.UTC(2024, 0, 1, 12, 5), left_pt: 0, width_pt: 400, events: [] };
  it("puts round clock times on an absolute axis", () => {
    const t = panelTicks(panel, "absolute");
    expect(t[0].label).toBe("09:00");
    expect(t.every((x) => x.x >= panel.x_lo && x.x <= panel.x_hi)).toBe(true);
  });
  it("labels elapsed time on a start axis and skips negatives", () => {
    const t = panelTicks({ ...panel, x_lo: -100_000, x_hi: 3 * 86_400_000 }, "start");
    expect(t[0].label).toBe("0");
    expect(t.at(-1)?.label).toMatch(/^\+\d+d/);
  });
  it("uses dates for multi-day steps and seconds for short spans", () => {
    expect(panelTicks({ ...panel, x_hi: panel.x_lo + 20 * 86_400_000 }, "absolute")[0].label).toMatch(/Jan/);
    expect(panelTicks({ ...panel, x_hi: panel.x_lo + 20_000 }, "absolute", { timeZone: "local" })[0].label).toMatch(/:\d\d:\d\d$/);
  });
});

describe("computeLayout xRange (zoom)", () => {
  const doc = {
    events: [
      { time: "2024-01-01T10:00:00Z", label: "a", lane: "x" },
      { time: "2024-01-01T10:00:10Z", label: "b", lane: "y" },
      { time: "2024-01-01T10:00:20Z", label: "c", lane: "x" },
      { time: "2024-01-01T12:00:00Z", label: "d", lane: "y" },
    ],
  };
  const t = (s: string) => Date.parse(s);

  it("lays out only the events in range, with the panel spanning the range", () => {
    const lo = t("2024-01-01T10:00:05Z");
    const hi = t("2024-01-01T10:00:25Z");
    const L = computeLayout(doc, { xRange: [hi, lo] }); // either order
    expect(L.events).toHaveLength(4); // indices stay stable
    expect(L.labels.map((b) => b.event)).toEqual([1, 2]);
    expect(L.panels).toHaveLength(1);
    expect(L.panels[0].events).toEqual([1, 2]);
    expect(L.panels[0].x_lo).toBeCloseTo(lo, 3);
    expect(L.panels[0].x_hi).toBeCloseTo(hi, 3);
    expect(L.lanes.map((l) => l.name)).toEqual(["x", "y"]); // lanes keep their places
  });

  it("keeps breaks inside the range, pinning only the outer panel edges", () => {
    const lo = t("2024-01-01T09:59:00Z");
    const hi = t("2024-01-01T12:01:00Z");
    const L = computeLayout(doc, { xRange: [lo, hi], thresholdMs: 600_000 });
    expect(L.panels).toHaveLength(2);
    expect(L.panels[0].x_lo).toBeCloseTo(lo, 3);
    expect(L.panels[1].x_hi).toBeCloseTo(hi, 3);
    expect(L.breaks).toHaveLength(1);
  });

  it("measures align='start' ranges from each lane's start in the full data", () => {
    // y starts at 10:00:10, so d is at +1h59m50s; c is x's +20s.
    const L = computeLayout(doc, { align: "start", xRange: [15_000, 30_000] });
    expect(L.labels.map((b) => b.event)).toEqual([2]);
  });

  it("draws one empty panel when nothing is in range", () => {
    const lo = t("2024-01-01T11:00:00Z");
    const L = computeLayout(doc, { xRange: [lo, lo + 60_000], widthPt: 500 });
    expect(L.labels).toEqual([]);
    expect(L.panels).toHaveLength(1);
    expect(L.panels[0].events).toEqual([]);
    expect(L.panels[0].x_lo).toBeCloseTo(lo, 3);
    expect(L.panels[0].left_pt + L.panels[0].width_pt).toBeLessThanOrEqual(500);
    expect(L.lanes).toHaveLength(2);
  });

  it("widens a zero-width range and rejects non-finite ones", () => {
    const at = t("2024-01-01T10:00:10Z");
    const L = computeLayout(doc, { xRange: [at, at] });
    expect(L.panels[0].x_hi).toBeGreaterThan(L.panels[0].x_lo);
    expect(L.labels.map((b) => b.event)).toEqual([1]);
    expect(() => computeLayout(doc, { xRange: [0, Number.NaN] })).toThrow(/finite/);
  });

  it("changes nothing when omitted or null", () => {
    expect(computeLayout(doc, { xRange: null })).toEqual(computeLayout(doc));
  });
});
