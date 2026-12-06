"""
A versioned JSON contract for timelines, so non-Python clients can use them.

Two documents:

**Events** (input), what any backend can produce::

    {"version": 1, "title": "Orders",
     "events": [{"time": "2025-03-03T09:12:04Z", "label": "Placed", "lane": "A-1001"}]}

``time`` is ISO 8601. A time without an offset is taken as UTC; a time with an
offset is converted to UTC. Times are kept to the millisecond. ``lane`` is
optional. A bare list of events is accepted too.

**Layout** (output), what :func:`layout_to_json` returns: the panels, lanes,
breaks and label boxes that :func:`timelineviz.layout.compute_layout` decided,
ready for any renderer (SVG in a browser, Java2D, ...). Sizes are points and
``x`` positions are milliseconds: since the Unix epoch for ``align="absolute"``,
or since the event's lane started for ``align="start"``. Vertical positions are
measured **down** from the top of the lane area, as in SVG.

Both documents carry ``"version": 1``. The ``conformance/`` folder at the
repository root holds input / expected-layout pairs that every implementation
of the layout (this one, the TypeScript port) must reproduce.
"""

from __future__ import annotations

import json
import os
from typing import Callable, Sequence

import pandas as pd

from timelineviz.layout import ABOVE, compute_layout
from timelineviz.model import Event, Timeline, default_lane_order

CONTRACT_VERSION = 1
ALIGN_MODES = ("absolute", "start")
MS_PER_DAY = 86_400_000
FIXED_CHAR_PT = 5.4  # deterministic measure used by the conformance cases


def _parse_time(value) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    if ts.tzinfo is not None:
        ts = ts.tz_convert("UTC").tz_localize(None)
    return ts.floor("ms")


