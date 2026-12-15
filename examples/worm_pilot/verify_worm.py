"""Reopen and fresh Append a single source Worm; compare native transforms and LBS."""
from collections import defaultdict
from hashlib import file_digest
import json
from pathlib import Path
import os
import shutil
import sys
from tempfile import TemporaryDirectory

import bpy
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from worm_source import ASSET, CLIP, FPS, LENGTH, MESH, PINS, RENDERER, require
from worm_stage import reopen_gate, sha
from worm_slots import verify_slots

COMPARE=2e-5
WORLD=2e-5
LOCAL=1.5e-4
AXS=[0,2,1]
C=np.eye(4)[[0,2,1,3]]
FIELDS={"location": ((0,2,1),(1,1,1)),"rotation_quaternion": ((3,0,2,1),(1,-1,-1,-1)),
        "scale":((0,2,1),(1,1,1))}

def digest(path):
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()

def compare(a,b,cap,diagnostic):
    a,b=np.asarray(a),np.asarray(b)
    require(a.shape==b.shape and np.isfinite(a).all() and np.isfinite(b).all(),
            "shape or finite value mismatch: "+diagnostic)
    e=float(np.max(np.abs(a-b),initial=0.))
    require(e<=cap,f"{diagnostic}: {e:.9g} > {cap:.9g}")
    return e

def native_matrix(t,q,s):
    x,y,z,w=q
    norm=np.dot(q,q)
    require(np.isfinite(norm) and norm>0.,"invalid native quaternion")
    R = np.array(((-y*y-z*z,x*y-z*w,x*z+y*w),
                  (x*y+z*w,-x*x-z*z,y*z-x*w),
                  (x*z-y*w,y*z+x*w,-x*x-y*y)),dtype=np.float64)
    M = np.eye(4)
    M[:3,:3]=(np.eye(3)+(2/norm)*R)*np.asarray(s)
    M[:3,3]=t
    return M

def world(nodes,pose):
    finished,search={},set()
    def f(k):
        if k in finished:
            return finished[k]
        require(k not in search,"native graph cycle")
        search.add(k)
        own=nodes[k]
        given=pose.get(k,{})
        local=native_matrix(given.get("location",own["position"]),
                            given.get("rotation_quaternion",own["rotation"]),
                            given.get("scale",own["scale"]))
        finished[k]=f(own["parent"])@local if own["parent"] else local
        search.remove(k)
        return finished[k]
    for uid in nodes:
        f(uid)
    return finished

def check_oracle(o):
    require(o["asset_id"]==ASSET and o["clip_id"]==CLIP and o["clip_sha256"]==PINS["clip"][-1]
            and o["clip_name"]=="Worm_walk" and o["sample_rate"]==FPS and o["duration"]==LENGTH
            and o["times"]==[i/60 for i in range(31)] and np.shape(o["rows"])==(31,110)
            and np.all(np.isfinite(o["rows"])) and not o["runtime_verified"],
            "wrong source oracle")
    expected=defaultdict(dict)
    total=0
    for b in o["bindings"]:
        phi=b["path"]
        k=b["node"]
        order,signs=FIELDS[phi]
        require(len(order)==b["width"] and b["offset"]==total,"noncontiguous source width")
        for axis,(si,sign) in enumerate(zip(order,signs,strict=True)):
            key=(phi,axis)
            require(key not in expected[k],"duplicate source scalar")
            expected[k][key]=(total+si,sign)
        total+=len(order)
    require(len(expected)==11 and total==110,"source scalar or slot count")
    return expected

