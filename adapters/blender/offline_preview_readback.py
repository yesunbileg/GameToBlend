"""Ordinary Blender reopen and fresh Append for a bounded offline PREVIEW batch.

Inputs are already exported .blends and their source receipts. No saves.
"""
from array import array
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

import bpy

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from game_direct_api.dots import require
from game_direct_api.offline_preview_index import BATCH, READBACK, _json, _relative, _sha, file_record, prop_evidence, scene_evidence
from game_direct_api.library_gate import BUILD, GAME
from adapters.blender import preview_static, rig_portable, scene_rig


def _digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def _values(h, data, channel, fmt, width):
    a = array(fmt,[0]) * (width * len(data))
    data.foreach_get(channel,a)
    require(fmt != "f" or all(map(math.isfinite,a)), "nonfinite mesh coordinates")
    if sys.byteorder != "little":
        a.byteswap()
    h.update(len(a).to_bytes(8,"little"))
    h.update(a)


def _geometry(obj):
    mesh = obj.data
    require(obj.is_editable and mesh.is_editable and mesh.vertices and mesh.polygons
            and mesh.uv_layers.active and mesh.uv_layers.active.active_render, "editable geometry or UV missing")
    h = sha256()
    for group, channel, fmt, width in ((mesh.vertices,"co","f",3),
            (mesh.loops,"vertex_index","i",1),(mesh.polygons,"loop_start","i",1),
            (mesh.polygons,"material_index","i",1),(mesh.corner_normals,"vector","f",3)):
        _values(h,group,channel,fmt,width)
    for uv in mesh.uv_layers:
        require(len(uv.data) == len(mesh.loops), "wrong corner UV count")
        h.update(uv.name.encode("utf-8")+b"\0")
        _values(h,uv.data,"uv","f",2)
    if mesh.shape_keys:
        for shape in mesh.shape_keys.key_blocks:
            h.update(shape.name.encode("utf-8")+b"\0")
            _values(h,shape.data,"co","f",3)
    return h.hexdigest()


def _images(meshes, packed):
    bindings, imaging = {}, set()
    for obj in meshes:
        require(obj.material_slots, "missing material slots")
        for slot in obj.material_slots:
            mat = slot.material
            require(mat and mat.is_editable and mat.node_tree, "missing editable material")
            nodes = mat.node_tree.nodes
            require(any(n.type == "OUTPUT_MATERIAL" and n.inputs[0].is_linked for n in nodes),
                    "disconnected material output")
            tex = [n for n in nodes if n.type == "TEX_IMAGE" and not n.mute]
            require(tex and all(n.image and n.outputs[0].is_linked for n in tex), "unbound texture node")
            imaging.update(n.image for n in tex)
    for image in imaging:
        ident = image.get("gdatb_texture_id") or image.get("source_id")
        require(ident and image.packed_file and len(image.packed_files) == 1
                and all(x > 0 for x in image.size), "missing packed image role")
        h = sha256(image.packed_file.data).hexdigest()
        require(bindings.setdefault(ident,h) == h, "conflicting packed bytes")
    require(bindings == packed and imaging == {i for i in bpy.data.images if i.packed_file}, "wrong packed image set")
    return sorted((image.get("gdatb_texture_id") or image.get("source_id"),image.alpha_mode,
                   image.colorspace_settings.name) for image in imaging)


def _mesh_key(obj):
    return obj.get("gdatb_renderer_id") or obj.get("source_renderer")


def _collection_digest(row, proof, appended, scene=None):
    col = bpy.data.collections.get(proof["collection"])
    require(col and col.asset_data and col in list(bpy.context.scene.collection.children), "missing local Collection")
    if row["kind"] == "actor":
        rig_portable.verify_actor(col,proof,appended=appended)
    elif scene is None:
        scene_rig.verify_map_actions(proof,col)
    else:
        from adapters.blender.offline_map_readback import check
        check(col,*scene,proof)
    meshes = [o for o in col.all_objects if o.type == "MESH"]
    require(meshes and all(_mesh_key(o) for o in meshes), "unidentified mesh")
    require(len({_mesh_key(o) for o in meshes}) == len(meshes), "duplicate renderer")
    if row["kind"] == "map":
        positions = {p["renderer_id"]:p for p in proof["placements"]}
        require(set(positions) == {_mesh_key(obj) for obj in meshes}, "wrong placed renderer set")
        for obj in meshes:
            p = positions[_mesh_key(obj)]
            require(obj.get("gdatb_owner_id") == p["owner_id"] and obj.get("gdatb_mesh_id") == p["mesh_id"]
                    and [s.material.get("gdatb_material_id") for s in obj.material_slots] == p["material_ids"],
                    "wrong placement source dependency")
    return _digest(dict(meshes=sorted((_mesh_key(o),_geometry(o)) for o in meshes),
                        image_roles=_images(meshes,row["packed"])))


