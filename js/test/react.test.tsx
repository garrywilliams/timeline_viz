import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { fixedMeasure } from "../src";
import { Timeline, panelAt, rangeFromDrag } from "../src/react";

const events = {
  title: "Orders",
  events: [
    { time: "2025-03-03T09:12:04Z", label: "Placed", lane: "A-1001" },
    { time: "2025-03-05T11:22:00Z", label: "Delivered", lane: "A-1001" },
    { time: "2025-03-07T16:20:12Z", label: "Placed", lane: "A-1004" },
    { time: "2025-03-13T15:35:00Z", label: "Delivered\n(late)", lane: "A-1004" },
  ],
};

describe("<Timeline>", () => {
  it("renders an empty container before it knows its width (SSR)", () => {
    expect(renderToStaticMarkup(<Timeline events={events} />)).toBe('<div style="position:relative;width:100%"></div>');
  });

  it("draws lanes, labels, ticks and breaks at a fixed width", () => {
    const html = renderToStaticMarkup(
      <Timeline events={events} width={900} thresholdMs={86_400_000} measure={fixedMeasure()} selected={1} />,
    );
    expect(html).toContain('aria-label="Orders"');
    expect(html).toContain(">A-1001</text>");
    expect(html).toContain(">A-1004</text>");
    expect(html.match(/role="button"/g)).toHaveLength(4);
    expect(html).toContain(">(late)</text>"); // multi-line label
    expect(html).toMatch(/>\+\d+d( \d+h)?<\/text>/); // a labelled break
    expect(html).toContain('aria-pressed="true"');
    expect(html).toContain('stroke="#eb6834"'); // second lane colour
  });

  it("aligns to lane start and honours colour overrides", () => {
    const html = renderToStaticMarkup(
      <Timeline events={events.events} width={600} align="start" laneColors={{ "A-1001": "#123456" }} measure={fixedMeasure()} />,
    );
    expect(html).toContain('stroke="#123456"');
    expect(html).toContain(">0</text>");
    expect(html).toContain('aria-label="Timeline"');
  });

  it("draws a single lane without a gutter", () => {
    const html = renderToStaticMarkup(
      <Timeline events={[{ time: "2024-01-01T10:00:00Z", label: "Only" }]} width={400} measure={fixedMeasure()} timeZone="local" />,
    );
    expect(html).toContain(">Only</text>");
    expect(html).not.toContain("<circle cx=\"10\"");
  });
});

describe("<Timeline> drawing order", () => {
  it("draws every connector before any label box, so boxes hide connectors", () => {
    const dense = Array.from({ length: 12 }, (_, i) => ({ time: `2024-01-01T09:00:${String(i * 2).padStart(2, "0")}Z`, label: `event number ${i}` }));
    const html = renderToStaticMarkup(<Timeline events={dense} width={320} measure={fixedMeasure()} />);
    const lastConnector = html.lastIndexOf('stroke-opacity="0.7"');
    const firstBox = html.indexOf('rx="4"');
    expect(lastConnector).toBeGreaterThan(0);
    expect(lastConnector).toBeLessThan(firstBox);
    expect(html).toContain("stroke-dasharray"); // the case does force fallback labels
  });

  it("labels long breaks in whole days", () => {
    const html = renderToStaticMarkup(
      <Timeline
        events={[
          { time: "2024-01-01T09:00:00Z", label: "Start" },
          { time: "2024-01-28T20:00:00Z", label: "Weeks later" },
        ]}
        width={600}
        thresholdMs={86_400_000}
        measure={fixedMeasure()}
      />,
    );
    expect(html).toContain(">+27d</text>"); // 27d 11h, shown in whole days
  });
});

describe("<Timeline> zoom", () => {
  const burst = [
    { time: "2024-01-01T10:00:00Z", label: "start", lane: "a" },
    { time: "2024-01-01T10:00:10Z", label: "middle", lane: "b" },
    { time: "2024-01-01T10:00:20Z", label: "end", lane: "a" },
  ];
  const t = (s: string) => Date.parse(s);

  it("shows only events in a controlled range, with a reset button", () => {
    const html = renderToStaticMarkup(
      <Timeline events={burst} width={600} measure={fixedMeasure()} zoomable range={[t("2024-01-01T10:00:05Z"), t("2024-01-01T10:00:15Z")]} onRangeChange={() => {}} />,
    );
    expect(html.match(/role="button"/g)).toHaveLength(1);
    expect(html).toContain(">middle</text>");
    expect(html).not.toContain(">start</text>");
    expect(html).toContain(">Reset zoom</button>");
    expect(html).toContain('style="display:block');
    expect(html).toContain("cursor:crosshair");
    expect(html).toContain('data-tlv-event="1"'); // indices stay those of the full data
  });

  it("starts from defaultRange when uncontrolled", () => {
    const html = renderToStaticMarkup(
      <Timeline events={burst} width={600} measure={fixedMeasure()} zoomable defaultRange={[t("2024-01-01T10:00:15Z"), t("2024-01-01T10:00:25Z")]} />,
    );
    expect(html.match(/role="button"/g)).toHaveLength(1);
    expect(html).toContain(">end</text>");
  });

  it("says so when the range holds no events", () => {
    const html = renderToStaticMarkup(
      <Timeline events={burst} width={600} measure={fixedMeasure()} zoomable range={[t("2024-01-01T11:00:00Z"), t("2024-01-01T11:01:00Z")]} />,
    );
    expect(html).toContain("No events in this range");
    expect(html).not.toContain('role="button"');
  });

  it("adds no zoom affordances unless asked", () => {
    const html = renderToStaticMarkup(<Timeline events={burst} width={600} measure={fixedMeasure()} />);
    expect(html).not.toContain("crosshair");
    expect(html).not.toContain("Reset zoom");
  });
});

describe("zoom helpers", () => {
  const panel = { x_lo: 1000, x_hi: 2000, left_pt: 100, width_pt: 200, events: [] };

  it("finds the panel under a point", () => {
    const second = { ...panel, left_pt: 350 };
    expect(panelAt([panel, second], 150)).toBe(0);
    expect(panelAt([panel, second], 400)).toBe(1);
    expect(panelAt([panel, second], 320)).toBe(-1); // in the break
    expect(panelAt([panel, second], 320, 25)).toBe(0); // nearer the first
    expect(panelAt([panel, second], 340, 25)).toBe(1);
    expect(panelAt([panel, second], 90, 21.6)).toBe(0); // the left margin
    expect(panelAt([panel, second], 50, 21.6)).toBe(-1); // the lane names
  });

  it("maps a drag to x, either direction, clamped to the panel", () => {
    expect(rangeFromDrag(panel, 150, 200)).toEqual([1250, 1500]);
    expect(rangeFromDrag(panel, 200, 150)).toEqual([1250, 1500]);
    expect(rangeFromDrag(panel, 250, 999)).toEqual([1750, 2000]);
  });

  it("treats a short drag as a click", () => {
    expect(rangeFromDrag(panel, 150, 154, 6)).toBeNull();
    expect(rangeFromDrag(panel, 150, 150)).toBeNull();
  });
});