def verify_surface(scene,lib,spec,native,worker,append_origin=None):
    proposal=native["renderer"]
    objs=[o for o in lib.all_objects if o.type=="MESH"]
    require(len(objs)==1 and objs[0].get("unity_id")==RENDERER
            and objs[0].data.get("unity_id")==MESH and objs[0].visible_get()
            and not objs[0].hide_render and not objs[0].hide_viewport
            and all(l.material_override is None for l in scene.view_layers),
            "not exactly the visible original mesh or overridden material")
    mesh=objs[0]
    require(len(mesh.material_slots)==1,"wrong source material count")
    mat=mesh.material_slots[0].material
    require(mat and mat.get("unity_id")==proposal["material_id"] and mat.node_tree,
            "missing source material")
    worker.verify_material(mat,spec["materials"][proposal["material_id"]],spec["images"])
    wanted={s["sha256"] for s in spec["images"].values()}
    actual=set()
    active_images={n.image for n in mat.node_tree.nodes if n.bl_idname=="ShaderNodeTexImage"
                   and any(socket.is_linked for socket in n.outputs) and not n.mute}
    require(len(active_images)==3 and all(im is not None for im in active_images),"texture nodes disconnected")
    for image in active_images:
        require(image.source=="FILE" and len(image.packed_files)==1,"external texture")
        pack,=image.packed_files
        h=sha(bytes(pack.packed_file.data))
        portable="//"+h+".png"
        expected_path=portable if append_origin is None else str(append_origin/(h+".png"))
        require(image.filepath in {portable,expected_path} and pack.filepath==portable
                and (append_origin is None or not (append_origin/(h+".png")).exists())
                and tuple(image.size)==(2048,2048), "unstable packed path or image size")
        actual.add(h)
    require(wanted==actual,"wrong packed source textures")
    libraries=list(bpy.data.libraries)
    # Blender 5.3 retains the source library name/weak remap on Append.
    # It is metadata only if every datablock is local and the exact temporary
    # file is the sole entry. QA removes that copied file before evaluating.
    require((not libraries if append_origin is None else (len(libraries)==1
                and Path(libraries[0].filepath).parent==append_origin and libraries[0].users==1
                and libraries[0].parent is None and not Path(libraries[0].filepath).exists()))
            and not bpy.data.texts and not bpy.data.sounds
            and not any(getattr(d,"library",None) for d in bpy.data.user_map()),
            "source-unrelated external or executable datablock")
    g = mesh.data
    require(len(g.vertices)==4217 and len(g.polygons)==3898 and g.has_custom_normals
            and g.shape_keys is None and all(p.material_index==0 for p in g.polygons)
            and [list(p.vertices)[::-1] for p in g.polygons]==proposal["faces"],
            "mesh topology changed")
    expected_uv=set(proposal["uvs"])
    require({u.name for u in g.uv_layers}==expected_uv,"lost source UV0/1/2")
    for name, coords in proposal["uvs"].items():
        u=g.uv_layers[name]
        for loop, sample in zip(g.loops,u.uv,strict=True):
            raw=coords[loop.vertex_index]
            require(max(abs(a-b) for a,b in zip(raw,sample.vector,strict=True))<=1e-6,"native UV changed")
    x=np.empty(len(g.vertices)*3,dtype=np.float32)
    g.vertices.foreach_get("co",x)
    compare(x.reshape((-1,3)),np.array(proposal["vertices"])[:,AXS],2e-6,"native mesh base coordinates")
    rig=mesh.modifiers.get("Unity Skin")
    require(len(mesh.modifiers)==1 and rig and rig.type=="ARMATURE" and rig.show_viewport
            and rig.show_render and rig.object and rig.object.type=="ARMATURE"
            and not rig.use_deform_preserve_volume and rig.use_vertex_groups
            and rig.object.data.pose_position=="POSE","missing original linear armature skin")
    link={b["unity_transform"]:b for b in rig.object.data.bones}
    skin=proposal["skin"]
    require(set(link)==set(skin["bones"]) and len(link)==10,"wrong armature bone names/count")
    index={mesh.vertex_groups[link[uid].name].index:i for i,uid in enumerate(skin["bones"])}
    for v, expected in zip(g.vertices,skin["weights"],strict=True):
        compare(sorted([(index[w.group],w.weight) for w in v.groups]),sorted(expected),1e-7,
                f"source mesh skin weights on vertex {v.index}")
    return mesh, sorted(actual)

