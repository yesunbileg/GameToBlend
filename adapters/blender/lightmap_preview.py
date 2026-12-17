"""Internal Blender boundary for a verified, single-atlas offline preview."""
import hashlib
import json
import os
from pathlib import Path
import sys

import bpy
import numpy as np
from mathutils import Matrix, Quaternion

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from game_direct_api import scenes
from game_direct_api.dots import require
from game_direct_api.scene_export import file_sha, put
from preview_mesh import build_geometry, parse_obj
import preview_material as materials
from proof_static import check_packet
from scene_collection import fit, unity_world, verified_delta
from verify_geometry import identity, verify_geometry

UV = "Source Lightmap UV1"
TRANSFORM = "Source Lightmap Scale Offset"
TEX = "Source Lightmap Atlas"
MIX = "Preview Base Times Baked Lightmap"
TAGS = ("instance_id", "owner_id", "renderer_id", "renderer_path_id", "mesh_id", "renderer_sha256")


def title(plan):
    return plan["member"].removeprefix("BuildPlayer-") + " Source Lightmap PREVIEW"


def atlas_shader(mat, row, image):
    """Preserve the source base/emission slots; approximate baked response in the shader only."""
    tree = mat.node_tree
    uv = tree.nodes.new("ShaderNodeUVMap")
    uv.uv_map, uv.name, uv.label, uv.location = "UV1", UV, UV, (-1500, -660)
    mapping = tree.nodes.new("ShaderNodeVectorMath")
    mapping.operation, mapping.name, mapping.label = "MULTIPLY_ADD", TRANSFORM, TRANSFORM
    mapping.location = (-1250, -660)
    sx, sy, ox, oy = row["atlas_st"]
    mapping.inputs[1].default_value = (sx, sy, 1)
    mapping.inputs[2].default_value = (ox, oy, 0)
    tex = tree.nodes.new("ShaderNodeTexImage")
    tex.name, tex.label, tex.location = TEX, TEX, (-1000, -660)
    tex.image, tex.interpolation, tex.extension = image, "Linear", "EXTEND"
    multiply = tree.nodes.new("ShaderNodeMixRGB")
    multiply.name, multiply.label, multiply.location = MIX, MIX, (-420, -660)
    multiply.blend_type, multiply.use_clamp, multiply.inputs[0].default_value = "MULTIPLY", False, 1
    principled, = [n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"]
    base = principled.inputs["Base Color"]
    old, = base.links
    source = old.from_socket
    tree.links.remove(old)
    for src, dst in ((uv.outputs["UV"], mapping.inputs[0]),
                     (mapping.outputs[0], tex.inputs["Vector"]),
                     (source, multiply.inputs[1]), (tex.outputs["Color"], multiply.inputs[2]),
                     (multiply.outputs[0], base)):
        tree.links.new(src, dst)
    mat["gdatb_lightmap_atlas_id"] = row["atlas_id"]
    mat["gdatb_baked_color_preview_only"] = True
    mat["gdatb_lighting_parity"] = False


def make(plan, stage, packet, parsed, saved, sha):
    require(not os.path.lexists(saved), "fresh output required")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scn = bpy.context.scene
    scn.name = title(plan)
    col = bpy.data.collections.new(title(plan))
    scn.collection.children.link(col)
    col.asset_mark()
    col.asset_data.description = ("Partial source color-atlas preview. "
                                  "Blender shader approximation, not original Unity lighting.")
    col.asset_data.tags.new("PREVIEW")
    col["gdatb_plan_sha256"] = sha
    col["gdatb_runtime_verified"] = False
    col["gdatb_full_scene"] = False
    col["gdatb_ready"] = False
    col["gdatb_lighting_parity"] = False
    img = bpy.data.images.load(str(stage / "atlas.exr"), check_existing=False)
    desc = plan["atlas"]["texture"]
    img.name = "Baked color atlas " + desc["texture_id"][:16]
    img.colorspace_settings.name, img.alpha_mode = "Non-Color", "NONE"
    img.filepath_raw = "//" + desc["texture_id"] + ".exr"
    raw = (stage / "atlas.exr").read_bytes()
    img.pack(data=raw, data_len=len(raw))
    del raw
    img["gdatb_texture_id"] = desc["texture_id"]
    img["gdatb_payload_sha256"] = desc["payload_sha256"]
    img["gdatb_encoded_sha256"] = desc["sha256"]
    pivots = {}
    for key, item in plan["nodes"].items():
        p = bpy.data.objects.new(item["name"] or "Transform " + item["path_id"], None)
        col.objects.link(p)
        pivots[key] = p
        p.empty_display_size = .1
        p["gdatb_pivot_id"] = key
        p["gdatb_path_id"] = item["path_id"]
    for key, item in plan["nodes"].items():
        p = pivots[key]
        p.parent = pivots.get(item["parent_id"])
        p.rotation_mode = "QUATERNION"
        loc, quat, scale = scenes.local_axes(item)
        p.location, p.rotation_quaternion, p.scale = loc, Quaternion(quat).normalized(), scale

    mesh = None
    uv1 = plan["uv1"]["uv"]
    unlit = None
    for row in plan["rows"]:
        pivot = pivots[row["instance_id"]]
        if mesh is None:
            obj = build_geometry(packet["geometry"], parsed)
            bpy.context.collection.objects.unlink(obj)
            mesh = obj.data
            layer = mesh.uv_layers.new(name="UV1", do_init=False)
            layer.data.foreach_set("uv", [v for loop in mesh.loops for v in uv1[loop.vertex_index]])
            mesh.uv_layers.active_index = 0
            mesh.uv_layers["UV0"].active_render = True
            materials.apply_slots(obj, packet["manifest"], stage / "geometry", object_link=True)
            unlit = obj.material_slots[0].material
        else:
            obj = bpy.data.objects.new(pivot.name + " Surface", mesh)
            for key, val in identity(packet["geometry"]).items():
                obj[key] = val
        col.objects.link(obj)
        obj.name = pivot.name + " Surface"
        obj.parent = pivot
        for key in TAGS:
            obj["gdatb_" + key] = row[key]
        obj["gdatb_lightmap_scale_offset"] = row["atlas_st"]
        slot, = obj.material_slots
        slot.link = "OBJECT"
        slot.material = unlit.copy()
        slot.material.name = pivot.name + " Baked Color Preview"
        atlas_shader(slot.material, row, img)
    require(unlit.users == 0, "unexpected shared base material")
    bpy.data.materials.remove(unlit)
    bpy.context.view_layer.update()
    center, rotation, span, _, diag = fit(col)
    scn.render.filepath = "x" * 1023
    scn.render.filepath = "//"
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "FILE_BROWSER" and space.params:
                    space.params.directory = b"x" * 2048
                    space.params.directory = b"//"
            if area.type == "VIEW_3D":
                view = area.spaces.active
                view.shading.type = "MATERIAL"
                view.shading.use_scene_lights = view.shading.use_scene_world = False
                view.overlay.show_overlays = False
                view.clip_end = max(1000, diag * 20)
                view.region_3d.view_perspective = "ORTHO"
                view.region_3d.view_location, view.region_3d.view_rotation = center, rotation
                view.region_3d.view_distance = span * 1.7
    require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(saved), compress=True,
                                                      relative_remap=False), "compressed preview save")


