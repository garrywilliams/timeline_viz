"""The default promtest style: series strips over check lanes on the shared layout."""

import matplotlib

matplotlib.use("Agg")

from pathlib import Path

import matplotlib.pyplot as plt
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg

from timelineviz.promtest import parse_promtest_file, parse_promtest_string, plot_promtest
from timelineviz.promtest_timeline import (
    EXPR_LANE,
    plot_promtest_timeline,
    promtest_anchors,
    promtest_checks,
    promtest_model,
)

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"

YAML = """
evaluation_interval: 1m
tests:
  - name: demo
    interval: 1m
    input_series:
      - series: 'errors{job="api"}'
        values: '0x9 5x4'
      - series: 'up{job="api"}'
        values: '1x14'
    promql_expr_test:
      - expr: errors > 1
        eval_time: 12m
        exp_samples:
          - labels: 'errors{job="api"}'
            value: 5
      - expr: sum(rate(errors[5m]))
        eval_time: 12m
        exp_samples:
          - labels: '{}'
            value: 0.5
      - expr: errors > 100
        eval_time: 2m
    alert_rule_test:
      - eval_time: 3m
        alertname: HighErrors
        exp_alerts: []
      - eval_time: 13m
        alertname: HighErrors
        exp_alerts:
          - exp_labels: {severity: page, team: core, region: eu}
          - exp_labels: {severity: page}
"""


@pytest.fixture
def group():
    return parse_promtest_string(YAML)[0]


def test_checks_become_events_in_lanes(group):
    checks = promtest_checks(group)
    assert [c.lane for c in checks] == [EXPR_LANE, EXPR_LANE, EXPR_LANE, "HighErrors", "HighErrors"]
    assert [c.kind for c in checks] == ["expr", "expr", "expr", "none", "firing"]
    assert checks[0].label == "errors > 1\n@12m → 5"
    assert checks[2].label.endswith("→ no samples")
    assert checks[3].label == "@3m no alerts"
    assert checks[4].label == "@13m firing ×2\nseverity=page, team=core"


def test_expected_samples_attach_only_to_series_on_the_same_scale(group):
    checks = promtest_checks(group)
    assert checks[0].expected == [(0, 5.0)]  # keeps the metric name: errors
    assert checks[1].expected == []  # sum(rate(...)) drops it: another scale


def test_anchors_keep_ends_changes_and_checks(group):
    minute = 1 / 1440
    anchors = [round(a / minute, 6) for a in promtest_anchors(group)]
    for m in (0, 1, 9, 10, 13, 14):  # ends and the 9m -> 10m step
        assert m in anchors
    for m in (2, 4, 11, 12):  # a step either side of each check
        assert m in anchors


def test_long_quiet_stretch_folds_into_a_break():
    groups = parse_promtest_file(EXAMPLES / "promtest_time_breaks.yml")
    ((fig, axes),) = plot_promtest(groups, show_plot=False)
    texts = [t.get_text() for t in fig.texts]
    assert "+43m" in texts
    # one series strip and one lane row, each split into two panels
    assert len(axes) == 4
    plt.close(fig)

    ((fig, axes),) = plot_promtest(groups, show_plot=False, break_gap_minutes=float("inf"))
    assert len(axes) == 2
    assert not any(t.get_text().startswith("+") for t in fig.texts)
    plt.close(fig)


def test_title_and_summary(group):
    ((fig, _),) = plot_promtest([group], show_plot=False, title="My Test")
    texts = [t.get_text() for t in fig.texts]
    assert "My Test" in texts
    assert "interval 1m · 2 series · 3 expression checks · 2 alert checks" in texts
    assert 'errors{job="api"}' in texts
    plt.close(fig)


def test_every_check_is_labelled(group):
    ((fig, axes),) = plot_promtest([group], show_plot=False)
    drawn = {t.get_text() for ax in axes for t in ax.texts}
    for c in promtest_checks(group):
        assert c.label in drawn
    plt.close(fig)


def test_labels_fit_the_figure_at_narrow_widths(group):
    ((fig, axes),) = plot_promtest([group], show_plot=False, figsize=(6, 5))
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    renderer = canvas.get_renderer()
    width = fig.bbox.width
    for ax in axes:
        for t in ax.texts:
            box = t.get_window_extent(renderer)
            assert box.x0 >= -1 and box.x1 <= width + 1, t.get_text()
    assert tuple(fig.get_size_inches()) == (6, 5)
    plt.close(fig)


