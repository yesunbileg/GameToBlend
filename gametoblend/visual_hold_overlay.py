"""Apply explicit lineage-pinned review marks to an immutable routing snapshot.

This changes work order only; it never decides that a HOLD is resolved or
generates a mark from the text in a queue.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from .visual_hold_queue import _GROUPS, _ORDER, _SHA, _id, _mark_review, _reviewed_holds


def _unique(pairs):
    data = {}
    for k, v in pairs:
        if k in data:
            raise ValueError("duplicate routing JSON field")
        data[k] = v
    return data


def apply_reviews(
    queue: bytes, reviews: bytes, *, queue_pin: str, review_pin: str
) -> dict:
    if (
        not _SHA.fullmatch(queue_pin)
        or len(queue) > 64 * 1024**2
        or hashlib.sha256(queue).hexdigest() != queue_pin
    ):
        raise ValueError("routing snapshot digest mismatch")
    out = json.loads(queue, object_pairs_hook=_unique)
    if (
        not isinstance(out, dict)
        or type(out.get("schema_version")) is not int
        or out["schema_version"] != 1
        or not isinstance(out.get("rows"), list)
        or any(
            not isinstance(out.get(k), str) or not _SHA.fullmatch(out[k])
            for k in ("source_index_sha256", "scene_index_sha256", "ledger_sha256")
        )
    ):
        raise ValueError("invalid or unpinned routing snapshot")
    marks = _reviewed_holds(
        reviews, review_pin, out["source_index_sha256"], out["scene_index_sha256"]
    )
    seen = set()
    for row in out["rows"]:
        if (
            not isinstance(row, dict)
            or not _id(row.get("original_id"))
            or row["original_id"] in seen
            or row.get("status") != "HOLD"
            or row.get("routing") not in _ORDER
            or not isinstance(row.get("hold_group"), str)
            or row["hold_group"] not in _GROUPS
            or not isinstance(row.get("hold_reason"), str)
            or not isinstance(row.get("alternate_file"), str)
        ):
            raise ValueError("invalid or duplicate HOLD row")
        seen.add(row["original_id"])
        row["review_disposition"] = _mark_review(row, marks)
    out["rows"].sort(
        key=lambda r: (
            r["review_disposition"] == "WAIT_FOR_NEW_EVIDENCE",
            _ORDER.index(r["routing"]),
            r["hold_group"] != "INDEX_MATCH_NEEDS_NATIVE_QA",
            bool(r["alternate_file"]),
            r["original_id"],
        )
    )
    out["reviewed_holds_sha256"] = review_pin
    out["review_counts"] = dict(
        sorted(Counter(r["review_disposition"] for r in out["rows"]).items())
    )
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("queue", "reviews", "output"):
        p.add_argument("--" + field, type=Path, required=True)
    for field in ("queue-sha256", "reviews-sha256"):
        p.add_argument("--" + field, required=True)
    a = p.parse_args(argv)
    result = apply_reviews(
        a.queue.read_bytes(),
        a.reviews.read_bytes(),
        queue_pin=a.queue_sha256,
        review_pin=a.reviews_sha256,
    )
    with a.output.open("x", encoding="utf8") as f:
        json.dump(result, f, sort_keys=True, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
