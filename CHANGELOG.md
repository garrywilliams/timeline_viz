# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.2.0] - 2026-12-06

Promtest diagrams rebuilt on the shared layout engine, drawn on pull requests by a GitHub Action, judged by promtool, and zoomable in HTML. Released with npm `@garrywilliams/timelineviz` 0.2.0.

### Changed

- **Promtest diagrams redrawn on the shared layout engine** (`style="timeline"`, now the default). Each `input_series` is a compact step strip, labelled where the value changes. Expected samples appear as diamonds on the series they describe. Expression checks and each alert name get a lane, with collision-free labels that stay inside the chart, and a guide up through the series. Quiet stretches fold into labelled breaks by default (ten intervals; `break_gap_minutes` / `--promtest-break-gap` sets the threshold, `inf` turns it off), and a break never hides a value change. Alerts read as expected to fire (red) or not (grey), and series colours avoid red and amber. The original renderer stays available for one release as `style="classic"` / `--promtest-style classic`; `label_layout` and `color_scheme` apply to it only.

### Added

- **Layout anchors:** `compute_layout(anchors=...)`, `layout_to_json(anchors_ms=...)` and, in JavaScript, `computeLayout({anchorsMs})` keep unlabelled positions visible: they take part in breaks and panel ranges, and a panel may hold only anchors. New conformance case `anchors_unlabelled`; the other cases are unchanged.
- **`promtest-action`**, a GitHub Action that draws the promtool tests a pull request changes and posts them in one sticky comment, with the previous version folded underneath. Images go to an orphan `timelineviz-diagrams` branch, and pull requests from forks get them as an artifact. This repository runs it on changes to the example tests.
- `python -m timelineviz.promtest_report`: the report behind the action, for any two git revisions (`--base`, `--head`, `--paths`, `--format`, `--url-template`).
- **Pass or fail from promtool:** `--promtool PATH` (CLI), `promtool_result=` (`plot_promtest`, timeline style) and `--promtool` (`promtest_report`) run `promtool test rules --junit` and mark each check ✓ passed or ✗ failed, with what promtool got for a failure and the totals in the title. Groups promtool can't test show its error. `timelineviz.promtest_promtool` parses the JUnit output (`run_promtool`, `parse_junit`). The action's new `promtool-version` input (off by default) downloads promtool, checks its sha256 and adds a verdict per file to the comment.
- **Zoomable promtest HTML:** `--promtest --format html` (or `timelineviz.promtest_html.promtest_html()`) writes one self-contained page with every test group as a chart you can zoom: drag to lay a span out again at full width, double-click to reset. Hovering a check shows its details. `promtest_timeline.promtest_model()` is the JSON model behind it.
- `layout_to_json()` and `computeLayout()` accept a timeline with no events when anchors are given (a test with series but no checks). New conformance case `anchors_only`.
- `timelineviz.promtest_timeline.promtest_checks()` / `promtest_anchors()`: the check events and anchors behind the promtest diagram, for other renderers.

### Fixed

- **Breaks at exactly the threshold.** A quiet gap equal to the break threshold (for example 13m to 23m with the default ten-interval threshold) could fold or not depending on float rounding, so the PNG and the HTML of the same test disagreed. A gap must now exceed the threshold by more than rounding error (a relative 1e-9, `GAP_TOLERANCE`), in both layout engines, the classic promtest renderer and Mermaid notes. New conformance case `gap_equals_threshold`. Layouts with no gap that close to the threshold are unchanged.
- **`NaN` and `Inf` in promtool series.** `values` strings with `NaN`, `Inf`, `+Inf` or `-Inf` (any case, also as `Infx2` or `1+Infx1`) failed to parse. They now parse, and the diagram marks those samples at the foot of the strip (`NaN`, `+Inf`, `-Inf`, once per run) instead of on the value axis. A run of NaNs no longer counts as a change at every sample. Expected samples of NaN or ±Inf appear in the check's label only. The first sample of `a+bxN` is now always `a` (it was `a + 0·b`, which is NaN when `b` is infinite).

### npm package

`@garrywilliams/timelineviz` 0.2.0:

- **Zoom in `<Timeline>`**: `zoomable` lets you drag across the chart to zoom into a span, then double-click or press "Reset zoom" to zoom out. The zoomed span is laid out again at full width. `range` / `onRangeChange` / `defaultRange` let your app control the zoom. Exports `TimeRange`, `panelAt()` and `rangeFromDrag()`.
- `computeLayout()` takes `anchorsMs` (see Added above), and accepts no events when anchors are given.
- **`<PromtestTimeline>`**: promtool test groups as series strips over check lanes, zoomable, with promtool's verdicts. It draws the model Python's `promtest_model()` writes. The core entry point gains `layoutPromtest()`, `stripRange()`, `stepPath()`, `valueChanges()` and `formatValue()`, plus the `PromtestModel` types. `dist/promtest-standalone.js` bundles the component with React for plain pages.
- `computeLayout()` takes `xRange: [lo, hi]` to lay out only the events in that span, with the outer panel edges pinned to it. Every event keeps its index. This is a JavaScript-only option, and layouts without it are unchanged (all conformance cases pass).

