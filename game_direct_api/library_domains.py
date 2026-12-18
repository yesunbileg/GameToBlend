"""Portable checks for the complete source-only census and all map dispositions."""

from collections import Counter, defaultdict
import gzip
import shutil

from examples.worm_pilot.qa_privacy import matches

from . import dots, library_gate as gate, library_links as links, scenes
from .dots import require

CORE_REPORTS = ("texture-census.json", "rig-census.json")
MAP_REPORTS = ("scene-census.json", "scene-placements.jsonl.gz")
REPORTS = CORE_REPORTS + MAP_REPORTS
MAX_REPORT = 64 << 20


def copy_report(source, dest):
    sha = gate.file_hash(source)
    require(0 < source.stat().st_size <= MAX_REPORT, "unexpected domain report size")
    if source.suffix != ".gz":
        require(not any(matches(source.read_bytes()).values()), "private path in domain evidence")
    with source.open("rb") as src, dest.open("xb") as out:
        shutil.copyfileobj(src, out)
    require(gate.file_hash(dest) == sha == gate.file_hash(source), "domain evidence changed")
    return sha


def verify_private_maps(base, summary):
    """Prove the compact, public ledger is a lossless per-placement projection."""
    from .scene_complete import _emit_ledger

    class Compare:
        def write(self, raw):
            require(
                len(raw) <= 1 << 20 and stream.read(len(raw)) == raw, "scene ledger differs from report"
            )

    written = set()
    compare = Compare()
    with gzip.open(gate.confined(base, "placements.jsonl.gz"), "rb") as stream:
        for item in summary["scenes"]:
            key = gate.hex_id(item["scene_id"])
            path = gate.confined(base, key + "/report.json")
            require(
                gate.file_hash(path) == item["report_sha256"] and 0 < path.stat().st_size <= MAX_REPORT,
                "unverified scene report",
            )
            report = dots.loads(path.read_bytes())
            require(
                report["scene_id"] == key
                and report["member"] == item["member"]
                and len(report["placements"]) + len(report["omitted"]) == item["renderer_count"]
                and len(written) + item["renderer_count"] <= 117268,
                "wrong scene report length",
            )
            _emit_ledger(compare, report, written)
        require(
            not stream.read(1) and len(written) == summary["placements"], "extra scene ledger entries"
        )


def stage_reports(plan, stage):
    sources = (plan.texture_report, plan.rig / "rig-census.json")
    if plan.skip_maps:
        return {
            name: copy_report(src, stage / "Reports" / name)
            for src, name in zip(sources, CORE_REPORTS, strict=True)
        }

    base = plan.scene / "scenes"
    summary_file = gate.confined(base, "summary.json")
    summary_sha = gate.file_hash(summary_file)
    summary = gate.document(base, "summary.json")
    verify_private_maps(base, summary)
    sources += (summary_file, gate.confined(base, "placements.jsonl.gz"))
    staged = {
        name: copy_report(src, stage / "Reports" / name)
        for src, name in zip(sources, REPORTS, strict=True)
    }
    require(
        staged["scene-census.json"] == summary_sha
        and staged["scene-placements.jsonl.gz"] == summary["ledger_sha256"],
        "scene records changed at staging",
    )
    return staged


def textures(db, root):
    from .texture_v2 import validate_census

    data = gate.document(root, "Reports/texture-census.json")
    validate_census(data, complete=True)
    index = {r["texture_id"]: r for r in data["rows"]}
    require(
        {key: r["object_sha256"] for key, r in index.items()}
        == dict(db.execute("SELECT id,sha256 FROM assets WHERE kind='texture'")),
        "unbound texture row",
    )
    return index


