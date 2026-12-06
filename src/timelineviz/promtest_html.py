"""
Promtest diagrams as one self-contained, zoomable HTML page.

The page embeds each test group as JSON (:func:`~timelineviz.promtest_timeline.promtest_model`)
and the JavaScript ``<PromtestTimeline>`` viewer from the npm package, React
included, so it opens offline from a file. Drag across a chart to zoom into
that span: it is laid out again at full width, with breaks recomputed.
Double-click or press "Reset zoom" to zoom out.

The viewer is built from ``js/`` with ``npm run build:python``.
"""

from __future__ import annotations

import html
import json
from importlib import resources

from timelineviz.promtest import PromTestGroup
from timelineviz.promtest_timeline import promtest_model

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  body {{ margin: 0; padding: 24px 28px 40px; background: #ffffff; color: #1f1f1d;
         font: 14px/1.4 system-ui, -apple-system, "Segoe UI", sans-serif; }}
  main {{ max-width: 1400px; margin: 0 auto; }}
  .tlv-group {{ margin: 0 0 40px; }}
  .tlv-hint {{ color: #6b6a66; font-size: 12px; margin: 0 0 20px; }}
</style>
</head>
<body>
<main>
<p class="tlv-hint">Drag across a chart to zoom in; double-click or press Reset zoom to zoom out.
Hover a check for details.</p>
<div id="tlv-promtest"></div>
</main>
<script type="application/json" id="tlv-promtest-data">{data}</script>
<script>{script}</script>
</body>
</html>
"""


def viewer_script() -> str:
    """The bundled viewer (``static/promtest.js``)."""
    return resources.files("timelineviz").joinpath("static/promtest.js").read_text("utf-8")


def _script_safe(text: str) -> str:
    # Inside <script>, "</" could close the element early; "<!--" opens a comment.
    return text.replace("</", "<\\/").replace("<!--", "<\\!--")


def promtest_html(
    groups: list[PromTestGroup],
    *,
    promtool_result=None,
    break_gap_minutes: float | None = None,
    title: str | None = None,
) -> str:
    """One HTML page drawing every group, zoomable.

    Parameters are as for :func:`~timelineviz.promtest_timeline.plot_promtest_timeline`;
    ``title`` names the page and, with one group, the chart.
    """
    models = [
        promtest_model(
            group,
            index=k,
            promtool_result=promtool_result,
            break_gap_minutes=break_gap_minutes,
            title=title if len(groups) == 1 else None,
        )
        for k, group in enumerate(groups)
    ]
    page_title = title or (models[0]["title"] if len(models) == 1 else "promtool tests")
    data = json.dumps(models, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return PAGE.format(
        title=html.escape(page_title),
        data=_script_safe(data),
        script=_script_safe(viewer_script()),
    )


def write_promtest_html(groups: list[PromTestGroup], path: str, **kwargs) -> str:
    """Write :func:`promtest_html` to ``path`` and return the path."""
    with open(path, "w", encoding="utf-8") as f:
        f.write(promtest_html(groups, **kwargs))
    return path
