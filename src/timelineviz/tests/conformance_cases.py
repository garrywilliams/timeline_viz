"""
Conformance cases for the timeline layout contract.

Each case is an events document, layout options and the layout that
:func:`timelineviz.contract.layout_to_json` produces for them with the
font-free :func:`~timelineviz.contract.fixed_measure`. Every implementation of
the layout (the TypeScript port in ``js/``) must reproduce the expected
layouts. Regenerate the files with ``make conformance`` after an intended
layout change; ``test_contract.py`` fails while they are stale.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import pandas as pd

from timelineviz.contract import (
    FIXED_CHAR_PT,
    MS_PER_DAY,
    fixed_measure,
    layout_to_json,
    timeline_from_json,
    timeline_to_json,
)
from timelineviz.model import Event, Timeline, timeline_from_wide_entities

ROOT = Path(__file__).resolve().parents[3]
CASES_DIR = ROOT / "conformance" / "cases"

APP_LOG = [
    ("2026-04-03 09:00:01.103", "INFO", "Boot sequence started for deployment blue"),
    ("2026-04-03 09:00:03.410", "INFO", "Cache primed with 128 configuration objects"),
    ("2026-04-03 09:00:05.822", "WARN", "Inbound queue depth crossed soft limit"),
    ("2026-04-03 09:00:08.117", "ERROR", "Failed to publish invoice.created event"),
    ("2026-04-03 09:00:14.992", "INFO", "Replay worker drained backlog after retry"),
    ("2026-04-03 09:00:27.661", "WARN", "Cache miss rate exceeded warmup budget"),
    ("2026-04-03 09:00:31.004", "INFO", "Cache warmup completed"),
    ("2026-04-03 13:42:02.415", "INFO", "Scheduled reporting window started"),
    ("2026-04-03 13:42:18.927", "WARN", "Report generation slowed by warehouse contention"),
    ("2026-04-03 13:42:44.183", "FATAL", "Revenue summary export aborted by upstream timeout"),
    ("2026-04-03 13:43:09.220", "INFO", "Retry pipeline activated with reduced batch size"),
    ("2026-04-03 13:43:38.007", "INFO", "Export completed after fallback path"),
]


def _events(timeline: Timeline) -> dict:
    return timeline_to_json(timeline)


def _dense(seed: int) -> Timeline:
    """Crowded, irregular events in two lanes: exercises every packing rule."""
    rng = random.Random(seed)
    start = pd.Timestamp("2025-01-01 08:00:00")
    words = ["cache", "retry", "deploy", "timeout", "queue", "db", "auth", "export", "sync"]
    events = []
    for _ in range(36):
        t = start + pd.Timedelta(milliseconds=rng.randrange(0, 3 * 3_600_000))
        label = " ".join(rng.choice(words) for _ in range(rng.randint(1, 4)))
        events.append(Event(t, label, rng.choice(["api", "worker"])))
    return Timeline(events, title=f"Dense, seed {seed}")


def case_inputs() -> list[dict]:
    """Case name, description, events document and options (all plain JSON)."""
    orders = timeline_from_wide_entities(
        str(ROOT / "examples" / "order_fulfilment.csv"), id_column="order_id", title="Orders"
    )
    app = Timeline(
        [Event(pd.Timestamp(t), msg, level) for t, level, msg in APP_LOG],
        title="Application log by level",
    )
    incident = pd.read_csv(ROOT / "examples" / "incident_log.csv")
    incident_tl = Timeline(
        [Event(pd.Timestamp(r.ts), r.message) for r in incident.itertuples()],
        title="Incident log",
    )
    multiline = Timeline(
        [
            Event(pd.Timestamp("2024-05-01 09:00"), "Kick-off\nall hands"),
            Event(pd.Timestamp("2024-05-01 09:20"), "Design review"),
            Event(pd.Timestamp("2024-05-01 09:25"), "Sign-off\nby\nsteering group"),
            Event(pd.Timestamp("2024-05-03 16:00"), "Launch"),
        ],
        title="Multi-line labels",
    )
    single = Timeline([Event(pd.Timestamp("2024-02-29T12:00:00"), "Only event")])
    # A record received months before a burst of events seconds apart, drawn at
    # phone width: the burst's labels are wider than their panel.
    burst = pd.Timestamp("2026-12-05T13:07:00")
    narrow = Timeline(
        [
            Event(pd.Timestamp("2026-10-03T16:00:00"), "Received", "Record"),
            Event(burst, "v1 from importer", "Record"),
            Event(burst + pd.Timedelta(seconds=38), "Check refused v1", "Check"),
            Event(burst + pd.Timedelta(seconds=40), "v2 edited by hand now", "Record"),
            Event(burst + pd.Timedelta(seconds=41), "Check accepted v2", "Check"),
        ],
        title="Narrow chart, wide labels",
    )

    # Two checks far apart; the anchors (where a plotted value changes) keep
    # 50m visible and add a panel at 29-31m that has no labelled event.
    t0 = pd.Timestamp("2024-01-01T00:00:00")
    checks = Timeline(
        [
            Event(t0 + pd.Timedelta(minutes=5), "check at 5m", "Checks"),
            Event(t0 + pd.Timedelta(minutes=52), "check at 52m", "Checks"),
            Event(t0 + pd.Timedelta(minutes=52), "alert fires", "Alerts"),
        ],
        title="Anchors without labels",
    )
    t0_ms = int(t0.tz_localize("UTC").value // 1_000_000)
    anchors = [t0_ms + m * 60_000 for m in (0, 29, 31, 50, 54)]

    def opts(**kw):
        base = {
            "align": "absolute",
            "threshold_ms": None,
            "width_pt": 1080,
            "gutter_pt": 0,
            "varying_height": False,
        }
        return {**base, **kw}

    return [
        {
            "name": "orders_start",
            "description": "Five orders, one lane each, aligned to each order's first event",
            "events": _events(orders),
            "options": opts(align="start", gutter_pt=58),
        },
        {
            "name": "orders_absolute_breaks",
            "description": "The same orders on a shared clock with one-day breaks",
            "events": _events(orders),
            "options": opts(threshold_ms=MS_PER_DAY, gutter_pt=58),
        },
        {
            "name": "app_log_levels",
            "description": "Log levels in severity order, with a 10-minute break",
            "events": _events(app),
            "options": opts(threshold_ms=600_000, gutter_pt=58),
        },
        {
            "name": "incident_single_lane",
            "description": "One unnamed lane with a 2-minute break",
            "events": _events(incident_tl),
            "options": opts(threshold_ms=120_000),
        },
        {
            "name": "incident_varying_height",
            "description": "The incident log with staggered label tracks",
            "events": _events(incident_tl),
            "options": opts(threshold_ms=120_000, varying_height=True, width_pt=720),
        },
        {
            "name": "dense_two_lanes",
            "description": "36 crowded events in two lanes at 10in wide",
            "events": _events(_dense(7)),
            "options": opts(width_pt=720, gutter_pt=50),
        },
        {
            "name": "dense_narrow_fallback",
            "description": "The dense case squeezed to 5in, forcing fallback placements",
            "events": _events(_dense(11)),
            "options": opts(width_pt=360, gutter_pt=50, threshold_ms=1_800_000),
        },
        {
            "name": "multiline_labels",
            "description": "Labels with newlines and a long gap",
            "events": _events(multiline),
            "options": opts(threshold_ms=MS_PER_DAY / 2),
        },
        {
            "name": "single_event",
            "description": "One event: the panel spans an hour either side",
            "events": _events(single),
            "options": opts(),
        },
        {
            "name": "narrow_wide_labels",
            "description": "Phone width: labels wider than their panel use the margins, not the space past the edge",
            "events": _events(narrow),
            "options": opts(width_pt=240, threshold_ms=12 * 3_600_000),
        },
        {
            "name": "narrow_too_wide_fallback",
            "description": "Narrower still: a label wider than its panel and margins is marked fallback",
            "events": _events(narrow),
            "options": opts(width_pt=240, gutter_pt=60, threshold_ms=12 * 3_600_000),
        },
        {
            "name": "anchors_unlabelled",
            "description": "Unlabelled anchors take part in breaks and panel ranges; one panel holds only an anchor",
            "events": _events(checks),
            "options": opts(width_pt=720, gutter_pt=50, threshold_ms=600_000, anchors_ms=anchors),
        },
        {
            "name": "gap_equals_threshold",
            "description": "A gap exactly equal to the threshold (6m to 16m, 10m; in days it rounds just past) "
            "never splits; a longer one does",
            "events": {
                "version": 1,
                "title": None,
                "events": [
                    {"time": "1970-01-01T00:06:00Z", "label": "a", "lane": None},
                    {"time": "1970-01-01T00:16:00Z", "label": "b", "lane": None},
                    {"time": "1970-01-01T00:26:01Z", "label": "c", "lane": None},
                ],
            },
            "options": opts(width_pt=720, threshold_ms=600_000),
        },
        {
            "name": "anchors_only",
            "description": "No events, only anchors (a test with series but no checks): panels, no lanes",
            "events": {"version": 1, "title": None, "events": []},
            "options": opts(
                width_pt=720, threshold_ms=600_000, anchors_ms=[0, 60_000, 1_800_000, 1_860_000]
            ),
        },
    ]


def expected_layout(case: dict) -> dict:
    o = case["options"]
    return layout_to_json(
        timeline_from_json(case["events"]),
        align=o["align"],
        threshold_days=None if o["threshold_ms"] is None else o["threshold_ms"] / MS_PER_DAY,
        fig_width_in=o["width_pt"] / 72,
        gutter_in=o["gutter_pt"] / 72,
        varying_height=o["varying_height"],
        measure=fixed_measure(),
        anchors_ms=o.get("anchors_ms"),
    )


def build_cases() -> dict[str, dict]:
    out = {}
    for case in case_inputs():
        out[case["name"]] = {
            "name": case["name"],
            "description": case["description"],
            "measure": {"kind": "fixed", "char_width_pt": FIXED_CHAR_PT},
            "events": case["events"],
            "options": case["options"],
            "expected": expected_layout(case),
        }
    return out


def dump(case: dict) -> str:
    return json.dumps(case, indent=1, ensure_ascii=False) + "\n"


def write(directory: Path = CASES_DIR) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, case in build_cases().items():
        path = directory / f"{name}.json"
        path.write_text(dump(case), encoding="utf-8")
        paths.append(path)
    return paths


if __name__ == "__main__":  # pragma: no cover
    for p in write(Path(sys.argv[1]) if len(sys.argv) > 1 else CASES_DIR):
        print(f"wrote {p.relative_to(ROOT)}")
