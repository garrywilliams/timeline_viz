"""Promtest diagrams for a change: file detection, rendering, Markdown and git."""

import subprocess
import sys

import pytest

from timelineviz.promtest_report import (
    MARKER,
    FileReport,
    GroupImage,
    build_reports,
    changed_yaml,
    is_promtest_yaml,
    main,
    report_markdown,
)

TEST_V1 = """
tests:
  - name: high_errors
    interval: 1m
    input_series:
      - series: errors
        values: '0x5 5x5'
    alert_rule_test:
      - eval_time: 8m
        alertname: HighErrors
        exp_alerts: [{exp_labels: {severity: page}}]
"""
TEST_V2 = TEST_V1.replace("eval_time: 8m", "eval_time: 9m")
RULES = "groups:\n  - name: r\n    rules: []\n"


def test_is_promtest_yaml():
    assert is_promtest_yaml(TEST_V1)
    assert not is_promtest_yaml(RULES)
    assert not is_promtest_yaml("tests: [1, 2]")
    assert not is_promtest_yaml("tests: [{name: x}]")
    assert not is_promtest_yaml("{{ not yaml")
    assert not is_promtest_yaml("- a\n- b")
    assert not is_promtest_yaml(None)


def test_build_reports(tmp_path):
    reports = build_reports(
        [
            ("rules/a_test.yml", TEST_V1, TEST_V2),
            ("rules/b_test.yml", None, TEST_V1),
            ("rules/c_test.yml", TEST_V1, None),
            ("rules/rules.yml", RULES, RULES + "#"),
            ("rules/same_test.yml", TEST_V1, TEST_V1),
            (
                "rules/broken_test.yml",
                None,
                "tests:\n  - input_series:\n      - series: x\n        values: 'nope'\n",
            ),
        ],
        tmp_path,
    )
    by_path = {r.path: r for r in reports}
    assert "rules/rules.yml" not in by_path  # not a promtool test
    a = by_path["rules/a_test.yml"]
    assert a.status == "modified" and len(a.head) == 1 and len(a.base) == 1
    assert (tmp_path / a.head[0].file).is_file() and (tmp_path / a.base[0].file).is_file()
    assert a.head[0].name == "high_errors"
    assert by_path["rules/b_test.yml"].status == "added" and not by_path["rules/b_test.yml"].base
    assert by_path["rules/c_test.yml"].status == "removed"
    assert by_path["rules/same_test.yml"].base == []  # unchanged content: no before image
    assert "nope" in by_path["rules/broken_test.yml"].error


def test_report_markdown():
    reports = [
        FileReport(
            "a_test.yml",
            "modified",
            head=[GroupImage("g1", "a__head__0.png")],
            base=[GroupImage("g1", "a__base__0.png"), GroupImage("old", "a__base__1.png")],
        ),
        FileReport("b_test.yml", "removed"),
        FileReport("c_test.yml", "added", error="ValueError: bad"),
    ]
    md = report_markdown(reports, "https://x/{name}?raw=true", footer="made by me")
    assert md.startswith(MARKER + "\n## Promtest diagrams")
    assert "3 promtool test files changed." in md
    assert "![g1](https://x/a__head__0.png?raw=true)" in md
    assert "<details><summary>Before this change</summary>" in md
    assert "![g1, before](https://x/a__base__0.png?raw=true)" in md
    assert "Removed groups: `old`" in md
    assert "The file was removed." in md
    assert "ValueError: bad" in md
    assert md.rstrip().endswith("<sub>made by me</sub>")


def test_report_markdown_empty_and_capped():
    assert "No promtool test files changed." in report_markdown([], "{name}")
    many = [FileReport(f"f{i}.yml", "removed") for i in range(3)]
    md = report_markdown(many, "{name}", max_files=2)
    assert "Not drawn here (more than 2 files): `f2.yml`" in md


def _git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "rules").mkdir()
    (repo / "rules" / "a_test.yml").write_text(TEST_V1)
    (repo / "rules" / "gone_test.yml").write_text(TEST_V1)
    (repo / "rules" / "rules.yml").write_text(RULES)
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "change")
    (repo / "rules" / "a_test.yml").write_text(TEST_V2)
    (repo / "rules" / "new_test.yaml").write_text(TEST_V1)
    (repo / "rules" / "rules.yml").write_text(RULES + "# edited\n")
    (repo / "README.md").write_text("hi\n")
    (repo / "rules" / "gone_test.yml").unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "change")
    monkeypatch.chdir(repo)
    return repo


def test_changed_yaml(repo):
    changes = {p: (b, h) for p, b, h in changed_yaml("main", "HEAD")}
    assert set(changes) == {
        "rules/a_test.yml",
        "rules/new_test.yaml",
        "rules/rules.yml",
        "rules/gone_test.yml",
    }
    assert changes["rules/a_test.yml"] == (TEST_V1, TEST_V2)
    assert changes["rules/new_test.yaml"][0] is None
    assert changes["rules/gone_test.yml"][1] is None
    narrowed = changed_yaml("main", "HEAD", ["rules/*_test.yml"])
    assert [p for p, _, _ in narrowed] == ["rules/a_test.yml", "rules/gone_test.yml"]


def test_main_writes_report(repo, tmp_path, capsys):
    out = tmp_path / "out"
    assert main(["--base", "main", "--out", str(out), "--url-template", "imgs/{name}"]) == 0
    md = (out / "report.md").read_text()
    assert "3 promtool test files changed." in md
    assert "### `rules/a_test.yml` (modified)" in md
    assert "### `rules/new_test.yaml` (added)" in md
    assert "### `rules/gone_test.yml` (removed)" in md
    assert "](imgs/rules-a_test.yml__head__0.png)" in md
    assert len(list(out.glob("*.png"))) == 3  # a: head + base, new: head
    assert "3 promtool test file(s), 3 image(s)" in capsys.readouterr().out


@pytest.mark.skipif(sys.platform == "win32", reason="fake promtool is a script")
def test_main_with_promtool_tests_head_in_a_worktree(repo, tmp_path):
    log = tmp_path / "calls.txt"
    fake = tmp_path / "promtool"
    fake.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        "out = next(a.split('=', 1)[1] for a in sys.argv if a.startswith('--junit='))\n"
        f"open({str(log)!r}, 'a').write(os.getcwd() + ' ' + sys.argv[-1] + '\\n')\n"
        "open(out, 'w').write('<testsuites><testsuite name=\"t\">"
        '<testcase name="high_errors"/></testsuite></testsuites>\')\n',
        encoding="utf-8",
    )
    fake.chmod(0o755)
    out = tmp_path / "out"
    assert main(["--base", "main", "--out", str(out), "--promtool", str(fake)]) == 0
    md = (out / "report.md").read_text()
    assert "✅ promtool passes on all of them." in md
    assert md.count("✅ promtool: 1 group passed") == 2
    calls = log.read_text().splitlines()
    assert sorted(c.split()[1] for c in calls) == ["rules/a_test.yml", "rules/new_test.yaml"]
    assert all("tlv-head-" in c for c in calls)  # run in the head worktree
    worktrees = subprocess.run(["git", "worktree", "list"], capture_output=True, text=True)
    assert len(worktrees.stdout.splitlines()) == 1  # and it was removed