def ledger(path):
    """Bound both compressed expansion and row count. No projection of missing inputs."""
    seen, renderers = set(), set()
    total = 0
    with gzip.open(path, "rb") as stream:
        while raw := stream.readline((1 << 20) + 1):
            total += len(raw)
            require(
                total <= 256 << 20 and len(raw) <= 1 << 20 and raw.endswith(b"\n") and len(seen) < 117268,
                "invalid map ledger bounds",
            )
            row = dots.loads(raw)
            require(
                row["game_id"] == gate.GAME
                and row["build_id"] == gate.BUILD
                and row["scene_id"] == scenes.scene_id(row)
                and row["status"] in ("PREVIEW", "HOLD", "NOT_RUN_BUDGET", "FAILED")
                and isinstance(row["reason"], str)
                and row["reason"].strip()
                and type(row["active"]) is bool
                and type(row["enabled"]) is bool
                and isinstance(row["lod"], list),
                "incorrect map ledger scope",
            )
            if row["status"] == "PREVIEW":
                gate.hex_id(row["variant_id"])
            else:
                require(row["variant_id"] is None, "omitted map row with a visual key")
            require(
                dots.asset_id(dict(row, path_id=row["owner_path_id"])) == row["owner_id"]
                and dots.asset_id(dict(row, path_id=row["renderer_path_id"])) == row["renderer_id"]
                and row["owner_id"] not in seen
                and row["renderer_id"] not in renderers,
                "altered or duplicate map source",
            )
            seen.add(row["owner_id"])
            renderers.add(row["renderer_id"])
            yield row


def verify_maps(db, root):
    data = gate.document(root, "Reports/scene-census.json")
    path = gate.confined(root, "Reports/scene-placements.jsonl.gz")
    require(
        data["schema"] == "gdatb.scene_census.v2"
        and data["build_id"] == gate.BUILD
        and data["game_id"] == gate.GAME
        and data["runtime_verified"] is False
        and data["ready"] == 0
        and data["ledger_sha256"] == gate.file_hash(path)
        and data["transforms"] == 141080 == sum(r["transforms"] for r in data["scenes"]),
        "wrong map ledger",
    )
    info = {r["member"]: r for r in data["scenes"]}
    require(
        len(info) == len(data["scenes"]) == 50
        and {m: r["renderer_count"] for m, r in info.items()}
        == dict(db.execute("SELECT member,expected FROM scenes")),
        "map coverage mismatch",
    )
    rows = {
        r[0]: r[1:]
        for r in db.execute("""SELECT p.owner_id,p.scene,p.source_sha256,p.path_id,p.renderer_id,
              m.renderer_id,m.variant_id,m.instance_id FROM placements p
              LEFT JOIN map_placements m ON m.owner_id=p.owner_id""")
    }
    statuses = Counter()
    by_member = defaultdict(Counter)
    reasons = defaultdict(Counter)
    unique = set()
    for row in ledger(path):
        member = row["member"]
        expected = rows.pop(row["owner_id"], None)
        require(
            expected
            and expected[:3] == (member, row["source_sha256"], row["owner_path_id"])
            and expected[3] in (None, row["renderer_id"])
            and row["source_sha256"] == info[member]["source_sha256"]
            and row["scene_id"] == info[member]["scene_id"],
            "map and catalog owner mismatch",
        )
        status = row["status"]
        if status == "PREVIEW":
            require(
                expected[4:]
                == (
                    row["renderer_id"],
                    row["variant_id"],
                    dots.asset_id(dict(row, path_id=row["transform_path_id"])),
                )
                and row["active"]
                and row["enabled"],
                "map renderer not placed",
            )
            unique.add(row["variant_id"])
        else:
            require(expected[4:] == (None, None, None), "omitted renderer present")
            reasons[member][row["reason"]] += 1
        statuses[status] += 1
        by_member[member][status] += 1
    require(
        not rows
        and statuses.total() == data["placements"] == 117268
        and statuses["PREVIEW"] == data["placed"] == 117268 - data["omitted"]
        and len(unique) == data["variants"] == data["placed"] - data["repeated_links"]
        and statuses == Counter(data["status_counts"]),
        "wrong map rollup",
    )
    files = dict(db.execute("SELECT source_id,sha256 FROM collections WHERE category='Maps'"))
    for name, summary in info.items():
        counts = by_member[name]
        require(
            counts.total() == summary["renderer_count"]
            and counts["PREVIEW"] == summary["placed"]
            and counts - Counter(PREVIEW=counts["PREVIEW"]) == Counter(summary["omissions"])
            and reasons[name] == Counter(summary["reasons"])
            and files.pop(summary["scene_id"], None) == summary["sha256"]
            and bool(summary["sha256"]) == bool(summary["placed"]),
            "map scope or omission mismatch",
        )
    require(not files, "orphan scene file")
    return data["status_counts"]


