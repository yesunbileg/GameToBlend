"""Independent two-material filter for an already-exported Rusty .blend.

Run in Blender 5.3 background with --factory-startup --disable-autoexec.
Uses only in-memory witness meshes and an ephemeral EXR; never saves an edit.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rusty_material_contract import MATERIALS, SHADER_ID, SHADER_SHA, color_of, digest, require, verify_plan


def bind(output, target, what):
    require(len(target.links) == 1 and target.links[0].from_socket == output
            and target.links[0].is_valid and not target.links[0].is_muted, what)


def close(a, b, what):
    require(np.allclose(a, b, rtol=0, atol=1e-6), what)


def verify_material(mat, mid, e, atlas):
    require(mat.get("unity_id") == mid and mat.get("unity_shader_id") == SHADER_ID
            and mat.library is None, "saved material identity")
    close(tuple(mat.diffuse_color), e["tint"], "source viewport tint")
    tree = mat.node_tree
    require(tree is not None, "shader graph")
    nodes = tree.nodes
    image_node = nodes["Source Base Texture"]
    mapping = nodes["Source UV Transform"]
    tint = nodes["Source Tint"]
    shader = nodes["GameToBlend Shader"]
    mix = nodes["Source Face Culling"]
    facing = nodes["Source Cull Facing"]
    back = nodes["Culled Face"]
    output, = [n for n in nodes if n.type == "OUTPUT_MATERIAL"]
    uv, = [n for n in nodes if n.type == "UVMAP"]
    require(len(nodes) == 12 and len(tree.links) == 11 and not any(n.mute for n in nodes),
            "unexpected or muted source graph")
    require(uv.uv_map == "UV0" and not uv.from_instancer and mapping.vector_type == "POINT",
            "explicit source UV0")
    close(tuple(mapping.inputs["Scale"].default_value), (1, 1, 1), "identity scale")
    close(tuple(mapping.inputs["Location"].default_value), (0, 0, 0), "identity offset")
    close(tuple(mapping.inputs["Rotation"].default_value), (0, 0, 0), "identity rotation")
    bind(uv.outputs["UV"], mapping.inputs["Vector"], "UV link")
    bind(mapping.outputs["Vector"], image_node.inputs["Vector"], "sampler link")
    require(image_node == nodes.active and image_node.projection == "FLAT"
            and image_node.interpolation == "Linear" and image_node.extension == "REPEAT"
            and image_node.get("unity_image_id") == atlas["id"] and not image_node.outputs["Alpha"].is_linked,
            "active source RGB sampler")
    image = image_node.image
    require(image.library is None and image.source == "FILE" and not image.is_dirty
            and image.alpha_mode == "CHANNEL_PACKED" and image.colorspace_settings.name == "sRGB"
            and len(image.packed_files) == 1 and image.packed_files[0].filepath.startswith("//"),
            "standalone packed image")
    require(tuple(image.size) == (e["size"], e["size"])
            and hashlib.sha256(image.packed_file.data).hexdigest() == atlas["packed_sha256"],
            "packed source PNG bytes")
    bind(image_node.outputs["Color"], tint.inputs[1], "texture → source tint")
    require(tint.blend_type == "MULTIPLY" and not tint.use_clamp and not tint.use_alpha
            and tint.inputs[0].default_value == 1, "source tint operator")
    close(tuple(tint.inputs[2].default_value), e["tint"], "authored tint")
    src = tint.outputs[0]
    for name, operation, constants in (
            ("Diffuse Scale", "MULTIPLY_ADD", (e["scale"], 1 - e["scale"])),
            ("Diffuse Floor", "MAXIMUM", (.1,)),
            ("Diffuse Ceiling", "MINIMUM", (3.,))):
        node = nodes[name]
        require(node.operation == operation, "source clamp operator")
        bind(src, node.inputs[0], "source clamp input")
        for i, value in enumerate(constants, 1):
            close(tuple(node.inputs[i].default_value), (value,) * 3, "source clamp constant")
        src = node.outputs["Vector"]
    bind(src, shader.inputs["Base Color"], "clamped base color")
    require(shader.inputs["Alpha"].default_value == 1
            and shader.inputs["Emission Strength"].default_value == 0
            and tuple(back.inputs["Color"].default_value) == (1, 1, 1, 1)
            and output.is_active_output, "opaque front with no invented emission")
    bind(facing.outputs["Backfacing"], mix.inputs[0], "source-facing policy")
    bind(shader.outputs["BSDF"], mix.inputs[1], "front-face shading")
    bind(back.outputs[0], mix.inputs[2], "backface culling")
    bind(mix.outputs[0], output.inputs["Surface"], "source active surface")
    return src, mix.inputs[1]


def asset_check(asset, plan):
    objs = [o for o in asset.all_objects if o.get("unity_role") == "renderer"]
    found = {o["unity_id"]: o for o in objs}
    require(len(found) == len(objs) == len(plan["renderers"]) and set(found) == set(plan["renderers"]),
            "one exact object per renderer")
    require(all(l.material_override is None for l in bpy.context.scene.view_layers), "no view layer override")
    materials, report = {}, {}
    for rid, e in plan["renderers"].items():
        o = found[rid]
        require(o.type == "MESH" and len(o.material_slots) == 1 and o.material_slots[0].link == "DATA",
                "exact single used material slot per renderer")
        require(o.visible_get() is e["visible"] and o.hide_render is (not e["visible"]),
                "reopened material renderer visibility")
        g = e["source"]["g"]
        require([p.material_index for p in o.data.polygons] == g["slots"]
                and [list(p.vertices)[::-1] for p in o.data.polygons] == g["faces"],
                "source face assignment and winding")
        require(set(o.data.uv_layers.keys()) == set(g["uvs"]), "all source UV layers")
        for name, packed in g["uvs"].items():
            saved = o.data.uv_layers[name]
            require(len(saved.data) == len(o.data.loops), "all source loop UVs")
            expect = np.array(packed, dtype="f4")[[p.vertex_index for p in o.data.loops]]
            actual = np.empty(2 * len(o.data.loops), dtype="f4")
            saved.data.foreach_get("uv", actual)
            require(np.array_equal(actual.reshape(-1, 2), expect), "exact source loop coordinates")
        mat, mid = o.material_slots[0].material, e["material"]
        verify_material(mat, mid, MATERIALS[mid], plan["materials"][mid])
        materials[mid] = mat
        report[rid] = {"visible": e["visible"], "faces": len(g["faces"]), "material": mid,
                       "uv": sorted(g["uvs"])}
    require(set(materials) == set(MATERIALS), "two source material IDs")
    return materials, report


def load_pixels(atlas, rgba_sha256):
    pic = bpy.data.images.load(atlas["path"], check_existing=False)
    pic.alpha_mode = "CHANNEL_PACKED"
    w, h = pic.size
    px = np.empty(4*w*h, dtype="f4")
    pic.pixels.foreach_get(px)
    px = px.reshape((h, w, 4))
    normalized = np.rint(px[::-1] * 255).astype("u1")
    require(hashlib.sha256(normalized.tobytes()).hexdigest() == rgba_sha256,
            "PNG decoded to independently matched source RGBA bytes")
    bpy.data.images.remove(pic)
    return px


def sample_reference(image, uv):
    h,w,_ = image.shape
    x,y = uv[0]*w-.5,uv[1]*h-.5
    a,b = math.floor(x), math.floor(y)
    out = np.zeros(3)
    for i in (a,a+1):
        for j in (b,b+1):
            out += image[j%h, i%w, :3] * ((1-abs(x-i))*(1-abs(y-j)))
    return out


def witnesses(materials, plan, qa, lib):
    # Do not test synthesized nodes: substitute emission for only the final
    # lighting closure in this temporary scene and sample the original graph.
    mats = list(materials.items())
    lookup = {mid:i for i,(mid, _) in enumerate(mats)}
    samples = []
    for renderer in plan["renderers"].values():
        if not renderer["visible"]: continue
        g = renderer["source"]["g"]
        uv = g["uvs"]["UV0"]
        for face in g["faces"]:
            p = tuple(sum(uv[idx][a] for idx in face) / 3 for a in range(2))
            samples.append((renderer["material"], p, False))
    samples += [(mid,next(p for m,p,_ in samples if m == mid),True) for mid,_ in mats]
    n = math.ceil(math.sqrt(len(samples)))
    verts, faces = [], []
    for i, (_mid,_p,reverse) in enumerate(samples):
        x,y=i%n,i//n
        face=tuple(range(len(verts),len(verts)+4))
        faces.append(face[::-1] if reverse else face)
        verts.extend(((x,y,0),(x+1,y,0),(x+1,y+1,0),(x,y+1,0)))
    mesh = bpy.data.meshes.new("UV0 color witnesses")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("UV0 color witnesses",mesh)
    bpy.context.scene.collection.objects.link(obj)
    atlas_pixels = {}
    for mid, mat in mats:
        temp = mat.copy()
        mesh.materials.append(temp)
        e = MATERIALS[mid]
        original = qa["materials"][mid]
        require(original["source"]["sha256"] == e["raw"] and original["shader"]["sha256"] == SHADER_SHA
                and original["tint"] == e["tint"] and original["wrap"] == e["scale"]
                and original["image"] == e["tex"]
                and qa["textures"][e["tex"]]["source"]["sha256"] == e["texture_raw"],
                "independent serialized material and shader bytes")
        atlas = plan["materials"][mid]
        atlas_pixels[mid] = load_pixels(atlas, qa["textures"][e["tex"]]["rgba_sha256"])
        base_color, visible_front = verify_material(temp, mid, e, atlas)
        em = temp.node_tree.nodes.new("ShaderNodeEmission")
        temp.node_tree.links.new(base_color, em.inputs["Color"])
        temp.node_tree.links.new(em.outputs["Emission"], visible_front)
    layer = mesh.uv_layers.new(name="UV0")
    for p, (mid, xy, _) in zip(mesh.polygons,samples,strict=True):
        p.material_index = lookup[mid]
        for index in p.loop_indices:
            layer.data[index].uv = xy
    expected=[]
    for p, (mid,_,reverse) in zip(mesh.polygons,samples,strict=True):
        xy = layer.data[p.loop_start].uv
        expected.append(None if reverse else color_of(sample_reference(atlas_pixels[mid],xy), MATERIALS[mid]))
    del atlas_pixels
    lib.hide_render = True
    scene = bpy.context.scene
    # Legacy source worker prepares preview worlds/cameras. Remove just the
    # scene's active assignment for this temporary shade witness.
    cam = bpy.data.cameras.new("Texture witness")
    cam.type, cam.ortho_scale = "ORTHO", n
    eye = bpy.data.objects.new("Texture witness", cam)
    scene.collection.objects.link(eye)
    eye.location = (n/2,n/2,4)
    scene.camera = eye
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.film_transparent = True
    scene.render.resolution_x = scene.render.resolution_y = 8*n
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "32"
    with tempfile.TemporaryDirectory() as temp:
        scene.render.filepath = str(Path(temp)/"witness.exr")
        require("FINISHED" in bpy.ops.render.render(write_still=True), "CPU diagnostic completed")
        pic = bpy.data.images.load(scene.render.filepath, check_existing=False)
        got = np.empty(4*(8*n)**2,dtype="f4")
        pic.pixels.foreach_get(got)
        got = got.reshape(8*n,8*n,4)
        colors = [tuple(got[(i//n)*8+4,(i%n)*8+4]) for i in range(len(samples))]
    report = {mid: dict(samples=0, rgb_error=0., backfaces=0, nonwhite=0, chromatic=0) for mid,_ in mats}
    for (mid,_,reverse), rgba, ref in zip(samples,colors,expected,strict=True):
        require(all(math.isfinite(v) for v in rgba), "finite diagnostic sample")
        record=report[mid]
        if reverse:
            require(abs(rgba[3]) < 1e-5, "backface is transparent")
            record["backfaces"] += 1
            continue
        require(abs(rgba[3]-1) < 1e-5, "opaque source-facing sample")
        error=max(abs(a-b) for a,b in zip(rgba[:3],ref,strict=True))
        record["rgb_error"]=max(record["rgb_error"],error)
        record["samples"]+=1
        record["nonwhite"]+=int(any(abs(c-1)>1e-3 for c in rgba[:3]))
        record["chromatic"]+=int(max(rgba[:3])-min(rgba[:3])>1e-3)
    require(sum(x["samples"] for x in report.values()) == plan["visible_faces"], "every visible triangle")
    require(all(v["backfaces"]==1 and v["samples"]>0 and v["rgb_error"]<1e-3 for v in report.values()),
            "RGB diagnostic difference or missing material")
    return report


def main():
    offset=sys.argv.index("--")
    require(bpy.app.background and "--disable-autoexec" in sys.argv[:offset]
            and "--factory-startup" in sys.argv[:offset]
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute, "scripts-off background")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("spec",type=Path)
    p.add_argument("geometry",type=Path)
    p.add_argument("native_qa",type=Path)
    p.add_argument("asset",type=Path)
    a=p.parse_args(sys.argv[offset+1:])
    paths=[a.spec,a.geometry,a.native_qa,a.asset]
    before=[digest(path) for path in paths]
    plan=verify_plan(json.loads(a.spec.read_bytes()), json.loads(a.geometry.read_bytes()), a.spec.parent)
    q=json.loads(a.native_qa.read_bytes())
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(a.asset),load_ui=False,use_scripts=False),
            "scripts-off reopen")
    lib,=[c for c in bpy.data.collections if c.asset_data is not None]
    title=lib.name
    _, reopened=asset_check(lib,plan)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(str(a.asset.resolve()),link=False,assets_only=True) as (src,dst):
        require(src.collections==[title], "one asset-marked collection")
        dst.collections=[title]
    lib,=dst.collections
    bpy.context.scene.collection.children.link(lib)
    bpy.context.view_layer.update()
    materials, appended=asset_check(lib,plan)
    require(reopened==appended, "same two surfaces after fresh Append")
    record=witnesses(materials,plan,q,lib)
    require(before==[digest(path) for path in paths], "unchanged inputs")
    print("RUSTY_MATERIAL_PASS",json.dumps(dict(sha256=before[-1],visible_faces=plan["visible_faces"],
                                               reopen=reopened,append=appended,swatches=record,
                                               scope="CPU base color and culling, not Unity runtime or lighting"),
                                          allow_nan=False))


if __name__=="__main__":
    main()
