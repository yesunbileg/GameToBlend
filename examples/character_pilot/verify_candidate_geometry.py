"""Independent raw geometry / exact morph / ancestry gate for a selected candidate."""
from hashlib import sha256
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rusty"))
from verify_rusty_geometry import axes,dep,key,mesh_report,require

def decoded_morphs(source):
    channels=source["skin"]["morphs"]["channels"] if source["skin"] else []
    return [
        dict(name=c["name"],hash=c["name_hash"]&0xffffffff,frames=[
            dict(weight=f["full_weight"],normal=f["has_normals"],tangent=f["has_tangents"],deltas=f["deltas"])
            for f in c["frames"]]) for c in channels
    ]

def verify_packet(proof,spec):
    d=spec["dependencies"]
    dep(d,spec["asset"]["id"],proof["root"],"exact selected actor")
    keyed={key(r["renderer"]):r for r in proof["rows"]}
    expected, detail, known={}, {}, set()
    for n in spec["nodes"]:
        for r in n["renderers"]:
            info=d[r["id"]]
            chain=info["container_chain"]
            require(len(chain)==1,"one source member")
            k=(info["file"],chain[0],info["path_id"],info["class"])
            require(k in keyed and k not in known,"exact unique renderer/issuer, AO cannot be silently included")
            known.add(k)
            src=keyed[k]
            visible=src["visible_at_lod0"]
            require(r.get("enabled") is visible and r.get("component_enabled") is src["component_enabled"],
                    "renderer visibility matches authored active state and LOD0 policy")
            require(n.get("active") is src["author_active_hierarchy"],"authoring activation state preserved")
            if src["lod_ordinal"] is not None:
                require(r.get("lod_visible") is visible,"authored LOD ordinal")
            dep(d,r["id"],src["renderer"],"source Renderer")
            dep(d,n["id"],src["transform"],"source Transform")
            dep(d,n["game_object"],src["owner"],"source GameObject")
            dep(d,r["mesh"],src["mesh"],"source Mesh")
            require(len(r["materials"])==len(src["materials"]),"strict ordered slots")
            for ms,m in zip(r["materials"],src["materials"],strict=True):
                dep(d,ms,m,"source material")
            m=spec["meshes"][r["mesh"]]
            g=src["geometry"]
            require(m["id"]==r["mesh"] and not m.get("source_vertices") and not m.get("repeated_triangles"),
                    "strict geometry no repaired or reordered vertex mapping")
            for f in ("vertices","normals","faces","slots","uvs"):
                require(m[f]==g[f],f"signed renderer {info['path_id']} {f}")
            require(len(g["counts"])==m["submeshes"]==len(src["materials"]),"every slot has real faces")
            require(bool(r.get("skin")) is bool(src["skin"]),"source skin ownership")
            morphs=decoded_morphs(src)
            require(morphs==m["blend_shapes"],"source morph delta arrays")
            values=src["skin"]["morphs"]["serialized_weights"] if src["skin"] else []
            output_values=r.get("blend_weights",[])
            require(values==output_values and len(values)==len(morphs)
                    and all(type(x) is float for x in output_values),
                    f"signed renderer {info['path_id']} initial morph values not exactly serialized")
            expected[r["id"]]=({**src,"g":g,"visible_lod0":visible},r["mesh"],tuple(r["materials"]))
            detail[r["id"]]=dict(node=n["id"], morphs=morphs, weights=values, vertices=g["vertices"])
    required={k for k,a in keyed.items() if a["visible_at_lod0"]}
    require(required<=known,"missing authored visible renderers")
    require(len({key(m) for src,_,_ in expected.values() if src["visible_lod0"] for m in src["materials"]})>=2,
            "two distinct real face-used visible materials")
    omitted=[a["renderer"]["path_id"] for k,a in keyed.items() if k not in known]
    return expected,detail,omitted

def labels_for(channels):
    allocated={c["name"] for c in channels}
    def take(base):
        while base in allocated:
            base+="_"
        allocated.add(base)
        return base
    basis=take("Basis")
    labels=[(c,[*(take(f"Unity frame {c['hash']:08x} {i+1}") for i in range(len(c["frames"])-1)),c["name"]]) for c in channels]
    return basis,labels

def match3(a,b,tol=2e-5):
    return len(a)==len(b)==3 and all(math.isfinite(x) and abs(x-y)<=tol for x,y in zip(a,b,strict=True))