## [1.1.1] - 2026-12-05

Fixes from the first downstream use of the npm package: labels at phone widths, and break labels at a scale of weeks.

### Fixed

- **Labels past the chart edge on narrow charts.** A label wider than its panel was centred on its event without any bound, so at phone widths the labels of the last panel ran past the right edge (and were cut off), without being marked `fallback`. Such a label is now kept inside the panel's share of the width (the panel plus the outer margin, or half the break gap towards a neighbour). A label wider than even that is marked `fallback` and kept inside the chart if it fits. Layouts where every label fits its panel are unchanged.
- **Panels wider than the chart.** When the minimum panel width did not fit (for example a lane-name gutter on a 240pt chart), panels were made wider than the requested width. The minimum now shrinks to an equal share, so panels always fit.
- Conformance: two new cases, `narrow_wide_labels` and `narrow_too_wide_fallback`, and the test suite checks that labels stay within bounds.

### Changed

- **Break labels from a week up show whole days** (`+27d`, not `+27d 11h`), in the matplotlib renderers and the React component. Shorter breaks keep two units (`+3d 21h`, `+4h 42m`). New helpers: `format_break()` in Python, `formatGap()` in JavaScript. Facts, Mermaid notes, tooltips and axis ticks keep exact durations.

### npm package

- `@garrywilliams/timelineviz` 0.1.3: the layout and break-label fixes above, and `<Timeline>` draws every connector before any label box, so a fallback label's connector passes behind lower boxes instead of being drawn over them (as the matplotlib renderer already did).
- `@garrywilliams/timelineviz` 0.1.2: export `./package.json`, so tools can read `@garrywilliams/timelineviz/package.json` (it threw `ERR_PACKAGE_PATH_NOT_EXPORTED`).
- `@garrywilliams/timelineviz` 0.1.1: the first version published from the release workflow, with npm provenance. No code changes from 0.1.0.

## [1.1.0] - 2026-12-05

JSON in and out, so other languages and web front ends can use the layout without Python.

### Added

- **Events JSON:** `timeline_from_json()` / `timeline_to_json()` and CLI `--input-format json` read and write a versioned events document (`{"version": 1, "events": [{"time", "label", "lane"}]}`). Times without an offset are UTC; precision is one millisecond.
- **Layout JSON:** `layout_to_json()` / `to_layout_json()` and `--format layout-json` return the computed layout (panels, lanes, breaks, label boxes) in points and milliseconds, for renderers in other languages.
- **JavaScript package** (`js/`, npm `@garrywilliams/timelineviz` 0.1.0): a TypeScript port of the layout that passes every conformance case, with helpers for ticks and durations, and a `<Timeline>` React component (`@garrywilliams/timelineviz/react`). CI typechecks, tests and builds it. Versioned separately from the Python package.
- **Conformance cases:** `conformance/` documents the contract and holds nine input / expected-layout cases, generated with a font-free measure (`fixed_measure()`). `make conformance` regenerates them, and CI fails while they are stale.

## [1.0.0] - 2026-11-23

First stable release. Function signatures are unchanged from 0.x; see "Changed" and the README's "Upgrading from 0.x" for defaults that moved.

### Added

- **Swimlanes:** `render_swimlanes()` and CLI `--swimlanes` draw one lane per `Event.lane`, with breaks shared by all lanes and lane names in a left gutter.
  - Event logs: `timeline_from_event_log(..., lane_column=)` / `--lane-column`. Raw logs default to the parsed `level`. Levels are ordered by severity and use status colours.
  - Entities: `timeline_from_wide_entities()`; in the CLI, `--swimlanes` on wide CSV gives one lane per `--id-column` value (or per row).
  - `align="start"` / `--align start` aligns each lane to its first event and shows elapsed time (`+1h 30m`). It is the default for entities, and has no breaks unless `--threshold-days` is given.
