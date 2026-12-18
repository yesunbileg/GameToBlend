"""Relational, portable catalog for the object-local Blender library.

Asset keys, renderer placements, visual variants and output files have
different denominators. Neither aliases nor raw inputs are exported objects.
"""

import sqlite3
import time
from collections import Counter
from contextlib import closing, nullcontext
from . import library_domains as domains, library_links as links

from . import library_collections as extras
from . import library_gate as gate
from .dots import STATUSES, require, validate
from .library_blender import CATEGORIES, checked_assets, tag, write_catalog


def create_tables(db):
    db.executescript("""
        PRAGMA user_version=1;
        PRAGMA foreign_keys=ON;
        CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
        CREATE TABLE scenes (member TEXT PRIMARY KEY, expected INTEGER NOT NULL) WITHOUT ROWID;
        CREATE TABLE assets (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, source_sha256 TEXT NOT NULL,
            member TEXT NOT NULL, path_id TEXT NOT NULL, media_id INTEGER, sha256 TEXT NOT NULL,
            route TEXT NOT NULL, reason TEXT NOT NULL
        ) WITHOUT ROWID;
        CREATE TABLE variants (
            id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, renderer_id TEXT NOT NULL, slot INTEGER NOT NULL,
            source_sha256 TEXT NOT NULL, dependency_sha256 TEXT NOT NULL, recipe TEXT NOT NULL,
            name TEXT NOT NULL, category TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL,
            worker_sha256 TEXT, path TEXT UNIQUE, sha256 TEXT, receipt TEXT, receipt_sha256 TEXT,
            runtime_verified INTEGER NOT NULL DEFAULT 0 CHECK(runtime_verified=0)
        ) WITHOUT ROWID;
        CREATE TABLE collections (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
            source_id TEXT NOT NULL, dependency_sha256 TEXT NOT NULL, tags TEXT NOT NULL,
            path TEXT UNIQUE NOT NULL, sha256 TEXT NOT NULL, receipt TEXT NOT NULL,
            receipt_sha256 TEXT NOT NULL, status TEXT NOT NULL CHECK(status='PREVIEW')
        ) WITHOUT ROWID;
        CREATE TABLE collection_dependencies (
            collection_id TEXT REFERENCES collections(id), asset_id TEXT REFERENCES assets(id),
            PRIMARY KEY (collection_id, asset_id)
        ) WITHOUT ROWID;
        CREATE TABLE dependencies (
            variant_id TEXT REFERENCES variants(id), role TEXT, asset_id TEXT REFERENCES assets(id),
            PRIMARY KEY (variant_id, role)
        ) WITHOUT ROWID;
        CREATE TABLE tags (
            variant_id TEXT REFERENCES variants(id), tag TEXT, PRIMARY KEY (variant_id, tag)
        ) WITHOUT ROWID;
        CREATE TABLE placements (
            owner_id TEXT PRIMARY KEY, name TEXT NOT NULL, source_sha256 TEXT NOT NULL,
            scene TEXT NOT NULL REFERENCES scenes(member), ordinal INTEGER NOT NULL,
            path_id TEXT NOT NULL, sha256 TEXT NOT NULL, renderer_id TEXT,
            variant_id TEXT REFERENCES variants(id), transform TEXT, hold_reason TEXT
        ) WITHOUT ROWID;
        CREATE VIEW searchable AS
        SELECT v.*, (SELECT group_concat(tag, ', ') FROM tags WHERE variant_id=v.id) AS tags
        FROM variants v WHERE v.path IS NOT NULL;
        CREATE VIEW placement_status AS
        SELECT p.*, coalesce(v.status,'HOLD') AS object_local_status,
               coalesce(v.reason,p.hold_reason) AS reason
        FROM placements p LEFT JOIN variants v ON p.variant_id=v.id;
    """)


def import_assets(db, rows, known, expected):
    counts = Counter()
    for i, row in enumerate(rows):
        require(
            row["scope"] == "catalog_asset"
            and row["offset"] == i
            and row["status"] in ("DEPENDENCY", "EXCLUDED", "HOLD"),
            "unexpected catalog route",
        )
        gate.check_source(row, row["id"], known)
        db.execute(
            "INSERT INTO assets VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                row["id"],
                row["name"],
                row["type"],
                row["source_sha256"],
                row["member"],
                row["path_id"],
                row["media_id"],
                gate.hex_id(row["sha256"]),
                row["status"],
                row["reason"],
            ),
        )
        counts[row["type"]] += 1
    require(dict(counts) == expected, "catalog gaps or unaccounted types")


