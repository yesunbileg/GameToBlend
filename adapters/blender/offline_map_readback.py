"""Independently check source-backed partial Blender map previews, read only."""
from functools import lru_cache
from hashlib import sha256
import json

import bpy
from mathutils import Matrix
import numpy as np

from .scene_rig import check_roles, image_roles, verify_embedded_bindings
from game_direct_api.dots import require

AXES = [0, 2, 1, 3]
BASIS = np.identity(4)[AXES, :]
IDENTITY = Matrix.Identity(4)


def _source_local(record):
    q = np.asarray(record["rotation"], dtype=np.float64)
    require(q.shape == (4,) and np.isfinite(q).all() and np.linalg.norm(q) > 0, "invalid source rotation")
    x, y, z, w = q / np.linalg.norm(q)
    rotation = np.array([
        [1 - 2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
        [2*(x*y+z*w), 1 - 2*(x*x+z*z), 2*(y*z-x*w)],
        [2*(x*z-y*w), 2*(y*z+x*w), 1 - 2*(x*x+y*y)],
    ])
    local = np.eye(4)
    local[:3,:3] = rotation * np.asarray(record["scale"])
    local[:3,3] = record["position"]
    require(np.isfinite(local).all(), "nonfinite source transform")
    return BASIS @ local @ BASIS


def _close(expected, actual, tolerance):
    value = float(np.max(np.abs(expected - np.asarray(actual, dtype=np.float64))))
    require(np.isfinite(value) and value <= tolerance + 5e-7*float(np.max(np.abs(expected))),
            "map transform differs from source witness")
    return value


def _arr(rows, attr, width, dtype):
    values = np.empty(width*len(rows),dtype=dtype)
    rows.foreach_get(attr,values)
    require(np.isfinite(values).all(),"map geometry contains a nonfinite value")
    return values.reshape(-1,width)


def _mesh_digest(mesh, secondary):
    uv = mesh.uv_layers
    submesh = mesh.attributes.get("unity_submesh")
    require(mesh.is_editable and mesh.vertices and mesh.has_custom_normals
            and uv.active and uv.active.name == "UV0" and uv.active.active_render
            and {u.name for u in uv} in ({"UV0"},{"UV0","UV1"})
            and submesh and submesh.domain == "FACE" and submesh.data_type == "INT"
            and len(mesh.loops) == 3*len(mesh.polygons) > 0 and not mesh.shape_keys,
            "source map mesh channels changed")
    winding = _arr(mesh.loops,"vertex_index",1,"<i4").reshape(-1,3)
    uv1 = _arr(uv["UV1"].data,"uv",2,"<f4").reshape(-1,3,2) if "UV1" in uv else None
    polys = _arr(mesh.polygons,"material_index",1,"<i4")
    sub = _arr(submesh.data,"value",1,"<i4")
    require(np.array_equal(polys,sub) and not polys.any(), "changed map submesh")
    if secondary is not None:
        source = secondary["uv"]
        require(secondary["vertices"] == len(mesh.vertices)
                and ((source is None and uv1 is None) or
                     (source is not None and uv1 is not None
                      and np.array_equal(np.asarray(source,dtype="<f4")[winding],uv1))),
                "map UV1 differs from the source vertex channel")
    fields = (
        _arr(mesh.vertices,"co",3,"<f4"), winding,
        _arr(mesh.corner_normals,"vector",3,"<f4").reshape(-1,3,3),
        _arr(uv["UV0"].data,"uv",2,"<f4").reshape(-1,3,2), polys, sub,
        _arr(mesh.polygons,"use_smooth",1,"bool"), uv1,
    )
    digest = sha256()
    for f in fields:
        if f is None:
            digest.update(b"null")
        else:
            digest.update(json.dumps(f.shape).encode())
            digest.update(f.dtype.str.encode())
            digest.update(f.tobytes(order="C"))
    return digest.hexdigest()


def check(col, plan, witness, inherited_plan, proof):
    """Compare signed placement TRS, exact topology/UV/normals and role-bound images."""
    bpy.context.view_layer.update()
    objects = list(col.all_objects)
    stamp = col.get("gdatb_plan_sha256")
    require(stamp in (None, proof["plan_sha256"], inherited_plan), "unmatched map collection provenance")
    require(col.asset_data and col.is_editable and col.get("gdatb_scene_id") == proof["scene_id"]
            and col.get("gdatb_missing") == len(plan["omitted"])
            and col.get("gdatb_fixed_lod0") == (plan["lod_level"] == 0)
            and len(objects) == len(bpy.context.scene.objects)
            and all(o.is_editable and not o.library for o in objects),
            "partial map collection identity")
    pivots = {o.get("gdatb_instance_id"):o for o in objects
              if o.type == "EMPTY" and not o.get("gdatb_actor_root")}
    geometry = {o.get("gdatb_renderer_id"):o for o in objects if o.type == "MESH"}
    require(set(pivots) == set(plan["nodes"]) and len(geometry) == proof["placed"]
            and None not in geometry and None not in pivots, "map hierarchy keys differ")
    @lru_cache(None)
    def local(key):
        return _source_local(plan["nodes"][key])
    @lru_cache(None)
    def world(key):
        parent = plan["nodes"][key]["parent_id"]
        return local(key) if parent is None else world(parent) @ local(key)
    bound = {}
    for key, obj in pivots.items():
        src = plan["nodes"][key]
        require(obj.parent == pivots.get(src["parent_id"]) and obj.matrix_parent_inverse == IDENTITY
                and obj.get("gdatb_owner_id") == src["owner_id"]
                and obj.get("gdatb_active_self") == src["active_self"], "map pivot parent or active state")
        _close(local(key),obj.matrix_basis,2e-6)
        _close(world(key),obj.matrix_world,2e-5)
    for row in plan["placements"]:
        obj = geometry[row["renderer_id"]]
        require(all(obj.get("gdatb_"+k) == row.get(k) for k in (
                    "owner_id","renderer_id","renderer_path_id","mesh_id","variant_id","enabled","active"))
                and json.loads(obj.get("gdatb_lod", "null")) == row["lod"],
                "source placement or visibility changed")
        if obj.get("gdatb_actor_root"):
            require(any(row["renderer_id"] in r["renderer_ids"] for r in proof["rigs"]),
                    "unreviewed actor surface")
            continue
        key, mid = row["instance_id"], row["mesh_id"]
        require(obj.parent == pivots[key] and obj.matrix_basis == obj.matrix_parent_inverse == IDENTITY
                and not obj.constraints and not obj.hide_viewport and not obj.hide_render
                and obj.data.get("gdatb_mesh_id") == mid
                and [s.material.get("gdatb_material_id") for s in obj.material_slots] == row["material_ids"],
                "wrong visible map placement or ordered material slots")
        _close(world(key),obj.matrix_world,2e-5)
        if mid not in bound:
            require(_mesh_digest(obj.data,plan["uv"].get(mid)) == witness["mesh_geometry"][mid],
                    "source map geometry fingerprint changed")
            bound[mid] = obj.data
        require(bound[mid] == obj.data, "map mesh no longer shared for exact source ID")
    require(set(bound) == set(witness["mesh_geometry"]), "map mesh set mismatch")
    check_roles(proof["checks"]["reopen"],image_roles(bpy.data.images,objects))
    require(verify_embedded_bindings(proof,objects), "wrong embedded source animation")
