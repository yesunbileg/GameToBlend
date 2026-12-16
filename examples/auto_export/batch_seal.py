"""Project a verified private batch to DOTS; read back every row, not totals alone."""
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

import auto_export as batch
from game_direct_api import dots
from game_direct_api.static_archive import materialized
from game_direct_api.static_packets import PROFILE, packet_proof, texture_catalog
import qa_auto_ledger as qa
from resume import cache_key, POLICY
import verify_parallel

STREAMS = ("jobs.jsonl", "records.jsonl", "receipts.jsonl", "placements.jsonl")
PINS = ("census/summary.json", "batch/summary.json", "batch/outcome.jsonl",
        "batch/concurrency.jsonl", *STREAMS)
SCOPE = "object-local only; no world placement, lightmaps, runtime, animation or complete shader proof"


def _exchange(case, outcome, recipe):
    ids = {key: case[key] for key in (*qa.IDS, "source_sha256", "dependency_sha256", "shader_id",
                                      "shader_sha256", "slot", "variant_id", "instances")}
    ids.update({k:case[k] for k in PROFILE if k in case})
    job = dict(ids, game_id="wz2", build_id=recipe["build"], recipe_version=recipe["recipe_version"],
               ordinal=outcome["ordinal"], encoding=recipe["encoding"], blender_version=recipe["blender_version"])
    result = dict(job, status=dots.status(outcome["status"]), runtime_verified=False,
                  reason=outcome.get("reason", SCOPE), sha256=None, asset_path=None)
    checks = {}
    if result["status"] == "PREVIEW":
        result.update(sha256=outcome["artifact_sha256"], asset_path="batch/"+outcome["asset_path"],
                      receipt_sha256=outcome["receipt_sha256"], rgb_sha256=outcome["rgb_sha256"],
                      cache_key=outcome["cache_key"], cache=outcome["cache"], name=outcome["name"])
        checks = dict(scripts_off_reopen=True, fresh_object_append=True, base_color=True,
                      private_paths=False, native_manifest_sha256=outcome["native_manifest_sha256"],
                      packed_texture_sha256=outcome["packed_texture_sha256"])
        if "packet_job_sha256" in outcome:
            checks.update(packet_job_sha256=outcome["packet_job_sha256"],
                          packet_receipt_sha256=outcome["packet_receipt_sha256"])
        if "emission_texture_id" in case:
            checks["packed_emission_sha256"] = outcome["packed_emission_sha256"]
        if "ao_texture_id" in case:
            checks["packed_ao_sha256"] = outcome["packed_ao_sha256"]
    return (dict(job, schema="gdatb.job.v1"), dict(result, schema="gdatb.result.v1"),
            dict(result, schema="gdatb.receipt.v1", checks=checks))


def _readback(root, recipe, create=False):
    """A result is a single verified local variant, not a proof for every alias."""
    qa.need(recipe["recipe_version"] == POLICY and recipe["build"] == qa.KNOWN_BUILD
            and recipe["encoding"] == "PNG" and qa.h(recipe["toolchain_sha256"]),
            "unknown source or output recipe")
    p = qa.dirpath(root / "batch")
    catalog = qa.dirpath(root / "census")
    base, groups, metadata = qa.census(catalog, recipe["build"], True)
    audited = qa.run(p, base, groups, metadata)
    census = qa.doc(catalog / "summary.json")
    profile = census["profile"]
    for flag in ("supplemental","supplemental_tint"):
        qa.need((flag in census) == (recipe.get(flag) is True), "changed supplemental selection")
    retained = recipe.get("retain_packets") is True
    texture_rows = texture_catalog(root,recipe)
    kept = set()
    summary = qa.doc(p / "summary.json")
    if audited["preview_verified"]:
        verify_parallel.verify_one(p, base, groups, metadata, report=audited)
    summary_stats = Counter()
    grouped = {}
    seen = {}
    cache = Counter()
    mapped = Counter()
    with ExitStack() as stack:
        mode = "xb" if create else "rb"
        streams = [stack.enter_context((root / name).open(mode)) for name in STREAMS]

        def emit(stream, row):
            if "schema" in row:
                dots.validate(row, base["build"])
            line = batch.encode(row)
            qa.need(len(line) <= qa.MAX_LINE, "oversized exchange row")
            if create:
                qa.need(stream.write(line) == len(line), "short DOTS stream")
            else:
                qa.need(stream.readline(qa.MAX_LINE+1) == line, "foreign or changed DOTS row")

        outcomes = batch.rows(p / "outcome.jsonl")
        for i, vid in enumerate(sorted(groups)):
            row = next(outcomes, None)
            qa.need(row and row["variant_id"] == vid and type(row["ordinal"]) is int
                    and row["ordinal"] == i, "ordinal/variant mismatch")
            case = groups[vid]
            dual = "emission_texture_id" in case
            profile_name = "emission" if dual else "diffuse"
            if case.get("typed_slots") is True:
                profile_name = ("supplemental_ao" if "ao_texture_id" in case else
                                "supplemental_tint" if case.get("supplemental_tint") else "supplemental_nofog")
            cohort = grouped.setdefault(profile_name, Counter())
            cohort["placements"] += case["instances"]
            cohort["variants"] += 1
            cohort[dots.status(row["status"])] += 1
            if row["status"] == "PREVIEW":
                leaf = p / "PREVIEW" / vid
                if retained:
                    packet_proof(root/"static-packets"/vid,case,row,recipe,texture_rows)
                    kept.add(vid)
                else:
                    qa.need(not {"packet_job_sha256","packet_receipt_sha256","texture_roles"}.intersection(row),
                            "packet proof without retention")
                qa.need(row["cache_key"] == cache_key(case, row["native_manifest_sha256"], recipe)
                        and row["cache"] in ("hit", "invalid", "miss", "retry")
                        and recipe["blender_version"] == "Blender " + qa.doc(leaf/"receipt.json")["blender"],
                        "cache or Blender version mismatch")
                cache[row["cache"]] += 1
                color = qa.doc(leaf / "rgb.json")
                with materialized(p, vid, row["artifact_sha256"], case=row) as asset:
                    summary_stats["blend_bytes"] += asset.stat().st_size
                cohort["uv_centroids"] += color["uv_centroids"]
                cohort["chromatic_centroids"] += color["chromatic"]
                if dual:
                    measured = color["slots"][0] if case.get("typed_slots") else color
                    cohort["nonzero_emission_centroids"] += measured["emission"]["nonzero_centroids"]
            job, result, receipt = _exchange(case, row, recipe)
            for stream, data in zip(streams[:3], (job, result, receipt), strict=True):
                emit(stream, data)
            seen[vid] = (result["sha256"], result["status"])
        qa.need(next(outcomes, None) is None, "surplus outcome")
        if retained:
            qa.need(kept == {p.name for p in qa.dirpath(root/"static-packets").iterdir()},
                    "surplus or missing retained packet")
        for placement in batch.rows(catalog / "instances.jsonl"):
            if placement["status"] != "CANDIDATE":
                continue
            vid = placement["variant_id"]
            digest, state = seen[vid]
            evidence = {k: placement[k] for k in (
                "scene", "offset", "owner_id", "renderer_id", "slot", "transform",
                "variant_id", "representative_owner_id", "dependency_sha256")}
            mapped[vid] += 1
            emit(streams[3], dict(evidence, status=state, sha256=digest, runtime_verified=False,
                                  scope="OBJECT_LOCAL_REFERENCE_NOT_PLACED"))
        qa.need(mapped == {vid: row["instances"] for vid, row in groups.items()}, "unmapped source placement")
        if not create:
            qa.need(all(not f.read(1) for f in streams), "surplus DOTS row")
    return dict(schema="gdatb.batch.v1", recipe=recipe, profile=profile,
                build_id=base["build"], verified_sources=base["verified_sources"],
                scene_placements=base["instances"], catalog_assets=base["assets"],
                candidate_placements=metadata["metadata_candidates"],
                metadata_holds=metadata["metadata_holds"], alias_count=metadata["alias_count"],
                unique_variants=len(groups), unique_meshes=len({c["mesh_id"] for c in groups.values()}),
                statuses={dots.status(k): v for k, v in audited["typed_state_counts"].items()},
                files_verified=audited["preview_verified"], ready=0, runtime_verified=False,
                retained_bytes=audited["retained_bytes"], blend_bytes=summary_stats["blend_bytes"],
                cache=dict(cache), cohorts=grouped, parallel=summary["parallel"], scope=SCOPE)


