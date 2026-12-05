import json

import pandas as pd
import pytest

from timelineviz import (
    Event,
    Timeline,
    layout_to_json,
    timeline_from_json,
    timeline_to_json,
    to_layout_json,
)
from timelineviz.cli import main, parse_args
from timelineviz.contract import MS_PER_DAY, fixed_measure
from timelineviz.tests import conformance_cases as cc

M = fixed_measure()


def T(s):
    return pd.Timestamp(s)


# --- events document ---------------------------------------------------------


def test_from_json_variants(tmp_path):
    doc = {
        "version": 1,
        "title": "X",
        "events": [
            {"time": "2024-01-01T10:00:00+02:00", "label": "b", "lane": "L"},
            {"time": "2024-01-01 07:00:00.1234", "label": 3},
        ],
    }
    t = timeline_from_json(doc)
    assert t.title == "X"
    # +02:00 is converted to UTC; sub-millisecond precision is dropped; sorted by time
    assert t.times == [T("2024-01-01 07:00:00.123"), T("2024-01-01 08:00:00")]
    assert t.labels == ["3", "b"] and t.lanes == [None, "L"]

    assert timeline_from_json(json.dumps(doc)).labels == t.labels
    p = tmp_path / "e.json"
    p.write_text(json.dumps(doc["events"]))
    assert len(timeline_from_json(str(p))) == 2


@pytest.mark.parametrize(
    "doc,match",
    [
        ({"events": [{"label": "x"}]}, "needs a"),
        ({"events": [{"time": "not a time", "label": "x"}]}, "cannot parse time"),
        ({"version": 2, "events": []}, "unsupported"),
        ({"items": []}, "events"),
        ("[1, 2]", "needs a"),
    ],
)
def test_from_json_errors(doc, match):
    with pytest.raises(ValueError, match=match):
        timeline_from_json(doc)


def test_to_json_round_trip():
    t = Timeline(
        [Event(T("2024-01-01 09:00:00.250"), "a", "L"), Event(T("2024-01-02"), "b")], title="R"
    )
    doc = timeline_to_json(t)
    assert doc == {
        "version": 1,
        "title": "R",
        "events": [
            {"time": "2024-01-01T09:00:00.250Z", "label": "a", "lane": "L"},
            {"time": "2024-01-02T00:00:00Z", "label": "b"},
        ],
    }
    back = timeline_from_json(doc)
    assert back.times == t.times and back.lanes == t.lanes
    assert "title" not in timeline_to_json(Timeline([Event(T("2024-01-01"), "a")]))


# --- layout document ---------------------------------------------------------


