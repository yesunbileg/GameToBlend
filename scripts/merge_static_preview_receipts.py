"""Check portable static-preview shard receipts against a pinned source index."""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

from gametoblend.common import file_hash, read
from scripts.verify_static_previews import selection

HEX_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


PUBLICATION_MODES = {"fresh", "reused"}


def merge_receipts(index, index_sha256, receipts, previous_preview_ids=(), *, expected_source_sha256=None,
                   expected_revision=None, require_fresh=False):
    """Reject missing, duplicated, or mixed shards; do not reinterpret a HOLD as passing."""
    expected = selection(index, "1/1")
    if not receipts:
        raise ValueError("No shard receipts supplied.")
    parts, seen, holds = set(), {}, set()
    modes = Counter()
    revision, toolchain = receipts[0]["revision"], receipts[0]["toolchain"]
    if not all(isinstance(value, str) and value.strip() for value in (revision, toolchain)):
        raise ValueError("Receipt is missing a converter revision or toolchain.")
    # A source-bound index pins the converter revision; a caller may pin one explicitly too.
    if "index_schema" in index and revision != index.get("revision"):
        raise ValueError("Receipt converter revision differs from the source index revision.")
    if expected_revision is not None and revision != expected_revision:
        raise ValueError("Receipt converter revision differs from the trusted revision.")
    count = len(receipts)
    source_sha256 = receipts[0].get("source_content_sha256")
    if source_sha256 is not None and (not isinstance(source_sha256, str) or not HEX_SHA256.fullmatch(source_sha256)):
        raise ValueError("Receipt has an invalid source content SHA-256.")
    if expected_source_sha256 is not None and source_sha256 != expected_source_sha256:
        raise ValueError("Receipt does not match the trusted source content SHA-256.")
    for r in receipts:
        part, denominator = map(int, r["shard"].split("/"))
        if denominator != count or not 1 <= part <= count or part in parts:
            raise ValueError("Missing, duplicate or incompatible shard.")
        parts.add(part)
        if r["source_index_sha256"] != index_sha256:
            raise ValueError("Receipt has a different source index SHA-256.")
        if r.get("source_content_sha256") != source_sha256:
            raise ValueError("Receipt source content hashes differ or mix legacy and pinned shards.")
        if r["revision"] != revision:
            raise ValueError("Receipt converter revisions differ.")
        if r["toolchain"] != toolchain:
            raise ValueError("Receipt toolchains differ.")
        mode = r.get("publication", "unrecorded")
        if "publication" in r and mode not in PUBLICATION_MODES:
            raise ValueError("Receipt has an invalid publication mode.")
        if require_fresh and mode != "fresh":
            raise ValueError("Receipt does not come from a fresh rebuild.")
        modes[mode] += 1
        wanted = {uid: expected[uid] for uid in sorted(expected)[part-1::count]}
        entries = r["audited_drafts"]
        if entries.keys() != wanted.keys() or seen.keys() & entries.keys():
            raise ValueError("Shard draft IDs do not exactly match the partition.")
        reported_holds = [x["id"] for x in r["failed_drafts"]]
        local_holds = set()
        for uid, record in entries.items():
            if record["source_id"] != wanted[uid]:
                raise ValueError(f"Receipt source owner differs for {uid}.")
            status = record["status"]
            if status == "HOLD":
                local_holds.add(uid)
                required = {"draft_report_sha256"}
            elif status == "PREVIEW":
                required = {"sha256", "preview_sha256"}
            else:
                raise ValueError(f"Unverified draft status for {uid}.")
            required.add("original_report_sha256")
            if set(record) != required | {"status", "source_id"} or not all(
                HEX_SHA256.fullmatch(record[k]) for k in required
            ):
                raise ValueError(f"Missing or invalid recorded hashes for {uid}.")
        if (local_holds != set(reported_holds) or len(reported_holds) != len(local_holds)
                or r["selected"] != len(wanted) or r["original_holds"] != len(wanted)
                or r["draft_holds"] != len(local_holds)
                or r["verified_previews"] != len(wanted) - len(local_holds)):
            raise ValueError("Receipt status counts disagree.")
        holds.update(local_holds)
        seen.update(entries)
    if seen.keys() != expected.keys():
        raise ValueError("Receipts do not cover one complete converter revision.")
    previous = set(previous_preview_ids)
    if not previous <= expected.keys():
        raise ValueError("Previous preview IDs include assets outside this index.")
    return {"selected": len(expected), "original_holds": len(expected),
            "verified_previews": len(expected) - len(holds), "draft_holds": len(holds),
            "held_ids": sorted(holds), "regressions": sorted(previous & holds),
            "baseline_ids_supplied": len(previous), "source_index_sha256": index_sha256,
            "source_content_sha256": source_sha256, "publication_modes": dict(sorted(modes.items())),
            "revision": revision, "toolchain": toolchain, "audited_drafts": dict(sorted(seen.items()))}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("receipts", nargs="+", type=Path)
    parser.add_argument("--previous-previews", type=Path, help="JSON list of earlier verified PREVIEW IDs")
    parser.add_argument("--expected-source-sha256", help="Require the trusted source digest on every shard")
    parser.add_argument("--expected-revision", help="Require this trusted converter revision on every shard")
    parser.add_argument("--require-fresh", action="store_true",
                        help="Reject shards that reused an earlier verified publication")
    args = parser.parse_args(argv)
    try:
        digest = file_hash(args.index)
        index = read(args.index)
        if file_hash(args.index) != digest:
            raise ValueError("Source index changed while being read.")
        previous = read(args.previous_previews) if args.previous_previews else ()
        if not isinstance(previous, (list, tuple)):
            raise ValueError("Previous previews must be a JSON list.")
        result = merge_receipts(index, digest, [read(path) for path in args.receipts], previous,
                                expected_source_sha256=args.expected_source_sha256,
                                expected_revision=args.expected_revision, require_fresh=args.require_fresh)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 2 if result["draft_holds"] else 0
    except (OSError, TypeError, ValueError, KeyError) as exc:
        print(f"Draft receipt audit failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