- **Mermaid output:** `to_mermaid()` and `--format mmd` (stdout without `-o`, `.mmd` file with it), as a `sequenceDiagram` (default) or `gantt` (`--mermaid-style gantt`).
- **Facts:** `to_facts()` / `timeline_facts()` and `--format facts` / `facts-json` state every event, duration and lane comparison (median, fastest, slowest, per-stage table) as exact Markdown or JSON. Log-level lanes get the largest gaps instead.
- **Briefs:** `fill_brief()` and `--brief-template FILE` fill `{{facts}}` / `{{title}}` in a template, e.g. a brief for an image model. `docs/brief-template.md` is a starting template and `docs/infographic-prompt.md` a worked example. Unknown placeholders are an error.
- `examples/order_fulfilment.csv` (synthetic) and `examples/swimlanes_levels.mmd`; `make example-charts` also renders `swimlanes_levels.png` and `swimlanes_orders.png`.
- `Event` / `Timeline` data model (`timelineviz.model`) with `timeline_from_wide` and `timeline_from_event_log` builders, and `render_timeline` to draw any `Timeline`. All are exported from `timelineviz`.
- Collision-free label layout (`timelineviz.layout`): label boxes never overlap, connectors never cross another label, and boxes stay inside their panel. The figure height grows to fit.
- Timeline breaks are labelled with the time skipped (e.g. `+3d 2h`).
- CLI `--format png|svg|pdf` and `output_format=` on `plot_multiple_timelines`. `output_file` already picked the format from its extension.
- `examples/patient_journeys.csv`; `make example-charts` now regenerates the README hero image too.

### Changed

- Timelines use a date-aware time axis (`ConciseDateFormatter`) along the bottom, with light gridlines, instead of two `HH:MM:SS` ticks per panel drawn on the timeline itself.
- `figsize` now defaults to `None`: 15in wide, height fitted to the labels. Pass `(width, None)` to fix only the width. CLI `--figsize` accepts `W` or `W,H` and defaults to auto.
- `date_rotation` now defaults to `0` (the concise date labels no longer need rotating).
- Panel widths are proportional to the label space each panel needs, and break marks are aligned with the timeline.
- `varying_height` still staggers labels, but it is no longer needed to avoid overlaps.
- The sdist no longer bundles `images/` (3.1 MB → 205 KB). The README loads its images from GitHub.
- Package status is now `Production/Stable`. The README is reorganised around the three inputs plus swimlanes and Mermaid, with an "Upgrading from 0.x" section.
- The README's AI-generated healthcare infographic is replaced by [`docs/infographic-prompt.md`](docs/infographic-prompt.md), a reproducible brief built from the synthetic order data.

### Fixed

- `$` in labels (e.g. log messages) is shown literally instead of being parsed as mathtext.
- Timestamps with UTC offsets are now converted to UTC instead of having the offset dropped, so events recorded in different offsets plot in true chronological order.
- `--colors` / `color_scheme` now honour every key and accept partial schemes (unspecified keys use the defaults). Previously the CLI required all eight keys but used only `line` and `point_face`, and a partial dict through the API raised `KeyError`. Unknown keys and invalid colours are now reported as errors.
- Wide mode with `--id-column`: an entity spread across several rows now shows the events from every row, not just the first.
- `show_plot=True` now opens a window on every GUI backend, including matplotlib's current Qt backend name `qtagg`.
- Promtest: Alert Checks rows keep a stable order between runs.
- Promtest: with several test groups, a non-`.png` `output_file` (e.g. `.svg`) now writes one file per group instead of overwriting a single file.

## [0.4.3] - 2026-04-07

#### Added

- Cap tick density for readability by @pecastro in #19


## [0.4.2] - 2026-04-03

### Added

- Raw log parsing for `--event-log` with `--raw-log-format auto` / `timestamped` / `kubectl`, so common timestamp-first logs can be piped directly into `timelineviz` without an intermediate CSV transform.
- `examples/raw_kubectl_logs.log` and `examples/raw_timestamped_app.log` plus rendered image assets to show what raw-log timelines look like in practice.

## [0.4.1] - 2026-04-03

### Added

- CLI stdin support: omit the input path or pass `-` to read CSV/YAML content from stdin in wide CSV mode, `--event-log`, or `--promtest`.

## [0.4.0] - 2026-04-03

### Added

- GitHub Actions CI workflow for linting, multi-version tests, packaging validation, and a Windows smoke test.
- GitHub Actions release workflow for GitHub Release-driven PyPI publishing with Trusted Publishing.
- Dependabot configuration for GitHub Actions, `uv`, and `pre-commit` updates.
- `.pre-commit-config.yaml` and `ruff` tooling for a consistent local developer loop.
- `varying_height` / `--varying-height` for non-promtest timelines, which staggers event label bubbles at multiple heights above and below the line.
- `examples/review_event_log_breaks.csv` and `images/event_log_timeline_breaks.png` as a richer documented event-log example with varying-height labels and multiple time breaks.

### Changed

