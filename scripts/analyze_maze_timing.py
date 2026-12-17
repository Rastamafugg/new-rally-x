#!/usr/bin/env python3
"""Summarize timing for the maze demo's keyboard-only corner trip."""

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path


FIELD_CYCLES = 29982
FIELD_RATE = 59.923
START = (4, 1324)
GOAL = (748, 4)
DEFAULT_TRACE = Path(__file__).resolve().parents[1] / "build" / "maze-demo" / "trace.json"


def positive_int(value):
    try:
        parsed = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a positive integer")
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def find_trip(frames):
    seed = next(
        (i for i, frame in enumerate(frames)
         if (frame["x"], frame["y"]) == START),
        None,
    )
    if seed is None:
        raise ValueError("trace has no start position (4, 1324)")

    first_key = next(
        (i for i in range(seed, len(frames)) if frames[i]["keys"] & 15),
        None,
    )
    if first_key is None or first_key == seed:
        raise ValueError("trace has no preceding frame before the trip's first key")
    begin = first_key - 1

    end = next(
        (i for i in range(begin, len(frames))
         if (frames[i]["x"], frames[i]["y"]) == GOAL),
        None,
    )
    if end is None:
        raise ValueError("trace has no goal position (748, 4) after the trip begins")
    if end <= begin:
        raise ValueError("trip has no timed intervals")
    return begin, end


def percentile_95(values):
    ordered = sorted(values)
    return ordered[int(math.ceil(0.95 * len(ordered))) - 1]