def run_checks(lib,o,spec,native,slot_check,worker,append_origin=None):
    require(lib.asset_data and min(lib.preview.image_size)>=64
            and lib.get("gdatb_pilot")=="AUTHORED_WORM_COLOR_RIG_LOCAL_ACTION_PREVIEW"
            and lib.get("gdatb_runtime_verified")==False and lib.get("gdatb_ready")==False,
            "not verified Asset Library candidate scope")
    scene=bpy.context.scene
    require(scene.render.fps==FPS and scene.render.fps_base==1.,"wrong playback speed")
    owners={ob["unity_id"]:ob for ob in lib.all_objects if ob.get("unity_game_object")}
    require(len(owners)==20 and owners.keys()==native["nodes"].keys(),"exact static hierarchy closure")
    for k,ob in owners.items():
        n=native["nodes"][k]
        require(ob.parent==owners.get(n["parent"]) and not ob.constraints
                and ob.get("unity_game_object")==n["game_object"] and ob.get("unity_active_hierarchy"),
                "source parent, active model, or owner changed")
    expected=check_oracle(o)
    animated,curves=slot_check(lib,o,expected)
    mesh,images=verify_surface(scene,lib,spec,native,worker,append_origin)
    r=native["renderer"]
    xyz=np.column_stack((np.asarray(r["vertices"],dtype=np.float64),np.ones(4217)))
    skin=r["skin"]
    inverse=np.asarray(skin["inverse_bind"])
    ids=np.zeros((4217,4),dtype=np.int64)
    w=np.zeros((4217,4),dtype=np.float64)
    for i,row in enumerate(skin["weights"]):
        for j,(b,value) in enumerate(row):
            ids[i,j]=b
            w[i,j]=value
    table=np.empty(4217*3,dtype=np.float32)
    max_key=max_play=max_world=max_local=max_matrix=motion=0.
    start=None
    for t,source in zip(o["times"],o["rows"],strict=True):
        frame=1+t*FPS
        scene.frame_set(int(frame),subframe=frame-int(frame))
        dg=bpy.context.evaluated_depsgraph_get()
        raw_pose=defaultdict(dict)
        for row in o["bindings"]:
            off=row["offset"]
            raw_pose[row["node"]][row["path"]]=source[off:off+row["width"]]
        W=world(native["nodes"],raw_pose)
        for uid,ob in owners.items():
            max_matrix=max(max_matrix,compare(ob.evaluated_get(dg).matrix_world,C@W[uid]@C,COMPARE,"native transform matrix"))
        for uid, props in expected.items():
            obj=animated[uid].evaluated_get(dg)
            require(obj.rotation_mode=="QUATERNION","wrong evaluated rotation type")
            for (prop,axis),(off,sign) in props.items():
                want=sign*source[off]
                actual=getattr(obj,prop)[axis]
                direct=curves[uid][prop,axis].evaluate(frame)
                max_key=max(max_key,compare(direct,want,COMPARE,f"FCurve {uid} frame {frame}"))
                max_play=max(max_play,compare(actual,want,COMPARE,f"NLA {uid} frame {frame}"))
        transforms=np.stack([W[k] for k in skin["bones"]])@inverse
        weighted=np.einsum("vbij,vj->vbi",transforms[ids],xyz)
        pts=np.einsum("vbi,vb->vi",weighted,w)
        pts/=w.sum(axis=1).reshape((-1,1))
        local=(pts@np.linalg.inv(W[r["node"]]).T)[:,:3][:,AXS]
        want=pts[:,:3][:,AXS]
        ob=mesh.evaluated_get(dg)
        require(len(ob.data.vertices)==4217,"altered evaluated mesh topology")
        ob.data.vertices.foreach_get("co",table)
        observed=table.reshape((-1,3)).astype(np.float64)
        max_local=max(max_local,compare(observed,local,LOCAL,f"local native LBS at frame {frame}"))
        observed_world=np.column_stack((observed,np.ones(len(observed))))@np.asarray(ob.matrix_world).T
        max_world=max(max_world,compare(observed_world[:,:3],want,WORLD,f"world native LBS at frame {frame}"))
        if start is None:
            start=observed_world.copy()
        motion=max(motion,float(np.max(np.abs(observed_world-start))))
    require(motion>.05,"mesh remains stationary on its published Action")
    scene.frame_set(1)
    return dict(native_times=31,whole_frames=16,half_frames=15,exact_endpoint_checked=True,
        source_samples_per_path=31*110,vertex_time_pairs=31*4217,transforms=20,
        vertices=4217,triangles=3898,bones=10,source_materials=1,packed_images=images,
        worst_curve=max_key,worst_playback=max_play,worst_world_matrix=max_matrix,
        worst_world_LBS=max_world,worst_local_LBS=max_local,max_mesh_motion=motion)