def validate_placement(db, row, case, known):
    """Bind the exact renderer and all ordered slot dependencies; no name joins."""
    require(
        row["variant_id"] == case["variant_id"]
        and row["slot"] == case["slot"] == 0
        and row["representative_owner_id"] == case["owner_id"]
        and row["owner_path_id"] == row["path_id"]
        and row["shader_sha256"] == case["shader_sha256"],
        "wrong representative",
    )
    gate.check_source(dict(row, path_id=row["renderer_path_id"]), row["renderer_id"], known)
    tr = row["transform"]
    gate.check_source(dict(row, path_id=tr["path_id"]), tr["id"], known)
    fields = ["mesh_id", "material_id", "shader_id", "texture_id"]
    fields.extend(k for k in ("emission_texture_id", "ao_texture_id") if k in case)
    require([d[0] for d in row["dependencies"]] == fields, "dependency role order")
    require(
        gate.digest(gate.encode(["gdatb-slot-v1", 0, row["dependencies"]])[:-1])
        == row["dependency_sha256"]
        == case["dependency_sha256"],
        "dependency mismatch",
    )
    require(
        gate.digest(
            gate.encode(["gdatb-static-object-local-v2", gate.BUILD, row["dependency_sha256"]])[:-1]
        )
        == case["variant_id"],
        "variant mismatch",
    )
    for role, identity, source, sha in row["dependencies"]:
        require(case[role] == row[role] == identity, "wrong role identity")
        expected_kind = "texture" if role.endswith("texture_id") else role.removesuffix("_id")
        saved = db.execute(
            "SELECT kind,source_sha256,sha256 FROM assets WHERE id=?", (identity,)
        ).fetchone()
        require(saved == (expected_kind, source, sha), "catalog dependency mismatch")
        if role == "shader_id":
            require(row["shader_sha256"] == sha, "shader source mismatch")
    if case["owner_id"] == row["owner_id"]:
        require(
            row["renderer_id"] == case["renderer_id"] and row["source_sha256"] == case["source_sha256"],
            "owner links",
        )


