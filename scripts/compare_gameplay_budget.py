#!/usr/bin/env python3
"""Compare gameplay state and normal-mode CPU headroom in two maze traces."""

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path
from analyze_maze_timing import find_trip


FIELD_CYCLES = 29982
NORMAL_BUDGET = 2 * FIELD_CYCLES
EXCLUDED_COSTS = frozenset(("wait", "flip"))
VOLATILE_FIELDS = frozenset(("clock", "cycles"))

GAMEPLAY_GROUPS = {
    "player": (
        "x", "y", "direction", "distance", "tick", "surface", "refill",
        "keys", "mode", "manual", "progress", "step_mode", "moved", "pfrac",
    ),
    "rival": ("car1", "car2", "car3", "car4", "car5", "rfrac", "visible"),
    "radar": ("field", "flash"),
    "camera": ("vx", "vy", "screen_x", "cx", "cy"),
}
REQUIRED_FIELDS = frozenset(
    field for fields in GAMEPLAY_GROUPS.values() for field in fields
) | VOLATILE_FIELDS
FIELD_GROUP = {
    field: group
    for group, fields in GAMEPLAY_GROUPS.items()
    for field in fields
}


def load_trace(path):
    resolved = path.resolve()
    with resolved.open("r", encoding="utf-8") as trace_file:
        frames = json.load(trace_file)
    if not isinstance(frames, list) or not frames:
        raise ValueError("trace JSON must contain a non-empty frame list")

    previous_clock = None
    for index, frame in enumerate(frames):
        if not isinstance(frame, dict):
            raise ValueError("frame {} is not an object".format(index))
        missing = sorted(REQUIRED_FIELDS - set(frame))
        if missing:
            raise ValueError(
                "frame {} is missing required fields: {}".format(
                    index, ", ".join(missing)
                )
            )
        clock = frame["clock"]
        if isinstance(clock, bool) or not isinstance(clock, int):
            raise ValueError("frame {} clock must be an integer".format(index))
        if previous_clock is not None and clock <= previous_clock:
            raise ValueError("clock must increase at frame {}".format(index))
        previous_clock = clock

        cycles = frame["cycles"]
        if not isinstance(cycles, dict) or not cycles:
            raise ValueError("frame {} cycles must be a non-empty object".format(index))
        for component, value in cycles.items():
            if (not isinstance(component, str) or isinstance(value, bool)
                    or not isinstance(value, int) or value < 0):
                raise ValueError(
                    "frame {} has an invalid cycle cost for {!r}".format(
                        index, component
                    )
                )
    return resolved, frames


def normal_profile(frames):
    """Profile frames outside startup and mode/refill/step transitions."""
    samples = []
    field_counts = Counter()
    component_totals = Counter()
    active_values = []
    headroom_values = []

    for index in range(2, len(frames)):
        window = frames[index - 2:index + 1]
        if any(frame["mode"] or frame["refill"] or frame["step_mode"] for frame in window):
            continue

        frame = frames[index]
        gap_cycles = frame["clock"] - frames[index - 1]["clock"]
        field_counts[round(gap_cycles / FIELD_CYCLES)] += 1
        components = {
            name: value
            for name, value in frame["cycles"].items()
            if name not in EXCLUDED_COSTS
        }
        active = sum(components.values())
        headroom = NORMAL_BUDGET - active
        for name, value in components.items():
            component_totals[name] += value
        active_values.append(active)
        headroom_values.append(headroom)
        samples.append({"index": index, "active": active, "headroom": headroom})

    if not samples:
        raise ValueError("trace has no normal-mode frames after startup exclusion")

    peak = max(samples, key=lambda sample: sample["active"])
    ordered_headroom = sorted(headroom_values)
    percentiles = {
        percentile: ordered_headroom[math.ceil(percentile * len(ordered_headroom) / 100) - 1]
        for percentile in (50, 90, 95, 99)
    }
    return {
        "samples": len(samples),
        "field_counts": dict(sorted(field_counts.items())),
        "headroom_min": min(headroom_values),
        "headroom_mean": sum(headroom_values) / len(headroom_values),
        "headroom_percentiles": percentiles,
        "active_mean": sum(active_values) / len(active_values),
        "component_means": {
            name: total / len(samples) for name, total in sorted(component_totals.items())
        },
        "peak": peak,
        "frames": frames,
    }


def compare_gameplay(left_frames, right_frames):
    mismatches = []
    if len(left_frames) != len(right_frames):
        mismatches.append(
            "frame count: {} != {}".format(len(left_frames), len(right_frames))
        )

    for index, (left, right) in enumerate(zip(left_frames, right_frames)):
        left_fields = set(left) - VOLATILE_FIELDS
        right_fields = set(right) - VOLATILE_FIELDS
        for field in sorted(left_fields ^ right_fields):
            mismatches.append(
                "frame {} [{}] {}: field present in only one trace".format(
                    index, FIELD_GROUP.get(field, "other"), field
                )
            )
        for field in sorted(left_fields & right_fields):
            if left[field] != right[field]:
                mismatches.append(
                    "frame {} [{}] {}: {!r} != {!r}".format(
                        index, FIELD_GROUP.get(field, "other"), field,
                        left[field], right[field],
                    )
                )
    return mismatches


