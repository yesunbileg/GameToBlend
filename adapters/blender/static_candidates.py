"""List metadata candidates from local GDATB status and instances JSON files.

This filter does not run the backend, read payloads or write any assets.
"""
import argparse
import json
from pathlib import Path
import re

if __package__:
    from .proof_static import candidate_ids, parse_json
else:
    from proof_static import candidate_ids, parse_json


def candidates(page, status):
    """Process one bounded GET /v1/instances response without name-based joins."""
    if not (isinstance(status, dict) and status.get("game") == "wz2"
            and isinstance(status.get("build"), str) and re.fullmatch("[0-9a-f]{64}", status["build"])
            and type(status.get("verified_sources")) is int and status["verified_sources"] > 0):
        raise ValueError("invalid source status")
    if not isinstance(page, dict) or page.get("evidence") != "SERIALIZED_SCENE":
        raise ValueError("expected serialized scene page")
    total, offset, rows = (page.get(k) for k in ("total", "offset", "items"))
    if not (type(total) is int and type(offset) is int and 0 <= offset <= total
            and isinstance(rows, list) and len(rows) <= min(32, total - offset)
            and (rows or offset == total)):
        raise ValueError("invalid instances page")

    choices, held = [], []
    for index, row in enumerate(rows, offset):
        try:
            choices.append(candidate_ids(status, row))
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError) as error:
            message = str(error) if isinstance(error, ValueError) else ""
            reason = message.removeprefix("static packet: ") if message.startswith("static packet: ") else "invalid selection"
            held.append(dict(offset=index, reason=reason))
    end = offset + len(rows)
    return dict(scope="SERIALIZED_METADATA_ONLY", build=status["build"], ready=False,
                runtime_verified=False, candidates=choices, held=held,
                next_offset=end if end < total else None)


def _read(path, limit):
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected a regular JSON file")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("response too large; request a smaller page")
    return parse_json(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("status", type=Path)
    parser.add_argument("instances", type=Path)
    args = parser.parse_args()
    try:
        result = candidates(_read(args.instances, 32 << 20), _read(args.status, 1 << 20))
        print(json.dumps(result, separators=(",", ":")))
    except (OSError, ValueError, RecursionError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