def test_layout_shape_and_units():
    t = Timeline(
        [
            Event(T("2024-01-01 09:00"), "a", "x"),
            Event(T("2024-01-01 10:00"), "b", "y"),
            Event(T("2024-01-03 09:00"), "c", "x"),
        ]
    )
    d = layout_to_json(t, threshold_days=1, measure=M, fig_width_in=10, gutter_in=1)
    assert d["version"] == 1 and d["units"] == {"x": "ms", "size": "pt"}
    assert d["width_pt"] == 720 and d["gutter_pt"] == 72
    assert [p["events"] for p in d["panels"]] == [[0, 1], [2]]
    assert d["breaks"] == [{"after_panel": 0, "gap_ms": pytest.approx(47 * 3_600_000)}]
    assert d["events"][0]["x"] == int(T("2024-01-01 09:00").value // 1_000_000)
    assert d["panels"][0]["left_pt"] == pytest.approx(72 + 0.3 * 72)
    lanes = d["lanes"]
    assert [lane["name"] for lane in lanes] == ["x", "y"]
    assert lanes[0]["top_pt"] == 0 and lanes[1]["top_pt"] == pytest.approx(
        lanes[0]["above_pt"] + lanes[0]["below_pt"]
    )
    assert d["height_pt"] == pytest.approx(sum(la["above_pt"] + la["below_pt"] for la in lanes))
    assert [lab["event"] for lab in d["labels"]] == [0, 1, 2]
    assert {lab["side"] for lab in d["labels"]} <= {"above", "below"}


def test_layout_start_align_and_no_breaks():
    t = Timeline(
        [
            Event(T("2024-01-01 09:00"), "a", "x"),
            Event(T("2024-01-01 09:30"), "b", "x"),
            Event(T("2024-06-01 12:00"), "c", "y"),
        ]
    )
    d = layout_to_json(t, align="start", measure=M)
    assert [e["x"] for e in d["events"]] == [0, 1_800_000, 0]
    assert len(d["panels"]) == 1 and d["breaks"] == [] and d["threshold_ms"] is None


def test_layout_default_measure_and_text():
    t = Timeline([Event(T("2024-01-01"), "hello")])
    d = json.loads(to_layout_json(t))
    assert d["labels"][0]["width_pt"] > 0  # matplotlib text metrics


def test_layout_errors():
    with pytest.raises(ValueError, match="align"):
        layout_to_json(Timeline([Event(T("2024-01-01"), "a")]), align="local")
    with pytest.raises(ValueError, match="no events"):
        layout_to_json(Timeline([]))


# --- conformance cases ---------------------------------------------------------


def test_committed_cases_are_current():
    built = cc.build_cases()
    files = sorted(p.stem for p in cc.CASES_DIR.glob("*.json"))
    assert files == sorted(built), "run `make conformance` to regenerate"
    for name, case in built.items():
        committed = (cc.CASES_DIR / f"{name}.json").read_text(encoding="utf-8")
        assert committed == cc.dump(case), f"{name} is stale: run `make conformance`"


def _check_rules(layout):
    """The three packing rules, checked independently of the packer."""
    labels, events = layout["labels"], layout["events"]
    gap_ok = 0
    for a in labels:
        if a["fallback"]:
            continue
        xa = events[a["event"]]["x"]
        for b in labels:
            if b is a or b["lane"] != a["lane"] or b["side"] != a["side"]:
                continue
            same_panel = any(
                a["event"] in p["events"] and b["event"] in p["events"] for p in layout["panels"]
            )
            if not same_panel:
                continue
            if b["level"] == a["level"]:
                assert a["box_hi"] <= b["box_lo"] or b["box_hi"] <= a["box_lo"], (a, b)
            if b["level"] < a["level"] and not b["fallback"]:
                assert not (b["box_lo"] < xa < b["box_hi"]), (a, b)  # connector crosses b
            gap_ok += 1
    return gap_ok


def _check_bounds(layout):
    """Panels fit the requested width, and labels stay inside it.

    A label stays in its panel's share of the width (the panel plus the outer
    margin at either end of the chart, or half the break gap towards a
    neighbour) unless it is marked fallback. Every label, fallback or not, stays
    inside the drawing area (right of the gutter) when it is narrow enough to.
    """
    margin, half_gap = 0.3 * 72, 0.7 * 72 / 2
    panels, width, gutter = layout["panels"], layout["width_pt"], layout["gutter_pt"]
    assert panels[-1]["left_pt"] + panels[-1]["width_pt"] + margin <= width + 0.01
    checked = 0
    for k, p in enumerate(panels):
        lo = p["left_pt"] - (margin if k == 0 else half_gap)
        hi = p["left_pt"] + p["width_pt"] + (margin if k == len(panels) - 1 else half_gap)
        scale = p["width_pt"] / (p["x_hi"] - p["x_lo"])
        for lab in layout["labels"]:
            if lab["event"] not in p["events"]:
                continue
            left = p["left_pt"] + (lab["box_lo"] - p["x_lo"]) * scale
            right = p["left_pt"] + (lab["box_hi"] - p["x_lo"]) * scale
            if not lab["fallback"]:
                assert lo - 0.01 <= left and right <= hi + 0.01, (lab, lo, hi)
            if lab["width_pt"] <= width - gutter:
                assert gutter - 0.01 <= left and right <= width + 0.01, lab
            checked += 1
    return checked


@pytest.mark.parametrize("name", sorted(p.stem for p in cc.CASES_DIR.glob("*.json")))
def test_case_layouts_obey_packing_rules(name):
    case = json.loads((cc.CASES_DIR / f"{name}.json").read_text(encoding="utf-8"))
    layout = case["expected"]
    assert len(layout["labels"]) == len(case["events"]["events"])
    _check_rules(layout)
    assert _check_bounds(layout) == len(layout["labels"])
    for lab in layout["labels"]:
        assert lab["box_lo"] <= layout["events"][lab["event"]]["x"] <= lab["box_hi"]


def test_narrow_chart_keeps_labels_inside():
    """Regression: at phone width, labels wider than their panel went past the edge."""
    case = json.loads((cc.CASES_DIR / "narrow_wide_labels.json").read_text(encoding="utf-8"))
    layout = case["expected"]
    assert not any(lab["fallback"] for lab in layout["labels"])
    widest_panel = max(p["width_pt"] for p in layout["panels"])
    assert max(lab["width_pt"] for lab in layout["labels"]) > widest_panel  # the case still bites
    _check_bounds(layout)


def test_label_wider_than_its_share_is_fallback():
    case = json.loads((cc.CASES_DIR / "narrow_too_wide_fallback.json").read_text(encoding="utf-8"))
    flagged = [lab for lab in case["expected"]["labels"] if lab["fallback"]]
    assert flagged, "the case should force at least one label wider than its share"
    _check_bounds(case["expected"])  # fallback labels still stay inside the chart


def test_cases_cover_fallback_and_breaks():
    built = cc.build_cases()
    assert any(lab["fallback"] for c in built.values() for lab in c["expected"]["labels"])
    assert any(c["expected"]["breaks"] for c in built.values())
    assert any(c["options"]["align"] == "start" for c in built.values())


def test_write_cases(tmp_path):
    paths = cc.write(tmp_path)
    assert len(paths) == len(cc.build_cases()) and all(p.read_text() for p in paths)


# --- CLI ---------------------------------------------------------------------


@pytest.fixture
def events_file(tmp_path):
    p = tmp_path / "events.json"
    p.write_text(json.dumps(cc.build_cases()["app_log_levels"]["events"]))
    return p


def test_cli_json_input_layout_stdout(events_file, capsys):
    assert main([str(events_file), "--input-format", "json", "--format", "layout-json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["title"] == "Application log by level" and len(d["events"]) == 12
    assert d["threshold_ms"] == MS_PER_DAY  # CLI default threshold of 1 day


def test_cli_json_input_layout_file_start(tmp_path, capsys):
    p = tmp_path / "o.json"
    p.write_text(json.dumps(cc.build_cases()["orders_start"]["events"]["events"]))
    out = tmp_path / "out"
    argv = [str(p), "--input-format", "json", "--swimlanes", "--align", "start"]
    assert main(argv + ["--format", "layout-json", "-o", str(out), "--figsize", "12"]) == 0
    d = json.loads((out / "timeline.layout.json").read_text())
    assert d["align"] == "start" and d["width_pt"] == 864 and d["title"] == "Timeline"
    assert "Saved layout to" in capsys.readouterr().out


def test_cli_json_input_png_and_errors(events_file, tmp_path, capsys):
    out = tmp_path / "out"
    argv = [str(events_file), "--input-format", "json", "--swimlanes", "-o", str(out)]
    assert main(argv + ["--no-show"]) == 0
    assert (out / "timeline.png").is_file()
    assert main(["missing.json", "--input-format", "json"]) == 1
    assert "not found" in capsys.readouterr().err
    bad = tmp_path / "bad.json"
    bad.write_text('{"events": [{"label": "x"}]}')
    assert main([str(bad), "--input-format", "json"]) == 1
    assert "needs a" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main([str(events_file), "--input-format", "json", "--figsize", "1,2,3"])


@pytest.mark.parametrize(
    "argv",
    [
        ["e.json", "--input-format", "json", "--event-log", "--log-time-column", "ts"],
        ["e.yml", "--input-format", "json", "--promtest"],
        ["x.csv", "--format", "layout-json"],  # CSV wide mode without --swimlanes
    ],
)
def test_cli_json_arg_errors(argv):
    with pytest.raises(SystemExit):
        parse_args(argv)


def test_run_json_input_bad_figsize_and_colors(events_file):
    from types import SimpleNamespace

    import timelineviz.cli as cli

    base = dict(csv_file=str(events_file), colors=None, figsize=None)
    assert cli._run_json_input(SimpleNamespace(**{**base, "figsize": "1,2,3"})) == 1
    assert cli._run_json_input(SimpleNamespace(**{**base, "colors": {"nope": "#fff"}})) == 1