def _object_digest(row, proof, packet_path, appended):
    packet = preview_static.check_packet(packet_path)
    native = preview_static.parse_obj(packet_path/"mesh.obj",packet["manifest"]["files"]["mesh.obj"])
    name, material = preview_static.validate(packet,packet_path,proof["manifest_sha256"],native,appended)
    require(material == proof["material"], "source material changed")
    obj = bpy.context.scene.objects[name]
    return name, _digest(dict(mesh=_geometry(obj),image_roles=_images([obj],row["packed"])))


def _prop_digest(row, proof, native, stage, appended):
    from examples.rig_source.rigid_blender import read_scene
    checked = read_scene(native,append_source=appended)
    expected = proof["checks"][stage]
    require(all(checked[key] == expected[key] for key in (
        "source_frames","scalar_checks","vertex_checks","distinct_evaluated_states",
        "authored_keys","slots","curves","source_action","source_normals","packed","material_proof")),
        "rigid local Action or material readback changed")
    col = bpy.data.collections[proof["collection"]]
    obj, = [obj for obj in col.all_objects if obj.type == "MESH"]
    return _digest(dict(mesh=_geometry(obj),image_roles=_images([obj],row["packed"]),
                        samples=checked["source_frames"],clip=row["clip_id"]))


def observe(root, row):
    asset = file_record(root,row["asset"],row["sha256"],row["size_bytes"])
    proof = _json(_relative(root,row["source_receipt"]),row["source_receipt_sha256"])
    require(proof.get("sha256") == row["sha256"] and proof.get("runtime_verified") is False,
            "unmatched source readback proof")
    scene = scene_evidence(root,row,proof) if proof.get("schema") == "gdatb.offline.partial-scene-receipt.v1" else None
    prop = prop_evidence(root,row,proof) if row["kind"] == "animated_prop" else None
    if prop is not None:
        with bpy.data.libraries.load(str(asset),link=False,assets_only=True) as (source,_):
            require(list(source.collections) == [proof["collection"]] and
                    list(source.actions) == [prop["clip"]["name"]], "missing rigid Action catalog entry")
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(asset),load_ui=True,use_scripts=False),
            "ordinary Blender reopen did not finish")
    if row["kind"] == "object":
        group = "Object"
        manifest = _relative(root,row["packet_manifest"])
        require(_sha(manifest) == proof["manifest_sha256"],"changed packet")
        name, first = _object_digest(row,proof,manifest.parent,None)
    else:
        group, name = "Collection", proof["collection"]
        first = (_collection_digest(row,proof,False,scene) if prop is None
                 else _prop_digest(row,proof,prop,"reopen",None))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    require(not bpy.data.objects and not bpy.data.materials and not bpy.data.images, "fresh Append setup")
    if prop is not None:
        bpy.context.scene.render.fps = int(prop["clip"]["sample_rate"])
    require("FINISHED" in bpy.ops.wm.append(directory=str(asset/group)+"/",filename=name,
                                             link=False,do_reuse_local_id=False,use_recursive=True,
                                             clear_asset_data=False), "ordinary Blender Append did not finish")
    if row["kind"] == "object":
        after = _object_digest(row,proof,manifest.parent,asset)[1]
    elif prop is not None:
        after = _prop_digest(row,proof,prop,"append",asset)
    else:
        after = _collection_digest(row,proof,True,scene)
    require(first == after and _sha(asset) == row["sha256"],"Append differs from reopened asset")
    return dict(schema=READBACK,status="PASS",key=row["key"],kind=row["kind"],sha256=row["sha256"],
                reopen=True,append=True,geometry_sha256=after,packed=row["packed"],
                source_receipt_sha256=row["source_receipt_sha256"],
                blender=bpy.app.version_string,build=bpy.app.build_hash.decode())


def main():
    require(bpy.app.background and bpy.app.version[:3] == (5,3,1) and
            "--disable-autoexec" in sys.argv and "--factory-startup" in sys.argv,
            "ordinary Blender 5.3.1 factory startup required")
    plan, result = map(Path,sys.argv[sys.argv.index("--")+1:])
    batch = _json(plan)
    require(batch.get("schema") == BATCH and batch.get("game_id") == GAME
            and batch.get("build_id") == BUILD and 0 < len(batch["rows"]) <= 32,
            "not a bounded offline batch")
    rows = [observe(plan.parent,row) for row in batch["rows"]]
    with result.open("x",encoding="utf-8") as out:
        json.dump(rows,out,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":"))
        out.write("\n")
    print("OFFLINE PREVIEW OPEN+APPEND",len(rows))


if __name__ == "__main__":
    main()
