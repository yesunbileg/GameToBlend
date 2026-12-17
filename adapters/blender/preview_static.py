"""Object-local, static material PREVIEW only. Run each mode in a fresh Blender.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python preview_static.py -- export PACKET_DIR NEW_ASSET.blend
blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python preview_static.py -- verify PACKET_DIR ASSET.blend NEW_RECEIPT.json
blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python preview_static.py -- portable PACKET_DIR NEW_UPRIGHT.blend

The opt-in portable command is for reviewed object-local packets, not prefabs.
It runs its own upright reopen, Append and vertex-edit checks before publication;
the ordinary verify command still expects the original source basis. Neither
the saved view nor these checks establish a visual match or READY status.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import struct
import tempfile

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preview_mesh import build_geometry, parse_obj
import preview_material
import prefab_root
from proof_static import SLOT_PROFILE, check_packet
from verify_geometry import require, verify_geometry


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity_keys(manifest):
    keys = ("game", "build", "owner_id", "renderer_id", "mesh_id")
    if manifest.get("source_scope") == "prefab":
        keys = (*keys, "source_scope")
    if manifest.get("profile") == SLOT_PROFILE:
        return (*keys, "material_ids", "texture_ids")
    keys = (*keys, "texture_id")
    return (*keys, "emission_texture_id") if "emission" in manifest else keys


def tags(manifest, packet_sha):
    return {
        "gda_state": "STATIC_PREVIEW", "gdatb_manifest_sha256": packet_sha,
        **{"gdatb_" + key: (json.dumps(manifest[key]) if key.endswith("_ids") else manifest[key])
           for key in identity_keys(manifest)},
    }


def configure_views(obj):
    # Center the view, never the geometry. Preserve the local coordinates.
    low, high = Vector(obj.bound_box[0]), Vector(obj.bound_box[6])
    span = (high - low).length
    require(math.isfinite(span) and span > 0, "nondegenerate bounding box")
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            space = area.spaces.active
            space.shading.color_type = "TEXTURE"
            space.shading.type = "MATERIAL"
            space.shading.use_scene_lights = False
            space.shading.use_scene_world = False
            space.overlay.show_overlays = False
            space.clip_end = max(1000.0, span * 20)
            space.clip_start = min(0.01, span * 0.01)
            region = space.region_3d
            region.view_perspective = "ORTHO"
            region.view_location = (low + high) * 0.5
            region.view_distance = span * 1.65


def verify_views():
    require(any(area.type == "VIEW_3D" for area in bpy.context.screen.areas), "active 3D view")
    count = 0
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            space = area.spaces.active
            require(space.shading.type == "MATERIAL" and space.shading.color_type == "TEXTURE"
                    and not space.shading.use_scene_world and not space.shading.use_scene_lights,
                    "material preview")
            require(space.region_3d.view_perspective == "ORTHO" and space.show_object_viewport_mesh
                    and not space.local_view, "visible 3D view")
            count += 1
    return count


def validate(packet, root, packet_sha, geometry, append_source=None, *, portable=False):
    bpy.context.view_layer.update()
    scene = bpy.context.scene
    require(len(bpy.data.scenes) == len(scene.objects) == len(bpy.data.objects)
            == len(bpy.data.meshes) == 1, "one mesh")
    obj = scene.objects[0]
    prefab = packet["manifest"].get("source_scope") == "prefab"
    basis = Matrix.Identity(4)
    if portable:
        import portable_static

        require(not prefab, "object-local portable preview")
        basis = portable_static.basis()
    if prefab:
        prefab_root.verify(obj, prefab_root.source(packet["selection"]), geometry[0])
    require(obj.type == "MESH" and obj.parent is None and not obj.constraints and not obj.modifiers
            and not obj.data.shape_keys and (prefab or obj.matrix_world == basis), "static local mesh")
    require(not obj.hide_render and not obj.hide_viewport and obj.display_type == "TEXTURED"
            and obj.visible_get(), "visible mesh")
    for layer in scene.view_layers:
        require(layer.material_override is None, "material override")
        require(obj.visible_get(view_layer=layer), "mesh visible in each view layer")
    # Blender may retain the append source as a weak reference for future
    # deduplication. No datablock may actually be linked to that library.
    allowed = set() if append_source is None else {append_source.resolve()}
    paths = bpy.utils.blend_paths(absolute=True, packed=False)
    require(not bpy.data.texts and not bpy.data.actions
            and all(Path(p).resolve() in allowed for p in paths)
            and all(Path(lib.filepath).resolve() in allowed for lib in bpy.data.libraries)
            and all(data.library is None for data in bpy.data.user_map()), "standalone dependencies")
    m = packet["manifest"]
    image_count = len(m["texture_ids"]) if "slots" in m else 2 if "emission" in m else 1
    require(len(bpy.data.materials) == len(m.get("slots", [None])) and len(bpy.data.images) == image_count,
            "expected exactly the bound materials and packed textures")
    require(all(not data.animation_data for data in (scene, obj, obj.data))
            and all(not mat.animation_data and mat.node_tree and not mat.node_tree.animation_data
                    for mat in bpy.data.materials), "unanimated preview")
    for key, expected in tags(packet["manifest"], packet_sha).items():
        require(obj.get(key) == expected, key)
    verify_geometry(obj, packet["geometry"], geometry)
    if prefab or m.get("profile") == SLOT_PROFILE:
        # Do not accept a near match on a steep texture discontinuity.
        layer = obj.data.uv_layers["UV0"].data
        require(all(struct.pack("<2f", *layer[loop.index].uv)
                    == struct.pack("<2f", *geometry[1][loop.vertex_index])
                    for loop in obj.data.loops), "source UV0 float32 bits")
    result = preview_material.verify(obj, packet["manifest"], root)
    return obj.name, result


def export(root, dst, packet, packet_sha, geometry, *, portable=False):
    if portable:
        require("source_scope" not in packet["manifest"], "object-local portable preview")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj = build_geometry(packet["geometry"], geometry)
    preview_material.apply(obj, packet["manifest"], root)
    for key, value in tags(packet["manifest"], packet_sha).items():
        obj[key] = value
    if packet["manifest"].get("source_scope") == "prefab":
        prefab_root.apply(obj, prefab_root.source(packet["selection"]))
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.context.view_layer.update()
    configure_views(obj)
    validate(packet, root, packet_sha, geometry)
    verify_views()
    if portable:
        import portable_static

        framing = portable_static.frame(obj)
    # Publish without overwriting existing files, even if two jobs race.
    with tempfile.TemporaryDirectory(dir=dst.parent) as temp:
        path = Path(temp) / "preview.blend"
        require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True,
                                                          relative_remap=False), "save preview")
        if portable:
            def readback(source):
                return validate(packet, root, packet_sha, geometry, source, portable=True)

            portable_static.verify_saved(path, framing, readback)
        require(path.is_file() and digest(root / "manifest.json") == packet_sha, "stable packet")
        os.link(path, dst)
        if portable:
            print("PORTABLE_STATIC_PREVIEW", digest(dst))


def verify(root, asset, receipt, packet, packet_sha, geometry):
    before = digest(asset)
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(asset), load_ui=True,
                                                   use_scripts=False), "scripts-off reopen")
    name, material = validate(packet, root, packet_sha, geometry)
    views = verify_views()
    # A fresh file must import only the object and its actual dependencies.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    require(not bpy.data.objects and not bpy.data.images and not bpy.data.materials, "fresh scene")
    require("FINISHED" in bpy.ops.wm.append(directory=str(asset / "Object") + os.sep,
                                             filename=name, link=False, do_reuse_local_id=False,
                                             use_recursive=True), "fresh Object append")
    new_name, appended = validate(packet, root, packet_sha, geometry, asset)
    require(new_name == name and material == appended, "same object after Append")
    require(before == digest(asset) and packet_sha == digest(root / "manifest.json"), "stable input")
    manifest = packet["manifest"]
    report = {
        "schema": "gdatb.static.receipt.v1", "status": "STATIC_PREVIEW",
        "ready": False, "runtime_verified": False, "blender": bpy.app.version_string,
        "sha256": before, "manifest_sha256": packet_sha, "material_views": views,
        "checks": ["scripts_off_reopen", "fresh_object_append"],
        "material": material, "vertices": len(geometry[0]), "triangles": len(geometry[3]),
        "scope": "One mesh in local coordinates, UV0 and packed base color. "
                 "No scene placement, shader parity, animation or gameplay claim.",
        **{key: manifest[key] for key in identity_keys(manifest)},
    }
    if manifest.get("profile") == SLOT_PROFILE:
        report["scope"] = ("Object-local indexed submeshes, UV and packed source material inputs. "
                           "No placement, lighting, runtime or shader parity claim.")
    elif "emission" in manifest:
        report["scope"] = ("One local mesh with UV0, packed base color and RGB emission. "
                           "No placement, lighting, runtime or shader parity claim.")
    if manifest.get("source_scope") == "prefab":
        report["prefab_root"] = prefab_root.verify(
            bpy.context.scene.objects[0], prefab_root.source(packet["selection"]), geometry[0])
        report["scope"] = "One isolated prefab, source root, local mesh, UV0 and diffuse inputs only."
    encoded = json.dumps(report, indent=2, allow_nan=False) + "\n"
    with receipt.open("x", encoding="utf-8") as file:
        file.write(encoded)
    print("STATIC_PREVIEW", before)


def main():
    pos = sys.argv.index("--")
    argv = sys.argv[:pos]
    require(bpy.app.background and "--disable-autoexec" in argv and "--factory-startup" in argv
            and not ({"--enable-autoexec", "-y"} & set(argv))
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "factory startup and scripts disabled")
    args = sys.argv[pos + 1:]
    require(len(args) in (3, 4) and
            (args[0], len(args)) in (("export", 3), ("portable", 3), ("verify", 4)),
            "export/portable PACKET NEW.blend or verify PACKET FILE.blend NEW.json")
    mode = args[0]
    require(not Path(args[1]).is_symlink(), "regular packet directory")
    root = Path(args[1]).resolve(strict=True)
    asset, output = Path(args[2]).absolute(), Path(args[-1]).absolute()
    require(asset.suffix == ".blend" and not asset.is_symlink()
            and not asset.resolve().is_relative_to(root), "separate .blend file")
    require(not output.is_symlink() and not output.exists() and output.parent.is_dir()
            and not output.resolve().is_relative_to(root), "new output outside packet")
    if mode == "verify":
        require(asset.is_file() and output.suffix == ".json", "saved preview and new JSON receipt")
    packet = check_packet(root)
    packet_sha = digest(root / "manifest.json")
    geometry = parse_obj(root / "mesh.obj", packet["manifest"]["files"]["mesh.obj"])
    if mode in ("export", "portable"):
        export(root, asset, packet, packet_sha, geometry, portable=mode == "portable")
    else:
        verify(root, asset, output, packet, packet_sha, geometry)


if __name__ == "__main__":
    main()
