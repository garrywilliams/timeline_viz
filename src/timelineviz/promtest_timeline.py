"""
Promtest diagrams drawn on the shared timeline layout.

One figure per test group, read top to bottom:

* **Series strips** - one compact step chart per ``input_series``. Values are
  labelled only where they change; a flat series gets a short strip. Expected
  samples from ``promql_expr_test`` sit on the series they describe as hollow
  diamonds, so a reviewer sees whether the input supports the expectation.
* **Check lanes** - a ``PromQL`` lane for expression checks and one lane per
  alert name, laid out by :func:`timelineviz.layout.compute_layout`: labels
  never overlap, wide ones stay inside the chart, and a dotted guide runs from
  every check up through the series.
* **One time axis** - long stretches where nothing changes fold into labelled
  breaks (``+43m``). Times where a series changes value are layout *anchors*,
  so a break never hides a step.

Every row shares the layout's panels, so a check lines up with the samples it
tests. :func:`promtest_checks` and :func:`promtest_anchors` expose the model
for other renderers (HTML, Mermaid).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import timedelta

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

from timelineviz.layout import (
    BOX_PAD,
    LABEL_FONTSIZE,
    MARGIN_X_IN,
    compute_layout,
    format_break,
    format_offset,
)
from timelineviz.promtest import (
    PromTestGroup,
    SeriesData,
    _group_output_path,
    _parse_metric_selector,
)
from timelineviz.render_mpl import (
    AXIS_LINE_COLOR,
    AXIS_TEXT_COLOR,
    LANE_BAND_COLOR,
    LANE_NAME_FONTSIZE,
    TEXT_COLOR,
    measure_text_pt,
)
from timelineviz.utils import show_or_close

DAY_S = 86_400.0
EXPR_LANE = "PromQL"
DEFAULT_WIDTH_IN = 12.0
AUTO_BREAK_STEPS = 10  # fold gaps longer than this many intervals with nothing happening

# Series take categorical colours; red and amber stay reserved for alert state.
SERIES_PALETTE = ("#2a78d6", "#1baf7a", "#6250d6", "#e87ba4", "#008300", "#eb6834")
FIRING_COLOR = "#d03b3b"  # status: critical
NO_ALERT_COLOR = "#8a8985"  # neutral
PASS_COLOR = "#0f8a52"  # status: good
FAIL_COLOR = "#d03b3b"  # status: critical
EXPR_COLOR = "#3d3d3a"
GUIDE_COLOR = "#9a9a96"
STRIP_BG = "#f7f7f5"
MUTED = "#6b6a66"

TITLE_IN = 0.62
SERIES_HEAD_IN = 0.24
SERIES_H_IN = 0.95
FLAT_SERIES_H_IN = 0.38
SERIES_GAP_IN = 0.12
TICKS_IN = 0.5
LEGEND_IN = 0.32  # per legend row
LEGEND_COLS = 4
GUTTER_MAX_IN = 2.4
VALUE_FONTSIZE = 7.5


@dataclass
class PromCheck:
    """One promtool check, as an event on the timeline."""

    x: float  # days from 0
    lane: str
    label: str
    kind: str  # "expr" | "firing" | "none"
    expected: list[tuple[int, float]] = field(default_factory=list)  # (series index, value)
    status: str | None = None  # promtool's verdict: "pass" | "fail" | None (not run)
    got: str | None = None  # what promtool got, for a failure


def _days(td: timedelta) -> float:
    return td.total_seconds() / DAY_S


def _offset(days: float) -> str:
    return "0" if abs(days) < 1e-12 else format_offset(days)


def _num(v) -> str:
    """Short number: ``10``, ``0.5``, ``1.25e+06``."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if not math.isfinite(f):
        return special_label(f)
    if f == int(f) and abs(f) < 1e15:
        return str(int(f))
    return f"{f:.4g}"


