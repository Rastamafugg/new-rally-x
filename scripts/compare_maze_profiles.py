#!/usr/bin/env python3
"""Compare maze timing profiles from two or more analyzer trace files."""

import argparse
import json
import sys
from pathlib import Path

from analyze_maze_timing import analyze


def load_report(trace_path):
    resolved_path = trace_path.resolve()
    with resolved_path.open("r", encoding="utf-8") as trace_file:
        frames = json.load(trace_file)
    if not isinstance(frames, list) or not frames:
        raise ValueError("trace JSON must contain a non-empty frame list")
    return analyze(frames, resolved_path)


def markdown_table(headers, rows):
    def cell(value):
        return str(value).replace("|", "\\|").replace("\n", " ")

    lines = [
        "| " + " | ".join(cell(value) for value in headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend(
        "| " + " | ".join(cell(value) for value in row) + " |"
        for row in rows
    )
    return "\n".join(lines)


def summarize(reports):
    trip_rows = []
    gap_rows = []
    delta_rows = []
    run_rows = []
    broad_rows = []

    for report in reports:
        trace = report["trace"]
        trip = report["trip"]
        timing = report["timing"]
        gaps = timing["gap_histogram_fields_rounded"]
        gap_summary = ", ".join(
            "{}: {}".format(fields, count) for fields, count in gaps.items()
        ) or "none"
        trip_rows.append((
            trace,
            "{:.2f}".format(timing["fps"]),
            trip["display_intervals"],
            "{:.2f}".format(timing["elapsed_fields"]),
            "{:.2f}".format(timing["p95_gap_fields"]),
            "{:.2f}".format(timing["worst_gap_fields"]),
            report["refills"],
            gap_summary,
        ))

        for delta, profile in sorted(report.get("trip_cycles", {}).items()):
            means = profile["mean"]
            delta_rows.append((
                trace,
                delta,
                profile["count"],
                profile["peak"],
                profile["p95"],
                means["active"],
                means["terrain"],
                means["hud"],
                means["sprites"],
                means["radar_fuel"],
                means["simulation_input"],
            ))

        normal = report.get("normal_run_cycles", {})
        if normal:
            normal_gaps = ", ".join(
                "{}: {}".format(fields, count)
                for fields, count in sorted(
                    normal.get("fields", {}).items(), key=lambda item: int(item[0])
                )
            ) or "none"
            run_rows.append((
                trace,
                normal_gaps,
                normal.get("peak", "n/a"),
                normal.get("peak_frame", "n/a"),
                normal.get("peak_visible", "n/a"),
            ))
        else:
            run_rows.append((trace, "unavailable", "n/a", "n/a", "n/a"))

        jumps = report["longest_jumps_px"]
        broad_rows.append((
            trace,
            report["refills"],
            jumps["x"],
            jumps["y"],
            jumps["camera_x"],
            jumps["camera_y"],
            report["t_mode_two_pixel_pans"],
        ))

    sections = [
        "## Trip timing and field gaps",
        markdown_table(
            ("Trace", "FPS", "Intervals", "Elapsed fields", "P95 gap", "Worst gap", "Refills", "Rounded gap histogram (fields: count)"),
            trip_rows,
        ),
        "## Trip cycles by display delta",
        markdown_table(
            ("Trace", "Delta", "Count", "Peak active", "P95 active", "Mean active", "Terrain", "HUD", "Sprites", "Radar/fuel", "Input"),
            delta_rows or [("n/a", "cycle data unavailable", "", "", "", "", "", "", "", "", "")],
        ),
        "## Normal-run profile",
        markdown_table(
            ("Trace", "Rounded gap histogram (fields: count)", "Peak active cycles", "Peak frame", "Visible at peak"),
            run_rows,
        ),
        "## Other trip metrics",
        markdown_table(
            ("Trace", "Refills", "Longest X jump (px)", "Longest Y jump (px)", "Longest camera X jump (px)", "Longest camera Y jump (px)", "T-mode 2-pixel pans"),
            broad_rows,
        ),
    ]
    return "\n\n".join(sections)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "traces", nargs="+", type=Path, metavar="TRACE",
        help="one or more trace JSON paths to compare",
    )
    args = parser.parse_args(argv)

    reports = []
    for trace_path in args.traces:
        try:
            reports.append(load_report(trace_path))
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
            print("error: {}: {}".format(trace_path, error), file=sys.stderr)
            return 2

    print(summarize(reports))
    return 0


if __name__ == "__main__":
    sys.exit(main())
