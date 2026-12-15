"""Compare adapter packet and Blender mesh readback to independent raw geometry."""
import argparse
import json
import math
from pathlib import Path
import sys

def require(ok, field):
    if not ok:
        raise ValueError(f"independent geometry mismatch: {field}")

def key(proof):
    return proof["file"], proof["container"], proof["path_id"], proof["class_name"]

def dep(dependencies, uid, exact, label):
    record=dependencies.get(uid)
    require(isinstance(record,dict) and record.get("id")==uid, label+" dependency ID")
    require((record.get("file"),record.get("container_chain"),record.get("path_id"),record.get("class"))
            == (exact["file"],[exact["container"]],exact["path_id"],exact["class_name"]),label+" serialized identity")
    return uid

def audit_packet(oracle,spec):
    require(oracle.get("schema")=="gdatb.rusty.geometry-source.v1","schema")
    d=spec["dependencies"]
    dep(d,spec["asset"]["id"],oracle["root"],"root")
    facts={key(r["renderer"]):r for r in oracle["rows"]}
    consumed, chosen={},{}
    for n in spec["nodes"]:
        for r in n["renderers"]:
            ref=d[r["id"]]
            chain=ref["container_chain"]
            require(len(chain)==1,"renderer member chain")
            k=ref["file"],chain[0],ref["path_id"],ref["class"]
            require(k in facts and k not in consumed,"exact expected unique renderer (no shadow/other donor)")
            src=facts[k]
            consumed[k]=(r,n)
            show=src["visible_lod0"]
            require(r["enabled"] is show and r["component_enabled"] is True,"explicit LOD0 admission")
            require(r.get("lod_visible",True) is show,"explicit LOD membership")
            dep(d,r["id"],src["renderer"],"renderer")
            dep(d,n["id"],src["transform"],"renderer transform")
            dep(d,n["game_object"],src["owner"],"renderer owner")
            dep(d,r["mesh"],src["mesh"],"mesh")
            require(len(r["materials"])==len(src["materials"]),"material slot count")
            for i,uid in enumerate(r["materials"]):
                dep(d,uid,src["materials"][i],"ordered material slot")
            m=spec["meshes"][r["mesh"]]
            g=src["g"]
            require(m["id"]==r["mesh"] and not m.get("source_vertices") and not m.get("repeated_triangles"),
                    "no relabeling, repair, or resequencing of vertices")
            for field in ("vertices","normals","uvs","faces","slots"):
                require(m[field]==g[field],field+" matches independent geometry")
            require(m["submeshes"]==len(g["counts"]) and all(c>0 for c in g["counts"]),
                    "each declared material slot is occupied by real source faces")
            require(bool(r.get("skin")) is (src["renderer"]["class_name"]=="SkinnedMeshRenderer"),
                    "rig ownership")
            chosen[r["id"]]=(src,r["mesh"],tuple(r["materials"]))
    require({k for k,x in facts.items() if x["visible_lod0"]}<=set(consumed),
            "LOD0 body and exact Mask_F must both be present")
    require(len({key(m) for s,_,_ in chosen.values() if s["visible_lod0"] for m in s["materials"]})>=2,
            "two face-used, distinct source material identities on visible LOD0 set")
    return chosen

def axes(v):
    return v[0],v[2],v[1]

