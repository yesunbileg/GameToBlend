"""Count original native GameObject HOLD evidence once per stable source ID."""
import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

_RULES = (
    ("canvas_renderer", r"uses CanvasRenderer"),
    ("shadows_only", r"ShadowsOnly"),
    ("repeated_triangles_without_normals", r"(?:repeated|duplicate) triangle.*(?:missing|no |without|need ).*normals"),
    ("repeated_triangles", r"(?:repeated|duplicate) triangle"),
    ("no_recoverable_mesh", r"(?:no|without) (?:reconstructable |recoverable |supported |usable |renderable |visible )?(?:source )?mesh|contains no .*geometry"),
    ("root_motion", r"root.motion|generic root transform"),
    ("animation", r"Clip ['\"]|animation binding"),
    ("procedural_ao_shadow", r"sphere-driven ambient occlusion"),
    ("vfx", r"ParticleSystem|unsupported VFX|runtime effect"),
    ("missing_source_uv", r"needs UV[0-7]|missing (?:source )?UV"),
    ("missing_vertex_color", r"requires authored vertex colors"),
)


def primary(reason):
    for label, expr in _RULES:
        if re.search(expr, reason, re.IGNORECASE):
            return label
    return "other"


def census(document):
    seen, held = set(), set()
    first, draft_refusals, diagnostics = defaultdict(list), defaultdict(list), defaultdict(list)
    for entry in document["entries"]:
        source = entry.get("source") or {}
        # A static draft is intentionally a different entry ID with the same source.
        if source.get("class") != "GameObject" or source.get("id") != entry.get("id"):
            continue
        uid = entry["id"]
        if not isinstance(uid, str) or not uid or uid in seen:
            raise ValueError("Missing or duplicate original GameObject source ID")
        seen.add(uid)
        if entry["status"] != "HOLD":
            continue
        held.add(uid)
        reasons = entry.get("reasons") or [""]
        first[primary(reasons[0])].append(uid)
        if refusal := entry.get("static_preview_error"):
            draft_refusals[primary(refusal)].append(uid)
        codes = {d["code"] for d in entry.get("diagnostics", ()) if d.get("disposition") == "hold"}
        for code in sorted(codes):
            diagnostics[code].append(uid)
    return {"original_gameobjects": len(seen), "held_gameobjects": len(held),
            "primary": {k: sorted(v) for k, v in sorted(first.items())},
            "static_draft_refusals": {k: sorted(v) for k, v in sorted(draft_refusals.items())},
            "diagnostic_ids": {k: sorted(v) for k, v in sorted(diagnostics.items())}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path, help="Local GameToBlend source-index JSON")
    args = parser.parse_args()
    with args.index.open(encoding="utf-8") as data:
        report = census(json.load(data))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
