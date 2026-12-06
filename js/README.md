# timelineviz for JavaScript

Collision-free event timelines and swimlanes in the browser. This is the layout engine from the [timelineviz](https://github.com/garrywilliams/timeline_viz) Python package, ported to TypeScript, plus a React component. **No Python is needed**: send events as JSON from any backend and draw them in the browser.

- **Labels never collide.** Boxes don't overlap, connectors don't cross other labels, and the chart grows to fit.
- **Swimlanes.** One lane per log level, service or entity, on a shared clock or aligned to each lane's start.
- **Long gaps collapse** into labelled breaks (`+4h 42m`).
- **Same results as Python.** Every release passes the shared [conformance cases](https://github.com/garrywilliams/timeline_viz/blob/main/conformance/README.md).
- About 15 KB for the core (unminified, before compression), with no runtime dependencies. React is an optional peer dependency.

## Install

```bash
npm install @garrywilliams/timelineviz
```

Until it is published to npm, install it from a checkout of this repository:

```bash
cd timeline_viz/js && npm ci && npm run build && npm pack   # makes garrywilliams-timelineviz-0.1.0.tgz
cd your-app && npm install /path/to/garrywilliams-timelineviz-0.1.0.tgz
```

## React

```tsx
import { Timeline } from "@garrywilliams/timelineviz/react";

const doc = {
  title: "Orders",
  events: [
    { time: "2025-03-03T09:12:04Z", label: "Placed", lane: "A-1001" },
    { time: "2025-03-05T11:22:00Z", label: "Delivered", lane: "A-1001" },
    { time: "2025-03-07T16:20:12Z", label: "Placed", lane: "A-1004" },
    { time: "2025-03-13T15:35:00Z", label: "Delivered", lane: "A-1004" },
  ],
};

export function OrderTimeline() {
  return <Timeline events={doc} align="start" onEventClick={(e) => console.log(e)} />;
}
```

The chart fills its container's width and re-lays itself out when the container resizes. Its height follows from the label stacks.

| Prop | Default | Meaning |
|---|---|---|
| `events` | (required) | Events document `{title, events}` or a bare array of `{time, label, lane?}` |
| `align` | `"absolute"` | `"start"` puts every lane's first event at 0 and shows elapsed time: good for comparing entities from different dates |
| `thresholdMs` | none | Gaps longer than this become labelled breaks |
| `laneOrder` | severity / first seen | Lanes top to bottom. Log levels sort by severity |
| `laneColors` | status colours / palette | `{laneName: colour}` overrides |
| `timeZone` | `"UTC"` | `"local"` shows axis and tooltip times in the viewer's zone |
| `fontSize`, `fontFamily` | `12`, system UI | Label text, in CSS pixels |
| `width` | container width | A fixed width in CSS pixels |
| `selected`, `onEventClick` | | Highlight an event (by index in time order) and react to clicks or Enter/Space |
| `renderTooltip` | label, time, gap | `(event, info) => ReactNode` |
| `varyingHeight` | `false` | Stagger labels across several tracks |
| `zoomable` | `false` | Drag across the chart to zoom in; double-click or press "Reset zoom" to zoom out |
| `range`, `onRangeChange` | | Control the zoom yourself: `[lo, hi]` or `null` for everything |
| `defaultRange` | everything | Initial range when you don't control it |

### Zoom

With `zoomable`, a drag across the chart's background selects a time span. The chart then lays out only that span's events at full width, so crowded bursts spread out and the axis switches to finer ticks. Lanes keep their places even when one has no events in view. Event indices (`selected`, `onEventClick`) stay those of the full data. Drags start on the background, not on a label, so clicks and hovers work as before.

A range is in the layout's x units: epoch milliseconds with `align="absolute"`, and milliseconds since each lane's start with `align="start"`. To keep the range in your own state, for example to sync two charts, show it in the URL, or zoom from buttons:

```tsx
const [range, setRange] = useState<TimeRange | null>(null); // import type { TimeRange } from ".../react"
<Timeline events={doc} zoomable range={range} onRangeChange={setRange} />
<button onClick={() => setRange([Date.parse("2025-03-03T09:00Z"), Date.parse("2025-03-03T18:00Z")])}>Day one</button>
```

Theme the selection with `--tlv-zoom` and `--tlv-zoom-edge`. Without React, pass `xRange: [lo, hi]` to `computeLayout()`.

Theme it with CSS variables on any ancestor: `--tlv-ink`, `--tlv-muted`, `--tlv-rule`, `--tlv-band`, `--tlv-box`, `--tlv-bg`, `--tlv-selected`, `--tlv-tooltip-bg`, `--tlv-tooltip-ink`, `--tlv-zoom`, `--tlv-zoom-edge`. Lane colours come from `laneColors`.

Every event is focusable and has an accessible name. Labels placed by the last-resort rule (no clean slot was free) have a dashed outline.

### Promtest diagrams

`<PromtestTimeline>` draws a promtool unit-test group: each input series as a step strip, expression and alert checks in collision-free lanes, quiet stretches folded into breaks, and promtool's ✓/✗ verdicts when it ran. It is zoomable by default. The model comes from Python, which parses the promtool notation:

```python
from timelineviz.promtest import parse_promtest_file
from timelineviz.promtest_timeline import promtest_model

models = [promtest_model(g, index=k) for k, g in enumerate(parse_promtest_file("rules_test.yml"))]
```

```tsx
import { PromtestTimeline } from "@garrywilliams/timelineviz/react";

<PromtestTimeline model={models[0]} />
```

Props: `width`, `fontSize`, `fontFamily`, `zoomable` (default `true`), `range` / `defaultRange` / `onRangeChange` (ms since the test started), `showTitle`, `measure`. The same CSS variables apply, plus `--tlv-strip` and `--tlv-rule-strong`. `layoutPromtest()`, `stripRange()` and `stepPath()` in the core entry point hold the geometry for other renderers.

`dist/promtest-standalone.js` bundles the component with React for plain pages. `timelineviz --promtest --format html` uses it to write a self-contained page.

## Without React

`computeLayout()` returns plain geometry (panels, lanes, breaks and label boxes, in points and milliseconds), so you can draw it with anything: D3, canvas, Vue, Svelte or server-side SVG.

```ts
import { canvasMeasure, computeLayout } from "@garrywilliams/timelineviz";

const layout = computeLayout(doc, {
  align: "absolute",
  thresholdMs: 10 * 60_000,
  widthPt: 960,
  measure: canvasMeasure("500 9px Inter, sans-serif"),
});
// layout.lanes, layout.panels, layout.breaks, layout.labels; see conformance/README.md
```

The layout document has the same shape as Python's `layout_to_json()`, and the fields are documented in [`conformance/README.md`](https://github.com/garrywilliams/timeline_viz/blob/main/conformance/README.md). `panelTicks()`, `formatDuration()` and `formatTime()` help with axes and text.

## From a Java / Spring Boot backend

The backend only has to produce the events document. `Instant.toString()` is already the ISO format the contract expects:

```java
public record TimelineEvent(String time, String label, String lane) {}
public record EventsDocument(int version, String title, List<TimelineEvent> events) {}

@GetMapping("/api/orders/{id}/timeline")
EventsDocument timeline(@PathVariable String id) {
    var events = orderEvents.findByOrderId(id).stream()
        .map(e -> new TimelineEvent(e.occurredAt().toString(), e.type(), e.orderId()))
        .toList();
    return new EventsDocument(1, "Order " + id, events);
}
```

```tsx
const [doc, setDoc] = useState(null);
useEffect(() => { fetch(`/api/orders/${id}/timeline`).then((r) => r.json()).then(setDoc); }, [id]);
return doc ? <Timeline events={doc} /> : null;
```

Times without an offset are treated as UTC. Send `Instant`s, or `OffsetDateTime`s with their offset, rather than `LocalDateTime`s, unless your local times really are UTC.

## Try it without a build step

[`examples/browser.html`](https://github.com/garrywilliams/timeline_viz/blob/main/js/examples/browser.html) loads React from a CDN and this package from `dist/`. Run `npm run build`, then serve the repository root (for example `python3 -m http.server`) and open `/js/examples/browser.html`.

## Development

```bash
npm ci
npm run check    # typecheck, tests (including every conformance case), build
```

`npm run build:python` also copies the standalone promtest viewer to `src/timelineviz/static/promtest.js` in the Python package. CI fails if that copy is out of date.

`src/layout.ts` is a line-for-line port of `src/timelineviz/layout.py` and must stay in step with it. After an intended layout change in Python, run `make conformance` at the repository root. This package's tests then show whether the port still matches.