def _shorten(text: str, n: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _series_matching(series: list[SeriesData], selector: str) -> list[int]:
    """Series an expected sample describes.

    PromQL functions and aggregations drop the metric name, so only a sample
    that still carries one (a selector, possibly filtered by a comparison) is
    on the same scale as an input series. Its labels must match too.
    """
    name, labels = _parse_metric_selector(str(selector or ""))
    if not name or "{" in name:
        return []
    return [
        k
        for k, s in enumerate(series)
        if s.metric == name and all(s.labels.get(key) == val for key, val in labels.items())
    ]


def promtest_checks(group: PromTestGroup, result=None) -> list[PromCheck]:
    """Expression and alert checks of a group, in file order.

    ``result`` (a :class:`~timelineviz.promtest_promtool.GroupResult`) marks each
    check passed or failed; a group with errors that name no check stays unmarked.
    """
    checks = []
    for ep in group.eval_points:
        samples = ep.expected_results or []
        if not samples:
            want = "no samples"
        elif len(samples) == 1:
            want = _num(samples[0].get("value")) if isinstance(samples[0], dict) else "1 sample"
        else:
            want = f"{len(samples)} samples"
        expected = []
        for sample in samples:
            if not isinstance(sample, dict) or "value" not in sample:
                continue
            try:
                value = float(sample["value"])
            except (TypeError, ValueError):
                continue
            if not math.isfinite(value):
                continue  # NaN / ±Inf have no place on the value axis; the label says it
            expected += [(k, value) for k in _series_matching(group.series, sample.get("labels"))]
        checks.append(
            PromCheck(
                x=_days(ep.eval_time),
                lane=EXPR_LANE,
                label=f"{_shorten(ep.expr, 44)}\n@{_offset(_days(ep.eval_time))} → {want}",
                kind="expr",
                expected=expected,
            )
        )
        _apply_verdict(checks[-1], result, "expr", ep.expr, ep.eval_time)
    for ac in group.alert_checks:
        at = f"@{_offset(_days(ac.eval_time))}"
        alerts = ac.exp_alerts or []
        if not alerts:
            label, kind = f"{at} no alerts", "none"
        else:
            first = alerts[0] if isinstance(alerts[0], dict) else {}
            pairs = [f"{k}={v}" for k, v in (first.get("exp_labels") or {}).items()]
            count = f" ×{len(alerts)}" if len(alerts) > 1 else ""
            detail = f"\n{_shorten(', '.join(pairs[:2]), 34)}" if pairs else ""
            label, kind = f"{at} firing{count}{detail}", "firing"
        checks.append(PromCheck(x=_days(ac.eval_time), lane=ac.alertname, label=label, kind=kind))
        _apply_verdict(checks[-1], result, "alert", ac.alertname, ac.eval_time)
    return checks


def promtest_model(
    group: PromTestGroup,
    *,
    index: int = 0,
    promtool_result=None,
    break_gap_minutes: float | None = None,
    title: str | None = None,
) -> dict:
    """One test group as JSON for the JavaScript ``<PromtestTimeline>``.

    Times are milliseconds from the start of the test. The renderer lays the
    checks out with ``computeLayout`` (times from the Unix epoch), so its
    breaks and zoom follow the same rules as the matplotlib diagram.
    ``promtool_result`` (a ``FileResult``) adds promtool's verdicts.
    """
    result, error = _group_result(promtool_result, group, index)
    checks = promtest_checks(group, result)
    step_ms = group.interval.total_seconds() * 1000.0 or 60_000.0
    threshold_ms = (
        AUTO_BREAK_STEPS * step_ms
        if break_gap_minutes is None
        else (None if math.isinf(break_gap_minutes) else break_gap_minutes * 60_000.0)
    )
    to_ms = lambda days: round(days * DAY_S * 1000.0, 3)  # noqa: E731
    series = []
    for k, s in enumerate(group.series):
        step = s.interval.total_seconds() * 1000.0
        series.append(
            {
                "name": s.display_name,
                "values_text": s.raw_values,
                "color": SERIES_PALETTE[k % len(SERIES_PALETTE)],
                "points": [_point_json(i * step, v) for i, v in enumerate(s.values)],
            }
        )
    verdict = _verdict(checks, error)
    return {
        "version": 1,
        "kind": "promtest",
        "title": title or group.name or "promtool test",
        "subtitle": _subtitle(group, checks),
        "verdict": {"text": verdict[0], "status": verdict[1]} if verdict else None,
        "interval_ms": step_ms,
        "threshold_ms": threshold_ms,
        "lanes": _lane_order(checks),
        "series": series,
        "checks": [
            {
                "t_ms": to_ms(c.x),
                "lane": c.lane,
                "label": c.label,
                "kind": c.kind,
                "status": c.status,
                "got": c.got,
                "expected": [{"series": sk, "value": v} for sk, v in c.expected],
            }
            for c in checks
        ],
        "anchors_ms": [to_ms(a) for a in promtest_anchors(group, checks)],
    }


def _point_json(t_ms: float, v) -> dict:
    """A sample: ``v`` is a finite number or null (missing, stale, NaN, ±Inf)."""
    if v == "stale":
        return {"t_ms": t_ms, "v": None, "stale": True}
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if math.isfinite(v):
            return {"t_ms": t_ms, "v": v}
        return {"t_ms": t_ms, "v": None, "note": special_label(v)}
    return {"t_ms": t_ms, "v": None}


def _apply_verdict(check: PromCheck, result, kind: str, key: str, eval_time: timedelta) -> None:
    if result is None or not result.ran or result.errors:
        return
    check.status, check.got = result.verdict(kind, key, eval_time.total_seconds())
    if check.status == "pass":
        check.label = f"✓ {check.label}"
    else:
        check.label = f"✗ {check.label}\ngot {check.got}"


def _sample_days(s: SeriesData) -> list[float]:
    step = _days(s.interval)
    return [i * step for i in range(len(s.values))]


def promtest_anchors(group: PromTestGroup, checks: list[PromCheck] | None = None) -> list[float]:
    """Times (days) that must stay visible: series ends and value changes, and
    a step either side of every check, so no cluster is a single instant."""
    step = _days(group.interval)
    out = [0.0]
    for s in group.series:
        xs = _sample_days(s)
        if not xs:
            continue
        out += xs[:2] + xs[-2:]  # both ends, a step wide, never a lone instant
        for i in range(1, len(xs)):
            if not _same(s.values[i], s.values[i - 1]):
                out += [xs[i - 1], xs[i]]
    for c in checks if checks is not None else promtest_checks(group):
        out += [c.x - step, c.x + step]
    return sorted(set(max(x, 0.0) for x in out))


def _lane_order(checks: list[PromCheck]) -> list[str]:
    order = [EXPR_LANE] if any(c.lane == EXPR_LANE for c in checks) else []
    for c in checks:
        if c.lane not in order:
            order.append(c.lane)
    return order


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _numeric(values) -> list[float | None]:
    """Finite values as floats; missing, stale, NaN and ±Inf samples as None."""
    return [float(v) if _is_number(v) and math.isfinite(v) else None for v in values]


def _same(a, b) -> bool:
    """Equal samples, with NaN equal to NaN (a run of NaNs is not a change)."""
    if _is_number(a) and _is_number(b) and math.isnan(a) and math.isnan(b):
        return True
    return a == b


def special_label(v) -> str | None:
    """``NaN``, ``+Inf`` or ``-Inf`` for a sample that can't be plotted, as promtool writes it."""
    if not _is_number(v) or math.isfinite(v):
        return None
    return "NaN" if math.isnan(v) else ("+Inf" if v > 0 else "-Inf")


def _nice_step_s(span_s: float, max_ticks: int) -> float:
    steps = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200]
    steps += [86400 * k for k in (1, 2, 7, 14, 30)]
    for s in steps:
        if span_s / s <= max_ticks:
            return float(s)
    return float(steps[-1])


