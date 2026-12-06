"""
Diagrams of the promtool tests a change touches, as a Markdown report.

Used by the ``promtest-action`` GitHub Action to comment on pull requests, and
runnable locally::

    python -m timelineviz.promtest_report --base origin/main --head HEAD --out diagrams

It lists the YAML files that changed between two git revisions, keeps the ones
that are promtool unit tests (a ``tests:`` list whose entries have
``input_series``, ``promql_expr_test`` or ``alert_rule_test``), renders the head
version of each test group and, for modified files, the base version too, and
writes ``report.md`` beside the images. Image links come from ``--url-template``
(``{name}`` is replaced by the image file name), so the report works wherever
the images end up.
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

MARKER = "<!-- timelineviz:promtest-diagrams -->"
TEST_KEYS = ("input_series", "promql_expr_test", "alert_rule_test")
YAML_GLOBS = ("*.yml", "*.yaml")
MAX_FILES = 20


@dataclass
class GroupImage:
    name: str
    file: str  # image file name, relative to the output directory


@dataclass
class FileReport:
    path: str
    status: str  # "added" | "modified" | "removed"
    head: list[GroupImage] = field(default_factory=list)
    base: list[GroupImage] = field(default_factory=list)
    error: str | None = None


def is_promtest_yaml(text: str | None) -> bool:
    """True if ``text`` parses as a promtool unit-test file."""
    if not text:
        return False
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError:
        return False
    tests = doc.get("tests") if isinstance(doc, dict) else None
    return isinstance(tests, list) and any(
        isinstance(t, dict) and any(k in t for k in TEST_KEYS) for t in tests
    )


def _slug(path: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", path).strip("-") or "file"


def render_groups(text: str, out_dir: Path, stem: str, fmt: str = "png") -> list[GroupImage]:
    """Render every test group in ``text``; one image per group."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from timelineviz.promtest import parse_promtest_string, plot_promtest

    images = []
    for k, group in enumerate(parse_promtest_string(text)):
        name = f"{stem}__{k}.{fmt}"
        results = plot_promtest([group], show_plot=False, output_file=str(out_dir / name), dpi=110)
        for fig, _ in results:
            plt.close(fig)
        images.append(GroupImage(group.name or f"group {k + 1}", name))
    return images