def main():
    sep=sys.argv.index("--")
    require(bpy.app.background and bpy.app.version[:2]==(5,3)
            and {"--factory-startup","--disable-autoexec"}<=set(sys.argv[:sep])
            and not {"--enable-autoexec","-y"}&set(sys.argv[:sep]),
            "scripts-disabled Blender 5.3 verification required")
    stage,legacy,blend,receipt=map(Path,sys.argv[sep+1:])
    require(all(x.resolve(strict=True)==x for x in (stage,legacy,blend))
            and not receipt.exists() and not receipt.is_symlink(),"bounded input or receipt")
    spec,o,_,native=reopen_gate(stage,legacy)
    slot_check=verify_slots
    sys.path.insert(0,str(legacy))
    from gametoblend import blender_worker as worker
    before=digest(blend)
    with TemporaryDirectory(prefix="gdatb-worm-only-blend-") as isolated:
        destination=Path(isolated).resolve(strict=True)/blend.name
        shutil.copyfile(blend,destination)
        require(digest(destination)==before and list(destination.parent.iterdir())==[destination],
                "relocated artifact must be the only file")
        require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(destination),use_scripts=False,load_ui=True),
                "scripts-off relocated reopen")
        lib,=[c for c in bpy.data.collections if c.get("unity_id")==ASSET]
        name=lib.name
        sc=bpy.context.scene
        require(sc.frame_start==1 and sc.frame_end==16 and sc.frame_current==1
                and sc.render.filepath=="//" and not bpy.data.texts
                and bpy.context.preferences.filepaths.use_scripts_auto_execute is False,
                "opening playback range, privacy, or script policy changed")
        require(all(a.spaces.active.shading.type=="MATERIAL" for s in bpy.data.screens for a in s.areas
                    if a.type=="VIEW_3D"),"default viewport hides the source shader")
        reopen=run_checks(lib,o,spec,native,slot_check,worker)
        reopen["relocated_only_blend"]=True
        bpy.ops.wm.read_factory_settings(use_empty=True)
        require(not bpy.data.objects and not bpy.data.actions,"not a clean append target")
        bpy.context.scene.render.fps=FPS
        bpy.context.scene.render.fps_base=1.
        require("FINISHED" in bpy.ops.wm.append(directory=str(destination/"Collection")+os.sep,filename=name,
                link=False,do_reuse_local_id=False,use_recursive=True),"fresh append failed")
        destination.unlink()
        require(not list(destination.parent.iterdir()),"unexpected external asset in append dir")
        lib,=[c for c in bpy.data.collections if c.get("unity_id")==ASSET]
        appended=run_checks(lib,o,spec,native,slot_check,worker,destination.parent)
        appended["relocated_only_blend"]=True
        appended["copied_library_deleted_before_playback"]=True
    require(digest(blend)==before,"proof changed final file")
    report=dict(blend_sha256=before,source_clip_sha256=PINS["clip"][-1],runtime_verified=False,
                title="Exact local Worm_walk + native skin and source mask color PREVIEW",
                scripts_off_reopen=reopen,fresh_collection_append_30fps=appended,ready=False)
    with receipt.open("x",encoding="utf8") as f:
        f.write(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print("WORM_SOURCE_PLAYBACK_AND_SKIN_VERIFIED",before,flush=True)

if __name__=="__main__":
    main()
