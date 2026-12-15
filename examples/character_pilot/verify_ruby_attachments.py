"""Verify rigid legbrace attachments follow the exact source Transform chains."""
import hashlib
import json
import math
from pathlib import Path
import sys
import bpy
from mathutils import Matrix, Quaternion, Vector

MARKERS={"15583":("11145","13144"),"15471":("13023","13136"),"15494":("13036","13141")}
RUBY_ROOT_HASH="1f10558eb57ee84c6d43191f4f8902018adea623d9af5630cb4a475ff96a3add"

def ok(flag, label):
    if not flag:
        raise ValueError("Ruby attachment mismatch: "+label)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def conjugated_transform(t):
    x,y,z,w=t["rotation"]
    p,s=t["position"],t["scale"]
    return Matrix.LocRotScale((p[0],p[2],p[1]),Quaternion((w,-x,-z,-y)).normalized(),(s[0],s[2],s[1]))

def matrix_delta(a,b):
    diffs=[abs(x-y) for ar,br in zip(a,b,strict=True) for x,y in zip(ar,br,strict=True)]
    ok(all(map(math.isfinite,diffs)),"finite transforms")
    return max(diffs)

def verify(collection,source,spec):
    deps=spec["dependencies"]
    actor_path=source["root_transform"]["path_id"]
    render={deps[r["id"]]["path_id"]:(r["id"],n["id"]) for n in spec["nodes"] for r in n["renderers"]}
    tr_map={deps[n["id"]]["path_id"]:n["id"] for n in spec["nodes"]}
    objs={o.get("unity_id"):o for o in collection.all_objects if o.get("unity_id") is not None}
    results=[]
    for pid,(node_pid,target_pid) in MARKERS.items():
        a,ta=render[pid]
        ok(ta==tr_map[node_pid],"exact source mesh/attachment assignment")
        ob,at,target=objs[a],objs[ta],objs[tr_map[target_pid]]
        ok(ob.parent==at and ob.parent_type=="OBJECT" and at.parent==target and at.parent_type=="OBJECT",
           "saved immediate brace/attachment/bone parenting")
        ok(ob.type=="MESH" and not ob.modifiers and not ob.hide_render and not ob.hide_viewport and not ob.library,
           "local visible rigid mesh")
        cell=source["nodes"][node_pid]
        ok(cell["parent"]==target_pid and cell["active"] is True,"source active brace and bone node")
        p=node_pid
        current=at
        depth=0
        while True:
            ok(current is not None and current.get("unity_id")==tr_map[p],"all source parent links to actor")
            if p==actor_path:
                break
            p=source["nodes"][p]["parent"]
            current=current.parent
            depth+=1
        expected=conjugated_transform(cell["transform_values"])
        results.append(dict(renderer=pid,transform=node_pid,parent=target_pid,depth=depth,o=ob,a=at,t=target,l=expected,
                            samples=0,world_samples=0,delta=0.,movement=0.,start=None))
    for half in range(2,85):
        scene=bpy.context.scene
        scene.frame_set(half//2,subframe=(half%2)/2)
        graph=bpy.context.evaluated_depsgraph_get()
        for case in results:
            mesh,tr,parent,w=(case[k] for k in ("o","a","t","l"))
            a=tr.evaluated_get(graph)
            b=mesh.evaluated_get(graph)
            inside=parent.evaluated_get(graph).matrix_world @ w
            ok(matrix_delta(a.matrix_local,w)<=2e-5,"unchanged source brace local rigid T/Q/S")
            ok(matrix_delta(a.matrix_world,inside)<=2e-5,"authored brace Transform follows exact animated target")
            ok(matrix_delta(b.matrix_world,inside)<=2e-5,"rigid renderer remains at authored socket transform")
            corners=[]
            for vv,source_vertex in zip(b.data.vertices,mesh.data.vertices,strict=True):
                p,q=b.matrix_world @ vv.co,inside @ source_vertex.co
                d=max(abs(x-y) for x,y in zip(p,q,strict=True))
                ok(math.isfinite(d) and d<=2e-5,"actual brace vertex follows source rigid transform")
                case["delta"]=max(case["delta"],d)
                corners.append(p.copy())
            if case["start"] is None:
                case["start"]=corners
            case["movement"]=max(case["movement"],max((v-u).length for v,u in zip(corners,case["start"],strict=True)))
            case["samples"]+=1
            case["world_samples"]+=len(corners)
    for r in results:
        ok(r["movement"]>0.001,"nonzero real observed attachment movement during Blender Action")
    return [{k:v for k,v in r.items() if k not in ("o","a","t","l","start")} for r in results]

def main():
    data,packet,blend,wanted=(sys.argv[sys.argv.index("--")+1:])
    src,spec,blend=(Path(v).resolve(strict=True) for v in (data,packet,blend))
    ok(digest(blend)==wanted and digest(src)=="0deeeb49ab6795950390466f594fe6afb824879fedba025d7dbf6a9bd6b870ae",
       "exact saved Blender and independent raw attachment proof hashes")
    source,spec=(json.loads(v.read_bytes()) for v in (src,spec))
    ok(source["model"]["sha256"]==RUBY_ROOT_HASH and source["model"]["path_id"]=="2401","exact scene actor")
    ok("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(blend),load_ui=False,use_scripts=False),"scripts-off reopen")
    coll,=[c for c in bpy.data.collections if c.asset_data is not None]
    name=coll.name
    reopen=verify(coll,source,spec)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(str(blend),assets_only=True,link=False) as (a,b):
        ok(a.collections==[name],"one asset")
        b.collections=[name]
    coll=b.collections[0]
    bpy.context.scene.collection.children.link(coll)
    appended=verify(coll,source,spec)
    print(json.dumps(dict(sha256=wanted,reopen=reopen,append=appended,runtime_verified=False),allow_nan=False,sort_keys=True))
if __name__=="__main__":
    main()