def recompose_rigs(data, docs):
    """Derive all outcome fields from the original census and verified reports."""
    from .rig_complete import _summary

    before = gate.digest(gate.encode(data))
    result = _summary(data, docs)
    require(
        gate.encode(result) == gate.encode(data["summary"]) and gate.digest(gate.encode(data)) == before,
        "recomputed rig coverage or source assignment mismatch",
    )


def verify_rigs(db, root):
    from .rig_complete import validate_discovery

    path = gate.confined(root, "Reports/rig-census.json")
    require(0 < path.stat().st_size <= MAX_REPORT, "unbounded rig ledger")
    data = dots.loads(path.read_bytes())
    counts = validate_discovery(data)
    summary = data["summary"]
    require(
        all(summary[k] == n for k, n in counts.items())
        and summary["ready"] == 0
        and summary["runtime_verified"] is False,
        "wrong rig summary",
    )
    for table, kind, n in (
        ("avatars", "rig", 555),
        ("clips", "action", 2538),
        ("controllers", "controller", 609),
    ):
        require(
            len(data[table]) == n
            and {r["id"]: r["sha256"] for r in data[table]}
            == dict(db.execute("SELECT id,sha256 FROM assets WHERE kind=?", (kind,))),
            "wrong " + table,
        )
    profiles = set()
    docs = []
    clips = Counter()
    bindings = {}
    represented = defaultdict(set)
    for (receipt,) in db.execute("SELECT receipt FROM collections WHERE category='Characters'"):
        doc = gate.document(root, receipt)["source_report"]
        docs.append(doc)
        keys = doc["direct_ids"]
        require(doc["profile"] not in profiles, "duplicate character profile")
        profiles.add(doc["profile"])
        for role in ("avatar", "animator", "controller", "base_controller"):
            for key in keys.get(role, []):
                represented[key].add(doc["profile"])
        for key in keys["clip"]:
            clips[key] += 1
            binding = keys["animator"][0], key
            require(binding not in bindings, "duplicate motion assignment")
            bindings[binding] = doc["profile"]
    for group in ("avatars", "controllers", "animators"):
        for entry in data[group]:
            target = sorted(represented[entry["id"]])
            require(
                entry.get("preview_profiles", []) == target
                and entry["status"] == ("PREVIEW" if target else "HOLD"),
                "unearned rig coverage",
            )
    for clip in data["clips"]:
        require(
            clip["preview_assignments"] == clips[clip["id"]]
            and clip["status"] == ("PREVIEW" if clips[clip["id"]] else "HOLD"),
            "wrong exported clip",
        )
    for pair in data["candidates"]:
        profile = bindings.pop((pair["animator_id"], pair["clip_id"]), None)
        require(
            pair.get("preview_profile") == profile
            and pair["status"] == ("PREVIEW" if profile else "HOLD"),
            "missed or duplicated animation target",
        )
    require(
        not bindings
        and len(profiles) == summary["preview_profiles"]
        and clips.total() == summary["preview_assignments"]
        and len(clips) == summary["preview_unique_clips"],
        "wrong rig assignment counts",
    )
    recompose_rigs(data, docs)
    return summary


def coverage(db, root, texture_rows):
    """Count actual packed uses separately from successfully decoded source textures."""
    represented = set()
    exact = set()
    alternate = set()
    uses = 0
    for (rel,) in db.execute("SELECT receipt FROM variants WHERE path IS NOT NULL"):
        uses_for_asset = gate.document(root, rel)["inputs"]["exchange"]["job"]["texture_roles"]
        for role in uses_for_asset:
            key = role["texture_id"]
            require(texture_rows[key]["descriptor"]["sha256"] == role["sha256"], "wrong role SHA")
            represented.add(key)
            exact.add(key)
            uses += 1
    static = len(represented)
    for (rel,) in db.execute("SELECT receipt FROM collections"):
        packed = gate.document(root, rel)["browser"]["packed"]
        for key, sha in packed.items():
            require(texture_rows[key]["status"] == "DECODED", "unproved collection image")
            if texture_rows[key]["descriptor"]["sha256"] == sha:
                exact.add(key)
            else:
                alternate.add(key)
            represented.add(key)
    require(
        represented
        == {
            r[0]
            for r in db.execute("""SELECT DISTINCT s.source_id FROM source_links s
             JOIN assets a ON s.source_id=a.id JOIN artifact_receipts r ON s.artifact=r.id
             WHERE r.path IS NOT NULL AND a.kind='texture'""")
        },
        "catalog packed image discrepancy",
    )
    return dict(
        decoded=669,
        held=5,
        distinct_bound_textures=len(represented),
        distinct_static_images=static,
        static_role_uses=uses,
        distinct_exact_encoded_images=len(exact),
        alternate_encoding_ids=sorted(alternate),
    )