def _ticks(x_lo: float, x_hi: float, width_in: float) -> list[float]:
    max_ticks = max(2, int(width_in / 0.85))
    step = _nice_step_s((x_hi - x_lo) * DAY_S, max_ticks) / DAY_S
    k = math.ceil(max(x_lo, 0.0) / step - 1e-9)
    out = []
    while k * step <= x_hi + 1e-12:
        out.append(k * step)
        k += 1
    return out


def plot_promtest_timeline(
    groups: list[PromTestGroup],
    *,
    figsize=None,
    show_plot: bool = True,
    output_file: str | None = None,
    dpi: int = 150,
    title: str | None = None,
    break_gap_minutes: float | None = None,
    promtool_result=None,
):
    """Draw each group as series strips over collision-free check lanes.

    Parameters
    ----------
    groups : list[PromTestGroup]
        From :func:`~timelineviz.promtest.parse_promtest_file`.
    figsize : (float, float), optional
        Width and height in inches. By default the width is 12in and the height
        follows from the rows.
    break_gap_minutes : float, optional
        Fold gaps longer than this (where no series changes and nothing is
        checked) into labelled breaks. Default: ten evaluation intervals.
        ``float('inf')`` keeps one continuous axis.
    output_file : str, optional
        Save path; the format follows the extension. Several groups are saved
        as ``name_0.ext``, ``name_1.ext``, ...
    promtool_result : FileResult, optional
        From :func:`timelineviz.promtest_promtool.run_promtool` on the same file:
        marks each check passed (✓) or failed (✗, with what promtool got).

    Returns
    -------
    list[tuple[Figure, list[Axes]]]
    """
    if break_gap_minutes is not None and not break_gap_minutes > 0:
        raise ValueError("break_gap_minutes must be positive when set")
    results = []
    for gi, group in enumerate(groups):
        result, error = _group_result(promtool_result, group, gi)
        fig, axes = _draw_group(group, figsize, title, break_gap_minutes, result, error)
        if output_file:
            fig.savefig(
                _group_output_path(output_file, gi, len(groups)),
                dpi=dpi,
                bbox_inches="tight",
                pad_inches=0.15,
            )
        show_or_close(fig, show_plot)
        results.append((fig, axes))
    return results


