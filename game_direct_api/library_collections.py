"""Opt-in, source-keyed scene and rig PREVIEW imports. No name-based fallback."""

import re
import shutil
import tempfile
from pathlib import Path

from examples.worm_pilot.qa_privacy import matches, plaintext

from . import library_gate as gate
from .dots import asset_id, loads, require, validate
from .library_blender import _pass, catalog


def _asset(db, identity, kind):
    found = db.execute("SELECT kind FROM assets WHERE id=?", (gate.hex_id(identity),)).fetchone()
    require(found == (kind,), "unknown or mismatched dependency: " + kind)


def _scene(db, d):
    signature = [d[k] for k in ("game_id", "build_id", "source_sha256", "member")]
    require(
        d.get("ready") is False
        and d.get("full_scene") is False
        and d.get("asset_path") == "Preview/map.blend"
        and d["scene_id"] == gate.digest(gate.encode(signature)[:-1])
        and db.execute("SELECT expected FROM scenes WHERE member=?", (d["member"],)).fetchone()
        == (d["scene_total"],)
        and d["selected"] + d["outside_scope"] == d["scene_total"]
        and 0 < d["placed"] == len(d["placements"]) == d["selected"] - len(d["omitted"]),
        "invalid scene coverage",
    )
    gate.hex_id(d["plan_sha256"])
    checked = d["checks"]["reopen"]
    require(
        checked == d["checks"]["append"]
        and checked["renderers"] == d["placed"]
        and checked["meshes"] > 0
        and checked["triangles"] > 0
        and checked["images"] == len(checked["packed_sha256"]) > 0,
        "scene verification",
    )
    for texture, sha in checked["packed_sha256"].items():
        _asset(db, texture, "texture")
        gate.hex_id(sha)
    seen = set()
    for row in d["placements"]:
        owner = gate.hex_id(row["owner_id"])
        record = db.execute(
            """SELECT source_sha256, scene, renderer_id FROM placements
                               WHERE owner_id=?""",
            (owner,),
        ).fetchone()
        require(
            record
            and record[:2] == (d["source_sha256"], d["member"])
            and record[2] in (None, row["renderer_id"])
            and row["renderer_id"] not in seen,
            "missing or duplicated scene placement",
        )
        seen.add(row["renderer_id"])
        for field, path in (("renderer_id", "renderer_path_id"), ("instance_id", "transform_path_id")):
            require(asset_id(dict(d, path_id=row[path])) == row[field], "wrong placement identity")
        _asset(db, row["mesh_id"], "mesh")
        require(row["material_ids"], "scene material slots missing")
        for item in row["material_ids"]:
            _asset(db, item, "material")
        gate.hex_id(d["manifest_sha256"].get(gate.hex_id(row["variant_id"])))
    if "exchange" in d:
        from .scene_complete import exchange

        require(gate.encode(d["exchange"]) == gate.encode(exchange(d, d)), "altered map exchange")
    return "Maps", d["asset_path"], d["scene_id"], d["plan_sha256"]


def _check_materials(d):
    """Never infer surface color or backface behavior from successful rig playback."""
    graphs = d["checks"]["reopen"].get("material_proof")
    require(
        isinstance(graphs, list)
        and graphs
        and gate.encode(graphs) == gate.encode(d["checks"]["append"].get("material_proof")),
        "missing or changed surface proof",
    )
    seen = set()
    for graph in graphs:
        require(isinstance(graph, dict), "invalid surface proof")
        renderer = gate.hex_id(graph.get("renderer_id"))
        gate.hex_id(graph.get("mesh_id"))
        gate.hex_id(graph.get("material_id"))
        gate.hex_id(graph.get("main_png_sha256"))
        gate.hex_id(graph.get("main_pixel_sha256"))
        require(
            gate.hex_id(graph.get("main_texture_id")) in d["dependencies"]["texture"],
            "unbound rig texture",
        )
        kind = graph.get("kind")
        tint = graph.get("tint_rgb")
        require(
            renderer not in seen
            and type(graph.get("triangles")) is int
            and graph["triangles"] > 0
            and kind in ("core", "wrapped", "awake", "worm")
            and graph.get("tint_property") == ("_StandaloneColor" if kind == "core" else "_TintColorHack")
            and isinstance(tint, list)
            and len(tint) == 3
            and all(type(v) in (int, float) and 0 <= v <= 1 for v in tint)
            and graph.get("cull") == "Back"
            and graph.get("cycles_backface_linked") is True,
            "unproven rig material or culling",
        )
        seen.add(renderer)
    require(
        d["renderer_id"] == graphs[0]["renderer_id"]
        and all(
            {g[k + "_id"] for g in graphs} == set(d["dependencies"][k]) for k in ("mesh", "material")
        ),
        "rig surface dependency mismatch",
    )