def format_number(value):
    if isinstance(value, float):
        return "{:,.1f}".format(value)
    return "{:,}".format(value)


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


def trip_state(frames):
    """Keep every gameplay field. Rebase only the render counter and owner bit."""
    start, end = find_trip(frames)
    tick = frames[start]["tick"]
    parity = frames[start]["surface"] & 1
    return [dict(frame, tick=(frame["tick"]-tick) % 256, surface=frame["surface"] ^ parity)
            for frame in frames[start:end+1]]


def summarize(left_path, right_path, left, right, mismatches, compared):
    left_name = left_path.name
    right_name = right_path.name
    left_stats = normal_profile(left[1])
    right_stats = normal_profile(right[1])

    if mismatches:
        state_line = "Gameplay state: DIFFERENT (clock and cycles excluded)."
    else:
        state_line = (
            "Gameplay state: identical across {:,} frames (clock and cycles excluded)."
            .format(compared)
        )

    rows = []

    def metric(label, left_value, right_value, delta_value=None):
        delta = "n/a" if delta_value is None else format_number(delta_value)
        rows.append((label, left_value, right_value, delta))

    metric("Normal-mode samples", left_stats["samples"], right_stats["samples"])
    left_gaps = ", ".join(
        "{} fields: {:,}".format(field_count, count)
        for field_count, count in left_stats["field_counts"].items()
    )
    right_gaps = ", ".join(
        "{} fields: {:,}".format(field_count, count)
        for field_count, count in right_stats["field_counts"].items()
    )
    metric("Observed field-gap counts", left_gaps, right_gaps)
    for label, key in (("Minimum headroom", "headroom_min"),
                        ("Mean headroom", "headroom_mean"),
                        ("Mean active cycles", "active_mean")):
        a, b = left_stats[key], right_stats[key]
        metric(label, format_number(a), format_number(b), b - a)
    for percentile, value in left_stats["headroom_percentiles"].items():
        a = value
        b = right_stats["headroom_percentiles"][percentile]
        metric("Headroom P{}".format(percentile), format_number(a), format_number(b), b - a)

    left_peak = left_stats["peak"]
    right_peak = right_stats["peak"]
    metric(
        "Peak active cycles",
        "{} @ frame {}".format(format_number(left_peak["active"]), left_peak["index"]),
        "{} @ frame {}".format(format_number(right_peak["active"]), right_peak["index"]),
        right_peak["active"] - left_peak["active"],
    )

    component_rows = []
    component_names = sorted(
        set(left_stats["component_means"]) | set(right_stats["component_means"])
    )
    for name in component_names:
        a = left_stats["component_means"].get(name, 0)
        b = right_stats["component_means"].get(name, 0)
        component_rows.append((name, format_number(a), format_number(b), format_number(b - a)))

    sections = [
        "# Gameplay budget comparison",
        state_line,
        "Normal-mode headroom is the 59,964-cycle two-field budget minus active cycle costs; `wait` and `flip` are excluded. Percentiles use nearest-rank values.",
        markdown_table(
            ("Measure", left_name, right_name, "Candidate minus baseline"), rows
        ),
        "## Mean active cycles by component",
        markdown_table(
            ("Component", left_name, right_name, "Candidate minus baseline"),
            component_rows,
        ),
    ]
    if mismatches:
        details = mismatches[:25]
        if len(mismatches) > len(details):
            details.append("{} additional differences omitted".format(len(mismatches) - len(details)))
        sections.extend(("## Gameplay differences", "\n".join("- " + item for item in details)))
    return "\n\n".join(sections)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, metavar="BASELINE_TRACE")
    parser.add_argument("candidate", type=Path, metavar="CANDIDATE_TRACE")
    parser.add_argument("--trip-state", action="store_true",
                        help="compare state on the driving trip relative to its first tick and buffer parity")
    args = parser.parse_args(argv)

    try:
        left = load_trace(args.baseline)
        right = load_trace(args.candidate)
        a, b = left[1], right[1]
        if args.trip_state:
            a, b = trip_state(a), trip_state(b)
            print("State comparison uses the driving trip with relative tick and buffer parity. "
                  "Timing uses both full normal-mode samples.")
        mismatches = compare_gameplay(a, b)
        print(summarize(left[0], right[0], left, right, mismatches, len(a)))
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        print("error: {}".format(error), file=sys.stderr)
        return 2
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