def _pins(root):
    return {file: qa.fh(root / file) for file in PINS}


def check_summary(report, rebuilt, execution_seconds):
    extras = {"files", "elapsed_seconds", "assets_per_second", "first_verified_seconds",
              "retries", "census_mode"}
    # JSON true and 1 compare equal in Python. Require the same typed projection.
    qa.need(set(report) == set(rebuilt) | extras
            and batch.encode({k:report[k] for k in rebuilt}) == batch.encode(rebuilt),
            "summary evidence differs from readback")
    elapsed, first = report["elapsed_seconds"], report["first_verified_seconds"]
    count = rebuilt["files_verified"]
    cache = rebuilt["cache"]
    qa.need(report["census_mode"] in ("fresh", "verified-copy")
            and qa.nat(report["retries"], rebuilt["unique_variants"])
            and report["retries"] >= cache.get("retry", 0) + cache.get("invalid", 0)
            and type(elapsed) in (int, float) and 0 < execution_seconds <= elapsed
            and ((not count and first is None)
                 or (count and type(first) in (int, float) and 0 <= first <= execution_seconds))
            and type(report["assets_per_second"]) in (int, float)
            and report["assets_per_second"] == round(count/elapsed, 6), "invalid summary telemetry")


def verify(root):
    root = qa.dirpath(Path(root))
    report = qa.doc(root / "summary.json")
    qa.need(_pins(root) == report["files"], "changed batch or census after seal")
    recomputed = _readback(root, report["recipe"])
    check_summary(report, recomputed, qa.doc(root / "batch/summary.json")["elapsed_seconds"])
    qa.need(report["files"] == _pins(root) and report == qa.doc(root/"summary.json"),
            "files altered during readback")
    return report


def seal(root, recipe, census_mode, progress, total, *, toolchain):
    report = _readback(root, recipe, create=True)
    # The root receipt is the *last* thing written. Verify exchange bytes,
    # including row counts and receipt links before allowing a consumer in.
    hashes = _pins(root)
    qa.need(report == _readback(root, recipe) and hashes == _pins(root), "changed run while sealing")
    qa.need(toolchain() == recipe["toolchain_sha256"], "toolchain changed during export")
    tick = progress.snapshot("complete", total)
    elapsed = tick["elapsed_seconds"]
    rebuilt = report.copy()
    report.update(files=hashes, census_mode=census_mode, first_verified_seconds=tick["first_verified_seconds"],
                  elapsed_seconds=elapsed, assets_per_second=round(report["files_verified"]/elapsed, 6)
                  if elapsed else 0., retries=tick["retries"])
    check_summary(report, rebuilt, qa.doc(root / "batch/summary.json")["elapsed_seconds"])
    with (root / "summary.json").open("xb") as out:
        data = batch.encode(report)
        qa.need(out.write(data) == len(data), "short run seal")
    return report
