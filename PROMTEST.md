# Prometheus Test Visualisation

Visualise [promtool unit-test](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/) YAML files as timeline charts — see how series values evolve, where evaluations happen, and when alerts fire.

## Overview

A promtool test file defines metric series as values over discrete time steps and then asserts the results of PromQL expressions or alerting rules at specific points. Each test group becomes one figure, read top to bottom:

- **Series strips.** Each `input_series` is a compact step chart. A value holds until the next sample, and values are labelled only where they change. A constant series gets a short strip. The value range sits in the left margin.
- **Expected samples on the data.** When a `promql_expr_test` expects a sample that still carries a series' metric name (a selector, possibly filtered by a comparison such as `errors > 1`), the expected value appears as a hollow diamond on that series at `eval_time`. You can see at a glance whether the input supports the expectation. Functions and aggregations (`rate()`, `sum()`) drop the metric name and put the result on a different scale, so they get no diamond.
- **Check lanes.** A `PromQL` lane holds expression checks (`errors > 1` / `@12m → 5`), and each alert name gets its own lane: red for "expected to fire" (with the first alert's labels), grey and hollow for "no alerts". The labels are placed by the same layout engine as the CSV timelines and the JavaScript package, so they never overlap and stay inside the chart. A dotted guide runs from each check up through the series strips.
- **One time axis with breaks.** Long stretches where no series changes and nothing is checked fold into labelled breaks (`+43m`). The times where a series changes value are kept visible, so a break never hides a step.
- **Gaps and stale samples.** Missing samples (`_`) break the line, and `stale` samples get a × at the bottom of the strip.

![Multi checkpoints: series strip, expected samples and check lanes](images/promtest_label_multi.png)

![Dense demo: two series, expression and alert checks](images/promtest_label_readable.png)

## Usage

### CLI

```bash
# Display interactively (use any promtool unit-test YAML; this repo ships examples under examples/)
timelineviz examples/promtest_label_minimal.yml --promtest

# Save to a directory without displaying (writes promtest.png; --format svg for SVG)
timelineviz examples/promtest_label_minimal.yml --promtest --output-dir images --no-show

# Custom size and resolution (height follows from the rows unless both are given)
timelineviz examples/promtest_label_minimal.yml --promtest --figsize 16,9 --dpi 300
```

### On pull requests

[`promtest-action/`](promtest-action/README.md) is a GitHub Action that draws the promtool tests a pull request changes and posts them in one comment, updated on every push. For modified files, the diagram from before the change is folded underneath. Images are stored on an orphan branch (`timelineviz-diagrams`), and pull requests from forks get them as a run artifact instead. To produce the same report locally:

```bash
python -m timelineviz.promtest_report --base origin/main --head HEAD --out diagrams
# with pass/fail from promtool (tests a checkout of --head):
python -m timelineviz.promtest_report --base origin/main --out diagrams --promtool promtool
```

### Pass or fail (`--promtool`)

timelineviz doesn't evaluate PromQL, but promtool does. Give `--promtool` the path to a `promtool` binary, and timelineviz runs `promtool test rules --junit` on the file and marks every check:

```bash
timelineviz examples/promtool/rules_test.yml --promtest --promtool promtool --no-show -o images
```

![A failing promtool test group: three checks marked failed with what promtool got, one marked passed](images/promtest_promtool.png)

- **✓ green box:** promtool agrees with the check.
- **✗ red box:** the check failed. The box adds what promtool got instead: `got nothing`, `got 5`, `got no alerts`, `got firing ×2`.
- **The title** gives the totals for the group: `promtool: 1 passed, 3 failed`.
- **The point** keeps the expectation: filled for an alert expected to fire, hollow for none. Red is kept for failures, so firing alerts are no longer red.

If promtool can't test a group (a rule file that doesn't parse, say), the title shows its error and the checks stay unmarked. In Python, pass `promtool_result=run_promtool(path_to_promtool, test_file)` (from `timelineviz.promtest_promtool`) to `plot_promtest`. The action does this when you set `promtool-version`.

### Zoomable HTML (`--format html`)

`--format html` writes one self-contained page, with no network access needed. It holds every test group as a chart you can zoom: drag across a span and it's laid out again at full width, with breaks recomputed. Double-click or press **Reset zoom** to zoom back out. Hovering a check shows its details, including what promtool got.

