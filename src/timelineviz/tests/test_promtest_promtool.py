"""promtool results: JUnit parsing, running promtool, and judged diagrams.

The JUnit samples are real output from promtool 3.16.0.
"""

import os
import stat
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pytest

from timelineviz.promtest import parse_promtest_string, plot_promtest
from timelineviz.promtest_promtool import (
    FileResult,
    GroupResult,
    group_key,
    parse_failure,
    parse_junit,
    run_promtool,
    summarise_got,
)
from timelineviz.promtest_report import build_reports, promtool_summary, report_markdown
from timelineviz.promtest_timeline import promtest_checks

JUNIT = (
    '<testsuites><testsuite name="rules_test.yml" tests="2" failures="3" errors="0" '
    'skipped="0" timestamp="2026-12-06T20:47:32"><testcase name="passing group"></testcase>'
    '<testcase name="failing group"><failure>    name: failing group,&#xA;    alertname: '
    "HighErrors, time: 5m, &#xA;        exp:[&#xA;            0:&#xA;              "
    "Labels:{alertname=&#34;HighErrors&#34;, job=&#34;api&#34;, severity=&#34;page&#34;}"
    "&#xA;              Annotations:{}&#xA;            ], &#xA;        got:[]</failure>"
    "<failure>    expr: &#34;errors &gt; 1&#34;, time: 2m,&#xA;        exp: "
    "{__name__=&#34;errors&#34;, job=&#34;api&#34;} 5E+00&#xA;        got: nil</failure>"
    "<failure>    expr: &#34;errors&#34;, time: 6m,&#xA;        exp: {__name__=&#34;errors"
    "&#34;, job=&#34;api&#34;} 7E+00&#xA;        got: {__name__=&#34;errors&#34;, "
    "job=&#34;api&#34;} 5E+00</failure></testcase></testsuite></testsuites>"
)

JUNIT_UNNAMED = (
    '<testsuites><testsuite name="u.yml" tests="2" failures="1"><testcase name="unnamed#0">'
    "<failure>    alertname: HighErrors, time: 4m, &#xA;        exp:[], &#xA;        got:[&#xA;"
    "            0:&#xA;              Labels:{alertname=&#34;HighErrors&#34;, job=&#34;api"
    "&#34;}&#xA;              Annotations:{}&#xA;            ]</failure></testcase>"
    '<testcase name="unnamed#1"></testcase></testsuite></testsuites>'
)

JUNIT_BAD_RULES = (
    '<testsuites><testsuite name="bad.yml" tests="1" failures="1"><testcase name="g">'
    "<failure>badrules.yml: 5:15: group &#34;x&#34;, rule 1, &#34;Bad&#34;: could not parse "
    "expression: 1:6: parse error: unclosed left parenthesis</failure></testcase></testsuite>"
    "</testsuites>"
)

TEST_YAML = """
rule_files: [rules.yml]
tests:
  - name: passing group
    interval: 1m
    input_series:
      - series: 'errors{job="api"}'
        values: '0x4 5x10'
    alert_rule_test:
      - eval_time: 3m
        alertname: HighErrors
        exp_alerts: []
    promql_expr_test:
      - expr: errors > 1
        eval_time: 6m
        exp_samples:
          - labels: 'errors{job="api"}'
            value: 5
  - name: failing group
    interval: 1m
    input_series:
      - series: 'errors{job="api"}'
        values: '0x4 5x10'
    alert_rule_test:
      - eval_time: 5m
        alertname: HighErrors
        exp_alerts:
          - exp_labels: {severity: page, job: api}
      - eval_time: 9m
        alertname: HighErrors
        exp_alerts:
          - exp_labels: {severity: page, job: api}
    promql_expr_test:
      - expr: errors > 1
        eval_time: 2m
        exp_samples:
          - labels: 'errors{job="api"}'
            value: 5
      - expr: errors
        eval_time: 6m
        exp_samples:
          - labels: 'errors{job="api"}'
            value: 7
"""


