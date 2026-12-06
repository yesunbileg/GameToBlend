#!/usr/bin/env python3
"""Compare numeric observations; this tool does not capture or prove provenance.

JSON object for each capture:
  engine: "unity" (reference) or "blender" (candidate)
  effect: "particle" or "trail" (run one comparison per effect)
  fixture_id, emitter_motion_id: matching nonempty identifiers
  seed: fixed nonnegative integer used for both observations
  coordinate_system: "world_xyz_m"
  step_seconds: positive fixed simulation step
  sample_ticks: increasing integer sample schedule starting at tick 0
  samples: [{"tick": 0, "time_seconds": 0, "items": [...]}, ...]
  particle item: {"id": "stable-id", "position": [x, y, z], "width": meters}
  trail item: {"position": [x, y, z], "width": meters}, oldest to newest

Capture producers must normalize axes/origin to the same world frame and size to
meters, verify source/emitter identity, and set matching deterministic inputs.
Tick 0 means the initial state, before advancing. Observation times must
increase and agree within the smaller of 1 ns or a quarter of a step.
Stable particle IDs must be
mapped across engines by the capture producers; list order is not a fallback.
Each capture needs the complete declared sample schedule, including empty samples.
The Unity reference must observe a live particle or a trail with at least two points.
A match covers only the recorded schedule and numeric fields, not renderer,
appearance, or unsampled behavior. It does not change any exporter support gate.
"""

import argparse
import json
import math
import sys
from pathlib import Path

MAX_TIME_TOLERANCE = 1e-9  # Seconds; no tolerance on tick/seed identity.
GEOMETRY_TOLERANCE = 1e-5  # Absolute per axis and width, in meters.


class IncompleteCapture(ValueError):
    pass


def require(condition, location, requirement):
    if not condition:
        raise IncompleteCapture(f"{location}: expected {requirement}")


def field(row, key, context):
    require(isinstance(row, dict) and key in row, f"{context}.{key}", "a captured field")
    return row[key]


def number(value, context):
    require(type(value) in (int, float), context, "a finite number")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    require(finite, context, "a finite number")
    return value


def tick(value, context):
    require(type(value) is int and 0 <= value, context, "a nonnegative integer")
    return value


def close(actual, expected, tolerance):
    return math.isclose(actual, expected, rel_tol=0, abs_tol=tolerance)


def time_tolerance(step):
    # A fixed absolute tolerance can cover an entire tick for short steps.
    return min(MAX_TIME_TOLERANCE, step / 4)