```bash
timelineviz rules_test.yml --promtest --format html -o diagrams       # diagrams/promtest.html
timelineviz rules_test.yml --promtest --promtool promtool --format html > tests.html
```

In Python: `timelineviz.promtest_html.write_promtest_html(groups, "tests.html", promtool_result=...)`. The page runs the npm package's `<PromtestTimeline>` with React bundled in (about 160 KB). React apps can use the component directly; see the [npm README](js/README.md#promtest-diagrams).

### Breaks

By default, gaps longer than **ten evaluation intervals** with no value change and no check fold into a break. `--promtest-break-gap MINUTES` (`break_gap_minutes=`) sets the threshold, and `inf` keeps one continuous axis:

```bash
timelineviz examples/promtest_time_breaks.yml --promtest --promtest-break-gap 20 --no-show -o images
timelineviz examples/promtest_time_breaks.yml --promtest --promtest-break-gap inf --no-show -o images
```

The times that stay visible are each series' first and last two samples, both sides of every value change, and one interval either side of every check.

### Classic style

The original renderer is still available for one release with `--promtest-style classic` (`style="classic"`). It draws one full-height subplot per series, with eval and alert callouts packed above them, and breaks are off unless you ask for them.

#### Label overlap (`--promtest-label-layout`)

These options apply to the classic style only (`--promtest-style classic`).

Dense tests often stack eval lines, value callouts, and alert text in the same region. Use:

| Value | Behaviour |
|-------|-----------|
| **`readable`** (default) | **Interval packing** for eval/alert **callouts** on series axes: each label gets a row track so estimated label widths on the time axis do not overlap; checkpoints that are far apart horizontally can **share a row** (greedy track assignment). A **vertical stroke** sits flush on the outer **left** or **right** edge of each callout box (leading vs trailing); glyphs are padded inward so they do not touch the bar. Boxes use `ha=left` / `ha=right` with the anchor at the checkpoint time. On the **Alert Checks** row, boxed labels for the same `alertname` use the same packing (extra vertical offset in points) when nearby `eval_time`s would otherwise overlap. Step value labels use a minimum horizontal gap and alternate above/below. |
| **`compact`** | Same packing as readable with **shorter text and smaller fonts**; fewer step value labels (larger minimum gap). |
| **`legacy`** | Original placement (matches older releases). |

```bash
timelineviz examples/promtest_label_demo.yml --promtest --promtest-style classic --promtest-label-layout compact --no-show
```

To compare layouts on the same fixture, use `examples/promtest_label_demo.yml` (several eval and alert times in a short window):

```bash
for layout in readable legacy compact; do
  timelineviz examples/promtest_label_demo.yml --promtest --promtest-style classic --no-show -o "images/_tmp_$layout" \
    --promtest-label-layout "$layout"
  cp "images/_tmp_$layout/promtest.png" "images/promtest_label_${layout}.png"
done
rm -rf images/_tmp_*
```

For a **minimal** chart with only two checkpoints (one expression eval and one alert), use `examples/promtest_label_minimal.yml`:

```bash
timelineviz examples/promtest_label_minimal.yml --promtest --promtest-style classic --no-show -o images/_minimal \
  --promtest-label-layout readable
```

For **several** mixed eval/alert times on one series (stacking stress test without the full dense demo), use `examples/promtest_label_multi.yml`:

```bash
timelineviz examples/promtest_label_multi.yml --promtest --promtest-style classic --no-show -o images/_multi \
  --promtest-label-layout readable
```

The checked-in screenshots under `images/` show the timeline style, except [`images/promtest_callout_packing_compact.png`](images/promtest_callout_packing_compact.png), which shows the classic `compact` layout. Use the `for layout in …` loop above to render the classic layouts locally.

### Python API

```python
from timelineviz import parse_promtest_file, parse_promtest_string, plot_promtest

# From a file
groups = parse_promtest_file("examples/promtest_label_minimal.yml")
results = plot_promtest(groups, output_file="timeline.png")

# From a YAML string (handy in notebooks)
yaml_str = """
evaluation_interval: 1m
tests:
  - interval: 1m
    input_series:
      - series: 'http_requests_total{method="GET"}'
        values: '0+10x15'
    promql_expr_test:
      - expr: rate(http_requests_total[5m])
        eval_time: 10m
        exp_samples:
          - labels: 'http_requests_total{method="GET"}'
            value: 0.1666
"""
groups = parse_promtest_string(yaml_str)
plot_promtest(groups)

# Fold quiet stretches longer than 30 minutes (default: ten intervals); inf: never
plot_promtest(groups, break_gap_minutes=30)

# The original renderer
plot_promtest(groups, style="classic", label_layout="compact")
```