def profile_cycles(frames, begin, end):
    """Compare each back buffer to its last use, two flips earlier."""
    groups = defaultdict(list)
    for i in range(begin + 1, end + 1):
        frame, owner = frames[i], frames[i-2]
        dx, dy = (abs(frame[k] // 8 - owner[k] // 8) for k in ('vx', 'vy'))
        fields = round((frame['clock'] - frames[i-1]['clock']) / FIELD_CYCLES)
        c = frame['cycles']
        work = dict(terrain=c['edge_stream'], hud=c['hud_draw'] + c['hud_erase'],
                    sprites=c['sprite_restore'] + c['sprite_draw_and_commit'],
                    radar_fuel=c['radar_fuel'], simulation_input=c['input'])
        work['active'] = sum(work.values())
        groups[f'{fields} fields'].append(work)
        groups[f'{fields} fields, {dx} columns, {dy} rows'].append(work)
    result = {}
    for label, rows in groups.items():
        active = [r['active'] for r in rows]
        result[label] = dict(count=len(rows), peak=max(active), p95=percentile_95(active),
                             mean={k: round(sum(r[k] for r in rows)/len(rows)) for k in rows[0]})
    return result


def normal_profile(frames):
    # Exclude startup and let both alternating buffers clear old panel saves.
    gaps = Counter()
    peaks = []
    for i in range(2, len(frames)):
        if any(f['mode'] or f['refill'] or f['step_mode'] for f in frames[i-2:i+1]):
            continue
        frame = frames[i]
        gaps[round((frame['clock'] - frames[i-1]['clock']) / FIELD_CYCLES)] += 1
        active = sum(v for k,v in frame['cycles'].items() if k not in ('wait', 'flip'))
        peaks.append((active, i, frame['visible']))
    if not peaks:
        return {}
    peak, index, cars = max(peaks)
    return dict(fields=dict(gaps), peak=peak, peak_frame=index, peak_visible=cars)


def analyze(frames, trace_path):
    required = (
        "clock", "x", "y", "vx", "vy", "refill", "keys", "step_mode"
    )
    for index, frame in enumerate(frames):
        if not isinstance(frame, dict):
            raise ValueError("frame {} is not an object".format(index))
        missing = [key for key in required if key not in frame]
        if missing:
            raise ValueError(
                "frame {} is missing required fields: {}".format(
                    index, ", ".join(missing)
                )
            )

    begin, end = find_trip(frames)
    trip = frames[begin:end + 1]
    intervals = []
    histogram = Counter()
    for previous, current in zip(trip, trip[1:]):
        cycle_gap = current["clock"] - previous["clock"]
        if cycle_gap <= 0:
            raise ValueError("trip clock values must increase between frames")
        field_gap = cycle_gap / FIELD_CYCLES
        intervals.append(field_gap)
        histogram[str(round(field_gap))] += 1

    total_cycles = trip[-1]["clock"] - trip[0]["clock"]
    if total_cycles <= 0:
        raise ValueError("trip elapsed cycles must be positive")
    elapsed_fields = total_cycles / FIELD_CYCLES

    x_jumps = [abs(b["x"] - a["x"]) for a, b in zip(trip, trip[1:])]
    y_jumps = [abs(b["y"] - a["y"]) for a, b in zip(trip, trip[1:])]
    camera_x_jumps = [abs(b["vx"] - a["vx"]) for a, b in zip(trip, trip[1:])]
    camera_y_jumps = [abs(b["vy"] - a["vy"]) for a, b in zip(trip, trip[1:])]

    refills = sum(frame["refill"] for frame in trip[1:])
    t_mode_two_pixel_pans = sum(
        1
        for previous, current in zip(frames, frames[1:])
        if current["step_mode"] and current["keys"] == 1
        and previous["x"] - current["x"] == 2
        and previous["vx"] - current["vx"] == 2
    )

    return {
        "trace": str(trace_path),
        **({"trip_cycles": profile_cycles(frames, begin, end),
            "normal_run_cycles": normal_profile(frames)} if "cycles" in trip[1] else {}),
        "trip": {
            "start": list(START),
            "goal": list(GOAL),
            "first_frame": begin,
            "last_frame": end,
            "display_intervals": len(trip) - 1,
        },
        "timing": {
            "elapsed_cycles": total_cycles,
            "elapsed_fields": elapsed_fields,
            "fps": (len(trip) - 1) * FIELD_CYCLES * FIELD_RATE / total_cycles,
            "p95_gap_fields": percentile_95(intervals),
            "worst_gap_fields": max(intervals),
            "gap_histogram_fields_rounded": dict(sorted(
                histogram.items(), key=lambda item: int(item[0])
            )),
        },
        "refills": refills,
        "longest_jumps_px": {
            "x": max(x_jumps),
            "y": max(y_jumps),
            "camera_x": max(camera_x_jumps),
            "camera_y": max(camera_y_jumps),
        },
        "t_mode_two_pixel_pans": t_mode_two_pixel_pans,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trace", type=Path, default=DEFAULT_TRACE,
        help="trace JSON path (default: %(default)s)",
    )
    parser.add_argument(
        "--max-fields", type=positive_int, metavar="N",
        help="fail if the trip takes more than N video fields",
    )
    parser.add_argument(
        "--no-refills", action="store_true",
        help="fail if the trip contains any refill events",
    )
    parser.add_argument(
        "--check-normal-cadence", action="store_true",
        help="require two refreshes per frame throughout the normal-mode sample",
    )
    parser.add_argument(
        "--max-gap-fields", type=positive_int, metavar="N",
        help="fail if a displayed frame spans more than N refreshes (rounded)",
    )
    args = parser.parse_args(argv)
    trace_path = args.trace.resolve()

    try:
        with trace_path.open("r", encoding="utf-8") as trace_file:
            frames = json.load(trace_file)
        if not isinstance(frames, list) or not frames:
            raise ValueError("trace JSON must contain a non-empty frame list")
        report = analyze(frames, trace_path)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        print("error: {}".format(error), file=sys.stderr)
        return 2

    failures = []
    if args.check_normal_cadence:
        gaps = report.get("normal_run_cycles", {}).get("fields", {})
        if set(gaps) != {2}:
            failures.append(f"expected only two-refresh normal frames, got {gaps}")
    if args.max_fields is not None and report["timing"]["elapsed_fields"] > args.max_fields:
        failures.append(
            "trip took {:.3f} fields, limit is {}".format(
                report["timing"]["elapsed_fields"], args.max_fields
            )
        )
    worst = round(report["timing"]["worst_gap_fields"])
    if args.max_gap_fields is not None and worst > args.max_gap_fields:
        failures.append("longest gap was {} fields, limit is {}".format(worst, args.max_gap_fields))
    if args.no_refills and report["refills"]:
        failures.append("trip recorded {} refill events".format(report["refills"]))
    report["regression_failures"] = failures
    print(json.dumps(report, indent=2, sort_keys=True))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