def _actor(db, d):
    validate(d, gate.BUILD)
    if "exchange" in d:
        from .rig_complete import validate_report

        validate_report(d)
        require(
            all(item["catalog_id"] == catalog("Animations") for item in d["action_assets"]),
            "wrong Action catalog",
        )
    require(
        d.get("recipe_version") == "rig-local-2",
        "unverified rig material recipe; re-export with current tint and culling proof",
    )
    filename = d.get("file")
    require(
        isinstance(filename, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,90}\.blend", filename),
        "invalid actor file",
    )
    _asset(db, d["source_take"], "action")
    for role in ("mesh", "material", "texture"):
        values = d["dependencies"][role]
        require(
            isinstance(values, list) and values and len(values) == len(set(values)),
            "missing rig dependencies",
        )
        for item in values:
            _asset(db, item, role)
    _check_materials(d)
    for proof in d["checks"].values():
        for field in ("source_points", "authored_keys", "checked_vertices", "joints", "packed"):
            require(type(proof.get(field)) is int and proof[field] > 0, "missing motion proof")
    return "Characters", filename, d["renderer_id"], d["dependency_sha256"]


def describe(db, doc):
    # A legacy envelope never had V2 actor identities, layout or map rigs.
    require(
        "exchange" in doc
        or not ({"action_assets", "direct_ids", "source_layout_sha256", "rigs"} & doc.keys()),
        "stripped collection exchange",
    )
    checks = doc.get("checks")
    require(
        doc.get("status") == "PREVIEW"
        and doc.get("runtime_verified") is False
        and doc.get("game_id") == gate.GAME
        and doc.get("build_id") == gate.BUILD
        and doc.get("asset_browser_discovered") is True
        and doc.get("collection")
        and isinstance(checks, dict)
        and all(isinstance(checks.get(k), dict) for k in ("reopen", "append")),
        "unverified collection",
    )
    if doc.get("schema") == "gdatb.scene_preview.v1":
        category, name, source, dependency = _scene(db, doc)
    else:
        require(doc.get("schema") == "gdatb.receipt.v1", "unknown collection report")
        category, name, source, dependency = _actor(db, doc)
    require(
        doc.get("catalog_id") == catalog(category)
        and isinstance(doc.get("asset_tags"), list)
        and {"PREVIEW", category} <= set(doc["asset_tags"]),
        "unexpected asset catalog",
    )
    gate.hex_id(doc["sha256"])
    key = gate.digest(gate.encode(["gdatb-collection-v1", category, source, dependency]))
    return dict(
        category=category,
        filename=name,
        source_id=source,
        dependency_sha256=dependency,
        name=doc["collection"],
        variant_id=key,
        tags=doc["asset_tags"],
        sha256=doc["sha256"],
    )


def _portable(executable, path, meta, proof):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        copy = folder / "collection.blend"
        shutil.copyfile(path, copy)
        require(
            gate.file_hash(copy) == meta["sha256"] and not any(matches(plaintext(copy)).values()),
            "altered collection or private path",
        )
        request = dict(**meta, file=str(copy), proof=proof)
        (result,) = _pass(executable, "collection", [request], folder, folder / "verify.log")
        require(
            result.get("sha256") == meta["sha256"]
            and result.get("editable") is True
            and result["runtime_verified"] is False,
            "collection did not pass relocated Append",
        )
        return result


def dependency_set(proof):
    """Unique source components. Full slot order is preserved in each receipt."""
    if proof["schema"] == "gdatb.scene_preview.v1":
        deps = set(proof["checks"]["reopen"]["packed_sha256"])
        for row in proof["placements"]:
            deps.add(row["mesh_id"])
            deps.update(row["material_ids"])
    else:
        deps = {proof["source_take"]}.union(*proof["dependencies"].values())
    if "exchange" in proof:
        from .library_links import KINDS, direct_ids

        for role, keys in direct_ids(proof).items():
            if role in KINDS:
                deps.update(keys)
    return deps