def link(dst, src):
    require(len(dst.links) == 1 and dst.links[0].from_socket == src, "changed atlas shader link")


def readback(plan, saved, packet, parsed, sha, mode):
    if mode == "reopen":
        require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(saved), use_scripts=False, load_ui=True),
                "scripts-disabled reopen")
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        require(not bpy.data.objects and not bpy.data.images and not bpy.data.materials, "empty Append host")
        require("FINISHED" in bpy.ops.wm.append(directory=str(saved / "Collection") + os.sep,
                                                filename=title(plan), link=False, use_recursive=True,
                                                do_reuse_local_id=False), "fresh Collection Append")
    bpy.context.view_layer.update()
    col, = bpy.context.scene.collection.children
    require(col.name == title(plan) and col.get("gdatb_plan_sha256") == sha and col.asset_data
            and all(col.get("gdatb_" + key) is False
                    for key in ("runtime_verified", "full_scene", "ready", "lighting_parity")),
            "unsealed preview classification")
    objs = {o.get("gdatb_renderer_path_id"): o for o in col.all_objects if o.type == "MESH"}
    require(set(objs) == {r["renderer_path_id"] for r in plan["rows"]} and len(bpy.data.meshes) == 1
            and len(bpy.data.materials) == len(objs), "altered source placements or dedup")
    atlas = plan["atlas"]["texture"]
    expected_image_hashes = {d["texture_id"]: d["sha256"]
                             for slot in packet["manifest"]["slots"]
                             for role in ("texture", "emission", "ao") if (d := slot.get(role))}
    expected_image_hashes[atlas["texture_id"]] = atlas["sha256"]
    seen = {}
    for im in bpy.data.images:
        key = im.get("gdatb_texture_id")
        require(key in expected_image_hashes, "unknown packed image")
        leaf = key + (".exr" if key == atlas["texture_id"] else ".png")
        relative = "//" + leaf
        # Blender rebases the live Image path to the appended file's sibling
        # directory. The packed-file path itself must remain logical/relative.
        allowed = (relative, str(saved.parent / leaf)) if mode == "append" else (relative,)
        require(key not in seen and im.packed_file and im.source == "FILE"
                and len(im.packed_files) == 1 and im.packed_files[0].filepath == relative
                and im.filepath_raw in allowed, "detached image or private path")
        seen[key] = hashlib.sha256(im.packed_file.data).hexdigest()
    require(seen == expected_image_hashes and not bpy.data.texts and not bpy.data.actions
            and not [p for p in bpy.utils.blend_paths(absolute=True, packed=False) if p != str(saved)]
            and all(idblock.library is None for idblock in bpy.data.user_map()), "portability or packed source image bytes")
    uv = plan["uv1"]["uv"]
    u_world = unity_world(plan["nodes"])
    axis = np.eye(4)[[0,2,1,3],:]
    worst = 0
    for row in plan["rows"]:
        obj = objs[row["renderer_path_id"]]
        require(all(obj.get("gdatb_" + k) == row[k] for k in TAGS)
                and tuple(obj.get("gdatb_lightmap_scale_offset")) == tuple(row["atlas_st"])
                and obj.parent["gdatb_pivot_id"] == row["instance_id"] and not obj.modifiers
                and not obj.constraints and not obj.animation_data and obj.matrix_basis == Matrix.Identity(4),
                "source mesh placement")
        worst = max(worst, verified_delta(axis @ u_world(row["instance_id"]) @ axis,
                                          np.asarray(obj.matrix_world, dtype="f8"), 5e-5))
        verify_geometry(obj, packet["geometry"], parsed)
        layer = obj.data.uv_layers["UV1"]
        require(all(tuple(layer.data[loop.index].uv) == tuple(uv[loop.vertex_index])
                    for loop in obj.data.loops) and obj.data.uv_layers["UV0"].active_render, "authored UV1 changed")
        slot, = obj.material_slots
        mat = slot.material
        require(slot.link == "OBJECT" and mat.get("gdatb_material_id") in row["material_ids"]
                and mat.get("gdatb_lightmap_atlas_id") == row["atlas_id"], "unbound or shared placement material")
        tree = mat.node_tree
        u, m, t, mix = [tree.nodes[n] for n in (UV, TRANSFORM, TEX, MIX)]
        sx, sy, ox, oy = row["atlas_st"]
        require(u.uv_map == "UV1" and m.operation == "MULTIPLY_ADD"
                and tuple(m.inputs[1].default_value) == (sx, sy, 1)
                and tuple(m.inputs[2].default_value) == (ox, oy, 0)
                and t.image.get("gdatb_texture_id") == atlas["texture_id"]
                and tuple(t.image.size) == (atlas["width"], atlas["height"])
                and t.image.colorspace_settings.name == "Non-Color"
                and (t.interpolation, t.extension) == ("Linear", "EXTEND")
                and mix.blend_type == "MULTIPLY" and not mix.use_clamp and mix.inputs[0].default_value == 1,
                "changed UV1 transform, atlas or preview sampler")
        link(m.inputs[0], u.outputs["UV"])
        link(t.inputs["Vector"], m.outputs[0])
        link(mix.inputs[2], t.outputs["Color"])
        shader, = [n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"]
        link(shader.inputs["Base Color"], mix.outputs[0])
        require(len(shader.inputs["Emission Color"].links) == 1 and shader.inputs["Emission Strength"].default_value > 0,
                "authored emission no longer bound")
    return {"sha256":file_sha(saved), "renderers":len(objs), "mesh_datablocks":len(bpy.data.meshes),
            "vertices_each":len(parsed[0]), "triangles_each":len(parsed[3]), "packed_image_sha256":seen,
            "materials":len(bpy.data.materials), "max_world_matrix_delta":worst, "blender":bpy.app.version_string,
            "ready":False, "runtime_verified":False, "full_scene":False, "lighting_parity":False}


def main():
    split = sys.argv.index("--")
    require(bpy.app.background and bpy.app.version[:2] == (5, 3)
            and "--disable-autoexec" in sys.argv[:split]
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute, "scripts-disabled Blender 5.3 required")
    mode, stage, sha, output, receipt = sys.argv[split + 1:]
    stage, output, receipt = map(Path, (stage, output, receipt))
    path = stage / "plan.json"
    require(mode in ("make","reopen","append") and not path.is_symlink() and path.stat().st_size <= 8 << 20
            and file_sha(path) == sha and not os.path.lexists(receipt) and not output.is_symlink(),
            "sealed lightmap preview plan")
    plan = json.loads(path.read_bytes())
    require(plan["status"] == "PREVIEW" and all(plan[key] is False for key in (
        "runtime_verified", "full_scene", "ready", "lighting_parity")), "preview only")
    root = stage / "geometry"
    pkt = check_packet(root)
    require(file_sha(root / "manifest.json") == plan["manifest_sha256"]
            and pkt["manifest"]["mesh"]["payload_sha256"] == plan["uv1"]["payload_sha256"]
            and file_sha(stage / "atlas.exr") == plan["atlas"]["texture"]["sha256"], "changed native packets")
    parsed = scenes.axes(parse_obj(root / "mesh.obj", pkt["manifest"]["files"]["mesh.obj"]))
    if mode == "make":
        make(plan, stage, pkt, parsed, output, sha)
    else:
        r = readback(plan, output, pkt, parsed, sha, mode)
        put(receipt, r)
    require(file_sha(path) == sha, "mutated plan")


if __name__ == "__main__":
    main()