def capture(data, engine):
    def get(key):
        return field(data, key, engine)

    require(get("engine") == engine, f"{engine}.engine", f"{engine!r}")
    effect = get("effect")
    require(effect in ("particle", "trail"), f"{engine}.effect", "particle or trail")
    names = {}
    for key in ("fixture_id", "emitter_motion_id"):
        value = get(key)
        require(isinstance(value, str) and value.strip(), f"{engine}.{key}", "a nonempty identifier")
        names[key] = value
    seed = tick(get("seed"), f"{engine}.seed")
    require(get("coordinate_system") == "world_xyz_m", f"{engine}.coordinate_system", "world_xyz_m")
    step = number(get("step_seconds"), f"{engine}.step_seconds")
    require(step > 0, f"{engine}.step_seconds", "a positive fixed step")
    tolerance = time_tolerance(step)
    schedule = get("sample_ticks")
    require(isinstance(schedule, list) and len(schedule) >= 2, f"{engine}.sample_ticks", "at least two ticks")
    expected = [tick(value, f"{engine}.sample_ticks") for value in schedule]
    require(expected[0] == 0 and all(a < b for a, b in zip(expected, expected[1:])),
            f"{engine}.sample_ticks", "strictly increasing ticks starting at zero")

    frames, active = {}, False
    previous_time = -1
    samples = get("samples")
    require(isinstance(samples, list) and len(samples) == len(expected), f"{engine}.samples",
            "one sample per declared tick")
    for at, sample in zip(expected, samples):
        where = f"{engine}.samples[tick={at}]"
        index = tick(field(sample, "tick", where), f"{where}.tick")
        require(index == at, f"{where}.tick", "the matching scheduled tick")
        time = number(field(sample, "time_seconds", where), f"{where}.time_seconds")
        try:
            planned = index * step
        except OverflowError:
            raise IncompleteCapture(f"{where}.time_seconds: simulation time exceeds numeric range") from None
        require(time >= 0 and close(time, number(planned, where), tolerance),
                f"{where}.time_seconds", "the scheduled time (tick × step_seconds)")
        require(time > previous_time, f"{where}.time_seconds", "a strictly increasing observation time")
        previous_time = time
        items = field(sample, "items", where)
        require(isinstance(items, list), f"{where}.items", "a list")
        active |= len(items) >= (1 if effect == "particle" else 2)
        geometry = {}
        for ordinal, item in enumerate(items):
            here = f"{where}.items[{ordinal}]"
            key = ordinal
            if effect == "particle":
                key = field(item, "id", here)
                require(isinstance(key, str) and key.strip() and key not in geometry, f"{here}.id",
                        "a unique nonempty stable particle ID in this sample")
            point = field(item, "position", here)
            require(isinstance(point, list) and len(point) == 3, f"{here}.position", "three coordinates")
            width = number(field(item, "width", here), f"{here}.width")
            require(width >= 0, f"{here}.width", "a nonnegative width")
            geometry[key] = tuple(number(value, f"{here}.position") for value in point) + (width,)
        frames[index] = (time, geometry)

    require(engine != "unity" or active, f"{engine}.samples",
            "at least one observed particle or one trail with at least two points")
    return {"effect": effect, **names, "seed": seed, "sample_ticks": expected}, step, frames


def compare(reference, candidate):
    """Return mismatch descriptions, or raise on incomplete/noncomparable input."""
    ref_meta, ref_step, ref_frames = capture(reference, "unity")
    new_meta, new_step, new_frames = capture(candidate, "blender")
    for key, expected in ref_meta.items():
        require(new_meta[key] == expected, f"blender.{key}", "the same value as unity")
    require(new_step == ref_step, "blender.step_seconds", "the same fixed step as unity")

    tolerance = time_tolerance(ref_step)
    differences = []
    for index in ref_meta["sample_ticks"]:
        ref_time, ref_items = ref_frames[index]
        new_time, new_items = new_frames[index]
        where = f"tick {index}"
        require(close(new_time, ref_time, tolerance), f"{where}.time_seconds", "matching observation times")
        if ref_items.keys() != new_items.keys():
            label = "particle IDs" if ref_meta["effect"] == "particle" else "trail point indices"
            missing = sorted(ref_items.keys() - new_items.keys())
            extra = sorted(new_items.keys() - ref_items.keys())
            differences.append(f"{where}: {label}: missing {missing!r}; extra {extra!r}")
        for key in sorted(ref_items.keys() & new_items.keys()):
            for axis, expected, actual in zip(("x", "y", "z", "width"), ref_items[key], new_items[key]):
                if not close(actual, expected, GEOMETRY_TOLERANCE):
                    differences.append(f"{where}, item {key!r}, {axis}: unity={expected}, blender={actual}")
    return differences


def _unique_object(pairs):
    row = {}
    for key, value in pairs:
        require(key not in row, key, "a single JSON field")
        row[key] = value
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description="Compare pre-captured Unity and Blender numeric effect samples.")
    parser.add_argument("unity", type=Path, help="Unity reference JSON")
    parser.add_argument("blender", type=Path, help="Blender candidate JSON")
    args = parser.parse_args(argv)
    try:
        captures = [json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
                    for path in (args.unity, args.blender)]
        differences = compare(*captures)
    except (OSError, ValueError) as exc:
        print(f"Not comparable: {exc}", file=sys.stderr)
        return 2
    if differences:
        print("\n".join(differences))
        return 1
    print("Recorded samples match; provenance, renderer output, and unsampled behavior were not verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