### Jupyter Notebook

```python
from timelineviz import parse_promtest_string, plot_promtest

# plot_promtest returns a list of (figure, axes) tuples — one per test group
results = plot_promtest(groups, show_plot=False)
fig, axs = results[0]
fig  # renders inline in Jupyter
```

## Promtool Notation Reference

This section summarises the promtool value notation so charts are easier to interpret.

### Durations

Used for `evaluation_interval`, `interval`, and `eval_time`:

| Example | Meaning |
|---------|---------|
| `1m`    | 1 minute |
| `5m`    | 5 minutes |
| `1h30m` | 1 hour 30 minutes |
| `2d`    | 2 days |
| `500ms` | 500 milliseconds |

### Series Value Notation

Each space-separated token in a `values` string represents one or more time steps:

| Token | Expansion | Description |
|-------|-----------|-------------|
| `42` | `42` | Single sample |
| `1+2x3` | `1 3 5 7` | Start at 1, increment by 2, repeat 3 more times (4 total) |
| `10-3x2` | `10 7 4` | Start at 10, decrement by 3, repeat 2 more times (3 total) |
| `5x4` | `5 5 5 5 5` | Repeat 5 four more times (5 total) |
| `_` | *(missing)* | One missing/gap sample |
| `_x3` | *(missing × 3)* | Three consecutive missing samples |
| `stale` | *(stale)* | Stale marker |
| `NaN`, `Inf`, `-Inf` | *(special values)* | Any case, and in the forms above (`Infx2`, `1+Infx1`). Drawn as a tick at the foot of the strip, labelled once per run |

Tokens can be combined freely:

```yaml
values: '1+0x6 0+0x5'
# Expands to: 1 1 1 1 1 1 1 0 0 0 0 0 0
#             ^^^^^^^^^^^^^^^ ^^^^^^^^^^^
#             7 ones           6 zeros
```

### How Time Steps Map to the Chart

Given `interval: 1m` and `values: '0+1x4'`:

| Step | Time | Value |
|------|------|-------|
| 0 | 0m | 0 |
| 1 | 1m | 1 |
| 2 | 2m | 2 |
| 3 | 3m | 3 |
| 4 | 4m | 4 |

The chart plots these as a step function with dots at each sample.

## Worked Example

Given a test file for an `InstanceDown` alert:

```yaml
# rules_test.yml
evaluation_interval: 1m

tests:
  - interval: 1m
    input_series:
      - series: 'up{job="api"}'
        values: '1+0x14 0+0x5'
      - series: 'up{job="web"}'
        values: '1x19'

    alert_rule_test:
      - eval_time: 15m
        alertname: InstanceDown
        exp_alerts:
          - exp_labels:
              job: api

    promql_expr_test:
      - expr: up == 0
        eval_time: 16m
        exp_samples:
          - labels: 'up{job="api"}'
            value: 0
```

```python
from timelineviz import parse_promtest_file, plot_promtest

groups = parse_promtest_file("rules_test.yml")
plot_promtest(groups, title="InstanceDown Alert Test")
```

Run `plot_promtest(..., output_file="instance_down.png")` (or `python examples/gen_charts.py`, which writes `images/promtest_example_1.png`) to generate a figure from this YAML.

**Reading the chart:**

1. **Top subplot** — `up{job="api"}`: value 1 for 0m–14m, drops to 0 at 15m. The raw notation `'1+0x14 0+0x5'` is shown in the italic subtitle below each series name.
2. **Middle subplot** — `up{job="web"}`: constant 1 across all 20 steps.
3. **Bottom row** (Alert Checks) — `InstanceDown` is marked FIRING at 15m with a red diamond and boxed label.
4. **Vertical markers** — dashed red line labelled `eval: up == 0 @ 16m` for the expression eval, dotted line for the alert check time.
5. **Value labels** appear above transition points (where the value changes) so you can read exact values without consulting a y-axis.
6. **Legend strip** at the bottom explains all marker types used in the chart.


