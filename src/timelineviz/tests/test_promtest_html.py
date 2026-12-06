"""Promtest diagrams as a zoomable HTML page: the JSON model and the page."""

import json
import re

import pytest

from timelineviz.cli import main
from timelineviz.promtest import parse_promtest_string
from timelineviz.promtest_html import promtest_html, viewer_script, write_promtest_html
from timelineviz.promtest_promtool import FileResult, GroupResult
from timelineviz.promtest_timeline import _point_json, promtest_model

YAML = """
tests:
  - name: g</script>
    interval: 1m
    input_series:
      - series: 'errors{job="api"}'
        values: '0x4 5x30 stale'
      - series: up
        values: '_ 1'
    alert_rule_test:
      - eval_time: 5m
        alertname: HighErrors
        exp_alerts: [{exp_labels: {severity: page}}]
    promql_expr_test:
      - expr: errors > 1
        eval_time: 6m
        exp_samples: [{labels: 'errors{job="api"}', value: 5}]
  - interval: 30s
    input_series:
      - series: x
        values: '1 2 3'
"""


def _data(page: str) -> list:
    m = re.search(r'id="tlv-promtest-data">(.*?)</script>', page, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


def test_model_shape():
    groups = parse_promtest_string(YAML)
    m = promtest_model(groups[0])
    assert m["version"] == 1 and m["kind"] == "promtest"
    assert m["title"] == "g</script>"
    assert m["lanes"] == ["PromQL", "HighErrors"]
    assert m["threshold_ms"] == 600_000
    assert m["verdict"] is None
    pts = m["series"][0]["points"]
    assert pts[0] == {"t_ms": 0.0, "v": 0}
    assert pts[-1] == {"t_ms": 36 * 60_000.0, "v": None, "stale": True}
    assert _point_json(0, float("nan")) == {"t_ms": 0, "v": None, "note": "NaN"}
    assert _point_json(0, float("-inf"))["note"] == "-Inf"
    assert m["series"][1]["points"][0] == {"t_ms": 0.0, "v": None}
    expr, firing = sorted(m["checks"], key=lambda c: c["kind"])
    assert expr["t_ms"] == 360_000 and expr["expected"] == [{"series": 0, "value": 5.0}]
    assert firing["kind"] == "firing" and firing["status"] is None
    assert 0.0 in m["anchors_ms"]
    json.dumps(m, allow_nan=False)  # valid JSON


def test_model_options_and_verdicts():
    groups = parse_promtest_string(YAML)
    assert promtest_model(groups[0], break_gap_minutes=float("inf"))["threshold_ms"] is None
    assert promtest_model(groups[0], break_gap_minutes=5)["threshold_ms"] == 300_000
    assert promtest_model(groups[1], index=1, title="T")["title"] == "T"
    result = FileResult(
        groups={"g</script>": GroupResult(failed={("alert", "HighErrors", 300.0): "no alerts"})}
    )
    m = promtest_model(groups[0], promtool_result=result)
    assert m["verdict"] == {"text": "promtool: 1 passed, 1 failed", "status": "fail"}
    assert {c["kind"]: c["status"] for c in m["checks"]} == {"firing": "fail", "expr": "pass"}
    missing = promtest_model(groups[1], index=1, promtool_result=result)
    assert missing["verdict"]["text"] == "promtool: promtool did not report this group"


def test_page_embeds_models_and_viewer(tmp_path):
    groups = parse_promtest_string(YAML)
    page = promtest_html(groups)
    assert page.startswith("<!DOCTYPE html>")
    assert "<title>promtool tests</title>" in page
    models = _data(page)
    assert [m["title"] for m in models] == ["g</script>", "promtool test"]
    # Nothing in the data or the script closes the <script> element early.
    body = page.split("<body>", 1)[1]
    assert body.count("</script>") == 2
    assert "TimelinevizPromtest" in viewer_script()

    one = promtest_html(groups[:1], title="Mine")
    assert "<title>Mine</title>" in one and _data(one)[0]["title"] == "Mine"
    path = write_promtest_html(groups, str(tmp_path / "p.html"))
    assert open(path, encoding="utf-8").read() == page


def test_cli_html(tmp_path, capsys):
    yml = tmp_path / "t.yml"
    yml.write_text(YAML)
    assert main([str(yml), "--promtest", "--format", "html", "-o", str(tmp_path)]) == 0
    assert "Wrote 2 test group(s)" in capsys.readouterr().out
    assert len(_data((tmp_path / "promtest.html").read_text(encoding="utf-8"))) == 2
    assert main([str(yml), "--promtest", "--format", "html", "--promtest-break-gap", "inf"]) == 0
    assert _data(capsys.readouterr().out)[0]["threshold_ms"] is None


@pytest.mark.parametrize(
    "extra, message",
    [
        (["--format", "html"], "--format html requires --promtest"),
        (
            ["--promtest", "--format", "html", "--promtest-style", "classic"],
            "needs --promtest-style",
        ),
    ],
)
def test_cli_html_errors(tmp_path, capsys, extra, message):
    yml = tmp_path / "t.yml"
    yml.write_text(YAML)
    with pytest.raises(SystemExit):
        main([str(yml), "--no-show", *extra])
    assert message in capsys.readouterr().err