def map_requested(stats):
    # A pre-flag catalog was always built with the complete map projection step.
    requested = stats.get("maps_requested", True)
    require(type(requested) is bool, "invalid map scope")
    return requested


def verify_map_scope(db, root, *, requested):
    if requested:
        return verify_maps(db, root)
    for name in MAP_REPORTS:
        path = root / "Reports" / name
        require(not path.exists() and not path.is_symlink(), "unexpected excluded map report")
    require(
        db.execute("SELECT 1 FROM collections WHERE category='Maps' LIMIT 1").fetchone() is None
        and db.execute("SELECT 1 FROM map_placements LIMIT 1").fetchone() is None,
        "unexpected excluded map output",
    )
    # Excluded is not HOLD, FAILED, or an attempted map with zero placements.
    return {}


def run_scope(stats):
    """A --complete request does not by itself prove an unbounded run."""
    requested = map_requested(stats)
    cap = stats["static_job_limit"]
    require(cap is None or (type(cap) is int and cap > 0), "wrong static job limit")
    deferred = any(
        stats[label].get(state, 0)
        for label in ("variants", "maps")
        for state in ("FAILED", "NOT_RUN_BUDGET")
    )
    return dict(
        bounded=cap is not None,
        all_supported_attempted=bool(
            requested and cap is None and stats["profile"] == "expanded" and not deferred
        ),
    )


def verified_totals(db, root, stats):
    from .library_blender import catalog_text

    require(
        stats.get("complete") is True
        and stats.get("catalog_version") == 2
        and gate.confined(root, "blender_assets.cats.txt").read_bytes() == catalog_text(True).encode(),
        "wrong complete catalog or tags",
    )
    metadata = dict(db.execute("SELECT key,value FROM metadata"))
    require(
        {
            "schema",
            "game_id",
            "build_id",
            "tools",
            "batch_sha256",
            "profile",
            "workers",
            "runtime_verified",
            "catalog_version",
            "recipes",
            "complete",
            "static_job_limit",
            "domain_reports",
        }
        | {k for k in ("coverage_version", "maps_requested") if k in stats}
        == set(metadata)
        and all(gate.encode(stats[k]).decode().strip() == v for k, v in metadata.items()),
        "wrong catalog metadata",
    )
    requested = map_requested(stats)
    reports = stats["domain_reports"]
    require(
        sorted(reports) == sorted(REPORTS if requested else CORE_REPORTS)
        and all(gate.file_hash(gate.confined(root, "Reports/" + k)) == sha for k, sha in reports.items()),
        "missing or changed domain reports",
    )
    batch = gate.document(root, "Reports/batch.json")
    require(
        batch["build_id"] == gate.BUILD
        and batch["profile"] == stats["profile"]
        and batch["recipe"]["texture_census_sha256"] == reports["texture-census.json"]
        and gate.file_hash(gate.confined(root, "Reports/batch.json")) == stats["batch_sha256"]
        and batch["candidate_placements"] == stats["candidate_placements"]
        and batch["metadata_holds"] == stats["held_placements"]
        and batch["unique_variants"] == stats["distinct_variants"]
        and batch["alias_count"] == stats["aliases"]
        and batch["unique_meshes"] == stats["distinct_meshes"]
        and batch["candidate_placements"] + batch["metadata_holds"] == stats["placements"] == 117268
        and batch["unique_variants"] + batch["alias_count"] == batch["candidate_placements"]
        and batch["unique_variants"] + stats["prefab_variants"] == sum(stats["variants"].values())
        and batch["catalog_assets"] == stats["assets"] == 16275
        and stats["scenes"] == 50,
        "inconsistent or incomplete domain accounting",
    )
    verified_maps = verify_map_scope(db, root, requested=requested)
    return dict(
        **run_scope(dict(stats, maps=verified_maps)),
        prefabs=links.verify_roots(db),
        maps=verified_maps,
        rigs=verify_rigs(db, root),
        textures=coverage(db, root, textures(db, root)),
    )