def _draw_group(group: PromTestGroup, figsize, title, break_gap_minutes, result=None, error=None):
    checks = promtest_checks(group, result)
    order = _lane_order(checks)
    step_days = _days(group.interval) or 1 / 1440
    threshold = (
        AUTO_BREAK_STEPS * step_days if break_gap_minutes is None else break_gap_minutes / 1440.0
    )
    fig_w = figsize[0] if figsize else DEFAULT_WIDTH_IN

    names = {lane: _shorten(lane, 28) for lane in order}
    gutter_in = 0.0
    if order:
        widest = max(measure_text_pt(n, LANE_NAME_FONTSIZE) for n in names.values())
        gutter_in = min((widest + 22.0) / 72.0, GUTTER_MAX_IN)
    gutter_in = max(gutter_in, 0.55)  # room for the series value range

    anchors = promtest_anchors(group, checks)
    if not checks and not anchors:
        anchors = [0.0, step_days]
    layout = compute_layout(
        [c.x for c in checks],
        [c.label for c in checks],
        threshold_days=threshold,
        measure=measure_text_pt,
        fig_width_in=fig_w,
        lanes=[c.lane for c in checks],
        lane_order=order,
        gutter_in=gutter_in,
        anchors=anchors,
    )

    series_vals = [_numeric(s.values) for s in group.series]
    flat = [len({v for v in vals if v is not None}) <= 1 for vals in series_vals]
    strip_h = [FLAT_SERIES_H_IN if f else SERIES_H_IN for f in flat]
    lanes_in = layout.total_height_pt / 72.0 if order else 0.0
    has_stale = any(v == "stale" for s in group.series for v in s.values)
    legend = _legend_items(checks, has_stale)
    legend_in = LEGEND_IN * math.ceil(len(legend) / LEGEND_COLS)
    content_h = (
        TITLE_IN
        + sum(SERIES_HEAD_IN + h + SERIES_GAP_IN for h in strip_h)
        + lanes_in
        + TICKS_IN
        + legend_in
    )
    fig_h = figsize[1] if figsize and figsize[1] else content_h
    fig = plt.figure(figsize=(fig_w, fig_h))
    scale = fig_h / content_h  # a fixed height squeezes every row alike
    y = fig_h  # running top edge, inches from the bottom

    def box(left, bottom, width, height):
        return [left / fig_w, bottom / fig_h, width / fig_w, height / fig_h]

    axes = []
    _draw_title(fig, group, title, fig_w, fig_h, checks, error)
    y -= TITLE_IN * scale
    guide_x = [c.x for c in checks]

    for k, s in enumerate(group.series):
        color = SERIES_PALETTE[k % len(SERIES_PALETTE)]
        head = SERIES_HEAD_IN * scale
        fig.text(
            layout.panels[0].left_in / fig_w,
            (y - head * 0.45) / fig_h,
            _shorten(s.display_name, 70),
            ha="left",
            va="center",
            fontsize=9,
            fontweight="bold",
            color=TEXT_COLOR,
            zorder=5,
            bbox=dict(boxstyle="square,pad=0.15", fc="white", ec="none"),
        )
        if s.raw_values:
            fig.text(
                (layout.panels[-1].left_in + layout.panels[-1].width_in) / fig_w,
                (y - head * 0.45) / fig_h,
                f"values: {_shorten(s.raw_values, 60)}",
                ha="right",
                va="center",
                fontsize=7.5,
                color=MUTED,
                family="monospace",
            )
        y -= head
        h = strip_h[k] * scale
        axes += _draw_series(
            fig, box, layout, s, series_vals[k], k, color, y - h, h, guide_x, checks, flat[k]
        )
        y -= h + SERIES_GAP_IN * scale

    if order:
        h = lanes_in * scale
        axes += _draw_lanes(fig, box, layout, checks, order, names, y - h, h)
        _draw_lane_names(fig, layout, order, names, y - h, h, fig_w, fig_h)
        y -= h
    axis_y = y
    _draw_time_axis(fig, box, layout, axis_y, fig_w, fig_h)
    _draw_breaks(fig, layout, scale, fig_w, fig_h, legend_in)
    if legend:
        _draw_legend(fig, legend, layout.panels[0].left_in / fig_w, 0.06 / fig_h)
    return fig, axes