def insert_variant(db, vid, r):
    state = gate.worker_state(r)
    db.execute(
        """INSERT INTO variants
        (id,owner_id,renderer_id,slot,source_sha256,dependency_sha256,recipe,
         name,category,status,reason,worker_sha256)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            vid,
            r["owner_id"],
            r["renderer_id"],
            r["slot"],
            r["source_sha256"],
            r["dependency_sha256"],
            r["recipe_version"],
            r.get("name") or "",
            "Props",
            state,
            r["reason"],
            r["sha256"],
        ),
    )


def import_placements(db, rows, known, scenes, variants):
    """Item identity is always source-based, even for filtered-out placements."""
    counts, aliases = Counter(), Counter()
    representatives = set()
    for scene in scenes:
        db.execute("INSERT INTO scenes VALUES (?,?)", (scene["scene"], scene["expected"]))
    for vid, r in variants.items():
        insert_variant(db, vid, r)
    for row in rows:
        scene, owner = row["scene"], row["owner_id"]
        require(
            row["scope"] == "scene_instance"
            and row["member"] == scene
            and counts[scene] == row["offset"],
            "non-contiguous scene rows",
        )
        gate.check_source(row, owner, known)
        counts[scene] += 1
        if row["status"] == "CANDIDATE":
            vid = row["variant_id"]
            require(vid in variants, "unreported candidate")
            case = variants[vid]
            validate_placement(db, row, case, known)
            aliases[vid] += 1
            if case["owner_id"] == owner:
                representatives.add(vid)
                for role, identity, _, _ in row["dependencies"]:
                    db.execute("INSERT INTO dependencies VALUES (?,?,?)", (vid, role, identity))
            renderer, transform, held = row["renderer_id"], gate.encode(row["transform"]).decode(), None
        else:
            require(row["status"] == "HOLD" and row["reason"], "unexpected metadata outcome")
            vid, renderer, transform, held = None, None, None, row["reason"]
        db.execute(
            "INSERT INTO placements VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                owner,
                row["name"],
                row["source_sha256"],
                scene,
                row["offset"],
                row["path_id"],
                gate.hex_id(row["sha256"]),
                renderer,
                vid,
                transform,
                held,
            ),
        )
    require(all(counts[s["scene"]] == s["expected"] for s in scenes), "missing placement")
    require(
        representatives == set(variants)
        and all(aliases[key] == row["instances"] for key, row in variants.items()),
        "missing aliases or owners",
    )


COVERAGE_VERSION = 2
REFERENCE_ONLY = frozenset(("shader", "controller"))


def _coverage_version(db, stats):
    row = db.execute("SELECT value FROM metadata WHERE key='coverage_version'").fetchone()
    if row is None:
        require("coverage_version" not in stats, "missing catalog coverage version")
        return 1  # Already published, sealed reports retain their historical accounting.
    version = stats.get("coverage_version")
    require(
        type(version) is int and version == COVERAGE_VERSION and row == (str(version),),
        "wrong coverage version",
    )
    return version


def _counts(db, *, coverage_version=COVERAGE_VERSION):
    variants = dict.fromkeys(STATUSES, 0)
    variants.update(db.execute("SELECT status, count(*) FROM variants GROUP BY status"))
    types = {}
    for kind, total, linked, represented, ready in db.execute("""
        WITH refs AS (
            SELECT d.asset_id AS asset_id, d.role!='shader_id' AS included,
                   v.status='READY' AS ready FROM dependencies d
            JOIN variants v ON d.variant_id=v.id WHERE v.path IS NOT NULL
            UNION ALL SELECT asset_id,1,0 FROM collection_dependencies
        ), merged AS (
            SELECT asset_id,max(included) AS used,max(ready) AS approved FROM refs GROUP BY asset_id
        )
        SELECT a.kind,count(*),count(m.asset_id),coalesce(sum(m.used),0),coalesce(sum(m.approved),0)
        FROM assets a LEFT JOIN merged m ON m.asset_id=a.id GROUP BY a.kind"""):
        if coverage_version == COVERAGE_VERSION and kind in REFERENCE_ONLY:
            # A Blender shader mapping or Action binding uses the source reference,
            # but does not export the native Unity shader or AnimatorController.
            represented = ready = 0
        types[kind] = dict(
            indexed=total,
            referenced=linked,
            converted_as_component=represented,
            ready=ready,
            converted_pct=round(100 * represented / total, 4),
            ready_pct=round(100 * ready / total, 4),
        )
    holds = {}
    for scope, query in {
        "placements": "SELECT hold_reason, count(*) FROM placements WHERE hold_reason IS NOT NULL GROUP BY 1",
        "catalog": "SELECT reason,count(*) FROM assets WHERE route='HOLD' GROUP BY 1",
        "variants": "SELECT reason,count(*) FROM variants WHERE status='HOLD' GROUP BY 1",
        "failed": "SELECT reason,count(*) FROM variants WHERE status='FAILED' GROUP BY 1",
    }.items():
        holds[scope] = dict(db.execute(query))
    return variants, types, holds


def _write(path, data):
    with path.open("xb") as f:
        f.write(gate.encode(data))


def _receipt(row, state, reason, checks, asset, output_hash, sources):
    ret = {
        key: row[key]
        for key in (
            "owner_id",
            "renderer_id",
            "slot",
            "source_sha256",
            "variant_id",
            "dependency_sha256",
            "recipe_version",
            "game_id",
            "build_id",
            "ordinal",
            "instances",
        )
    }
    ret.update(
        schema="gdatb.receipt.v1",
        status=state,
        reason=reason,
        checks=checks,
        asset_path=asset,
        sha256=output_hash,
        runtime_verified=False,
        inputs=sources,
    )
    return validate(ret, gate.BUILD)


def finalize(db, batch, stage, blender, variants, receipts, started, *, plan=None):
    """Restore at most the next group of eight private inputs through marking."""
    from contextlib import ExitStack
    from .static_archive import present

    if plan is None or not plan.compact:
        return _window(db, batch, stage, blender, variants, receipts, started, plan=plan)
    first = None
    keys = list(variants)
    for offset in range(0, len(keys), 8):
        window = keys[offset : offset + 8]
        rows = {key: variants[key] for key in window}
        jobs = {key: receipts[key] for key in window}
        with ExitStack() as inputs:
            for row in rows.values():
                if row["status"] == "PREVIEW" and row.get("source_scope") != "prefab":
                    path = inputs.enter_context(present(batch=batch, row=row))
                    require(path == batch / row["asset_path"], "unexpected restored path")
            elapsed = _window(db, batch, stage, blender, rows, jobs, started, plan=plan)
            if first is None:
                first = elapsed
    return first


def _window(db, batch, stage, blender, variants, receipts, started, *, plan=None):
    from . import library_admission as admission

    requests, outputs, producer = [], {}, {}
    first = None
    for vid, row in variants.items():
        if row["status"] != "PREVIEW":
            continue
        input_file, proof, rgb = gate.preview(batch, row)
        admission.preflight(row, receipts[vid], proof, rgb)
        extra = {}
        ready = False
        files = {}
        if plan:
            scope = admission.candidate(plan, batch, row, proof, rgb, input_file)
            ready = admission.approved(scope, row, proof, rgb)
            extra = dict(
                scope=scope,
                exchange=plan.exchange[vid],
                witness_bytes=admission.original_bytes(batch, row),
            )
            if scope:
                files.update(scope=scope, packet=str(batch / "static-packets" / vid))
        dest = stage / ("Props" if ready else "Preview/Props") / (vid + ".blend")
        metadata = tag(row, "Props", proof, ready=ready)
        requests.append(dict(source=str(input_file), target=str(dest), proof=proof, **files, **metadata))
        producer[vid] = (proof, rgb, metadata, dest, extra)
    for report in checked_assets(blender, requests, stage.parent):
        vid = report["variant_id"]
        require(vid not in outputs and vid in producer, "missing or duplicate QA result")
        outputs[vid] = report
        if "error" not in report:
            if first is None:
                first = round(time.monotonic() - started, 3)
            if plan:
                plan.retire(variants[vid], producer[vid][3], report["sha256"])
    require(outputs.keys() == producer.keys(), "unaccounted Blender jobs")
    for vid, row in variants.items():
        state, reason, name = gate.worker_state(row), row["reason"], row.get("name", "")
        sha = asset = None
        checks, sources = {}, dict(worker=row, worker_receipt=receipts[vid])
        if row["status"] == "PREVIEW":
            proof, rgb, metadata, dest, extra = producer[vid]
            qa = outputs[vid]
            sources.update(static=proof, rgb=rgb, browser=qa, **extra)
            if "error" in qa:
                state, reason = "FAILED", qa["error"]
            else:
                require(
                    "Blender " + qa["blender"] == row["blender_version"]
                    and proof["blender"] == qa["blender"],
                    "Blender changed",
                )
                if plan:
                    state, reason, checks = admission.reconcile(sources)
                else:
                    checks = dict(
                        qa["checks"],
                        source=True,
                        dependencies=True,
                        owner=True,
                        slot=True,
                        variant=True,
                        color=True,
                        receipt=True,
                    )
                    state, reason = gate.assess(proof["material"]["mapping"], checks)
                require(
                    state == metadata["tags"][0] and gate.file_hash(dest) == qa["sha256"],
                    "unadmitted asset",
                )
                sha, asset = qa["sha256"], dest.relative_to(stage).as_posix()
                name = metadata["name"]
                for label in metadata["tags"]:
                    db.execute("INSERT INTO tags VALUES (?,?)", (vid, label))
        receipt = _receipt(row, state, reason, checks, asset, sha, sources)
        path = stage / "Reports" / "Receipts" / (vid + ".json")
        _write(path, receipt)
        db.execute(
            """UPDATE variants SET name=?,status=?,reason=?,path=?,sha256=?,
                      receipt=?,receipt_sha256=? WHERE id=?""",
            (
                name,
                state,
                reason,
                asset,
                sha,
                path.relative_to(stage).as_posix(),
                gate.file_hash(path),
                vid,
            ),
        )
    if plan:
        require(
            not any("error" in result for result in outputs.values()),
            "failed Asset Browser verification; see private Reports/Receipts and library-blender.log",
        )
    return first


def color_summary(rows):
    """Every CPU centroid, not the bounded Blender nearest-neighbour diagnostic."""
    report = dict(
        tested_centroids=0,
        chromatic_centroids=0,
        chromatic_variants=0,
        nonzero_emission_centroids=0,
        max_linear_rgb_error=0,
        max_emission_error=0,
        neutral_only=[],
    )
    for vid, rgb in rows:
        if "slots" in rgb:
            (rgb,) = rgb["slots"]
        report["tested_centroids"] += rgb["uv_centroids"]
        report["chromatic_centroids"] += rgb["chromatic"]
        if rgb["chromatic"]:
            report["chromatic_variants"] += 1
        else:
            report["neutral_only"].append(vid)
        report["max_linear_rgb_error"] = max(report["max_linear_rgb_error"], rgb["max_linear_rgb_error"])
        emit = rgb.get("emission") or {}
        report["nonzero_emission_centroids"] += emit.get("nonzero_centroids", 0)
        report["max_emission_error"] = max(
            report["max_emission_error"], emit.get("max_linear_rgb_error", 0)
        )
    report["neutral_only"].sort()
    return report


def _crosscheck(db, root, executable=None):
    files, centroids = set(), []
    complete = db.execute("PRAGMA user_version").fetchone() == (2,)
    if complete:
        from .library_admission import audit_variant

        textures = domains.textures(db, root)
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "failed SQLite integrity")
    require(
        db.execute("PRAGMA quick_check").fetchone() == ("ok",)
        and not db.execute("PRAGMA foreign_key_check").fetchone(),
        "catalog integrity",
    )
    for vid, state, name, sha, rel, proof_sha in db.execute(
        "SELECT id,status,path,sha256,receipt,receipt_sha256 FROM variants"
    ):
        doc = gate.document(root, rel)
        validate(doc, gate.BUILD)
        require(
            doc["variant_id"] == vid
            and (doc["status"], doc["asset_path"], doc["sha256"]) == (state, name, sha)
            and proof_sha == gate.file_hash(gate.confined(root, rel)),
            "catalog and receipt mismatch",
        )
        if complete:
            require(rel == "Reports/Receipts/" + vid + ".json", "unexpected variant receipt location")
            audit_variant(db, doc, textures)
        if state in ("PREVIEW", "READY"):
            expected = ("Props/" if state == "READY" else "Preview/Props/") + vid + ".blend"
            require(
                name == expected
                and gate.file_hash(gate.confined(root, name)) == sha
                and (
                    complete
                    or gate.assess(doc["inputs"]["static"]["material"]["mapping"], doc["checks"])[0]
                    == state
                ),
                "artifact and receipt mismatch",
            )
            files.add(name)
            centroids.append((vid, doc["inputs"]["rgb"]))
        else:
            require(state not in ("READY", "PREVIEW") and name is None and sha is None, "invalid route")
    files |= extras.crosscheck(db, root, executable)
    require(
        {p.relative_to(root).as_posix() for p in root.rglob("*.blend")} == files,
        "unrecorded Blender file",
    )
    return color_summary(centroids)


def read_jobs(batch):
    rows, receipts = {}, {}
    for i, (row, receipt) in enumerate(
        zip(gate.records(batch, "records.jsonl"), gate.records(batch, "receipts.jsonl"), strict=True)
    ):
        gate.worker_state(row)
        validate(row, gate.BUILD)
        validate(receipt, gate.BUILD)
        vid = gate.hex_id(row["variant_id"])
        require(
            row["schema"] == "gdatb.result.v1"
            and row["game_id"] == gate.GAME
            and receipt["schema"] == "gdatb.receipt.v1"
            and receipt == dict(row, schema="gdatb.receipt.v1", checks=receipt["checks"])
            and row["ordinal"] == i
            and vid not in rows,
            "worker receipt mismatch",
        )
        rows[vid], receipts[vid] = row, receipt
    return rows, receipts


def assemble(
    batch,
    stage,
    blender,
    known,
    tools,
    profile,
    workers,
    started,
    *,
    scene_reports=(),
    rig_reports=(),
    plan=None,
):
    from .static_streams import records as census_records

    report = gate.document(batch, "summary.json")
    census = gate.document(batch, "census/summary.json")
    status = gate.document(batch, "census/status.json")
    require(
        report["schema"] == "gdatb.batch.v1"
        and report["build_id"] == census["build"] == gate.BUILD == status["build"]
        and census["coverage_complete"] is True
        and report["runtime_verified"] is False
        and report["ready"] == 0
        and report["profile"] == census["profile"] == profile
        and report["scene_placements"] == status["instances"] == 117268
        and report["catalog_assets"] == status["assets"] == 16275
        and report["verified_sources"] == status["verified_sources"] == 77
        and status["scenes"] == len(census["scenes"]) == 50,
        "wrong-source batch",
    )
    pins = {
        **report["files"],
        **{"census/" + k: v for k, v in census["files"].items()},
        "summary.json": gate.file_hash(batch / "summary.json"),
    }

    def verify_pins():
        for name, sha in pins.items():
            require(gate.file_hash(gate.confined(batch, name)) == sha, "worker ledger changed")

    verify_pins()
    for category in CATEGORIES:
        (stage / category).mkdir()
        (stage / "Preview" / category).mkdir(parents=True)
    (stage / "Reports" / "Receipts").mkdir(parents=True)
    write_catalog(stage, complete=plan is not None)
    variants, receipts = read_jobs(batch)
    require(len(variants) == report["unique_variants"], "incomplete job ledger")
    meta = dict(
        schema=gate.VERSION,
        game_id=gate.GAME,
        build_id=gate.BUILD,
        tools=tools,
        batch_sha256=pins["summary.json"],
        profile=profile,
        workers=workers,
        runtime_verified=False,
        catalog_version=1,
        coverage_version=COVERAGE_VERSION,
        recipes=gate.RECIPES,
    )
    prefabs = []
    if plan:
        require(not (plan.skip_maps and scene_reports), "unexpected excluded map reports")
        prefabs = plan.prepare_static(variants)
        for row, case, receipt, exchange in prefabs:
            vid = row["variant_id"]
            require(
                vid not in variants and vid not in plan.exchange, "prefab collides with another variant"
            )
            plan.exchange[vid] = exchange
        meta.update(
            catalog_version=2,
            complete=True,
            static_job_limit=plan.max_jobs,
            maps_requested=not plan.skip_maps,
            domain_reports=domains.stage_reports(plan, stage),
        )
    try:
        with closing(sqlite3.connect(stage / "library.db")) as db:
            create_tables(db)
            if plan:
                links.install(db)
            with db:
                db.executemany(
                    "INSERT INTO metadata VALUES (?,?)",
                    ((k, gate.encode(v).decode().strip()) for k, v in meta.items()),
                )
                import_assets(db, census_records(batch, "census/assets.jsonl"), known, status["counts"])
                import_placements(
                    db, census_records(batch, "census/instances.jsonl"), known, census["scenes"], variants
                )
                db.execute("CREATE INDEX dependencies_by_asset ON dependencies(asset_id)")
                db.execute("CREATE INDEX aliases ON placements(variant_id) WHERE variant_id IS NOT NULL")
                with (
                    plan.detached(stage) if plan else nullcontext(),
                    plan.clock("mark") if plan else nullcontext(),
                ):
                    first = finalize(db, batch, stage, blender, variants, receipts, started, plan=plan)
                    if plan:
                        extra, proofs = links.add_roots(db, plan.roots, prefabs, known)
                        first_root = finalize(
                            db, plan.prefab, stage, blender, extra, proofs, started, plan=plan
                        )
                        first = first if first is not None else first_root
                    supplements = extras.add(db, stage, blender, scene_reports, rig_reports)
            _write(stage / "Reports" / "color.json", _crosscheck(db, stage))
            states, kinds, reasons = _counts(db)
            require(
                sum(reasons["placements"].values()) == report["metadata_holds"]
                and sum(states.values()) == len(variants) + len(prefabs),
                "incorrect outcome totals",
            )
            _write(stage / "Reports" / "holds.json", reasons)
            _write(stage / "Reports" / "coverage.json", kinds)
            if plan:
                domains.copy_report(batch / "summary.json", stage / "Reports" / "batch.json")
            else:
                _write(stage / "Reports" / "batch.json", report)
            result = dict(
                **meta,
                assets=status["assets"],
                scenes=status["scenes"],
                placements=status["instances"],
                candidate_placements=report["candidate_placements"],
                held_placements=report["metadata_holds"],
                aliases=report["alias_count"],
                distinct_variants=len(variants),
                distinct_meshes=report["unique_meshes"],
                variants=states,
                collection_previews=Counter(supplements.values()),
                blender_files=states["PREVIEW"] + states["READY"] + len(supplements),
                first_verified_preview_seconds=first,
                worker_cache=report["cache"],
                scope="Object-local parts plus optional scoped collections; not game-runtime parity.",
            )
            if plan:
                result["prefab_variants"] = len(prefabs)
                result["scope"] = (
                    "Offline isolated static objects and partial actor projections; maps excluded."
                    if plan.skip_maps
                    else "Offline verified isolated static objects and partial scene/actor projections."
                )
                result.update(domains.verified_totals(db, stage, result))
            _write(stage / "Reports" / "summary.json", result)
    except sqlite3.Error as e:
        raise ValueError("inconsistent catalog or database failure") from e
    verify_pins()
    return result


def open_db(root):
    path = gate.confined(root, "library.db")
    db = sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro&immutable=1", uri=True)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    if db.execute("PRAGMA user_version").fetchone() not in ((1,), (2,)):
        db.close()
        raise ValueError("unsupported catalog version")
    return db


def search(root, query, limit=50):
    """Unicode case-insensitive display lookup, not a source-identity resolver."""
    from .library import inspect

    require(isinstance(query, str) and 0 < limit <= 1000, "invalid search")
    inspect(root)
    needle = query.casefold()
    matches = []
    try:
        with closing(open_db(root)) as db:
            v2 = db.execute("PRAGMA user_version").fetchone() == (2,)
            ready = db.execute(
                "SELECT 1 FROM searchable WHERE status='READY' UNION ALL SELECT 1 FROM collections WHERE status='READY' LIMIT 1"
            ).fetchone()
            require(v2 or not ready, "unsupported READY in legacy catalog")
            by_source = set()
            if v2:
                check_catalog(root)
                if needle:
                    by_source = {
                        x[0]
                        for x in db.execute(
                            "SELECT artifact FROM source_links WHERE instr(source_id,?)>0", (needle,)
                        )
                    }
            db.row_factory = sqlite3.Row
            for row in db.execute("""SELECT id, name, category, status, tags, path, sha256,
                            owner_id, renderer_id FROM searchable
                            UNION ALL SELECT id,name,category,status,tags,path,sha256,source_id,NULL
                            FROM collections ORDER BY name,id"""):
                if row["id"] in by_source or any(
                    needle in value.casefold() for value in row if isinstance(value, str)
                ):
                    matches.append(dict(row))
                    if len(matches) == limit:
                        break
    except sqlite3.Error as e:
        raise ValueError("unreadable catalog") from e
    return matches


def check_catalog(root, *, executable=None, include_collections=False):
    stats = gate.document(root, "Reports/summary.json")
    require(
        stats["schema"] == gate.VERSION
        and stats["build_id"] == gate.BUILD
        and stats["game_id"] == gate.GAME
        and stats["runtime_verified"] is False,
        "wrong library scope",
    )
    try:
        with closing(open_db(root)) as db:
            require(
                _crosscheck(db, root, executable) == gate.document(root, "Reports/color.json"),
                "color summary changed",
            )
            counts, coverage, reasons = _counts(db, coverage_version=_coverage_version(db, stats))
            categories = Counter(row[0] for row in db.execute("SELECT category FROM collections"))
            supplements = sum(categories.values())
            require(
                counts == stats["variants"]
                and counts["PREVIEW"] + counts["READY"] + supplements == stats["blender_files"]
                and categories == stats.get("collection_previews", {})
                and coverage == gate.document(root, "Reports/coverage.json")
                and reasons == gate.document(root, "Reports/holds.json")
                and db.execute("SELECT count(*) FROM assets").fetchone()[0] == stats["assets"]
                and db.execute("SELECT count(*) FROM placements").fetchone()[0] == stats["placements"]
                and db.execute("SELECT count(*) FROM scenes").fetchone()[0] == stats["scenes"],
                "summary mismatch",
            )
            if db.execute("PRAGMA user_version").fetchone() == (2,):
                totals = domains.verified_totals(db, root, stats)
                require(
                    all(gate.encode(stats[k]) == gate.encode(v) for k, v in totals.items()),
                    "wrong domain coverage",
                )
            else:
                require(not stats.get("complete") and not counts["READY"], "invalid v1 completion")
            refs = list(
                db.execute("SELECT path,receipt FROM variants WHERE path IS NOT NULL ORDER BY id")
            )
            return (refs, supplements) if include_collections else refs
    except sqlite3.Error as e:
        raise ValueError("catalog check failed") from e
