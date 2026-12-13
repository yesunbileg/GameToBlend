"""Rebuild selected static drafts from an index and verify every published pair."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from gametoblend.analyzer import analyze
from gametoblend.cache import source_fingerprint
from gametoblend.common import Hold, artifact, file_hash, read
from gametoblend.pipeline import required_checks, run
from gametoblend.static_preview import draft_id


def audited_source_digest(source):
    """Hash the classified relative inputs, not the machine's absolute source path."""
    _, root, probe = analyze(source)
    return source_fingerprint("portable-source-audit", root, probe, ["static-preview-source-v1"])


def selection(index, shard):
    if index.get("errors"):
        raise ValueError("Source indexing failed. Resolve input errors before comparing draft coverage.")
    part, count = map(int, shard.split("/"))
    if not 1 <= part <= count:
        raise ValueError("Use a one-based shard such as 1/2")
    originals = {row["id"]: row for row in index["entries"] if row.get("static_preview_id")}
    drafts = {}
    for row in index["entries"]:
        if row["status"] != "SOURCE_PASS" or not row.get("static_preview"):
            continue
        uid = row["id"]
        source = row["static_preview"]["source_id"]
        original = originals.get(source, {})
        if (uid in drafts or draft_id(source) != uid or original.get("status") != "HOLD"
                or original.get("static_preview_id") != uid or not row["static_preview"]["omissions"]):
            raise ValueError(f"Invalid draft linkage for {uid}")
        drafts[uid] = source
    if len(originals) != len(drafts):
        raise ValueError("Incomplete original and draft pairs. Use the full static source index.")
    subset = {uid: drafts[uid] for uid in sorted(drafts)[part - 1::count]}
    if not subset:
        raise ValueError("No eligible drafts in this selection. Check --static-preview and --shard.")
    return subset


def verify(library, manifest, pairs):
    entries = {e["id"]: e for e in manifest["entries"]}
    expected = set(pairs) | set(pairs.values())
    if len(entries) != len(manifest["entries"]) or entries.keys() != expected:
        raise ValueError("Changed or incomplete selection. Reindex the source and inspect the new manifest.")
    failures, audited = [], {}
    for uid, original in pairs.items():
        row, held = entries[uid], entries[original]
        info = row.get("static_preview", {})
        if (held["status"] != "HOLD" or held.get("static_preview_id") != uid or info.get("source_id") != original
                or "file" in held or "preview" in held
                or not info.get("omissions") or read(artifact(library, held["report"])) != held):
            raise ValueError(f"Missing original HOLD or omission evidence for {uid}")
        evidence = audited[uid] = {"source_id": original, "status": row["status"],
                                   "original_report_sha256": file_hash(artifact(library, held["report"]))}
        if row["status"] == "HOLD":
            if "file" in row or "preview" in row or read(artifact(library, row["report"])) != row:
                raise ValueError(f"Invalid HOLD publication for {uid}")
            evidence["draft_report_sha256"] = file_hash(artifact(library, row["report"]))
            failures.append({"id": uid, "reasons": row["reasons"]})
            continue
        if (row["status"] != "PREVIEW" or not row["file"].startswith("PREVIEW/")
                or not required_checks(row, {}).issubset(row["qa"])):
            raise ValueError(f"Missing PREVIEW validation for {uid}")
        for key, digest in (("file", "sha256"), ("preview", "preview_sha256")):
            if file_hash(artifact(library, row[key])) != row[digest]:
                raise ValueError(f"Invalid {key} digest for {uid}")
        evidence.update(sha256=row["sha256"], preview_sha256=row["preview_sha256"])
    return {"selected": len(pairs), "original_holds": len(pairs), "verified_previews": len(pairs) - len(failures),
            "draft_holds": len(failures), "failed_drafts": failures, "audited_drafts": audited}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--index", required=True, type=Path, help="Full JSON from index --static-preview")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--permission-note", required=True)
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--shard", default="1/1", help="One-based partition of sorted draft IDs, e.g. 1/2")
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--expected-source-sha256", help="Trusted portable digest of the classified source inputs")
    args = parser.parse_args(argv)
    try:
        if args.db.resolve() == args.index.resolve():
            raise ValueError("Select a database separate from the source index")
        index_digest = file_hash(args.index)
        pairs = selection(read(args.index), args.shard)
        if file_hash(args.index) != index_digest:
            raise ValueError("Source index changed while being read.")
        source_digest = audited_source_digest(args.source)
        if args.expected_source_sha256 is not None and args.expected_source_sha256 != source_digest:
            raise ValueError("Live source content SHA-256 does not match the trusted digest.")
        library, manifest = run(
            args.source, args.output, args.db, args.permission_note,
            asset_id=list(pairs), static_preview=True, rebuild=args.rebuild, timeout=args.timeout,
            progress=lambda msg: print(msg, file=sys.stderr, flush=True),
        )
        result = verify(library, manifest, pairs)
        if audited_source_digest(args.source) != source_digest:
            raise ValueError("Source content changed during the draft audit; no shard receipt emitted.")
        result.update(library=str(library), revision=manifest["revision"], toolchain=manifest["toolchain"],
                      shard=args.shard, source_index_sha256=index_digest, source_content_sha256=source_digest,
                      inputs=dict(Counter(d["code"] for d in manifest.get("input_diagnostics", []))))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 2 if result["draft_holds"] else 0
    except (OSError, TypeError, ValueError, KeyError, RuntimeError, Hold) as exc:
        print(f"Draft audit failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