def _subtitle(group: PromTestGroup, checks: list[PromCheck]) -> str:
    n_expr = sum(c.kind == "expr" for c in checks)
    n_alert = len(checks) - n_expr
    bits = [f"interval {_offset(_days(group.interval))}"]
    bits.append(f"{len(group.series)} series" if group.series else "no input series")
    if n_expr:
        bits.append(f"{n_expr} expression check{'s' * (n_expr != 1)}")
    if n_alert:
        bits.append(f"{n_alert} alert check{'s' * (n_alert != 1)}")
    return " · ".join(bits)


def _verdict(checks: list[PromCheck], error: str | None) -> tuple[str, str] | None:
    """``(text, "pass" | "fail")`` for promtool's verdict on a group, if it ran."""
    if error:
        return f"promtool: {_shorten(error, 140)}", "fail"
    if any(c.status for c in checks):
        n_fail = sum(c.status == "fail" for c in checks)
        n_pass = sum(c.status == "pass" for c in checks)
        text = f"promtool: {n_pass} passed" + (f", {n_fail} failed" if n_fail else "")
        return text, "fail" if n_fail else "pass"
    return None


def _group_result(promtool_result, group: PromTestGroup, index: int):
    """``(GroupResult | None, error | None)`` for one group of a promtool run."""
    if promtool_result is None:
        return None, None
    result = promtool_result.for_group(group.name, index)
    error = promtool_result.error
    if result is None and error is None:
        error = "promtool did not report this group"
    if result is not None and result.errors:
        error = "; ".join(result.errors)
    return result, error


def _draw_title(fig, group, title, fig_w, fig_h, checks, error=None):
    head = title or group.name or "promtool test"
    x = MARGIN_X_IN / fig_w
    fig.text(x, 1 - 0.1 / fig_h, head, ha="left", va="top", fontsize=15, fontweight="bold")
    sub = fig.text(
        x, 1 - 0.38 / fig_h, _subtitle(group, checks), ha="left", va="top", fontsize=9, color=MUTED
    )
    verdict = _verdict(checks, error)
    if verdict:
        verdict = (verdict[0], PASS_COLOR if verdict[1] == "pass" else FAIL_COLOR)
        renderer = fig.canvas.get_renderer()
        width_in = sub.get_window_extent(renderer=renderer).width / fig.dpi
        fig.text(
            x + (width_in + 0.15) / fig_w,
            1 - 0.38 / fig_h,
            verdict[0],
            ha="left",
            va="top",
            fontsize=9,
            fontweight="bold",
            color=verdict[1],
        )


