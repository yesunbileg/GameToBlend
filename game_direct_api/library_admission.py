"""Reconcile original worker bytes, independent source reads and detached Blender evidence.

Workers cannot declare READY.  The only admitted scope is an isolated, source-
complete WzDiffuse visual object. Scene aliases never certify an entire scene.
"""

import subprocess
from . import dots, dots_v2 as v2, library_gate as gate
from .dots import require, loads
from .library_isolation import check_receipt

TYPED = "gdatb.static.slots.v1"


def verify_bytes(inputs):
    row = inputs["worker"]
    for key, column in (("static", "receipt_sha256"), ("rgb", "rgb_sha256")):
        raw = inputs["witness_bytes"][key].encode("utf8")
        require(
            gate.digest(raw) == row[column] and gate.encode(loads(raw)) == gate.encode(inputs[key]),
            "wrong worker witness bytes: " + key,
        )


def original_bytes(batch, row):
    leaf = gate.confined(batch, row["asset_path"]).parent
    return {
        key: gate.confined(leaf, name).read_bytes().decode("utf8")
        for key, name in (("static", "receipt.json"), ("rgb", "rgb.json"))
    }


def read_scopes(plan, variants):
    """One more verified native index. Never use a display label as a selection."""
    from .scene_hierarchy import static_hierarchy

    rows = [
        r
        for r in variants.values()
        if r["status"] == "PREVIEW" and r["shader_sha256"] == gate.RECIPES["wzdiffuse-v1"]
    ]
    if not rows:
        return {}, {}
    scopes = static_hierarchy(
        source=plan.source, binary=plan.binary, owner_ids=[r["owner_id"] for r in rows]
    )
    require(set(scopes) == {r["owner_id"] for r in rows}, "incomplete static witnesses")
    root = plan.review / "verified-surfaces"
    root.mkdir(mode=0o700)
    jobs = b"".join(
        gate.encode(dict(owner_id=r["owner_id"], renderer_id=r["renderer_id"], slots=True)) for r in rows
    )
    result = subprocess.run(
        [plan.binary, "static-worker", plan.source, root],
        input=jobs,
        stdout=subprocess.PIPE,
        check=True,
        timeout=900,
    )
    start, *responses = map(loads, result.stdout.splitlines())
    require(
        start["status"] == "INDEX_READY"
        and start["build"] == gate.BUILD
        and start["verified_sources"] == 77,
        "wrong native source index",
    )
    typed = {}
    for i, (r, reply) in enumerate(zip(rows, responses, strict=True)):
        path = root / f"{i:06}"
        require(
            reply["status"] == "STATIC_INPUT"
            and reply["seq"] == i
            and reply["runtime_verified"] is False
            and all(reply[key] == r[key] for key in ("owner_id", "renderer_id", "mesh_id"))
            and reply["material_ids"] == [r["material_id"]]
            and reply["texture_ids"] == [r["texture_id"]]
            and reply["manifest_sha256"] == gate.file_hash(gate.confined(path, "manifest.json")),
            "wrong independently regenerated surface",
        )
        typed[r["variant_id"]] = path
    return scopes, typed


def _binding(scope, row, proof, rgb):
    return v2.digest(
        ["source-static-v2", row, proof, rgb, {k: v for k, v in scope.items() if k != "binding"}]
    )


def candidate(plan, batch, row, proof, rgb, asset):
    if proof["material"]["mapping"] != "wzdiffuse-v1":
        return None
    from adapters.blender.proof_static import check_packet
    from adapters.blender.material_ready import assess_diffuse

    vid = gate.hex_id(row["variant_id"])
    packet = batch / "static-packets" / vid
    manifest = check_packet(packet)["manifest"]
    require(
        gate.file_hash(gate.confined(packet, "manifest.json")) == proof["manifest_sha256"]
        and all(manifest[k] == row[k] for k in ("owner_id", "renderer_id", "mesh_id", "texture_id")),
        "changed source packet",
    )
    prefab = row.get("source_scope") == "prefab"
    hierarchy = (plan.roots if prefab else plan.hierarchy)[row["owner_id"]]
    typed = None if prefab else plan.typed[vid]
    material = assess_diffuse(
        source=plan.source,
        binary=plan.binary,
        row=row,
        proof=proof,
        rgb=rgb,
        private=plan.review / ("surface-" + vid),
        asset=asset,
        blender=plan.blender,
        packet_dir=typed,
    )
    scope = dict(hierarchy=hierarchy, material=material, packet_files=manifest["files"])
    scope["binding"] = _binding(scope, row, proof, rgb)
    return scope