def verify_saved(bpy,collection,expected,detail,label):
    report=mesh_report(bpy,collection,expected,label)
    objects={o.get("unity_id"):o for o in collection.all_objects if o.type=="MESH"}
    scope={o.get("unity_id"):o for o in collection.all_objects if o.get("unity_game_object")}
    count=0
    for uid,d in detail.items():
        o=objects[uid]
        require(scope.get(d["node"]) == o.parent and o.parent is not None,"saved mesh not on exact source Transform")
        keys=o.data.shape_keys
        if not d["morphs"]:
            require(keys is None,"unexpected morph keys")
            continue
        basis,labels=labels_for(d["morphs"])
        require(keys is not None and keys.use_relative and keys.reference_key is not None
                and keys.reference_key.name==basis and not o.show_only_shape_key
                and list(keys.key_blocks.keys())==[basis, *(name for _,lines in labels for name in lines)],
                "exact source Blender shape keys")
        bpy.context.view_layer.update()
        for (c,ls),authored in zip(labels,d["weights"],strict=True):
            weight_prop=f"unity_weight_{c['hash']:08x}"
            require(keys.get(weight_prop)==authored,"exact saved authored morph weights")
            for i,(frame,name) in enumerate(zip(c["frames"],ls,strict=True)):
                k=keys.key_blocks[name]
                require(not k.mute and k.relative_key==keys.reference_key and not k.vertex_group,
                        "saved editable relative morph shape")
                delta={x[0]:x[1:] for x in frame["deltas"]}
                data=k.data
                require(len(data)==len(d["vertices"]),"shape point extent")
                for ix,(point,v) in enumerate(zip(data,d["vertices"],strict=True)):
                    ref=axes(v); movement=axes(delta[ix][0]) if ix in delta else (0.,0.,0.)
                    require(match3(point.co,tuple(a+b for a,b in zip(ref,movement,strict=True))),
                            f"stored morph position: {name} point {ix}")
                    count+=1
                for attr_name,field,select in (("Normal","normal",1),("Tangent","tangent",2)):
                    attr=o.data.attributes.get(f"UnityMorph{attr_name}_{c['hash']:08x}_{i}")
                    if frame[field]:
                        require(attr and attr.domain=="POINT" and attr.data_type=="FLOAT_VECTOR"
                                and len(attr.data)==len(data),"stored source morph channel")
                        require(all(match3(point.vector,axes(delta[ix][select]) if ix in delta else (0.,0.,0.))
                                    for ix,point in enumerate(attr.data)),"stored morph normal/tangent deltas")
                    else:
                        require(attr is None,"surplus morph vector data")
    return dict(meshes=report,position_shape_checks=count)

def blender_audit(path,expected,details):
    import bpy
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False),
            "scripts-disabled reopen")
    coll=[c for c in bpy.data.collections if c.asset_data is not None]
    require(len(coll)==1,"single marked asset")
    name=coll[0].name
    opened=verify_saved(bpy,coll[0],expected,details,"reopen")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(str(path),link=False,assets_only=True) as (source,target):
        require(source.collections==[name],"unique authored asset import")
        target.collections=[name]
    collection=target.collections[0]
    require(collection is not None,"fresh append")
    bpy.context.scene.collection.children.link(collection)
    return dict(reopen=opened,append=verify_saved(bpy,collection,expected,details,"append"))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("oracle",type=Path)
    p.add_argument("actor")
    p.add_argument("spec",type=Path)
    p.add_argument("--blend",type=Path)
    args=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else None)
    oracle=json.loads(args.oracle.read_bytes())
    require(oracle["schema"]=="gdatb.next-characters-geometry-source.v1","authored geometry oracle schema")
    e,d,omitted=verify_packet(oracle["assets"][args.actor],json.loads(args.spec.read_bytes()))
    result=dict(actor=args.actor,spec_exact=True,meshes=len(e),omitted_not_visible_at_lod0=omitted,
                runtime_verified=False)
    if args.blend:
        file=args.blend.resolve(strict=True)
        result.update(blend=blender_audit(file,e,d),blend_sha256=sha256(file.read_bytes()).hexdigest())
    print(json.dumps(result,separators=(",",":"),allow_nan=False))
if __name__=="__main__":
    main()