def build_reports(
    changes: list[tuple[str, str | None, str | None]],
    out_dir: Path,
    fmt: str = "png",
) -> list[FileReport]:
    """Render ``(path, base_text, head_text)`` changes that are promtool tests.

    A text is ``None`` where the file does not exist on that side. Files that
    are not promtool tests on either side are skipped.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    reports = []
    for path, base_text, head_text in changes:
        base_ok, head_ok = is_promtest_yaml(base_text), is_promtest_yaml(head_text)
        if not (base_ok or head_ok):
            continue
        if head_text is None:
            reports.append(FileReport(path, "removed"))
            continue
        report = FileReport(path, "modified" if base_text is not None else "added")
        slug = _slug(path)
        try:
            report.head = render_groups(head_text, out_dir, f"{slug}__head", fmt)
            if base_ok and base_text != head_text:
                report.base = render_groups(base_text, out_dir, f"{slug}__base", fmt)
        except Exception as e:  # a broken test file should not hide the others
            report.error = f"{type(e).__name__}: {e}"
        reports.append(report)
    return reports


def report_markdown(
    reports: list[FileReport],
    url_template: str,
    *,
    heading: str = "Promtest diagrams",
    footer: str = "",
    max_files: int = MAX_FILES,
) -> str:
    """The report as Markdown, led by :data:`MARKER` so a bot can find and update it."""
    url = lambda name: url_template.replace("{name}", name)  # noqa: E731
    lines = [MARKER, f"## {heading}", ""]
    if not reports:
        lines.append("No promtool test files changed.")
    else:
        n = len(reports)
        lines += [f"{n} promtool test file{'s' * (n != 1)} changed.", ""]
    for report in reports[:max_files]:
        lines += [f"### `{report.path}` ({report.status})", ""]
        if report.status == "removed":
            lines += ["The file was removed.", ""]
            continue
        if report.error:
            lines += ["Could not render this file:", "", "```", report.error, "```", ""]
            continue
        base_by_name = {g.name: g for g in report.base}
        for g in report.head:
            before = base_by_name.get(g.name)
            lines += [f"**{g.name}**", "", f"![{g.name}]({url(g.file)})", ""]
            if before:
                lines += [
                    "<details><summary>Before this change</summary>",
                    "",
                    f"![{g.name}, before]({url(before.file)})",
                    "",
                    "</details>",
                    "",
                ]
        dropped = [g.name for g in report.base if g.name not in {h.name for h in report.head}]
        if dropped:
            lines += ["Removed groups: " + ", ".join(f"`{d}`" for d in dropped), ""]
    if len(reports) > max_files:
        rest = ", ".join(f"`{r.path}`" for r in reports[max_files:])
        lines += [f"Not drawn here (more than {max_files} files): {rest}", ""]
    if footer:
        lines += ["", f"<sub>{footer}</sub>"]
    return "\n".join(lines).rstrip() + "\n"


# --- git -------------------------------------------------------------------


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], check=True, capture_output=True, text=True, encoding="utf-8"
    ).stdout


def _show(rev: str, path: str) -> str | None:
    try:
        return _git("show", f"{rev}:{path}")
    except subprocess.CalledProcessError:
        return None


def changed_yaml(base: str, head: str, patterns: list[str] | None = None) -> list[tuple]:
    """``(path, base_text, head_text)`` for YAML files changed from ``base`` to ``head``.

    ``base`` is compared through the merge base, as a pull request diff is.
    ``patterns`` (fnmatch globs on the repository path) narrow the files.
    """
    out = _git("diff", "--name-status", "-z", "--no-renames", f"{base}...{head}")
    fields = [f for f in out.split("\0") if f]
    merge_base = _git("merge-base", base, head).strip()
    changes = []
    for status, path in zip(fields[::2], fields[1::2]):
        if not any(fnmatch.fnmatch(Path(path).name, g) for g in YAML_GLOBS):
            continue
        if patterns and not any(fnmatch.fnmatch(path, p) for p in patterns):
            continue
        base_text = None if status.startswith("A") else _show(merge_base, path)
        head_text = None if status.startswith("D") else _show(head, path)
        changes.append((path, base_text, head_text))
    return changes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m timelineviz.promtest_report",
        description="Render the promtool tests changed between two git revisions.",
    )
    parser.add_argument("--base", required=True, help="Base revision (e.g. origin/main)")
    parser.add_argument("--head", default="HEAD", help="Head revision (default HEAD)")
    parser.add_argument(
        "--out", required=True, type=Path, help="Directory for images and report.md"
    )
    parser.add_argument(
        "--paths",
        default="",
        help="Newline- or comma-separated globs to narrow the files (default: every YAML file)",
    )
    parser.add_argument("--format", choices=("png", "svg"), default="png")
    parser.add_argument(
        "--url-template",
        default="{name}",
        help="Image link, with {name} for the file name (default: relative links)",
    )
    parser.add_argument("--heading", default="Promtest diagrams")
    parser.add_argument("--footer", default="")
    args = parser.parse_args(argv)

    patterns = [p.strip() for p in re.split(r"[\n,]", args.paths) if p.strip()]
    reports = build_reports(changed_yaml(args.base, args.head, patterns), args.out, args.format)
    md = report_markdown(reports, args.url_template, heading=args.heading, footer=args.footer)
    (args.out / "report.md").write_text(md, encoding="utf-8")
    images = sum(len(r.head) + len(r.base) for r in reports)
    print(f"{len(reports)} promtool test file(s), {images} image(s) in {args.out}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
