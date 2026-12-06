"""
Pass or fail for each promtool check, from ``promtool test rules --junit``.

timelineviz cannot evaluate PromQL, but promtool can. Running it with
``--junit`` gives one ``<testcase>`` per test group (``unnamed#<index>`` for a
group without a name) and one ``<failure>`` per failing check, such as::

    alertname: HighErrors, time: 5m,
        exp:[ 0: Labels:{alertname="HighErrors", ...} ],
        got:[]

    expr: "errors > 1", time: 2m,
        exp: {__name__="errors", job="api"} 5E+00
        got: nil

:func:`run_promtool` runs promtool on one test file and returns a
:class:`GroupResult` per group. The diagram marks every check of a group that
ran as passed or failed, and shows what promtool got for a failure. A failure
that names no check (a rule file that does not parse, say) is kept as a group
error.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from timelineviz.promtest import parse_duration

_ALERT_RE = re.compile(r"^\s*alertname:\s*(?P<name>[^,]+),\s*time:\s*(?P<time>[^,\s]+),", re.M)
_EXPR_RE = re.compile(
    r'^\s*expr:\s*(?P<expr>"(?:[^"\\]|\\.)*"),\s*time:\s*(?P<time>[^,\s]+),', re.M
)
_GOT_RE = re.compile(r"^\s*got:\s?(?P<got>.*)", re.M | re.S)
_SAMPLE_VALUE_RE = re.compile(r"}\s*(?P<value>[-+]?[0-9.]+(?:[eE][-+]?\d+)?|NaN|[+-]?Inf)")


def _seconds(text: str) -> float | None:
    try:
        return parse_duration(text).total_seconds()
    except ValueError:
        return None


def _short_number(text: str) -> str:
    try:
        f = float(text)
    except ValueError:
        return text
    return str(int(f)) if f == int(f) and abs(f) < 1e15 else f"{f:.4g}"


def summarise_got(kind: str, got: str) -> str:
    """What promtool got, in a few words: ``no alerts``, ``firing ×2``, ``nothing``, ``5``."""
    got = got.strip()
    if kind == "alert":
        n = got.count("Labels:{")
        if not n:
            return "no alerts"
        return "firing" + (f" ×{n}" if n > 1 else "")
    if got in ("nil", "", "[]", "{}"):
        return "nothing"
    values = _SAMPLE_VALUE_RE.findall(got)
    if len(values) == 1:
        return _short_number(values[0])
    if values:
        return f"{len(values)} samples"
    return " ".join(got.split())[:40]


@dataclass
class GroupResult:
    """promtool's verdict on one test group."""

    ran: bool = True
    # (kind, alertname or expr, eval seconds) -> summary of what promtool got
    failed: dict[tuple[str, str, float], str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)  # failures that name no check

    @property
    def passed(self) -> bool:
        return self.ran and not self.failed and not self.errors

    def verdict(self, kind: str, key: str, seconds: float) -> tuple[str, str | None]:
        """``("fail", got)`` or ``("pass", None)`` for one check."""
        hit = self.failed.get((kind, key.strip(), seconds))
        return ("fail", hit) if hit is not None else ("pass", None)


def parse_failure(text: str) -> tuple[str, str, float, str] | None:
    """``(kind, key, eval seconds, got summary)`` for one ``<failure>``, or ``None``."""
    got_m = _GOT_RE.search(text)
    got = got_m.group("got") if got_m else ""
    m = _ALERT_RE.search(text)
    if m:
        seconds = _seconds(m.group("time"))
        if seconds is not None:
            return "alert", m.group("name").strip(), seconds, summarise_got("alert", got)
    m = _EXPR_RE.search(text)
    if m:
        seconds = _seconds(m.group("time"))
        try:
            expr = json.loads(m.group("expr"))  # Go's %q quoting is JSON for these
        except json.JSONDecodeError:
            expr = m.group("expr")[1:-1]
        if seconds is not None:
            return "expr", expr.strip(), seconds, summarise_got("expr", got)
    return None


def parse_junit(xml_text: str) -> dict[str, dict[str, GroupResult]]:
    """Results by test file (as promtool named it) and group name."""
    root = ET.fromstring(xml_text)
    out: dict[str, dict[str, GroupResult]] = {}
    for suite in root.iter("testsuite"):
        groups = out.setdefault(suite.get("name", ""), {})
        for case in suite.iter("testcase"):
            result = GroupResult()
            for failure in [*case.iter("failure"), *case.iter("error")]:
                text = failure.text or failure.get("message") or ""
                parsed = parse_failure(text)
                if parsed:
                    kind, key, seconds, got = parsed
                    result.failed[(kind, key, seconds)] = got
                else:
                    result.errors.append(" ".join(text.split()))
            if case.find("skipped") is not None:
                result.ran = False
            groups[case.get("name", "")] = result
    return out


def group_key(name: str, index: int) -> str:
    """The name promtool reports for a group: its name, or ``unnamed#<index>``."""
    return name or f"unnamed#{index}"


@dataclass
class FileResult:
    groups: dict[str, GroupResult] = field(default_factory=dict)
    error: str | None = None  # promtool could not run or report on the file

    def for_group(self, name: str, index: int) -> GroupResult | None:
        return self.groups.get(group_key(name, index))


def run_promtool(promtool: str, test_file: str, cwd: str | None = None) -> FileResult:
    """Run ``promtool test rules --junit`` on one file (paths relative to ``cwd``)."""
    fd, junit = tempfile.mkstemp(suffix=".xml")
    os.close(fd)
    try:
        proc = subprocess.run(
            [promtool, "test", "rules", f"--junit={junit}", test_file],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=300,
        )
        with open(junit, encoding="utf-8") as f:
            xml_text = f.read()
    except (OSError, subprocess.SubprocessError) as e:
        return FileResult(error=f"could not run promtool: {e}")
    finally:
        try:
            os.unlink(junit)
        except OSError:
            pass
    if not xml_text.strip():
        message = " ".join((proc.stdout + proc.stderr).split())[-400:]
        return FileResult(error=f"promtool reported nothing (exit {proc.returncode}): {message}")
    try:
        suites = parse_junit(xml_text)
    except ET.ParseError as e:
        return FileResult(error=f"could not read promtool's JUnit output: {e}")
    groups: dict[str, GroupResult] = {}
    for found in suites.values():
        groups.update(found)
    return FileResult(groups=groups)