## Multi-Series Example

A more complex example with gaps, stale markers, and multiple series:

```yaml
evaluation_interval: 1m
tests:
  - interval: 1m
    input_series:
      - series: 'http_requests_total{method="GET"}'
        values: '0+10x9'
      - series: 'http_requests_total{method="POST"}'
        values: '0+5x4 _ stale 30+5x2'
      - series: 'error_rate'
        values: '0x4 0.5+0.5x3 2x2'
    promql_expr_test:
      - expr: error_rate > 1
        eval_time: 8m
        exp_samples:
          - labels: 'error_rate'
            value: 2
```

Run `python examples/gen_charts.py` to write `images/promtest_example_2.png`, or call `plot_promtest` with the parsed YAML and `output_file=`.

**Things to notice:**

- The POST series has a **missing sample** (hollow square at 5m) and a **stale marker** (× at 6m) before resuming at 30.
- The error_rate series shows a **gradual ramp** from 0 → 0.5 → 1.0 → 1.5 → 2.0 then holds at 2.
- The eval line at 8m checks `error_rate > 1` — at that point the value is indeed 2.
- Each subplot's italic subtitle shows the raw promtool notation, making it easy to cross-reference with your YAML test file.

## API Reference

### Parsing

| Function | Description |
|----------|-------------|
| `parse_promtest_file(path)` | Parse a YAML file, returns `list[PromTestGroup]` |
| `parse_promtest_string(yaml_string)` | Parse a YAML string, returns `list[PromTestGroup]` |
| `parse_duration(s)` | Parse a Prometheus duration (`'5m'`) → `timedelta` |
| `expand_values(notation)` | Expand series notation (`'1+2x3'`) → `[1.0, 3.0, 5.0, 7.0]` |

### Data Model

| Class | Key Fields |
|-------|------------|
| `PromTestGroup` | `interval`, `series`, `eval_points`, `alert_checks`, `name` |
| `SeriesData` | `metric`, `labels`, `values`, `interval`, `raw_values`, `display_name`, `time_offsets` |
| `EvalPoint` | `expr`, `eval_time`, `expected_results` |
| `AlertCheck` | `alertname`, `eval_time`, `exp_alerts` |

### Visualisation

```python
plot_promtest(
    groups,  # list[PromTestGroup]
    figsize=None,  # (width, height) or auto-sized
    show_plot=True,  # display interactively
    output_file=None,  # save PNG path
    dpi=150,  # resolution
    title=None,  # custom figure title
    break_gap_minutes=None,  # fold quiet gaps longer than this; default ten intervals
    style="timeline",  # or "classic"
    color_scheme=None,  # classic only: override PROMTEST_COLOR_SCHEME keys
    label_layout="readable",  # classic only
)
# Returns list[(matplotlib.Figure, list[matplotlib.Axes])]

# The model behind the timeline style, for other renderers:
from timelineviz.promtest_timeline import promtest_anchors, promtest_checks
```

### Colour Scheme

Classic style only. Override any of these keys via the `color_scheme` parameter:

```python
{
    "series_colors": [
        "#0046be",
        "#e6194b",
        "#3cb44b",
        "#f58231",
        "#911eb4",
        "#42d4f4",
        "#f032e6",
        "#bfef45",
    ],
    "eval_line": "#e6194b",  # eval_time vertical lines
    "alert_pending": "#ffc107",  # pending alert markers
    "alert_firing": "#dc3545",  # firing alert markers
    "grid": "#e0e0e0",
    "background": "#fafafa",
    "text": "#333333",
    "stale_marker": "#999999",  # × marks for stale samples
    "missing_marker": "#cccccc",  # □ marks for missing samples
}
```

## Limitations

- **No PromQL evaluation** — the chart shows raw input series and where checks happen, but does not compute derived expressions like `rate()` or `avg()`.
- **Alert state transitions are not computed** — we show whether `exp_alerts` is populated (expected to fire) or empty at each `eval_time`, but we don't simulate the `for` duration logic.
- **Pass or fail needs promtool** — on its own, the chart shows what each test expects. With `--promtool` it also shows whether promtool agrees (see [Pass or fail](#pass-or-fail---promtool)).
- **Native histogram notation** is not yet supported — histogram-valued series will raise a parse error.
- **One figure per test group** — if your YAML has several `tests:` entries, each gets a separate figure.
