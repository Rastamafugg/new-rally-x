#!/usr/bin/env python3
"""Summarize renderer timing for consecutive six-visible normal frames.

An interval is eligible when both endpoint frames report six visible cars and
none of the current or preceding two records has a mode, refill, or step-mode
event. Camera-axis deltas compare the current frame with the same buffer's
previous use two records earlier.
"""

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path


FIELD_CYCLES = 29982
EXCLUDED_CYCLES = frozenset(("wait", "flip"))
EVENT_FIELDS = ("mode", "refill", "step_mode")
REQUIRED_FIELDS = frozenset((
    "clock", "visible", "vx", "vy", "mode", "refill", "step_mode", "cycles",
))
PERCENTILES = (50, 90, 95, 99)


def rounded_fields(cycles):
    """Round positive cycle counts to the nearest video field."""
    return math.floor(cycles / FIELD_CYCLES + 0.5)


def percentile(values, percent):
    ordered = sorted(values)
    return ordered[math.ceil(percent * len(ordered) / 100) - 1]


def active_cycles(frame):
    return sum(value for name, value in frame["cycles"].items()
               if name not in EXCLUDED_CYCLES)


def timing_summary(values):
    return {
        "count": len(values),
        "mean_cycles": sum(values) / len(values),
        "peak_cycles": max(values),
        "percentiles_cycles": {
            "p{}".format(p): percentile(values, p) for p in PERCENTILES
        },
    }


def validate_frames(frames):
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

        for name in ("clock", "visible", "vx", "vy"):
            value = frame[name]
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError("frame {} {} must be an integer".format(index, name))
        if previous_clock is not None and frame["clock"] <= previous_clock:
            raise ValueError("clock must increase at frame {}".format(index))
        previous_clock = frame["clock"]

        for name in EVENT_FIELDS:
            if isinstance(frame[name], bool):
                continue
            if not isinstance(frame[name], int):
                raise ValueError("frame {} {} must be an integer flag".format(index, name))

        costs = frame["cycles"]
        if not isinstance(costs, dict) or not costs:
            raise ValueError("frame {} cycles must be a non-empty object".format(index))
        missing_costs = sorted(EXCLUDED_CYCLES - set(costs))
        if missing_costs:
            raise ValueError(
                "frame {} cycles is missing required costs: {}".format(
                    index, ", ".join(missing_costs)
                )
            )
        for name, value in costs.items():
            if (not isinstance(name, str) or isinstance(value, bool)
                    or not isinstance(value, int) or value < 0):
                raise ValueError(
                    "frame {} has an invalid cycle cost for {!r}".format(index, name)
                )


def analyze(frames, trace_path=None):
    validate_frames(frames)

    samples = []
    field_counts = Counter()
    active_by_x = defaultdict(list)
    active_by_y = defaultdict(list)
    for index in range(2, len(frames)):
        previous, current = frames[index - 1], frames[index]
        if previous["visible"] != 6 or current["visible"] != 6:
            continue
        if any(frame[name] for frame in frames[index - 2:index + 1]
               for name in EVENT_FIELDS):
            continue

        gap_cycles = current["clock"] - previous["clock"]
        exact_fields = gap_cycles / FIELD_CYCLES
        fields = rounded_fields(gap_cycles)
        active = active_cycles(current)
        wait = current["cycles"].get("wait", 0)
        owner = frames[index - 2]
        dx = abs(current["vx"] // 8 - owner["vx"] // 8)
        dy = abs(current["vy"] // 8 - owner["vy"] // 8)
        samples.append({
            "frame": index,
            "gap_cycles": gap_cycles,
            "gap_fields": exact_fields,
            "rounded_fields": fields,
            "active_cycles": active,
            "wait_cycles": wait,
            "camera_x_columns": dx,
            "camera_y_rows": dy,
        })
        field_counts[fields] += 1
        active_by_x[dx].append(active)
        active_by_y[dy].append(active)

    if not samples:
        raise ValueError("trace has no eligible intervals with six visible cars")

    peak = max(samples, key=lambda sample: sample["active_cycles"])
    slowest = max(samples, key=lambda sample: sample["gap_cycles"])
    minimum_wait = min(samples, key=lambda sample: sample["wait_cycles"])

    runs = []
    run_start = previous_index = None
    for sample in samples:
        index = sample["frame"]
        if previous_index is None or index != previous_index + 1:
            if run_start is not None:
                runs.append((run_start, previous_index))
            run_start = index
        previous_index = index
    runs.append((run_start, previous_index))
    longest_start, longest_end = max(runs, key=lambda run: run[1] - run[0])

    def axis_groups(groups, label):
        return [
            {label: delta, **timing_summary(values)}
            for delta, values in sorted(groups.items())
        ]

    result = {
        "intervals": len(samples),
        "field_histogram_rounded": {
            str(fields): count for fields, count in sorted(field_counts.items())
        },
        "peak_active": {
            "cycles": peak["active_cycles"],
            "frame": peak["frame"],
        },
        "slowest_frame": {
            "frame": slowest["frame"],
            "active_cycles": slowest["active_cycles"],
            "gap_cycles": slowest["gap_cycles"],
            "gap_fields": slowest["gap_fields"],
            "rounded_fields": slowest["rounded_fields"],
        },
        "active_percentiles_cycles": {
            "p{}".format(p): percentile(
                [sample["active_cycles"] for sample in samples], p
            ) for p in PERCENTILES
        },
        "per_axis_timing": {
            "camera_x_columns": axis_groups(active_by_x, "columns_since_buffer_use"),
            "camera_y_rows": axis_groups(active_by_y, "rows_since_buffer_use"),
        },
        "minimum_wait": {
            "cycles": minimum_wait["wait_cycles"],
            "frame": minimum_wait["frame"],
        },
        "longest_run": {
            "intervals": longest_end - longest_start + 1,
            "first_frame": longest_start - 1,
            "last_frame": longest_end,
        },
    }
    if trace_path is not None:
        result["trace"] = str(trace_path)
    return result, samples


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path, help="frame trace JSON path")
    parser.add_argument(
        "--require-two-fields", action="store_true",
        help="return status 1 if any eligible interval is not two fields",
    )
    args = parser.parse_args(argv)

    trace_path = args.trace.resolve()
    try:
        with trace_path.open("r", encoding="utf-8") as trace_file:
            frames = json.load(trace_file)
        report, samples = analyze(frames, trace_path)
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as error:
        print("error: {}".format(error), file=sys.stderr)
        return 2

    violations = [
        {"frame": sample["frame"], "rounded_fields": sample["rounded_fields"]}
        for sample in samples if sample["rounded_fields"] != 2
    ]
    if args.require_two_fields:
        report["two_field_check"] = {
            "passed": not violations,
            "violations": violations,
        }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 1 if args.require_two_fields and violations else 0


if __name__ == "__main__":
    sys.exit(main())
