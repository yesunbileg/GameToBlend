"""Write only reviewed profile candidates; never load scripts embedded in assets."""
import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profiles import PROFILES
from source_stage import scope_stage, require, stable_json, regular_bytes, sha, hash_file
from build_blender import activate_source

CATALOG = "fd0fd82d-42bf-49b8-998a-44678f731e74"


def scoped_palette_nodes(worker, spec):
    old_mesh, old_material = worker.create_mesh, worker.assign_material

    def mesh(source):
        data = old_mesh(source)
        rows = source.get("awake_palette_rgb")
        if rows is not None:
            require(len(rows) == len(data.vertices) > 0
                    and data.color_attributes.get("UnityAwakePaletteRGB") is None, "palette point domain")
            attribute = data.color_attributes.new(name="UnityAwakePaletteRGB", type="FLOAT_COLOR", domain="POINT")
            attribute.data.foreach_set("color", [v for c in rows for v in c])
        return data

    def material(source, imgs, metadata):
        clamp = source.get("diffuse_clamp")
        if source.get("vertex_color") != "UnityAwakePaletteRGB":
            return old_material(source, imgs, metadata)
        require(bool(clamp), "palette recipe lost exact clamp state")
        # The stock path orders the two modifiers when they are used
        # separately. For this one palette material apply the reviewed
        # combined order: RGB*tint*palette, then the display clamp.
        result = old_material({**source, "diffuse_clamp": None}, imgs, metadata)
        graph = result.node_tree
        worker.map_diffuse_clamp(graph, graph.nodes["GameToBlend Shader"].inputs["Base Color"],
                                 clamp, source["tint"])
        return result

    return old_mesh, old_material, mesh, material


def pack_relative(spec, count):
    expected = {m["sha256"] for m in spec["images"].values()}
    seen = set()
    for image in bpy.data.images:
        if not image.packed_files:
            continue
        require(image.source == "FILE" and len(image.packed_files) == 1, "unexpected image pack")
        raw = bytes(image.packed_files[0].packed_file.data)
        h = sha(raw)
        require(h in expected and h not in seen, "exact image source hash/uniqueness")
        seen.add(h)
        relative = "//" + h + ".png"
        image.filepath_raw = "x"*1023
        image.filepath_raw = relative
        image.pack(data=raw, data_len=len(raw))
        pf, = image.packed_files
        require(pf.filepath == relative and sha(bytes(pf.packed_file.data)) == h, "relative pack changed")
    require(seen == expected and len(seen) == count, "missing packed source image")


def write(target, stage, legacy):
    profile = PROFILES[target]
    raw_manifest = regular_bytes(stage/"stage-manifest.json", 128 << 10)
    desc, spec, oracle, evidence = scope_stage(stage, legacy, profile)
    require(stable_json(raw_manifest) == desc, "stage differs from sealed source bytes")
    sys.path.insert(0, str(legacy))
    from gametoblend import blender_worker as worker
    bpy.context.preferences.filepaths.use_scripts_auto_execute=False
    parked, asset = stage/"unpublished-rest.blend", stage/profile["filename"]
    require(not any(p.exists() or p.is_symlink() for p in (parked, asset)), "new output only")
    old_m, old_s, setup_m, setup_s = scoped_palette_nodes(worker, spec)
    try:
        worker.create_mesh, worker.assign_material = setup_m, setup_s
        worker.build(spec, stage, parked, CATALOG, "pack-images-v1")
    finally:
        worker.create_mesh, worker.assign_material = old_m, old_s
    reopen = worker.validate(spec, parked, CATALOG)
    appended = worker.validate_append(spec, parked, CATALOG)
    require(set(reopen) == set(appended), "legacy rest reopen/append differs")
    bpy.ops.wm.open_mainfile(filepath=str(parked), use_scripts=False, load_ui=True)
    lib, = [c for c in bpy.data.collections if c.get("unity_id") == profile["asset"]]
    targets = activate_source(spec["actions"][0], lib)
    pack_relative(spec, profile["pack_count"])
    scene = bpy.context.scene
    scene.render.filepath = "x"*1023
    scene.render.filepath = "//"
    lib["gdatb_pilot"] = "AUTHORED_CHARACTER_PREVIEW"
    lib["gdatb_rig_runtime_verified"] = False
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(asset), compress=True)
    print("CHARACTER_CANDIDATE " + json.dumps(
        {"status": "REQUIRES_INDEPENDENT_QA", "asset": profile["filename"], "sha256": hash_file(asset),
         "stage_manifest_sha256": sha(raw_manifest), "targets": targets, "frame_range": [1,42],
         "packed_images": profile["pack_count"], "authored_actions": 1, "legacy_rest_checks": reopen},
        allow_nan=False), flush=True)


if __name__ == "__main__":
    name, stage, legacy = sys.argv[sys.argv.index("--")+1:]
    write(name, Path(stage).resolve(strict=True), Path(legacy).resolve(strict=True))
