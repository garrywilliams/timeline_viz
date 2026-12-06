"""
Command-line interface for the timeline visualization library.

This module provides a command-line tool for generating timeline visualizations
from CSV files without writing Python code.
"""

import argparse
import io
import json
import os
import re
import sys

import pandas as pd

from timelineviz.contract import timeline_from_json, to_layout_json
from timelineviz.facts import fill_brief, to_facts
from timelineviz.model import timeline_from_event_log, timeline_from_wide_entities
from timelineviz.promtest import parse_promtest_file, parse_promtest_string, plot_promtest
from timelineviz.render_mermaid import to_mermaid, write_mermaid
from timelineviz.render_mpl import render_swimlanes, render_timeline
from timelineviz.timeline import (
    plot_event_log_timeline,
    plot_multiple_timelines,
)
from timelineviz.utils import detect_timestamp_columns, resolve_color_scheme

TEXT_FORMATS = ("mmd", "facts", "facts-json", "layout-json")


def parse_args(args=None):
    """Parse command line arguments.

    Parameters:
    -----------
    args : list, optional
        Command line arguments. If None, uses sys.argv[1:]
    """
    parser = argparse.ArgumentParser(
        description="Generate timeline visualizations from CSV data",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Example usage:
  # Generate timelines using auto-detected timestamp columns:
  timelineviz data.csv --output-dir timelines --detect-timestamps
  
  # Specify timestamp columns:
  timelineviz data.csv --timestamp-columns created_at updated_at completed_at
  
  # Set entity identifier column and name:
  timelineviz patients.csv --id-column patient_id --entity-name Patient
  
  # Use custom color scheme:
  timelineviz orders.csv --colors '{"line":"#336699","point_face":"#FFCC00"}'
  
  # Set custom label mappings:
  timelineviz events.csv --label-mappings '{"created_at":"Creation Date","completed_at":"Completion"}'
  
  # Process a specific number of entities:
  timelineviz large_data.csv --max-entities 5

  # Long-format log: one timestamp column, many rows (filter by level/type):
  timelineviz incident.csv --event-log --log-time-column ts \\
    --log-label-column message --log-filter-column level \\
    --log-include ERROR WARN --output-dir out

  # Raw timestamped logs from stdin:
  kubectl logs deploy/my-app --timestamps \\
    | timelineviz --event-log --raw-log-format auto --log-include ERROR WARN

  # Swimlanes: one lane per log level (raw logs default to the level column):
  timelineviz app.log --event-log --raw-log-format auto --swimlanes -o out

  # Swimlanes: one lane per entity, each aligned to its own first event:
  timelineviz orders.csv --id-column order_id --swimlanes -o out

  # Mermaid (renders in GitHub/GitLab markdown); printed to stdout without -o:
  timelineviz app.log --event-log --raw-log-format auto --swimlanes --format mmd

  # Events JSON from any backend, rendered or laid out for a web client:
  timelineviz events.json --input-format json --swimlanes -o out
  timelineviz events.json --input-format json --format layout-json

  # Exact facts (Markdown) for a write-up or an image-model brief:
  timelineviz orders.csv --id-column order_id --swimlanes --format facts
  timelineviz orders.csv --id-column order_id --swimlanes --format facts \\
    --brief-template docs/brief-template.md > brief.md
""",
    )

    parser.add_argument(
        "csv_file",
        nargs="?",
        help="CSV/YAML file containing timeline data; omit or use '-' to read from stdin",
    )

    parser.add_argument(
        "--timestamp-columns", "-t", nargs="+", help="Column names containing timestamps"
    )

    parser.add_argument(
        "--detect-timestamps",
        "-d",
        action="store_true",
        help="Automatically detect timestamp columns",
    )

    parser.add_argument("--id-column", "-i", help="Column name for entity identifier")

    parser.add_argument(
        "--entity-name",
        "-e",
        default="Entity",
        help="Name to use for entities in titles (e.g., Patient, Order, User)",
    )

    parser.add_argument("--output-dir", "-o", help="Directory to save timeline images")

    parser.add_argument(
        "--max-entities", "-m", type=int, help="Maximum number of entities to process"
    )

    parser.add_argument(
        "--threshold-days",
        "-T",
        type=float,
        default=None,
        help="Number of days gap to consider as a break in timeline (default: 1; "
        "start-aligned swimlanes have no breaks unless this is given)",
    )

    parser.add_argument(
        "--figsize",
        default=None,
        metavar="W[,H]",
        help="Figure size in inches. Default: 15in wide, height sized to fit the labels. "
        "Give 'W' to fix only the width or 'W,H' to fix both",
    )

    parser.add_argument(
        "--format",
        dest="output_format",
        choices=("png", "svg", "pdf", "html", *TEXT_FORMATS),
        default="png",
        help="Output format (default: png). 'html' (with --promtest): one self-contained page "
        "with zoomable charts. Text formats and html are printed to stdout when "
        "--output-dir is not given, and need --event-log or --swimlanes: 'mmd' Mermaid "
        "source, 'facts' exact facts as Markdown, 'facts-json' the same as JSON, 'layout-json' "
        "the computed layout (panels, lanes, label boxes) for any renderer",
    )
    parser.add_argument(
        "--input-format",
        choices=("csv", "json"),
        default="csv",
        help="'json': read a timelineviz events document "
        '({"events": [{"time", "label", "lane"}]}) instead of CSV',
    )
    parser.add_argument(
        "--brief-template",
        metavar="FILE",
        help="With --format facts: fill this template's {{facts}} (and {{title}}) "
        "placeholders and output the result, e.g. a brief for an image model",
    )

    parser.add_argument(
        "--swimlanes",
        action="store_true",
        help="Draw one lane per log level (--event-log, see --lane-column) or per entity "
        "(wide CSV) in a single chart",
    )
    parser.add_argument(
        "--lane-column",
        metavar="COL",
        help="With --event-log: column naming each event's lane (default: --log-filter-column, "
        "which raw logs set to 'level'). Implies --swimlanes",
    )
    parser.add_argument(
        "--align",
        choices=("auto", "absolute", "start"),
        default="auto",
        help="Swimlane time axis: 'absolute' clock time, or 'start' = time since each lane's "
        "first event. Default: absolute for logs, start for entities",
    )
    parser.add_argument(
        "--mermaid-style",
        choices=("sequence", "gantt"),
        default="sequence",
        help="With --format mmd: 'sequence' (ordered notes per lane) or 'gantt' "
        "(milestones on a time axis; absolute alignment only)",
    )

    parser.add_argument("--point-size", type=int, default=10, help="Size of the event points")

    parser.add_argument(
        "--varying-height",
        action="store_true",
        help="Stagger non-promtest event labels at varying heights above/below the timeline",
    )

    parser.add_argument("--colors", "-c", help="JSON string with custom color scheme")

    parser.add_argument("--label-mappings", "-l", help="JSON string with custom label mappings")

    parser.add_argument(
        "--remove-suffixes", "-r", nargs="+", help="Suffixes to remove when creating labels"
    )

    parser.add_argument(
        "--no-show", action="store_true", help="Don't display plots (only save to files)"
    )

    parser.add_argument("--dpi", type=int, default=150, help="Resolution for saved images")

    parser.add_argument(
        "--promtest",
        action="store_true",
        help="Treat input as a promtool unit-test YAML file and visualise series/alerts",
    )
    parser.add_argument(
        "--promtest-break-gap",
        dest="promtest_break_gap_minutes",
        type=float,
        default=None,
        metavar="MINUTES",
        help=(
            "With --promtest: fold gaps longer than this many minutes (where no series changes "
            "and nothing is checked) into labelled breaks. Default: ten intervals with the "
            "timeline style, none with classic. 'inf' keeps one continuous axis"
        ),
    )
    parser.add_argument(
        "--promtest-style",
        choices=("timeline", "classic"),
        default="timeline",
        help=(
            "With --promtest: 'timeline' (default) draws series strips over collision-free check "
            "lanes; 'classic' is the original renderer"
        ),
    )
    parser.add_argument(
        "--promtool",
        metavar="PATH",
        help=(
            "With --promtest (timeline style, a file not stdin): run 'PATH test rules' on the "
            "file and mark each check passed or failed"
        ),
    )
    parser.add_argument(
        "--promtest-label-layout",
        choices=("readable", "legacy", "compact"),
        default="readable",
        help="With --promtest --promtest-style classic: how to place labels (default: readable)",
    )

    parser.add_argument(
        "--event-log",
        action="store_true",
        help="Long-format mode: one timestamp column across many rows (see --log-*)",
    )
    parser.add_argument(
        "--log-time-column", metavar="COL", help="Timestamp column (required with --event-log)"
    )
    parser.add_argument(
        "--log-label-column", metavar="COL", help="Column to use as the text label for each event"
    )
    parser.add_argument(
        "--log-filter-column",
        metavar="COL",
        help="Column for --log-include / --log-exclude (e.g. level, event_type)",
    )
    parser.add_argument(
        "--log-include",
        nargs="+",
        metavar="VALUE",
        help="Keep only rows where the filter column equals one of these values",
    )
    parser.add_argument(
        "--log-exclude",
        nargs="+",
        metavar="VALUE",
        help="Drop rows where the filter column equals one of these values",
    )
    parser.add_argument(
        "--raw-log-format",
        nargs="?",
        const="auto",
        choices=("auto", "timestamped", "kubectl"),
        help="With --event-log: parse plain-text logs instead of CSV input (default: auto)",
    )

    # Parse the arguments
    args = parser.parse_args(args)

    try:
        _parse_figsize_arg(args.figsize)
    except ValueError:
        parser.error("Figure size must be 'width' or 'width,height' in inches")

    # Convert JSON strings to dicts
    if args.colors:
        try:
            args.colors = json.loads(args.colors)
        except json.JSONDecodeError:
            parser.error("Invalid JSON format for --colors")

    if args.label_mappings:
        try:
            args.label_mappings = json.loads(args.label_mappings)
        except json.JSONDecodeError:
            parser.error("Invalid JSON format for --label-mappings")

    if args.event_log and args.promtest:
        parser.error("--event-log cannot be combined with --promtest")
    if args.raw_log_format and not args.event_log:
        parser.error("--raw-log-format requires --event-log")
    if args.promtool:
        if not args.promtest:
            parser.error("--promtool requires --promtest")
        if args.promtest_style != "timeline":
            parser.error("--promtool needs --promtest-style timeline")
        if args.csv_file in (None, "-"):
            parser.error("--promtool needs a test file, not stdin")
    if args.promtest_break_gap_minutes is not None:
        if not args.promtest:
            parser.error("--promtest-break-gap requires --promtest")
        if args.promtest_break_gap_minutes <= 0:
            parser.error("--promtest-break-gap must be positive")
    if args.raw_log_format:
        if args.log_time_column is None:
            args.log_time_column = "ts"
        if args.log_label_column is None:
            args.log_label_column = "message"
        if args.log_filter_column is None:
            args.log_filter_column = "level"
    if args.event_log and not args.log_time_column:
        parser.error("--event-log requires --log-time-column")

    args.threshold_explicit = args.threshold_days is not None
    if args.threshold_days is None:
        args.threshold_days = 1.0

    if args.lane_column:
        if not args.event_log:
            parser.error("--lane-column requires --event-log")
        args.swimlanes = True
    if args.promtest and (args.swimlanes or args.output_format in TEXT_FORMATS):
        parser.error(
            f"--swimlanes and --format {args.output_format} are not available with --promtest"
        )
    if args.swimlanes and args.event_log and not args.lane_column:
        if not args.log_filter_column:
            parser.error("--swimlanes with --event-log needs --lane-column")
        args.lane_column = args.log_filter_column
    if args.input_format == "json" and (args.event_log or args.promtest):
        parser.error("--input-format json cannot be combined with --event-log or --promtest")
    if args.output_format == "html":
        if not args.promtest:
            parser.error("--format html requires --promtest")
        if args.promtest_style != "timeline":
            parser.error("--format html needs --promtest-style timeline")
    if args.output_format in TEXT_FORMATS and not (
        args.event_log or args.swimlanes or args.input_format == "json"
    ):
        parser.error(f"--format {args.output_format} requires --event-log or --swimlanes")
    if args.brief_template and args.output_format != "facts":
        parser.error("--brief-template requires --format facts")

    return args


def main(args=None):
    """Main entry point for the CLI tool.

    Parameters:
    -----------
    args : list, optional
        Command line arguments. If None, uses sys.argv[1:]
    """
    if args is None:
        args = sys.argv[1:]

    args = parse_args(args)

    # --- Events JSON (the timelineviz contract) ---
    if getattr(args, "input_format", "csv") == "json":
        return _run_json_input(args)

    # --- Event log (long-format) mode ---
    if args.event_log:
        return _run_event_log(args)

    # --- Promtest mode ---
    if args.promtest:
        return _run_promtest(args)

    # --- Wide CSV, one lane per entity ---
    if getattr(args, "swimlanes", False):
        return _run_entity_swimlanes(args)

    figsize, err = _figsize_from_args(args)
    if err:
        return err

    input_data = None

    color_scheme, err = _color_scheme_from_args(args)
    if err:
        return err

    # Validate label mappings if provided (wide CSV mode only)
    if args.label_mappings and not args.event_log:
        try:
            input_data = _load_csv_input(args.csv_file)
        except FileNotFoundError:
            print(f"Error: File '{args.csv_file}' not found", file=sys.stderr)
            return 1
        except ValueError as e:
            print(f"Error: {e}", file=sys.stderr)
            return 1

        df = input_data if isinstance(input_data, pd.DataFrame) else pd.read_csv(input_data)
        invalid_columns = [col for col in args.label_mappings if col not in df.columns]
        if invalid_columns:
            print(f"Error: Label mappings reference non-existent columns: {invalid_columns}")
            return 1

    # Check if either timestamp columns or detection are specified
    if not args.timestamp_columns and not args.detect_timestamps and not args.event_log:
        print(
            "Warning: No timestamp columns specified and auto-detection disabled.",
            "Will attempt to detect common timestamp column patterns anyway.",
            file=sys.stderr,
        )
        args.detect_timestamps = True

    # Generate the timelines
    try:
        if input_data is None:
            input_data = _load_csv_input(args.csv_file)

        processed = plot_multiple_timelines(
            data=input_data,
            timestamp_columns=args.timestamp_columns,
            id_column=args.id_column,
            detect_timestamps=args.detect_timestamps,
            output_dir=args.output_dir,
            max_entities=args.max_entities,
            threshold_days=args.threshold_days,
            figsize=figsize,
            point_size=args.point_size,
            color_scheme=color_scheme,
            show_plots=not args.no_show,
            dpi=args.dpi,
            label_mappings=args.label_mappings,
            remove_suffixes=args.remove_suffixes,
            entity_name=args.entity_name,
            varying_height=args.varying_height,
            output_format=getattr(args, "output_format", "png"),
        )

        if not processed:
            print(
                "No timelines were generated. Check your input data and parameters.",
                file=sys.stderr,
            )
            return 1

        print(f"Successfully processed {len(processed)} timelines.")
        return 0

    except Exception as e:
        print(f"Error generating timelines: {e}", file=sys.stderr)
        import traceback

        traceback.print_exc()
        return 1


def _parse_figsize_arg(value):
    """``None`` → None; ``"W"`` → ``(W, None)``; ``"W,H"`` → ``(W, H)``. Raises ValueError."""
    if value is None:
        return None
    parts = [float(p) for p in value.split(",")]
    if len(parts) == 1:
        return parts[0], None
    if len(parts) == 2:
        return parts[0], parts[1]
    raise ValueError("Figure size must be 'width' or 'width,height'")


def _figsize_from_args(args):
    """Resolve ``--figsize``. Returns ``(figsize, exit_code)``."""
    try:
        return _parse_figsize_arg(args.figsize), 0
    except ValueError as e:
        print(f"Error parsing figure size: {e}", file=sys.stderr)
        return None, 1


def _color_scheme_from_args(args):
    """Resolve ``--colors`` into a full scheme. Returns ``(scheme, exit_code)``."""
    if not args.colors:
        return None, 0
    if not isinstance(args.colors, dict):
        print("Error: --colors must be a JSON object", file=sys.stderr)
        return None, 1
    try:
        return resolve_color_scheme(args.colors), 0
    except ValueError as e:
        print(f"Error: Invalid color scheme: {e}", file=sys.stderr)
        return None, 1


def _uses_stdin(input_arg):
    """Return True when CLI input should be read from stdin."""
    return input_arg in (None, "-")


def _read_stdin_text():
    """Read piped stdin content with a friendly error for interactive use."""
    if getattr(sys.stdin, "isatty", lambda: False)():
        raise ValueError("No input file provided. Pass a file path or pipe data to stdin.")

    text = sys.stdin.read()
    if not text.strip():
        raise ValueError("No input data received on stdin.")
    return text


def _load_csv_input(input_arg):
    """Load CSV input from a path or stdin for CLI use."""
    if _uses_stdin(input_arg):
        try:
            return pd.read_csv(io.StringIO(_read_stdin_text()))
        except pd.errors.EmptyDataError as e:
            raise ValueError("No CSV data received on stdin.") from e

    if not os.path.isfile(input_arg):
        raise FileNotFoundError(input_arg)

    return input_arg


def _load_text_input(input_arg):
    """Load plain-text input from a path or stdin for CLI use."""
    if _uses_stdin(input_arg):
        return _read_stdin_text()

    if not os.path.isfile(input_arg):
        raise FileNotFoundError(input_arg)

    with open(input_arg, encoding="utf-8") as f:
        text = f.read()

    if not text.strip():
        raise ValueError(f"No input data found in '{input_arg}'.")
    return text


_RAW_TIMESTAMP_PREFIX_RE = re.compile(
    r"^(?P<ts>"
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?"
    r"(?:Z|[+-]\d{2}:?\d{2})?"
    r")(?P<rest>\s+.*)?$"
)
_LEVEL_PREFIX_RE = re.compile(
    r"^\s*(?:\[)?(?P<level>TRACE|DEBUG|INFO|WARN|WARNING|ERROR|CRITICAL|FATAL)(?:\])?"
    r"(?:\s*[:|,-]\s*|\s+)(?P<message>.*)$",
    re.IGNORECASE,
)


def _normalize_log_level(level):
    """Normalize parsed log levels for filtering."""
    normalized = level.strip().upper()
    if normalized == "WARNING":
        return "WARN"
    if normalized == "CRITICAL":
        return "FATAL"
    return normalized


def _parse_raw_timestamped_logs(text):
    """Parse common timestamp-first plain-text logs into a DataFrame."""
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue

        ts_match = _RAW_TIMESTAMP_PREFIX_RE.match(line)
        if not ts_match:
            continue

        rest = (ts_match.group("rest") or "").strip()
        level = ""
        message = rest

        level_match = _LEVEL_PREFIX_RE.match(rest)
        if level_match:
            level = _normalize_log_level(level_match.group("level"))
            message = level_match.group("message").strip()
        elif rest.startswith("|"):
            message = rest[1:].strip()

        rows.append(
            {
                "ts": ts_match.group("ts"),
                "level": level,
                "message": message,
            }
        )

    if not rows:
        raise ValueError("No timestamped log lines matched the expected timestamp-first format.")

    return pd.DataFrame(rows)


def _load_event_log_input(input_arg, raw_log_format=None):
    """Load event-log input from CSV or supported raw-log formats."""
    if raw_log_format is None:
        return _load_csv_input(input_arg)

    if raw_log_format in {"auto", "timestamped", "kubectl"}:
        text = _load_text_input(input_arg)
        return _parse_raw_timestamped_logs(text)

    raise ValueError(f"Unsupported raw log format: {raw_log_format}")


def _load_promtest_groups(input_arg):
    """Load promtest YAML from a path or stdin for CLI use."""
    if _uses_stdin(input_arg):
        return parse_promtest_string(_read_stdin_text())

    if not os.path.isfile(input_arg):
        raise FileNotFoundError(input_arg)

    return parse_promtest_file(input_arg)


def _run_event_log(args):
    """Handle --event-log mode."""
    figsize, err = _figsize_from_args(args)
    if err:
        return err

    color_scheme, err = _color_scheme_from_args(args)
    if err:
        return err

    if getattr(args, "swimlanes", False) or getattr(args, "output_format", "png") in TEXT_FORMATS:
        return _run_event_log_lanes(args, figsize, color_scheme)

    output_file = None
    if args.output_dir:
        os.makedirs(args.output_dir, exist_ok=True)
        ext = getattr(args, "output_format", "png")
        output_file = os.path.join(args.output_dir, f"event_log_timeline.{ext}")

    try:
        input_data = _load_event_log_input(args.csv_file, raw_log_format=args.raw_log_format)
        fig, _axs = plot_event_log_timeline(
            data=input_data,
            timestamp_column=args.log_time_column,
            label_column=args.log_label_column,
            filter_column=args.log_filter_column,
            include_values=args.log_include,
            exclude_values=args.log_exclude,
            threshold_days=args.threshold_days,
            figsize=figsize,
            point_size=args.point_size,
            color_scheme=color_scheme,
            show_plot=not args.no_show,
            dpi=args.dpi,
            output_file=output_file,
            varying_height=args.varying_height,
        )
    except FileNotFoundError:
        print(f"Error: File '{args.csv_file}' not found", file=sys.stderr)
        return 1
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Error generating event log timeline: {e}", file=sys.stderr)
        import traceback

        traceback.print_exc()
        return 1

    if fig is None:
        print("No event log timeline was generated. Check filters and timestamps.", file=sys.stderr)
        return 1

    # Save path is already printed by plot_event_log_timeline / _plot_sorted_events
    print("Successfully generated event log timeline.")
    return 0


def _run_event_log_lanes(args, figsize, color_scheme):
    """--event-log with --swimlanes and/or a text format (mmd, facts)."""
    lane_column = getattr(args, "lane_column", None) if getattr(args, "swimlanes", False) else None
    try:
        input_data = _load_event_log_input(args.csv_file, raw_log_format=args.raw_log_format)
        timeline = timeline_from_event_log(
            input_data,
            args.log_time_column,
            label_column=args.log_label_column,
            filter_column=args.log_filter_column,
            include_values=args.log_include,
            exclude_values=args.log_exclude,
            lane_column=lane_column,
            title=f"Event log by {lane_column}" if lane_column else "Event log",
        )
    except FileNotFoundError:
        print(f"Error: File '{args.csv_file}' not found", file=sys.stderr)
        return 1
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    stem = "event_log_swimlanes" if lane_column else "event_log_timeline"
    return _emit_lanes(timeline, args, figsize, color_scheme, stem, default_align="absolute")


def _run_json_input(args):
    """--input-format json: a timelineviz events document from a file or stdin."""
    figsize, err = _figsize_from_args(args)
    if err:
        return err
    color_scheme, err = _color_scheme_from_args(args)
    if err:
        return err
    try:
        text = _load_text_input(args.csv_file)
        timeline = timeline_from_json(text)
    except FileNotFoundError:
        print(f"Error: File '{args.csv_file}' not found", file=sys.stderr)
        return 1
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    if timeline.title is None:
        timeline.title = "Timeline"
    return _emit_lanes(timeline, args, figsize, color_scheme, "timeline", default_align="absolute")


def _run_entity_swimlanes(args):
    """Wide CSV with --swimlanes: one lane per entity."""
    figsize, err = _figsize_from_args(args)
    if err:
        return err
    color_scheme, err = _color_scheme_from_args(args)
    if err:
        return err
    try:
        df = _load_csv_input(args.csv_file)
        df = df if isinstance(df, pd.DataFrame) else pd.read_csv(df)
        columns = args.timestamp_columns or detect_timestamp_columns(df)
        if not columns:
            raise ValueError("No timestamp columns specified or detected")
        timeline = timeline_from_wide_entities(
            df,
            columns,
            args.id_column,
            max_entities=args.max_entities,
            label_mappings=args.label_mappings,
            remove_suffixes=args.remove_suffixes,
            title=f"{args.entity_name} swimlanes",
        )
    except FileNotFoundError:
        print(f"Error: File '{args.csv_file}' not found", file=sys.stderr)
        return 1
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    stem = f"{args.entity_name.lower()}_swimlanes"
    return _emit_lanes(timeline, args, figsize, color_scheme, stem, default_align="start")


def _emit_lanes(timeline, args, figsize, color_scheme, stem, *, default_align):
    """Render a lane timeline as an image or Mermaid, per --format / --align."""
    if not timeline.events:
        print("No events to plot. Check filters, columns and timestamps.", file=sys.stderr)
        return 1
    align = getattr(args, "align", "auto")
    align = default_align if align == "auto" else align
    threshold = args.threshold_days
    if align == "start" and not getattr(args, "threshold_explicit", False):
        threshold = None  # no breaks when every lane starts at 0, unless asked for
    fmt = getattr(args, "output_format", "png")
    lanes_wanted = getattr(args, "swimlanes", False)

    try:
        if fmt == "mmd":
            text = to_mermaid(
                timeline,
                style=getattr(args, "mermaid_style", "sequence"),
                align=align,
                threshold_days=threshold,
            )
            if args.output_dir:
                os.makedirs(args.output_dir, exist_ok=True)
                write_mermaid(text, os.path.join(args.output_dir, f"{stem}.mmd"))
            else:
                sys.stdout.write(text)
            return 0
        if fmt in ("facts", "facts-json"):
            return _emit_facts(timeline, args, stem, fmt)
        if fmt == "layout-json":
            text = to_layout_json(
                timeline,
                align=align,
                threshold_days=threshold,
                fig_width_in=figsize[0] if figsize else 15.0,
            )
            return _emit_text(text, args, f"{stem}.layout.json", "layout")

        output_file = None
        if args.output_dir:
            os.makedirs(args.output_dir, exist_ok=True)
            output_file = os.path.join(args.output_dir, f"{stem}.{fmt}")
        render = render_swimlanes if lanes_wanted else render_timeline
        extra = {"align": align} if lanes_wanted else {}
        render(
            timeline,
            threshold_days=threshold if threshold is not None else float("inf"),
            figsize=figsize,
            point_size=args.point_size,
            color_scheme=color_scheme,
            varying_height=args.varying_height,
            output_file=output_file,
            dpi=args.dpi,
            show_plot=not args.no_show,
            **extra,
        )
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(
        "Successfully generated swimlanes." if lanes_wanted else "Successfully generated timeline."
    )
    return 0


def _emit_text(text, args, filename, what):
    """Write text to --output-dir/filename, or stdout without --output-dir."""
    if args.output_dir:
        os.makedirs(args.output_dir, exist_ok=True)
        path = os.path.join(args.output_dir, filename)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"Saved {what} to {path}")
    else:
        sys.stdout.write(text)
    return 0


def _emit_facts(timeline, args, stem, fmt):
    """Write --format facts / facts-json, optionally through --brief-template."""
    text = to_facts(timeline, format="json" if fmt == "facts-json" else "markdown")
    suffix = "facts.json" if fmt == "facts-json" else "facts.md"
    template_path = getattr(args, "brief_template", None)
    if template_path:
        try:
            with open(template_path, encoding="utf-8") as f:
                template = f.read()
        except OSError as e:
            print(f"Error: cannot read brief template: {e}", file=sys.stderr)
            return 1
        text = fill_brief(template, text, title=timeline.title)
        suffix = "brief.md"
    return _emit_text(text, args, f"{stem}.{suffix}", "brief" if template_path else "facts")


def _run_promtest(args):
    """Handle --promtest mode."""
    try:
        figsize = _parse_figsize_arg(args.figsize)
    except ValueError:
        figsize = None
    if figsize is not None and figsize[1] is None:
        figsize = None  # promtest sizes itself unless both dimensions are given

    try:
        groups = _load_promtest_groups(args.csv_file)
    except FileNotFoundError:
        print(f"Error: File '{args.csv_file}' not found", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Error parsing promtest file: {e}", file=sys.stderr)
        return 1

    if not groups:
        print("No test groups found in the file.", file=sys.stderr)
        return 1

    if args.output_dir:
        os.makedirs(args.output_dir, exist_ok=True)

    promtool_result = None
    if getattr(args, "promtool", None):
        from timelineviz.promtest_promtool import run_promtool

        promtool_result = run_promtool(args.promtool, args.csv_file)
        if promtool_result.error:
            print(f"Warning: {promtool_result.error}", file=sys.stderr)

    if getattr(args, "output_format", "png") == "html":
        from timelineviz.promtest_html import promtest_html

        page = promtest_html(
            groups,
            promtool_result=promtool_result,
            break_gap_minutes=args.promtest_break_gap_minutes,
        )
        if args.output_dir:
            path = os.path.join(args.output_dir, "promtest.html")
            with open(path, "w", encoding="utf-8") as f:
                f.write(page)
            print(f"Wrote {len(groups)} test group(s) to {path}")
        else:
            sys.stdout.write(page)
        return 0

    try:
        results = plot_promtest(
            groups,
            figsize=figsize,
            show_plot=not args.no_show,
            output_file=(
                os.path.join(args.output_dir, f"promtest.{getattr(args, 'output_format', 'png')}")
                if args.output_dir
                else None
            ),
            dpi=args.dpi,
            break_gap_minutes=args.promtest_break_gap_minutes,
            label_layout=args.promtest_label_layout,
            style=getattr(args, "promtest_style", "timeline"),
            promtool_result=promtool_result,
        )
        print(f"Successfully visualised {len(results)} test group(s).")
        return 0
    except Exception as e:
        print(f"Error generating promtest visualisation: {e}", file=sys.stderr)
        import traceback

        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