def _draw_series(fig, box, layout, s, vals, k, color, bottom, height, guide_x, checks, flat):
    xs = _sample_days(s)
    present = [v for v in vals if v is not None]
    expected = [(c.x, v) for c in checks for (sk, v) in c.expected if sk == k]
    lo = min(present + [v for _, v in expected], default=0.0)
    hi = max(present + [v for _, v in expected], default=1.0)
    pad = (hi - lo) * 0.18 if hi > lo else max(abs(hi) * 0.5, 1.0)
    falls = any(
        a is not None and b is not None and b < a for a, b in zip(vals, vals[1:])
    )  # labels after a drop go below the point
    ylim = (lo - pad * (2.2 if falls else 1.0), hi + pad * (1.0 if flat else 1.9))
    axes = []
    for pi, panel in enumerate(layout.panels):
        ax = fig.add_axes(box(panel.left_in, bottom, panel.width_in, height))
        axes.append(ax)
        ax.set_xlim(panel.x_lo, panel.x_hi)
        ax.set_ylim(*ylim)
        ax.set_facecolor(STRIP_BG)
        for side in ax.spines.values():
            side.set_visible(False)
        ax.set_xticks(_ticks(panel.x_lo, panel.x_hi, panel.width_in))
        ax.tick_params(length=0, labelbottom=False, labelleft=False)
        ax.set_yticks([])
        ax.grid(axis="x", color=AXIS_LINE_COLOR, alpha=0.45, lw=0.6)
        for gx in guide_x:
            if panel.x_lo <= gx <= panel.x_hi:
                ax.axvline(gx, color=GUIDE_COLOR, lw=0.9, ls=(0, (1.5, 2)), zorder=1)

        # Step line: each value holds until the next sample; gaps break it.
        line_x, line_y = [], []
        for i, (x, v) in enumerate(zip(xs, vals)):
            if v is None:
                line_x.append(x)
                line_y.append(float("nan"))
                continue
            line_x.append(x)
            line_y.append(v)
            nxt = xs[i + 1] if i + 1 < len(xs) else None
            if nxt is not None:
                line_x.append(nxt)
                line_y.append(v)
        ax.plot(line_x, line_y, color=color, lw=1.8, solid_capstyle="round", zorder=3)
        in_panel = [i for i, x in enumerate(xs) if panel.x_lo <= x <= panel.x_hi]
        pts_per_sample = panel.width_in * 72.0 / max(len(in_panel), 1)
        if pts_per_sample >= 7:
            ax.plot(
                [xs[i] for i in in_panel if vals[i] is not None],
                [vals[i] for i in in_panel if vals[i] is not None],
                "o",
                color=color,
                ms=3.2 if pts_per_sample < 14 else 4,
                zorder=4,
            )
        stale = [xs[i] for i in in_panel if s.values[i] == "stale"]
        if stale:
            ax.plot(stale, [ylim[0] + pad * 0.5] * len(stale), "x", color=MUTED, ms=5, mew=1.4)
        # NaN / ±Inf can't sit on the value axis: a tick at each, a label per run.
        specials = [i for i in in_panel if special_label(s.values[i])]
        if specials:
            ax.plot(
                [xs[i] for i in specials],
                [ylim[0] + pad * 0.5] * len(specials),
                "|",
                color=MUTED,
                ms=6,
                mew=1.2,
            )
            for i in specials:
                if i == in_panel[0] or not _same(s.values[i], s.values[i - 1]):
                    ax.text(
                        xs[i],
                        ylim[0] + pad * 1.1,
                        special_label(s.values[i]),
                        ha="left",
                        va="bottom",
                        fontsize=VALUE_FONTSIZE,
                        color=MUTED,
                        family="monospace",
                    )
        for ex, ev in expected:
            if panel.x_lo <= ex <= panel.x_hi:
                ax.plot([ex], [ev], "D", ms=7, mfc="white", mec=TEXT_COLOR, mew=1.5, zorder=6)
        _label_changes(ax, panel, xs, vals, in_panel)
        if pi == 0:
            _value_range(fig, box, panel, bottom, height, ylim, lo, hi, flat)
    return axes


def _label_changes(ax, panel, xs, vals, in_panel):
    """Label the value where it changes, skipping labels that would collide."""
    marks = []
    for i in in_panel:
        v = vals[i]
        if v is None:
            continue
        if i == in_panel[0] or vals[i - 1] != v:
            marks.append(i)
    data_per_pt = panel.data_per_pt
    last_hi = -math.inf
    kept = []
    for i in marks:
        text = _num(vals[i])
        half = (measure_text_pt(text, VALUE_FONTSIZE) / 2 + 3) * data_per_pt
        if xs[i] - half >= last_hi:
            kept.append((i, text))
            last_hi = xs[i] + half
    for i, text in kept:
        # Below the point after a drop, so the label clears the vertical step.
        fell = i > 0 and vals[i - 1] is not None and vals[i - 1] > vals[i]
        ax.annotate(
            text,
            (xs[i], vals[i]),
            xytext=(0, -6 if fell else 5),
            textcoords="offset points",
            ha="center",
            va="top" if fell else "bottom",
            fontsize=VALUE_FONTSIZE,
            color=TEXT_COLOR,
            zorder=5,
            annotation_clip=False,
        )


