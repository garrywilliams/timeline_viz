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
    promtest_anchors,
    promtest_checks,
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
