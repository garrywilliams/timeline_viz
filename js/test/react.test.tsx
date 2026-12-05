import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { fixedMeasure } from "../src";
import { Timeline } from "../src/react";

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