def _value_range(fig, box, panel, bottom, height, ylim, lo, hi, flat):
    """The series' value range in the gutter: max at the top, min at the bottom."""
    x = (panel.left_in - 0.08) / fig.get_size_inches()[0]
    fig_h = fig.get_size_inches()[1]

    def y_of(v):
        return (bottom + height * (v - ylim[0]) / (ylim[1] - ylim[0])) / fig_h

    if flat:
        fig.text(x, y_of(lo), _num(lo), ha="right", va="center", fontsize=7.5, color=MUTED)
        return
    fig.text(x, y_of(hi), _num(hi), ha="right", va="center", fontsize=7.5, color=MUTED)
    fig.text(x, y_of(lo), _num(lo), ha="right", va="center", fontsize=7.5, color=MUTED)


def _check_style(kind: str, status: str | None = None) -> tuple[str, str, str]:
    """(box edge, point face, point edge) for a check kind.

    Without a promtool verdict, red marks an alert expected to fire. With one,
    the box says passed (green) or failed (red) and the point keeps the
    expectation: filled for firing, hollow for no alerts.
    """
    if status is not None:
        edge = PASS_COLOR if status == "pass" else FAIL_COLOR
        if kind == "none":
            return edge, "white", NO_ALERT_COLOR
        return edge, EXPR_COLOR, EXPR_COLOR
    if kind == "firing":
        return FIRING_COLOR, FIRING_COLOR, FIRING_COLOR
    if kind == "none":
        return NO_ALERT_COLOR, "white", NO_ALERT_COLOR
    return EXPR_COLOR, EXPR_COLOR, EXPR_COLOR


def _draw_lanes(fig, box, layout, checks, order, names, bottom, height):
    total = layout.total_height_pt
    by_index = {p.index: p for p in layout.labels}
    axes = []
    for panel in layout.panels:
        ax = fig.add_axes(box(panel.left_in, bottom, panel.width_in, height))
        axes.append(ax)
        ax.set_xlim(panel.x_lo, panel.x_hi)
        ax.set_ylim(0, total)
        ax.axis("off")
        for k, lane in enumerate(layout.lanes):
            if len(layout.lanes) > 1 and k % 2 == 0:
                lo = lane.baseline_pt - lane.below_pt
                ax.axhspan(lo, lo + lane.height_pt, color=LANE_BAND_COLOR, lw=0, zorder=0)
            ax.axhline(lane.baseline_pt, color=AXIS_LINE_COLOR, lw=1.4, zorder=1)
        for i in panel.indices:
            c, p = checks[i], by_index[i]
            base = layout.lanes[p.lane].baseline_pt
            edge, face, point_edge = _check_style(c.kind, c.status)
            # Guide from the check up through the series strips above.
            ax.plot(
                [c.x, c.x], [base, total], color=GUIDE_COLOR, lw=0.9, ls=(0, (1.5, 2)), zorder=1
            )
            near = base + p.y
            far = near + p.side * p.height_pt
            ax.plot([c.x, c.x], [base, near], color=edge, lw=1.1, alpha=0.85, zorder=2)
            ax.text(
                p.box_center,
                (near + far) / 2,
                c.label,
                ha="center",
                va="center",
                fontsize=LABEL_FONTSIZE,
                linespacing=1.2,
                color=TEXT_COLOR,
                zorder=4,
                bbox=dict(
                    boxstyle=f"round,pad={BOX_PAD / LABEL_FONTSIZE}",
                    fc="white",
                    ec=edge,
                    lw=1.8 if c.status == "fail" or (c.kind == "firing" and not c.status) else 1.0,
                    ls="--" if p.fallback else "-",
                ),
            )
            ax.plot([c.x], [base], "o", ms=6.5, mfc=face, mec=point_edge, mew=1.5, zorder=5)
    return axes