- Supported Python versions are now 3.11+.
- `Makefile` now includes local lint, format, dependency lock, dist validation, and `check` targets that mirror CI.
- `DEVELOPING.md` now documents the contributor workflow, release flow, Mermaid diagrams, and the one-time PyPI/GitHub environment setup.

## [0.3.1] - 2026-03-25

### Added

- **Examples:** `examples/promtest_callout_packing.yml` plus `images/promtest_callout_packing.png` and `promtest_callout_packing_compact.png` (directional callout packing demos); `examples/promtest_alert_panel_demo.yml` and `images/promtest_alert_panel_demo.png` for dense Alert Checks rows.

### Changed

- **Promtest callout packing:** interval packing uses **directional** x-extents (left- vs right-anchored rows) so well-separated eval/alert callouts reuse lower tracks instead of over-stacking.
- **Promtest Alert Checks panel:** extra y-axis headroom from stacked label depth so labels stay inside the axes; annotations use `clip_on=True` where appropriate.
- **Promtest top series key:** first-series subtitle (metric + `values:` string) moves **below** the top subplot when callouts or a lower panel would obscure it; slightly increased multi-row vertical spacing.

### Documentation

- **PROMTEST.md** and **`examples/gen_charts.py`:** cover new fixtures and generated figures.

## [0.3.0] - 2026-03-24

### Added

- **Promtest label layouts:** `plot_promtest(..., label_layout=...)` and CLI **`--promtest-label-layout`** with **`readable`** (default), **`compact`**, and **`legacy`**. Readable/compact use **interval packing** so eval/alert callouts on different minutes can share a vertical track when their estimated widths do not overlap; figure height follows the packed row count.
- **Callout styling:** vertical accent on the leading or trailing box edge (flush with the frame), inward text padding from the bar, and point-based vertical spacing between rows.
- **Examples:** `examples/promtest_label_minimal.yml`, `examples/promtest_label_multi.yml`, and updates to `promtest_label_demo.yml` for comparing layouts.
- **Docs asset:** `images/event_log_timeline.png` plus a README figure for **long-format** `--event-log` using `examples/incident_log.csv` (ERROR/WARN filter), alongside existing promtest label screenshots.

### Changed

- Promtest multi-column **time breaks** (`break_gap_minutes` / `--promtest-break-gap`): shared x-scale per column, aligned duration tick formatting, and x-tick labels only on the bottom row; ticks omit negative minutes when padding extends left of 0.
- README hero image restored to wide-format CSV example **`timeline1.png`**; promtest quick-start figure uses **`promtest_label_multi.png`**.

### Documentation

- **PROMTEST.md:** label-layout behaviour, time-break details, checked-in figures for multi/readable fixtures, and commands for minimal/multi/dense demos.

## [0.2.1] - 2026-03-23

### Added

- `images/executive_infographic_example.png` and README section **From chart output to executive infographics** — using exported timelines with multimodal / image LLMs for stakeholder visuals.

### Documentation

- README: absolute `raw.githubusercontent.com` / `github.com` links for images and docs so the PyPI project page renders screenshots and links correctly.

## [0.2.0] - 2026-03-23

### Added

- Long-format (“event log”) timelines: `plot_event_log_timeline` — one timestamp column across many rows, optional `label_column`, and optional `filter_column` with `include_values` / `exclude_values` (e.g. log level or event type).
- CLI flags `--event-log`, `--log-time-column`, `--log-label-column`, `--log-filter-column`, `--log-include`, `--log-exclude`; with `--output-dir`, writes `event_log_timeline.png`.
- `examples/incident_log.csv` sample for long-format usage.
- Root `Makefile` for common tasks (`install`, `sync`, `test`, `build`, `clean`, `publish`, `example-charts`, `example-event-log`, etc.).
- `uv.lock` for reproducible installs with `uv sync`.

### Changed

- Wide-format `plot_timeline` now shares rendering with long format via internal `_plot_sorted_events`.

### Fixed

- CLI: removed duplicate save announcement for `--event-log` when using `--output-dir`.

### Documentation

- README and DEVELOPING.md: long-format quick start, Makefile reference, and `make example-event-log`.

## [0.1.0] - 2025-01-01

### Added

- Timeline visualisation from CSV / DataFrame timestamp data.
- Automatic timestamp column detection (columns ending `_utc`).
- Cluster detection for grouping related timestamps.
- Prometheus test file parser (`parse_promtest_file`, `parse_promtest_string`).
- `plot_promtest` step-chart visualiser with self-documenting annotations.
- `expand_values` helper for expanding Prometheus value notation.
- CLI entry point `timelineviz` with `--promtest` flag.
- 113 unit tests with >90 % coverage.