def approved(scope, row, proof, rgb):
    if proof["material"]["mapping"] != "wzdiffuse-v1":
        require(scope is None and row.get("source_scope") != "prefab", "unsupported scope")
        return False
    require(
        isinstance(scope, dict)
        and set(scope) == {"binding", "hierarchy", "material", "packet_files"}
        and scope["binding"] == _binding(scope, row, proof, rgb),
        "wrong complete scope",
    )
    from adapters.blender.material_ready import verify_diffuse_evidence
    from .scene_hierarchy import verify_static_hierarchy

    h = scope["hierarchy"]
    require(
        row["slot"] == 0
        and type(row["slot"]) is int
        and gate.worker_state(row) == "PREVIEW"
        and scope["material"]["job"]["mesh_sha256"] == scope["packet_files"]["mesh.obj"]
        and proof["material"]["packed_sha256"] == scope["packet_files"]["texture.png"]
        and h["mesh_channels"]["vertices"] == proof["vertices"],
        "wrong source mesh or texture",
    )
    signed = verify_diffuse_evidence(scope["material"], row=row, proof=proof, rgb=rgb)
    complete = verify_static_hierarchy(
        h,
        owner_id=row["owner_id"],
        renderer_id=row["renderer_id"],
        mesh_id=row["mesh_id"],
        material_ids=[row["material_id"]],
    )
    prefab = row.get("source_scope") == "prefab"
    require(h["source_scope"] == ("prefab" if prefab else "instance"), "wrong root type")
    if prefab:
        t = proof["prefab_root"]["source"]
        root = h["root"]
        require(
            t["transform_id"] == root["instance_id"]
            and all(gate.encode(t[k]) == gate.encode(root[k]) for k in ("position", "rotation", "scale"))
            and h["texture_id"] == row["texture_id"]
            and h["shader_id"] == row["shader_id"]
            and h["shader_sha256"] == row["shader_sha256"]
            and h["texture"]["payload_sha256"] == scope["material"]["job"]["texture"]["payload_sha256"],
            "changed standalone transform or material",
        )
    # A parented instance cannot inherit READY from an object-local matrix.
    return signed and complete and prefab


def preflight(row, receipt, proof, rgb):
    require(gate.worker_state(row) == "PREVIEW", "expected a preview")
    gate.validate_producer(row, proof, rgb)
    checks = receipt["checks"]
    typed = proof["material"]["mapping"] == TYPED
    mat = proof["material"]["slots"][0] if typed else proof["material"]
    color = rgb["slots"][0] if typed else rgb
    require(
        checks["native_manifest_sha256"] == proof["manifest_sha256"]
        and checks["packed_texture_sha256"] == mat["packed_sha256"]
        and mat["shader_sha256"] == row["shader_sha256"],
        "producer and native packet disagree",
    )
    if "emission" in mat:
        require(
            checks["packed_emission_sha256"] == mat["emission"]["packed_sha256"]
            and color["emission"]["max_linear_rgb_error"] < 1e-5,
            "emission evidence",
        )
    if "ao" in mat:
        require(checks["packed_ao_sha256"] == mat["ao"]["packed_sha256"], "AO evidence")


def check_job(inputs, textures):
    """Replay the v2 job against the immutable v1 bytes and pinned census, not its flags."""
    from .texture_v2 import role_descriptor

    row, proof = inputs["worker"], inputs["static"]
    job, receipt = inputs["exchange"]["job"], inputs["exchange"]["receipt"]
    v2.validate(job, receipt, gate.GAME, gate.BUILD)
    checks = inputs["worker_receipt"]["checks"]
    require(
        job["kind"] == "static"
        and job["slot"] == row["slot"] == 0
        and job["recipe_version"] == row["recipe_version"]
        and job["source_dependency_sha256"] == row["dependency_sha256"]
        and job["shader_sha256"] == row["shader_sha256"]
        and job["packet_sha256"] == proof["manifest_sha256"]
        and receipt["status"] == "PREVIEW"
        and receipt["sha256"] == row["sha256"]
        and checks["packet_job_sha256"] == receipt["job_sha256"]
        and receipt["evidence"]
        == dict(packet=proof["manifest_sha256"], blender=row["receipt_sha256"], rgb=row["rgb_sha256"]),
        "unbound producer receipt",
    )
    for role in ("owner", "renderer"):
        require(
            v2.source_id(job[role], gate.GAME, gate.BUILD) == row[role + "_id"]
            and job[role]["source_sha256"] == row["source_sha256"],
            "wrong source-bound " + role,
        )
    if row.get("source_scope") == "prefab":
        require(
            job["source_scope"] == "prefab"
            and job["hierarchy_sha256"] == inputs["scope"]["hierarchy"]["witness_sha256"],
            "prefab job mismatch",
        )
    typed = row.get("typed_slots") is True
    mat = proof["material"]["slots"][0] if typed else proof["material"]
    roles = []
    for key, prop, legacy in (
        ("texture_id", "_MainTex", "texture"),
        ("emission_texture_id", "_EmissivieTexture", "emission"),
        ("ao_texture_id", "_AO", "ao"),
    ):
        if key not in row:
            continue
        tid = row[key]
        source = textures[tid]
        d = source["descriptor"]
        require(
            source["status"] == "DECODED"
            and d["sha256"] == (mat if key == "texture_id" else mat[legacy])["packed_sha256"]
            and any(m["from"] == row["material_id"] and m["to"] == tid for m in source["material_links"]),
            "unbound image or wrong packed data",
        )
        roles.append(role_descriptor(dict(d, file=(tid if typed else legacy) + ".png"), prop, 0))
    require(gate.encode(roles) == gate.encode(job["texture_roles"]), "wrong ordered material image roles")


