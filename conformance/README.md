# Timeline layout contract (version 1)

`timelineviz` lays out a timeline (panels, lanes, label boxes) and then draws it. The layout step is pure geometry, so any language can implement it. This folder defines what that step must produce, so implementations in other languages give the same result as Python. The TypeScript package in [`../js`](../js) runs every case in its test suite.

## Events document (input)

What a backend sends: a Spring Boot controller, a log pipeline, a hand-written file.

```json
{
  "version": 1,
  "title": "Orders",
  "events": [
    {"time": "2025-03-03T09:12:04Z", "label": "Placed", "lane": "A-1001"},
    {"time": "2025-03-03T09:12:41Z", "label": "Paid", "lane": "A-1001"}
  ]
}
```

- `time`: ISO 8601. **A time without an offset is UTC**, and a time with an offset is converted to UTC. Precision is one millisecond; anything finer is dropped.
- `label`: text for the event's box. A `\n` starts a new line.
- `lane`: optional. Events with the same lane share a row. Omit it on every event for a single timeline.
- `version` is optional and defaults to 1. A bare array of events is also accepted.

Python: `timeline_from_json()` / `timeline_to_json()`. CLI: `timelineviz events.json --input-format json ...`.

## Layout document (output)

`layout_to_json()` in Python, or `timelineviz events.json --input-format json --format layout-json`.

| Field | Meaning |
|---|---|
| `align` | `"absolute"`: `x` is milliseconds since the Unix epoch. `"start"`: `x` is milliseconds since the event's lane began |
| `width_pt`, `gutter_pt` | Total width, and the left margin kept for lane names. Sizes are points (1/72 in); scale them to pixels as you like |
| `height_pt` | Height of all lanes stacked (no title or axis band) |
| `threshold_ms` | Gap that splits panels, or `null` for none |
| `lanes[]` | Top to bottom. `top_pt` and `baseline_pt` (the lane's line) are measured **down from the top**, as in SVG. `above_pt` / `below_pt` are the label space each side of the line |
| `panels[]` | Continuous time segments, left to right: `x_lo`/`x_hi` (ms), `left_pt`/`width_pt`, and the indices of their `events` (empty for a panel that holds only anchors) |
| `breaks[]` | Between panel `after_panel` and the next: `gap_ms` skipped |
| `events[]` | Every event in time order, with `index`, normalised `time`, `label`, `lane` and its `x` |
| `labels[]` | One box per event: `event` index, `lane` index, `side` (`above`/`below`), `level` (track, 0 nearest the line), `box_lo`/`box_hi` (ms), `offset_pt` (line to the box's near edge), `width_pt`, `height_pt`, and `fallback` |

To draw a label in panel `p` and lane `l`, map `x` with `left_pt + (x - x_lo) / (x_hi - x_lo) * width_pt`. The box's near edge is `offset_pt` above (`baseline_pt - offset_pt`) or below (`baseline_pt + offset_pt`) the lane line. Draw a connector from the event's point on the line to that edge.

`fallback: true` means the label could not be placed cleanly. Either no position satisfied the packing rules (the box is stacked above everything on its side, and its connector may run behind another box), or the box is wider than its panel's share of the width (below), so it extends past it. Renderers draw fallback boxes differently, and a caller can widen the chart when it sees them.

## The algorithm

The reference is [`src/timelineviz/layout.py`](../src/timelineviz/layout.py): `find_clusters`, `pack_labels` and `compute_layout`, with its constants. In short:

1. Sort events by time and split them into panels wherever a gap exceeds the threshold.
2. Share the width between panels in proportion to the label width each needs.
3. In each panel and lane, place labels in time order, alternating the preferred side. Each label goes in the lowest track where its box (centred, or anchored left or right, kept inside the panel) does not:
   1. overlap another box in the same track;
   2. need a connector through a lower box;
   3. cover the connector of a taller label already placed.
   A box wider than its panel is kept inside the panel's *share* instead: the panel plus the outer margin (0.3in) at either end of the chart, or half the break gap (0.35in) towards a neighbouring panel. Shares never overlap, so labels of adjacent panels cannot collide. A box wider than its share is placed the same way but marked `fallback`.
4. Size each lane to fit its tallest stacks.

Implementations must use the same arithmetic as the reference: `days = ms / 86400000`, the same constants, and the same order of operations. Then comparisons in the packer agree exactly, not just approximately.

## Conformance cases

[`cases/*.json`](cases) each hold:

- `events`: an events document;
- `options`: `align`, `threshold_ms`, `width_pt`, `gutter_pt`, `varying_height`, and optionally `anchors_ms`: positions in x units that must stay visible without a label (e.g. where a plotted value changes). Anchors take part in splitting panels and in each panel's `x_lo`/`x_hi`; a panel may hold only anchors, and then its `events` is empty. Python: `layout_to_json(anchors_ms=...)`; TypeScript: `computeLayout({anchorsMs})`;
- `measure`: `{"kind": "fixed", "char_width_pt": 5.4}`. Every character of a line is 5.4pt wide, so no fonts are involved. A line's width is its number of Unicode code points × 5.4;
- `expected`: the layout document.

An implementation passes when, for every case, it produces the same panels, lanes, breaks and labels (same `side`, `level` and `fallback`), with numbers equal to within 0.01pt and 1ms. The expected values are rounded to three decimal places.

The cases are generated by [`src/timelineviz/tests/conformance_cases.py`](../src/timelineviz/tests/conformance_cases.py). After an intended layout change, run `make conformance` and commit the result. CI fails while the committed files are stale, and each case is also checked against the packing rules independently of the packer.