def add(db, root, executable, scene_reports, rig_reports):
    folders = {}
    for category, paths in (("Maps", scene_reports), ("Characters", rig_reports)):
        for path in paths:
            path = Path(path)
            require(
                path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= 16 << 20,
                "expected bounded collection report",
            )
            source = path.parent.resolve(strict=True)
            raw = path.read_bytes()
            require(not any(matches(raw).values()), "private path in collection report")
            reports = loads(raw)
            reports = [reports] if category == "Maps" else reports
            require(isinstance(reports, list) and reports, "empty collection reports")
            for doc in reports:
                meta = describe(db, doc)
                vid = meta["variant_id"]
                require(
                    category == meta["category"] and vid not in folders, "duplicate or wrong collection"
                )
                original = gate.confined(source, meta["filename"])
                require(gate.file_hash(original) == meta["sha256"], "collection digest mismatch")
                filename = f"Preview/{category}/{vid}.blend"
                receipt = f"Reports/Receipts/{vid}.json"
                target = root / filename
                with original.open("rb") as inp, target.open("xb") as out:
                    shutil.copyfileobj(inp, out)
                result = _portable(executable, target, meta, doc)
                body = gate.encode(dict(source_report=doc, browser=result))
                with (root / receipt).open("xb") as out:
                    out.write(body)
                db.execute(
                    "INSERT INTO collections VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        vid,
                        meta["name"],
                        category,
                        meta["source_id"],
                        meta["dependency_sha256"],
                        ", ".join(meta["tags"]),
                        filename,
                        meta["sha256"],
                        receipt,
                        gate.digest(body),
                        "PREVIEW",
                    ),
                )
                db.executemany(
                    "INSERT INTO collection_dependencies VALUES (?,?)",
                    ((vid, key) for key in sorted(dependency_set(doc))),
                )
                if db.execute("PRAGMA user_version").fetchone() == (2,):
                    from .library_links import collection

                    require("exchange" in doc, "unbound collection")
                    collection(db, vid, doc, write=True)
                folders[vid] = category
    return folders


def verify_browser(vid, category, doc, browser):
    """A file hash alone does not bind a collection's declared image uses."""
    if category == "Characters":
        job = doc["exchange"]["job"]
        images = {k: v["output_sha256"] for k, v in job["images"].items()}
        actions = len(doc["action_assets"])
        meshes = len(job["surfaces"])
    else:
        require(category == "Maps", "invalid collection category")
        images = doc["checks"]["reopen"]["packed_sha256"]
        actions = sum(len(r["clip_ids"]) for r in doc.get("rigs", []))
        meshes = doc["placed"]
    require(
        browser["variant_id"] == vid
        and browser["sha256"] == doc["sha256"]
        and images
        and images == browser["packed"]
        and browser["blender"] == "5.3.1"
        and browser["blender_build"] == "6dba84d904e6"
        and type(browser["actions"]) is int
        and browser["actions"] == actions
        and type(browser["meshes"]) is int
        and len(browser["fingerprints"]) == meshes == browser["meshes"] > 0
        and all(gate.hex_id(k) for k in browser["fingerprints"])
        and browser["runtime_verified"] is False
        and all(
            browser[k] is True
            for k in (
                "relocated",
                "editable",
                "scripts_off_reopen",
                "fresh_append",
                "source_and_staging_hidden",
            )
        ),
        "unverified asset count, Action, image, Blender build or Append proof",
    )


def crosscheck(db, root, executable=None):
    files = set()
    for vid, category, path, sha, receipt, receipt_hash in db.execute(
        "SELECT id,category,path,sha256,receipt,receipt_sha256 FROM collections"
    ):
        require(
            path == f"Preview/{category}/{vid}.blend"
            and path not in files
            and gate.file_hash(gate.confined(root, receipt)) == receipt_hash
            and gate.file_hash(gate.confined(root, path)) == sha,
            "collection index mismatch",
        )
        data = gate.document(root, receipt)
        doc = data["source_report"]
        meta = describe(db, doc)
        require(
            meta["variant_id"] == vid
            and meta["category"] == category
            and meta["sha256"] == data["browser"]["sha256"] == sha,
            "foreign collection evidence",
        )
        if db.execute("PRAGMA user_version").fetchone() == (2,):
            from .library_links import collection
            from .library_isolation import check_receipt
            from .library_blender import DRIVER

            require(
                "exchange" in doc
                and data["browser"]["source_and_staging_hidden"] is True
                and data["browser"]["runtime_verified"] is False,
                "missing collection proof",
            )
            check_receipt(data["browser"]["isolation"], DRIVER)
            verify_browser(vid, category, doc, data["browser"])
            collection(db, vid, doc, write=False)
            require(
                db.execute(
                    "SELECT name,source_id,dependency_sha256,tags FROM collections WHERE id=?", (vid,)
                ).fetchone()
                == (meta["name"], meta["source_id"], meta["dependency_sha256"], ", ".join(meta["tags"])),
                "collection metadata mismatch",
            )
        refs = {
            row[0]
            for row in db.execute(
                "SELECT asset_id FROM collection_dependencies WHERE collection_id=?", (vid,)
            )
        }
        require(refs == dependency_set(doc), "wrong collection dependencies")
        if executable is not None:
            fresh = _portable(executable, root / path, meta, doc)
            if "exchange" in doc:
                for key in (
                    "variant_id",
                    "sha256",
                    "packed",
                    "actions",
                    "meshes",
                    "fingerprints",
                    "editable",
                    "blender",
                    "blender_build",
                    "runtime_verified",
                    "relocated",
                    "fresh_append",
                    "scripts_off_reopen",
                ):
                    require(
                        gate.encode(fresh[key]) == gate.encode(data["browser"][key]),
                        "fresh collection evidence mismatch",
                    )
        files.add(path)
    return files