def mesh_report(bpy,collection,expected,label):
    objects=[o for o in collection.all_objects if o.type=="MESH"]
    by_id={o.get("unity_id"):o for o in objects}
    require(len(objects)==len(by_id)==len(expected) and set(by_id)==set(expected),
            label+" exact renderer instance collection")
    report=[]
    for uid,(src,mesh_id,mat_ids) in expected.items():
        obj=by_id[uid]
        stored=obj.data
        g=src["g"]
        show=src["visible_lod0"]
        require(stored.get("unity_id")==mesh_id,"saved exact mesh ID")
        require(obj.get("unity_renderer_enabled") is True and obj.get("unity_lod_preview_visible",True) is show
                and (not obj.hide_render) is show and (not obj.hide_viewport) is show,
                label+" stored LOD visibility")
        require([s.material.get("unity_id") if s.material else None for s in obj.material_slots]==list(mat_ids),
                label+" Blender ordered material IDs")
        require(len(stored.vertices)==len(g["vertices"]) and len(stored.polygons)==len(g["faces"]),
                label+" exact stored vertex/face counts")
        require(all(tuple(v.co)==axes(s) for v,s in zip(stored.vertices,g["vertices"],strict=True)),
                label+" exact stored Float32 coordinates with unit handedness swap")
        coord_error=0.0
        require(stored.has_custom_normals and len(stored.corner_normals)==3*len(g["faces"]),
                label+" custom corner normals")
        normal_error=0.
        for loop,normal in zip(stored.loops,stored.corner_normals,strict=True):
            s=axes(g["normals"][loop.vertex_index])
            length=math.hypot(*s)
            require(all(math.isfinite(a) for a in normal.vector),label+" custom normal finite")
            error=max(abs(a-b/length) for a,b in zip(normal.vector,s,strict=True))
            normal_error=max(normal_error,error)
        require(normal_error<=.0012,label+" preserved source normal directions")
        bpy.context.view_layer.update()
        arrays=[("stored",stored)]
        if show:
            arrays.append(("evaluated",obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data))
        for mode,m in arrays:
            require(len(m.vertices)==len(g["vertices"]) and len(m.polygons)==len(g["faces"])
                    and len(m.loops)==3*len(g["faces"]),label+" "+mode+" topology extent")
            require(all(tuple(p.vertices)==tuple(reversed(f)) and p.material_index==slot
                        for p,f,slot in zip(m.polygons,g["faces"],g["slots"],strict=True)),
                    label+" "+mode+" reversed triples + source slot ordering")
            require(set(m.uv_layers.keys())==set(g["uvs"]),label+" "+mode+" exact set of UV layers")
            for layer,reference in g["uvs"].items():
                require(all(tuple(uv.uv)==tuple(reference[loop.vertex_index]) for loop,uv in
                            zip(m.loops,m.uv_layers[layer].data,strict=True)),
                        label+" "+mode+" premultiplication-free UV coordinates")
        report.append(dict(renderer=src["renderer"]["path_id"],mesh=src["mesh"]["path_id"],
                           vertices=len(stored.vertices),triangles=g["counts"],uv_layers=list(g["uvs"]),
                           max_coordinate_delta=coord_error,max_normal_component_delta=normal_error,visible=show))
    return report

def audit_blend(path,expected):
    import bpy
    ok=bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
    require("FINISHED" in ok,"scripts-disabled reopen")
    assets=[c for c in bpy.data.collections if c.asset_data is not None]
    require(len(assets)==1,"single asset-marked collection")
    label=assets[0].name
    report={"reopen":mesh_report(bpy,assets[0],expected,"reopen")}
    # Start fresh, append a single collection as the user can, and exercise the readback.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(str(path),link=False,assets_only=True) as (src,dst):
        require(src.collections==[label],"single appendable asset collection")
        dst.collections=[label]
    appended=dst.collections[0]
    require(appended is not None,"fresh collection Append")
    bpy.context.scene.collection.children.link(appended)
    report["append"]=mesh_report(bpy,appended,expected,"append")
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("oracle",type=Path)
    p.add_argument("spec",type=Path)
    p.add_argument("--blend",type=Path)
    args=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else None)
    o=json.loads(args.oracle.read_bytes())
    s=json.loads(args.spec.read_bytes())
    expected=audit_packet(o,s)
    report={"packet_exact":True,"geometries":len(expected),"visible_renderers":sum(x[0]["visible_lod0"] for x in expected.values())}
    if args.blend is not None:
        report["blend"]=audit_blend(args.blend.resolve(strict=True),expected)
    print(json.dumps(report,separators=(",",":"),allow_nan=False))
if __name__=="__main__":
    main()