def test_every_example_renders(tmp_path):
    for path in sorted(EXAMPLES.glob("promtest_*.yml")):
        out = tmp_path / f"{path.stem}.svg"
        results = plot_promtest(parse_promtest_file(path), show_plot=False, output_file=str(out))
        assert results
        assert out.exists() or (tmp_path / f"{path.stem}_0.svg").exists()
        for fig, _ in results:
            plt.close(fig)


def test_series_only_and_checks_only():
    series_only = parse_promtest_string(
        "tests:\n  - interval: 30s\n    input_series:\n      - series: a\n        values: '1 2 _ stale 3'\n"
    )
    ((fig, axes),) = plot_promtest(series_only, show_plot=False)
    assert len(axes) == 1
    plt.close(fig)
    checks_only = parse_promtest_string(
        "tests:\n  - interval: 1m\n    alert_rule_test:\n      - eval_time: 5m\n        alertname: A\n"
    )
    ((fig, axes),) = plot_promtest(checks_only, show_plot=False)
    assert len(axes) == 1
    plt.close(fig)


def test_options_are_validated(group):
    with pytest.raises(ValueError, match="break_gap_minutes"):
        plot_promtest([group], show_plot=False, break_gap_minutes=0)
    with pytest.raises(ValueError, match="style"):
        plot_promtest([group], show_plot=False, style="fancy")


def test_nan_and_inf_samples():
    import math

    from timelineviz.promtest import expand_values

    vals = expand_values("NaN Inf -inf +Inf Infx1 1+Infx1 nanx1 2")
    assert math.isnan(vals[0]) and vals[1:4] == [math.inf, -math.inf, math.inf]
    assert vals[4:8] == [math.inf, math.inf, 1.0, math.inf]
    assert all(math.isnan(v) for v in vals[8:10]) and vals[10] == 2.0

    groups = parse_promtest_string(
        "tests:\n  - name: odd\n    interval: 1m\n    input_series:\n"
        "      - series: s\n        values: '1 2 NaNx3 Inf -Inf 3'\n"
    )
    anchors = promtest_anchors(groups[0], [])
    # A run of NaNs is one change in and one out, not a change per sample.
    assert [round(a * 1440) for a in anchors] == [0, 1, 2, 5, 6, 7, 8]
    fig, _ = plot_promtest_timeline(groups, show_plot=False)[0]
    texts = [t.get_text() for ax in fig.axes for t in ax.texts]
    assert texts.count("NaN") == 1 and "+Inf" in texts and "-Inf" in texts
    plt.close(fig)
    classic = plot_promtest(groups, show_plot=False, style="classic")  # must not crash
    plt.close(classic[0][0])


def test_gap_equal_to_the_threshold_does_not_fold():
    # 13m to 23m with a 10m threshold: the PNG and the HTML model agree on no break.
    groups = parse_promtest_file(EXAMPLES / "promtest_alert_panel_demo.yml")
    fig, _ = plot_promtest_timeline(groups, show_plot=False)[0]
    assert not any(t.get_text().startswith("+") for t in fig.texts)
    plt.close(fig)
    model = promtest_model(groups[0])
    from timelineviz.contract import fixed_measure
    from timelineviz.layout import compute_layout

    layout = compute_layout(
        [c["t_ms"] / 86_400_000 for c in model["checks"]],
        [c["label"] for c in model["checks"]],
        threshold_days=model["threshold_ms"] / 86_400_000,
        anchors=[a / 86_400_000 for a in model["anchors_ms"]],
        measure=fixed_measure(),
    )
    assert len(layout.panels) == 1


def test_expected_nan_is_labelled_not_plotted():
    from timelineviz.promtest_html import promtest_html

    groups = parse_promtest_string(
        "tests:\n  - interval: 1m\n    input_series:\n      - series: r\n        values: '1 NaN'\n"
        "    promql_expr_test:\n      - expr: r\n        eval_time: 1m\n"
        "        exp_samples: [{labels: r, value: NaN}]\n"
    )
    (check,) = promtest_checks(groups[0])
    assert check.label.endswith("→ NaN") and check.expected == []
    assert "→ NaN" in promtest_html(groups)  # valid JSON despite the NaN