def _epoch_ms(ts: pd.Timestamp) -> int:
    return int(ts.value // 1_000_000)


def _iso(ts: pd.Timestamp) -> str:
    text = ts.isoformat(timespec="milliseconds")
    if text.endswith(".000"):
        text = text[:-4]
    return text + "Z"


def timeline_from_json(data) -> Timeline:
    """Build a :class:`Timeline` from an events document.

    ``data`` may be a dict, a list of events, JSON text, or a path to a
    ``.json`` file.

    Raises
    ------
    ValueError
        For an unsupported version or an event without a parseable ``time``
        or a ``label``.
    """
    if isinstance(data, str):
        if os.path.isfile(data):
            with open(data, encoding="utf-8") as f:
                data = json.load(f)
        else:
            data = json.loads(data)
    if isinstance(data, list):
        data = {"events": data}
    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
        raise ValueError('events JSON must be an object with an "events" list, or a list')
    version = data.get("version", CONTRACT_VERSION)
    if version != CONTRACT_VERSION:
        raise ValueError(f"unsupported events JSON version {version!r}")

    events = []
    for i, item in enumerate(data["events"], start=1):
        if not isinstance(item, dict) or "label" not in item or "time" not in item:
            raise ValueError(f'event {i} needs a "time" and a "label"')
        try:
            ts = _parse_time(item["time"])
        except (ValueError, TypeError) as e:
            raise ValueError(f"event {i}: cannot parse time {item['time']!r}") from e
        lane = item.get("lane")
        events.append(Event(ts, str(item["label"]), None if lane is None else str(lane)))
    return Timeline(events, title=data.get("title"))


def timeline_to_json(timeline: Timeline) -> dict:
    """The events document for a timeline (the inverse of :func:`timeline_from_json`)."""
    events = []
    for e in timeline.events:
        item = {"time": _iso(_parse_time(e.time)), "label": e.label}
        if e.lane is not None:
            item["lane"] = e.lane
        events.append(item)
    doc = {"version": CONTRACT_VERSION}
    if timeline.title:
        doc["title"] = timeline.title
    doc["events"] = events
    return doc


def fixed_measure(char_width_pt: float = FIXED_CHAR_PT) -> Callable[[str], float]:
    """A font-free measure: every character is ``char_width_pt`` wide.

    Used by the conformance cases so every implementation sizes boxes alike.
    """
    return lambda line: len(line) * char_width_pt


def _r(value: float, places: int = 3) -> float:
    out = round(float(value), places)
    return 0.0 if out == 0 else out  # no "-0.0" in the JSON


def layout_to_json(
    timeline: Timeline,
    *,
    align: str = "absolute",
    threshold_days: float | None = None,
    lane_order=None,
    fig_width_in: float = 15.0,
    gutter_in: float = 0.0,
    varying_height: bool = False,
    measure: Callable[[str], float] | None = None,
    anchors_ms: Sequence[float] | None = None,
) -> dict:
    """Lay out a timeline and return the layout document.

    Parameters
    ----------
    timeline : Timeline
        Events; ``Event.lane`` picks the lane (``None`` = one unnamed lane).
    align : {'absolute', 'start'}
        Shared clock, or time since each lane's first event.
    threshold_days : float, optional
        Gaps longer than this split the timeline into panels. ``None``: no breaks.
    lane_order : list, optional
        Lanes top to bottom. Defaults to severity order for log levels, else
        first appearance.
    fig_width_in : float
        Total width, including ``gutter_in``. Output sizes are in points
        (72 per inch).
    gutter_in : float
        Left margin reserved for lane names.
    varying_height : bool
        Stagger labels across several tracks.
    measure : callable, optional
        ``measure(line) -> width in points``. Defaults to matplotlib's text
        metrics; :func:`fixed_measure` gives font-independent results.
    anchors_ms : sequence of float, optional
        Positions in the layout's x units (epoch ms, or ms since lane start
        with ``align='start'``) that must stay visible without a label, e.g.
        where a plotted value changes. They take part in breaks and panel
        ranges.

    Box sizes come from each event's ``label`` (newlines make extra lines).
    """
    if align not in ALIGN_MODES:
        raise ValueError(f"align must be one of {ALIGN_MODES}, not {align!r}")
    if not timeline.events and not anchors_ms:
        raise ValueError("timeline has no events (or anchors)")
    if measure is None:
        from timelineviz.render_mpl import measure_text_pt

        measure = measure_text_pt

    order = list(lane_order) if lane_order is not None else default_lane_order(timeline.lanes)
    ms = [_epoch_ms(_parse_time(e.time)) for e in timeline.events]
    if align == "start":
        start: dict = {}
        for lane, t in zip(timeline.lanes, ms):
            start[lane] = min(start.get(lane, t), t)
        ms = [t - start[lane] for lane, t in zip(timeline.lanes, ms)]
    days = [t / MS_PER_DAY for t in ms]

    layout = compute_layout(
        days,
        timeline.labels,
        threshold_days=float("inf") if threshold_days is None else threshold_days,
        measure=measure,
        fig_width_in=fig_width_in,
        varying_height=varying_height,
        lanes=timeline.lanes,
        lane_order=order,
        gutter_in=gutter_in,
        anchors=None if anchors_ms is None else [t / MS_PER_DAY for t in anchors_ms],
    )
    total = layout.total_height_pt

    return {
        "version": CONTRACT_VERSION,
        "title": timeline.title,
        "align": align,
        "units": {"x": "ms", "size": "pt"},
        "width_pt": _r(fig_width_in * 72),
        "gutter_pt": _r(gutter_in * 72),
        "height_pt": _r(total),
        "threshold_ms": None if threshold_days is None else _r(threshold_days * MS_PER_DAY),
        "lanes": [
            {
                "name": lane.name,
                "top_pt": _r(total - lane.baseline_pt - lane.above_pt),
                "baseline_pt": _r(total - lane.baseline_pt),
                "above_pt": _r(lane.above_pt),
                "below_pt": _r(lane.below_pt),
            }
            for lane in layout.lanes
        ],
        "panels": [
            {
                "x_lo": _r(p.x_lo * MS_PER_DAY),
                "x_hi": _r(p.x_hi * MS_PER_DAY),
                "left_pt": _r(p.left_in * 72),
                "width_pt": _r(p.width_in * 72),
                "events": sorted(p.indices),
            }
            for p in layout.panels
        ],
        "breaks": [
            {"after_panel": i, "gap_ms": _r(gap * MS_PER_DAY)} for i, gap in enumerate(layout.gaps)
        ],
        "events": [
            {
                "index": i,
                "time": _iso(_parse_time(e.time)),
                "label": e.label,
                "lane": e.lane,
                "x": ms[i],
            }
            for i, e in enumerate(timeline.events)
        ],
        "labels": [
            {
                "event": p.index,
                "lane": p.lane,
                "side": "above" if p.side == ABOVE else "below",
                "level": p.level,
                "box_lo": _r(p.box_lo * MS_PER_DAY),
                "box_hi": _r(p.box_hi * MS_PER_DAY),
                "offset_pt": _r(abs(p.y)),
                "width_pt": _r(p.width_pt),
                "height_pt": _r(p.height_pt),
                "fallback": p.fallback,
            }
            for p in sorted(layout.labels, key=lambda p: p.index)
        ],
    }


def to_layout_json(timeline: Timeline, **kwargs) -> str:
    """:func:`layout_to_json` as indented JSON text."""
    return json.dumps(layout_to_json(timeline, **kwargs), indent=2, ensure_ascii=False) + "\n"


__all__ = [
    "CONTRACT_VERSION",
    "fixed_measure",
    "layout_to_json",
    "timeline_from_json",
    "timeline_to_json",
    "to_layout_json",
]