def reconcile(inputs):
    """Return the only justified state and checks. No checks supplied by a caller are trusted."""
    from .library_blender import DRIVER, tag

    worker, proof, rgb, browser = (inputs[k] for k in ("worker", "static", "rgb", "browser"))
    scope = inputs.get("scope")
    preflight(worker, inputs["worker_receipt"], proof, rgb)
    verify_bytes(inputs)
    ready = approved(scope, worker, proof, rgb)
    require(
        "Blender " + browser["blender"] == worker["blender_version"]
        and proof["blender"] == browser["blender"] == "5.3.1"
        and browser["runtime_verified"] is False
        and browser["variant_id"] == worker["variant_id"]
        and browser["name"] == tag(worker, "Props", proof, ready=ready)["name"]
        and gate.hex_id(browser["geometry_sha256"]) == browser["appended_geometry_sha256"]
        and gate.hex_id(browser["icon_sha256"])
        and browser["visible_preview_pixels"] > 0,
        "wrong Blender identity or Append bytes",
    )
    check_receipt(browser.get("isolation"), DRIVER)
    require(browser["checks"]["source_and_staging_hidden"] is True, "missing mount denial proof")
    checks = dict(
        browser["checks"],
        source=True,
        dependencies=True,
        owner=True,
        slot=True,
        variant=True,
        color=True,
        receipt=True,
    )
    state, why = gate.assess(proof["material"]["mapping"], checks)
    require(state == "PREVIEW", "incomplete Blender checks")
    if scope is not None:
        require(
            browser["source_mesh_sha256"] == scope["packet_files"]["mesh.obj"]
            and browser["scope_binding"] == scope["binding"],
            "wrong Blender geometry proof",
        )
        missing = [*scope["hierarchy"]["blockers"], *scope["material"]["blockers"]]
        if missing:
            why = "; ".join(dict.fromkeys(missing))
    if ready:
        checks.update(
            complete_scope=True,
            full_hierarchy=True,
            motion_or_absence_proved=True,
            skin_or_absence_proved=True,
            morph_or_absence_proved=True,
            shader_parity=True,
        )
        require(all(checks.get(k) is True for k in gate.REQUIRED), "incomplete admission evidence")
        return "READY", "", checks
    return state, why, checks


def audit_variant(db, doc, textures):
    from . import library_links
    from .library_blender import tag

    inputs = doc["inputs"]
    row, worker = inputs["worker"], inputs["worker_receipt"]
    dots.validate(row, gate.BUILD)
    dots.validate(worker, gate.BUILD)
    require(
        doc["schema"] == "gdatb.receipt.v1"
        and row["schema"] == "gdatb.result.v1"
        and gate.encode(worker)
        == gate.encode(dict(row, schema="gdatb.receipt.v1", checks=worker["checks"])),
        "foreign worker receipt",
    )
    state = gate.worker_state(row)
    library_links.variant(db, doc)
    if state != "PREVIEW":
        require(
            state == doc["status"]
            and doc["reason"] == row["reason"]
            and not doc["checks"]
            and not row.get("asset_path"),
            "manufactured output",
        )
        return
    check_job(inputs, textures)
    state, why, checks = reconcile(inputs)
    meta = tag(row, "Props", inputs["static"], ready=state == "READY")
    tags = sorted(
        r[0] for r in db.execute("SELECT tag FROM tags WHERE variant_id=?", (doc["variant_id"],))
    )
    require(
        state == doc["status"]
        and why == doc["reason"]
        and gate.encode(checks) == gate.encode(doc["checks"])
        and doc["sha256"] == inputs["browser"]["sha256"]
        and tags == sorted(meta["tags"])
        and db.execute("SELECT name FROM variants WHERE id=?", (doc["variant_id"],)).fetchone()
        == (meta["name"],),
        "unjustified status or catalog substitution",
    )