def _fake_promtool(tmp_path: Path, xml: str, exit_code: int = 1) -> str:
    """An executable that writes ``xml`` to its --junit path, as promtool would."""
    (tmp_path / "junit.xml.src").write_text(xml, encoding="utf-8")
    script = tmp_path / "promtool"
    script.write_text(
        f"#!{sys.executable}\n"
        "import sys, shutil, pathlib\n"
        "out = next(a.split('=', 1)[1] for a in sys.argv if a.startswith('--junit='))\n"
        f"shutil.copy({str(tmp_path / 'junit.xml.src')!r}, out)\n"
        f"sys.exit({exit_code})\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


needs_posix = pytest.mark.skipif(os.name == "nt", reason="fake promtool is a script")


def test_parse_junit_maps_failures_to_checks():
    groups = parse_junit(JUNIT)["rules_test.yml"]
    assert groups["passing group"].passed
    failing = groups["failing group"]
    assert not failing.passed
    assert failing.failed == {
        ("alert", "HighErrors", 300.0): "no alerts",
        ("expr", "errors > 1", 120.0): "nothing",
        ("expr", "errors", 360.0): "5",
    }
    assert failing.verdict("alert", "HighErrors", 540.0) == ("pass", None)
    assert failing.verdict("expr", "errors", 360.0) == ("fail", "5")


def test_unnamed_groups_and_errors():
    groups = parse_junit(JUNIT_UNNAMED)["u.yml"]
    assert groups["unnamed#0"].failed == {("alert", "HighErrors", 240.0): "firing"}
    assert groups["unnamed#1"].passed
    assert group_key("", 1) == "unnamed#1" and group_key("g", 1) == "g"

    bad = parse_junit(JUNIT_BAD_RULES)["bad.yml"]["g"]
    assert not bad.failed and "unclosed left parenthesis" in bad.errors[0]
    assert not bad.passed


def test_skipped_case_did_not_run():
    xml = '<testsuites><testsuite name="f"><testcase name="g"><skipped/></testcase></testsuite></testsuites>'
    assert not parse_junit(xml)["f"]["g"].ran


@pytest.mark.parametrize(
    "kind, got, want",
    [
        ("alert", "[]", "no alerts"),
        ("alert", "[0: Labels:{a=1} 1: Labels:{a=2}]", "firing ×2"),
        ("expr", "nil", "nothing"),
        ("expr", '{__name__="x"} 2.5E+00', "2.5"),
        ("expr", '{a="1"} 1E+00, {a="2"} 2E+00', "2 samples"),
        ("expr", "something odd", "something odd"),
    ],
)
def test_summarise_got(kind, got, want):
    assert summarise_got(kind, got) == want


def test_parse_failure_ignores_unknown_text():
    assert parse_failure("could not load rules") is None
    assert parse_failure('expr: "up", time: soon,\n got: nil') is None


def test_checks_get_verdicts():
    groups = parse_promtest_string(TEST_YAML)
    result = parse_junit(JUNIT)["rules_test.yml"]
    passing = promtest_checks(groups[0], result["passing group"])
    assert {c.status for c in passing} == {"pass"}
    assert all(c.label.startswith("✓ ") for c in passing)

    failing = promtest_checks(groups[1], result["failing group"])
    assert [c.status for c in failing] == ["fail", "fail", "fail", "pass"]
    assert failing[1].label.endswith("got 5")
    assert failing[2].got == "no alerts"

    # A group whose rule files did not load stays unjudged.
    broken = GroupResult(errors=["could not parse"])
    assert {c.status for c in promtest_checks(groups[1], broken)} == {None}


def test_plot_marks_verdicts_and_errors():
    groups = parse_promtest_string(TEST_YAML)
    result = FileResult(groups=parse_junit(JUNIT)["rules_test.yml"])
    figs = plot_promtest(groups, show_plot=False, promtool_result=result)
    texts = [[t.get_text() for t in fig.texts] for fig, _ in figs]
    assert "promtool: 2 passed" in texts[0]
    assert "promtool: 1 passed, 3 failed" in texts[1]
    for fig, _ in figs:
        plt.close(fig)

    missing = plot_promtest(groups[:1], show_plot=False, promtool_result=FileResult())
    assert any("did not report" in t.get_text() for t in missing[0][0].texts)
    plt.close(missing[0][0])

    with pytest.raises(ValueError, match="style='timeline'"):
        plot_promtest(groups, show_plot=False, style="classic", promtool_result=result)


@needs_posix
def test_run_promtool_reads_junit(tmp_path):
    result = run_promtool(_fake_promtool(tmp_path, JUNIT), "rules_test.yml", cwd=str(tmp_path))
    assert result.error is None
    assert set(result.groups) == {"passing group", "failing group"}
    assert result.for_group("failing group", 1).failed


@needs_posix
def test_run_promtool_failures(tmp_path):
    missing = run_promtool(str(tmp_path / "nope"), "t.yml")
    assert "could not run promtool" in missing.error

    silent = run_promtool(_fake_promtool(tmp_path, ""), "t.yml")
    assert "reported nothing" in silent.error

    garbled = run_promtool(_fake_promtool(tmp_path, "<testsuites"), "t.yml")
    assert "JUnit" in garbled.error


def test_promtool_summary():
    assert promtool_summary(None) == ""
    assert promtool_summary(FileResult(error="boom")) == "⚠️ promtool: boom"
    ok = FileResult(groups={"a": GroupResult()})
    assert promtool_summary(ok) == "✅ promtool: 1 group passed"
    bad = FileResult(groups=parse_junit(JUNIT)["rules_test.yml"])
    assert promtool_summary(bad) == "❌ promtool: 1 of 2 groups failed (`failing group`)"


@needs_posix
def test_build_reports_with_promtool(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "rules_test.yml").write_text(TEST_YAML, encoding="utf-8")
    promtool = _fake_promtool(tmp_path, JUNIT)
    out = tmp_path / "out"
    changes = [("rules_test.yml", None, TEST_YAML), ("other_test.yml", None, TEST_YAML)]
    reports = build_reports(changes, out, promtool=promtool, root=root)
    assert reports[0].promtool.error is None
    assert "not at the head commit" in reports[1].promtool.error
    md = report_markdown(reports, "{name}")
    assert "❌ promtool fails on 2 of them." in md
    assert "❌ promtool: 1 of 2 groups failed (`failing group`)" in md
    assert len(list(out.glob("*.png"))) == 4

    passing = FileResult(groups={"g": GroupResult()})
    reports[0].promtool = reports[1].promtool = passing
    assert "✅ promtool passes on all of them." in report_markdown(reports, "{name}")