def _draw_lane_names(fig, layout, order, names, bottom, height, fig_w, fig_h):
    total = layout.total_height_pt
    for k, lane in enumerate(layout.lanes):
        y = (bottom + height * lane.baseline_pt / total) / fig_h
        fig.text(
            MARGIN_X_IN / fig_w,
            y,
            names[order[k]],
            ha="left",
            va="center",
            fontsize=LANE_NAME_FONTSIZE,
            fontweight="bold",
            color=TEXT_COLOR,
            family="monospace" if order[k] == EXPR_LANE else None,
        )


def _draw_time_axis(fig, box, layout, axis_y, fig_w, fig_h):
    for panel in layout.panels:
        ax = fig.add_axes(box(panel.left_in, axis_y - 0.01, panel.width_in, 0.01))
        ax.set_xlim(panel.x_lo, panel.x_hi)
        ax.set_yticks([])
        for side in ("left", "right", "top"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(AXIS_LINE_COLOR)
        ticks = _ticks(panel.x_lo, panel.x_hi, panel.width_in)
        ax.set_xticks(ticks)
        ax.set_xticklabels([_offset(t) for t in ticks])
        ax.tick_params(axis="x", colors=AXIS_TEXT_COLOR, labelsize=8, length=3)
        ax.patch.set_alpha(0)


def _draw_breaks(fig, layout, scale, fig_w, fig_h, legend_in):
    """A dashed rule through every row at each break, labelled with the gap."""
    if len(layout.panels) < 2:
        return
    y_top = fig_h - TITLE_IN * scale
    y_bottom = (TICKS_IN + legend_in) * scale
    for left, right, gap in zip(layout.panels, layout.panels[1:], layout.gaps):
        x = (left.left_in + left.width_in + right.left_in) / 2 / fig_w
        fig.add_artist(
            Line2D(
                [x, x],
                [y_bottom / fig_h, y_top / fig_h],
                transform=fig.transFigure,
                color=AXIS_LINE_COLOR,
                lw=0.8,
                ls=(0, (4, 3)),
                zorder=1,
            )
        )
        fig.text(
            x,
            (y_bottom - 0.12) / fig_h,
            f"+{format_break(gap, offset_axis=True)}",
            ha="center",
            va="top",
            fontsize=8,
            fontweight="bold",
            color=AXIS_TEXT_COLOR,
        )


def _legend_items(checks: list[PromCheck], has_stale: bool):
    items = [(Line2D([], [], color=SERIES_PALETTE[0], lw=1.8), "value, held until the next sample")]
    if any(c.expected for c in checks):
        items.append(
            (
                Line2D([], [], ls="", marker="D", ms=6, mfc="white", mec=TEXT_COLOR, mew=1.4),
                "expected sample",
            )
        )
    judged = any(c.status for c in checks)
    if any(c.kind == "firing" for c in checks):
        fire = EXPR_COLOR if judged else FIRING_COLOR
        items.append(
            (Line2D([], [], ls="", marker="o", ms=6, color=fire), "alert expected to fire")
        )
    if any(c.kind == "none" for c in checks):
        items.append(
            (
                Line2D([], [], ls="", marker="o", ms=6, mfc="white", mec=NO_ALERT_COLOR, mew=1.4),
                "no alert expected",
            )
        )
    if has_stale:
        items.append((Line2D([], [], ls="", marker="x", ms=5, color=MUTED, mew=1.4), "stale"))
    for status, color, text in (("pass", PASS_COLOR, "✓ passed"), ("fail", FAIL_COLOR, "✗ failed")):
        if any(c.status == status for c in checks):
            box = Line2D([], [], ls="", marker="s", ms=8, mfc="white", mec=color, mew=1.6)
            items.append((box, f"{text} (promtool)"))
    return items if len(items) > 1 or checks else []


def _draw_legend(fig, items, x, y):
    fig.legend(
        [h for h, _ in items],
        [t for _, t in items],
        loc="lower left",
        bbox_to_anchor=(x, y),
        ncol=min(len(items), LEGEND_COLS),
        frameon=False,
        fontsize=8,
        handlelength=1.6,
        columnspacing=1.6,
        borderaxespad=0,
    )
