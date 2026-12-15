"""Independent test-only GenericMan_A receive gate; no exporter or worker import.
blender -b --factory-startup --disable-autoexec --python-exit-code 1 \\
    --python qa_char.py -- NATIVE.json SPEC.json ASSET.blend --lod 0
"""
from bisect import bisect_right
from collections import Counter
from hashlib import sha256
from pathlib import Path
import argparse,json,math,sys
import numpy as np

WORLD_LIMIT=2e-5
LOCAL_LIMIT=1.5e-4
CHANNEL_LIMIT=1.5e-4
SWAP=np.eye(4)[[0,2,1,3]]
REF_SCHEMA="gdatb.char.qa.generic.v1"


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def error(actual, expected):
    a=np.asarray(actual);b=np.asarray(expected)
    check(a.shape==b.shape and np.isfinite(a).all() and np.isfinite(b).all(),"nonfinite or missing sample")
    return float(np.max(np.abs(a-b),initial=0))


def close(actual, expected, msg, limit=1e-6):
    e=error(actual,expected)
    check(e<=limit,f"{msg} (max absolute error {e:.8g}, limit {limit})")
    return e


def digest(p):
    with p.open("rb") as f:
        return __import__("hashlib").file_digest(f,"sha256").hexdigest()


def scalar(terms,t):
    j=bisect_right(terms,t,key=lambda x:x[0])-1
    check(j>=0,"stream has no covering initial values")
    start,a,b,c,val=terms[j]
    dt=t-start
    return ((a*dt+b)*dt+c)*dt+val


def matrix(p,q,s):
    x,y,z,w=np.asarray(q,dtype=np.float64)
    z2=np.dot(q,q)
    check(z2>0 and math.isfinite(z2),"invalid quaternion")
    # Linear scale acts in local coordinates.
    xyz=np.array([[y*y+z*z,x*y-z*w,x*z+y*w],
                  [x*y+z*w,x*x+z*z,y*z-x*w],
                  [x*z-y*w,y*z+x*w,x*x+y*y]],dtype=float)
    out=np.eye(4)
    out[:3,:3]=(np.eye(3)+(2/z2)*xyz*np.array([[-1,1,1],[1,-1,1],[1,1,-1]]))*np.asarray(s)
    out[:3,3]=p
    return out


def world(nodes, poses=None):
    result={};poses=poses or {};inprogress=set()
    def visit(k):
        if k in result:
            return result[k]
        check(k not in inprogress,"cyclic native transform hierarchy")
        inprogress.add(k)
        n=nodes[k];a=poses.get(k,{})
        m=matrix(*(a.get(key,n[key]) for key in ("position","rotation","scale")))
        result[k]=m if n["parent"] is None else visit(n["parent"])@m
        inprogress.remove(k)
        return result[k]
    for k in nodes:
        visit(k)
    return result


def state(ref,t):
    pose={}
    for x in ref["clip"]["bindings"]:
        pose.setdefault(x["node"],{})[x["property"]]=[scalar(c,t) for c in x["channels"]]
    return pose,world(ref["nodes"],pose)


def skin_arrays(r):
    g=r["geometry"]
    P=np.column_stack([np.array(g["vertices"]),np.ones(len(g["vertices"]))])
    skin=r["skin"]
    if skin is None:
        return P,None,None,None
    ws=g["weights"]
    width=max(len(w) for w in ws)
    inds=np.zeros((len(ws),width),dtype=np.int64)
    weights=np.zeros((len(ws),width),dtype=np.float64)
    for j,row in enumerate(ws):
        for k,(b,w) in enumerate(row):
            inds[j,k]=b
            weights[j,k]=w
    return P,np.array(skin["bind"]),inds,weights


def predict(renderer,arrays,W):
    xyz,inverse,inds,weights=arrays
    carrier=W[renderer["node"]]
    if inverse is None:
        points=xyz@carrier.T
    else:
        joints=np.array([W[k] for k in renderer["skin"]["bones"]]) @ inverse
        # Explicit weighted transform of homogeneous source coordinates, float64.
        # Read every positive bone ID from the serialized skin data, not Blender.
        vertices=np.einsum("vbij,vj->vbi",joints[inds],xyz)
        points=np.einsum("vbi,vb->vi",vertices,weights)
    local=(points@np.linalg.inv(carrier).T)[:,:3]
    return points[:,[0,2,1]],local[:,[0,2,1]]


def same_ref(given,native):
    return (given.get("id")==native["id"] and given.get("file")==native["bundle"]
        and given.get("container_chain")==[native["member"]]
        and given.get("path_id")==native["path_id"] and given.get("class")==native["kind"])


def skinned_shape_default_guess(renderer):
    return any(not math.isfinite(v) or v!=0.0 for v in renderer.get("blend_weights",[]))


def palette_for_vertex(r,pal):
    uv=np.asarray(r["geometry"]["uvs"]["UV2"])
    faces=np.asarray(r["geometry"]["faces"])
    raw=np.floor(uv*4).astype(int)
    vi=np.clip(raw[:,0]*4+raw[:,1],0,15)
    check(np.all(vi[faces]==vi[faces[:,[0]]]),"source face spans more than one palette color")
    return np.array(pal)[vi]


def source_gate(ref,spec,lod):
    check(ref.get("schema")==REF_SCHEMA,"wrong native witness schema")
    selected={r["source"]["id"]:r for r in ref["renderers"] if r["source"]["id"] in ref["lod"][str(lod)]}
    check(set(selected)==set(ref["lod"][str(lod)]) and len(selected)==3,"wrong visible renderer set")
    check(same_ref(spec["asset"]["source"],ref["model"]),"wrong source owner")
    dep=spec["dependencies"]
    owners={}
    for n in spec["nodes"]:
        expected=ref["nodes"].get(n["id"])
        check(expected and expected["parent"]==n["parent"] and expected["active"]==n["active"]
              and expected["active_self"]==n["active_self"],"source transform topology/activation changed")
        for k in ("position","rotation","scale"):
            close(n[k],expected[k],f"serialized {k}")
        for r in n["renderers"]:
            if not r.get("enabled"):
                continue
            rid=r["id"]
            check(rid not in owners and rid in selected,"unapproved visible renderer or LOD")
            native=selected[rid];g=native["geometry"]
            check(n["id"]==native["node"] and r["mesh"]==native["mesh"]["id"]
                  and r["materials"]==native["materials"],"renderer points to wrong mesh, owner or material")
            gm=spec["meshes"][r["mesh"]]
            check(gm["faces"]==g["faces"] and gm["slots"]==g["slots"],"spec face/slot mismatch")
            check(same_ref(dep[rid],native["source"]) and same_ref(dep[r["mesh"]],native["mesh"]),"renderer/mesh source provenance")
            check(not r.get("morph_only"),"rig silently downgraded to morph-only")
            check(len(gm.get("blend_shapes",[]))==len(native.get("morph",[])),"source morph channels dropped from spec")
            if native.get("morph"):
                check(not skinned_shape_default_guess(r), "non-neutral initial shape in spec")
            close(gm["vertices"],g["vertices"],"spec vertex array")
            sk=native["skin"]
            if sk is None:
                check(not r["skin"],"rig attached to source rigid renderer")
            else:
                check(r["skin"]["bones"]==sk["bones"],"spec skin joint order")
                close(r["skin"]["bind"],sk["bind"],"spec bind pose matrices",2e-6)
                check(len(r["skin"]["weights"])==len(g["weights"]),"spec weight count")
                for actual,want in zip(r["skin"]["weights"],g["weights"],strict=True):
                    check(len(actual)==len(want),"spec weight entries changed")
                    # This comparison respects source joint IDs; serialized order is
                    # not significant to a Blender group. Sum policy must match LBS.
                    close(sorted(actual),sorted(want),"source weights changed",1e-6)
            owners[rid]=n["id"]
    check(set(owners)==selected.keys(),f"exact LOD{lod} renderers not present")
    only,=spec["actions"]
    c=ref["clip"]
    check(only["id"]==c["source"]["id"] and only["owner"]==c["owner"] and same_ref(dep[only["id"]],c["source"]),
          "wrong Action/Animator/Clip provenance")
    check(only["duration"]==c["stop"] and only["sample_rate"]==c["rate"],"source duration/sample-rate changed")
    symbol={"position":"location","scale":"scale","rotation":"rotation_quaternion"}
    expected={(b["node"],symbol[b["property"]]) for b in c["bindings"]}
    actual=[(b["node"],b["path"]) for b in only["curves"]]
    check(len(actual)==len(expected) and set(actual)==expected,"wrong scope of source transform Action")
    used={t for r in selected.values() for t in r["materials"]}
    check(len(used)==2,"fewer than two source materials on visible faces")
    for mid in used:
        native=ref["materials"][mid];m=spec["materials"][mid]
        check(same_ref(dep[mid],native["source"]) and m["shader_id"]==native["shader"]["id"],"material provenance")
        close(m["tint"][:3],native["tint"][:3],"_TintColorHack RGB data")
        if native["palette"] is None:
            check(m["diffuse_clamp"]=={"scale":native["wrap"],"min":0.1,"max":3.0}
                  and m["cull"]=="Back","clamped diffuse recipe changed")
        else:
            source=m["authored_awake_palette"]
            close(source["palette"],native["palette"],"exact authored Awake palette")
            check(source["sha256"]==ref["palette_source"]["palette_sha256"]
                  and source["setter_sha256"]==ref["palette_source"]["sha256"]
                  and source["setter_path_id"]==ref["palette_source"]["path_id"],
                  "palette witness source identity")
            check(m["diffuse_clamp"]=={"scale":native["wrap"],"min":0.1,"max":3.0}
                  and m["cull"]=="Back","palette wrap or cull")
            for rr in selected.values():
                if mid in rr["materials"]:
                    close(spec["meshes"][rr["mesh"]["id"]]["awake_palette_rgb"],
                          palette_for_vertex(rr,native["palette"]),"per-vertex authored palette mapping")
        check(m["base"]["image"]==native["image"]+"-packed" and m["base"]["scale"]==[1,1]
              and m["base"]["offset"]==[0,0],"source UV0 or texture binding changed")
    return selected


def inspect_materials(ref,spec,meshes,selected,stage):
    def linked(socket):
        return next(iter(socket.links)).from_node if len(socket.links)==1 else None
    seen={};palette={};png={};rgb_evidence={}
    for r in selected.values():
        obj=meshes[r["source"]["id"]]
        check(len(obj.material_slots)==len(r["materials"]),"actual material slot count")
        usage=Counter(f.material_index for f in obj.data.polygons)
        for i,(slot,uid) in enumerate(zip(obj.material_slots,r["materials"],strict=True)):
            mat=slot.material
            check(usage[i]>0 and mat and mat.get("unity_id")==uid and mat.use_nodes,"visible source material missing or disconnected")
            m=ref["materials"][uid];t=ref["textures"][m["image"]]
            seen[uid]=mat
            tree=mat.node_tree;nodes=tree.nodes
            shader,=[n for n in nodes if n.type=="BSDF_PRINCIPLED"]
            out,=[n for n in nodes if n.type=="OUTPUT_MATERIAL" and n.is_active_output]
            tex,=[n for n in nodes if n.type=="TEX_IMAGE"]
            uv,=[n for n in nodes if n.type=="UVMAP"]
            tint=nodes.get("Source Tint")
            check(shader.inputs["Alpha"].default_value==1 and not shader.inputs["Alpha"].is_linked,
                  "opaque source surface alpha was changed")
            check(tint and tint.blend_type=="MULTIPLY" and not tint.use_clamp
                  and not tint.inputs[0].is_linked and tint.inputs[0].default_value==1
                  and linked(tint.inputs[1])==tex and not tint.inputs[2].is_linked,"bad RGB tint path")
            close(tint.inputs[2].default_value[:3],m["tint"][:3],"live source tint RGB")
            check(tex.inputs["Vector"].is_linked and not tex.outputs["Alpha"].is_linked
                  and tex.interpolation=="Linear" and tex.extension=="REPEAT"
                  and uv.uv_map=="UV0" and uv.uv_map in obj.data.uv_layers,"texture sampler or UV set")
            # Search only reachable upstream sockets (not any unused texture node).
            def upstream(previous):
                todo=list(previous);visited=set()
                while todo:
                    s=todo.pop()
                    for e in s.links:
                        q=e.from_node
                        if q not in visited:
                            visited.add(q);todo.extend(q.inputs)
                return visited
            check(shader in upstream([out.inputs["Surface"]])
                  and tex in upstream([shader.inputs["Base Color"]])
                  and tint in upstream([shader.inputs["Base Color"]])
                  and uv in upstream([tex.inputs["Vector"]]),"assigned Base Color or Surface is disconnected")
            connected=tint
            if m["palette"] is not None:
                vertex,=[n for n in upstream([shader.inputs["Base Color"]]) if n.type=="VERTEX_COLOR"]
                mpy,=[n for n in nodes if n.type=="MIX_RGB" and n.blend_type=="MULTIPLY"
                      and linked(n.inputs[1])==tint and linked(n.inputs[2])==vertex]
                layer=obj.data.color_attributes.get(vertex.layer_name)
                check(layer and layer.domain=="POINT" and layer.data_type=="FLOAT_COLOR"
                      and not vertex.mute and not mpy.mute and not mpy.use_clamp
                      and not mpy.inputs[0].is_linked and mpy.inputs[0].default_value==1,
                      "live source palette attribute disconnected")
                close([list(x.color) for x in layer.data],palette_for_vertex(r,m["palette"]),"saved actual authored palette colors")
                connected=mpy
            wrap=m["wrap"]
            for op,params in (("MULTIPLY_ADD",[(1,[wrap]*3),(2,[1-wrap]*3)]),
                              ("MAXIMUM",[(1,[0.1]*3)]),("MINIMUM",[(1,[3.0]*3)])):
                node,=[n for n in nodes if n.type=="VECT_MATH" and n.operation==op and linked(n.inputs[0])==connected]
                check(not node.mute,"live authored clamp muted")
                for k,want in params:
                    check(not node.inputs[k].is_linked,"live authored clamp parameter overridden")
                    close(node.inputs[k].default_value,want,"live RGB clamp parameter")
                connected=node
            check(linked(shader.inputs["Base Color"])==connected,"live clamp does not reach visible RGB")
            p=tex.image
            info=spec["images"][m["image"]+"-packed"]
            check(p and p.library is None and p.packed_file is not None and len(p.packed_files)==1
                  and list(p.size)==t["size"] and p.colorspace_settings.name=="sRGB"
                  and (p.filepath.startswith("//") if stage=="reopen" else not Path(p.filepath).is_file()),
                  "packed portable image or sRGB missing")
            raw=sha256(p.packed_file.data).hexdigest()
            check(raw==info["sha256"],"packed bytes differ from checked fresh spec")
            if uid not in palette:
                w,h=p.size
                check(not p.is_float and p.channels in (3,4),"non-byte color atlas")
                pix=np.empty(w*h*4,dtype=np.float32)
                p.pixels.foreach_get(pix)
                pix=np.rint(pix.reshape(h,w,4)*255).astype(np.uint8)
                check(sha256(pix[::-1].tobytes()).hexdigest()==t["rgba_sha256"],
                      "packed PNG pixels differ from exact source decode")
                palette[uid]=pix
                png[uid]=raw
            uv0=np.asarray(r["geometry"]["uvs"]["UV0"])
            tris=np.asarray(r["geometry"]["faces"])[np.asarray(r["geometry"]["slots"])==i]
            midpoints=np.mean(uv0[tris],axis=1)%1
            rows,cols=palette[uid].shape[:2]
            pi=palette[uid][np.floor(midpoints[:,1]*rows).astype(int),np.floor(midpoints[:,0]*cols).astype(int),:3]/255
            srgb=np.where(pi<.04045, pi/12.92,((pi+.055)/1.055)**2.4)
            pat=palette_for_vertex(r,m["palette"])[tris[:,0],:3] if m["palette"] is not None else 1.
            combined=np.clip(srgb*pat*np.array(m["tint"][:3])*m["wrap"]+(1-m["wrap"]), .1, 3)
            count=int(np.sum(np.max(np.abs(combined-1),axis=1)>.01))
            check(count==len(tris), "source-proven RGB path has a white-collapsed visible slot")
            rgb_evidence[r["source"]["id"]]=dict(faces=len(tris),nonwhite=count,
                chromatic=int(np.sum(np.ptp(combined,axis=1)>1/255)),
                scope="nearest UV centroid diagnostic; not viewport/Unity comparison")
    check(set(seen)==set(ref["materials"]) and len(set(png.values()))==len(ref["textures"]),
          "visible material identities or intended shared atlas changed")
    return dict(textures=png, color_centroids=rgb_evidence)


def playback_scene(c,ref,spec,selected,bpy,start,stage):
    check(not bpy.context.preferences.filepaths.use_scripts_auto_execute,"Blender scripts are enabled")
    # Blender retains the append source as a Library bookkeeping record.
    # Local vs linked means data.library is None, not whether that record exists.
    data=(v for prop in bpy.data.bl_rna.properties if prop.type=="COLLECTION" and prop.identifier!="libraries"
          for v in getattr(bpy.data,prop.identifier))
    check(not any(getattr(v,"library",None) for v in data) and not list(bpy.data.texts),"linked data or embedded scripts")
    scenes=bpy.data.scenes
    check(all(layer.material_override is None for s in scenes for layer in s.view_layers),"view-layer material override")
    scene=bpy.context.scene; fps=ref["clip"]["rate"]
    check(scene.render.fps/scene.render.fps_base==fps,"wrong project playback fps")
    check(c.get("unity_id")==ref["model"]["id"] and c.asset_data is not None,"wrong asset-browser collection")
    armatures=[o for o in c.all_objects if o.type=="ARMATURE"]
    meshes={};controllers={}
    for o in c.all_objects:
        check(not o.animation_data or not o.animation_data.drivers,"requires autoexecuting driver")
        if o.type=="EMPTY" and o.get("unity_id") in ref["nodes"]:
            check(o["unity_id"] not in controllers,"duplicate animation control")
            controllers[o["unity_id"]]=o
        if o.type=="MESH":
            revealed=o.visible_get() and not o.hide_render and not o.hide_viewport
            viewonly=o.visible_get() and o.hide_render
            check(not viewonly,"unapproved viewport-only geometry")
            if revealed:
                rid=o.get("unity_id")
                check(rid in selected and rid not in meshes,"duplicate/extra visible placement or wrong LOD")
                meshes[rid]=o
    check(set(meshes)==set(selected) and armatures,"missing visible renderer or editable armature")
    if stage=="reopen":
        check(any(a.type=="VIEW_3D" and a.spaces.active.shading.type=="MATERIAL"
                  for screen in bpy.data.screens for a in screen.areas),"saved layout has no Material Preview")
    rid_clip=ref["clip"]["source"]["id"]
    only=[a for a in bpy.data.actions if a.get("unity_role")!="rest_action"]
    check(len(only)==1 and only[0].get("unity_id")==rid_clip,"unexpected or synthetic saved Actions")
    needed={b["node"] for b in ref["clip"]["bindings"]}
    used=set()
    for owner in c.all_objects:
        ad=owner.animation_data
        if not ad:
            continue
        if ad.action==only[0]:
            used.add(owner.get("unity_id"))
        for tr in ad.nla_tracks:
            for st in tr.strips:
                if st.action==only[0] and not tr.mute and not st.mute:
                    check(not st.use_animated_time_cyclic and not st.use_reverse,"cyclic/reverse strip changed clip")
                    used.add(owner.get("unity_id"))
    check(set(controllers)>=needed and used==needed,"source Action is not bound and enabled on exact transform slots")
    transforms={}
    for rid,r in selected.items():
        o=meshes[rid];g=r["geometry"]
        check(o.data.get("unity_id")==r["mesh"]["id"] and o.parent==controllers[r["node"]],"wrong saved source mesh")
        check(len(o.data.vertices)==len(g["vertices"]) and len(o.data.polygons)==len(g["faces"]),"stored topology size")
        check([list(reversed(f.vertices)) for f in o.data.polygons]==g["faces"],"stored source face winding/topology changed")
        check([f.material_index for f in o.data.polygons]==g["slots"],"wrong face material")
        loopidx=[lp.vertex_index for lp in o.data.loops]
        for k, row in g["uvs"].items():
            u=o.data.uv_layers.get(k)
            check(u is not None,f"missing authored {k}")
            close([list(x.uv) for x in u.data],np.array(row)[loopidx],f"saved loop {k}",3e-6)
        p=np.empty(len(o.data.vertices)*3,np.float32)
        o.data.vertices.foreach_get("co",p)
        close(p.reshape(-1,3),np.asarray(g["vertices"])[:,[0,2,1]],"saved undeformed mesh coords",2e-6)
        if r.get("morph"):
            keys=o.data.shape_keys
            check(keys is not None and len(keys.key_blocks)==1+len(r["morph"]),"source morph authoring data not editable")
            base_shape=keys.reference_key
            v0=np.asarray(g["vertices"],dtype=float)[:,[0,2,1]]
            check(base_shape is not None,"missing source shape Basis")
            close([list(x.co) for x in base_shape.data],v0,"stored source rest shape",2e-6)
            for channel in r["morph"]:
                key=keys.key_blocks.get(channel["name"])
                check(key is not None and key.relative_key==base_shape,"source morph target name or relative source")
                want=v0.copy()
                for idx,delta in channel["points"].items():
                    want[int(idx)]+=np.asarray(delta)[[0,2,1]]
                close([list(d.co) for d in key.data],want,"stored source morph target",3e-6)
            if keys.animation_data:
                check(all(d.driver.is_simple_expression for d in keys.animation_data.drivers),"additional nonlocal source morph drivers")
        skin=r["skin"]
        mods=[m for m in o.modifiers if m.type=="ARMATURE"]
        if skin:
            m,=mods; rig=m.object
            check(m.show_viewport and m.show_render and m.use_vertex_groups and not m.use_bone_envelopes
                  and not m.use_deform_preserve_volume and rig in armatures and rig.data.pose_position=="POSE",
                  "skin doesn't evaluate editable LBS")
            bones={b.get("unity_transform"):b for b in rig.data.bones}
            check(set(bones)==set(skin["bones"]) and len(rig.data.bones)==len(skin["bones"]),"skin joint identities")
            groups={o.vertex_groups[bones[k].name].index:i for i,k in enumerate(skin["bones"])}
            for v,row in zip(o.data.vertices,g["weights"],strict=True):
                want=sorted(row)
                w=sorted((groups[x.group],x.weight) for x in v.groups if x.weight>0)
                check(len(w)==len(want),"wrong positive weight count")
                close(w,want,"stored weight/joint binding",1e-6)
            transforms[rid]=(o,rig,bones)
        else:
            check(not mods and not o.vertex_groups,"rigid mask converted to fake skin")
    packed=inspect_materials(ref,spec,meshes,selected,stage)
    arrays={k:skin_arrays(v) for k,v in selected.items()}
    stop=ref["clip"]["stop"]
    times=[j/(2*fps) for j in range(math.floor(2*fps*stop)+1)]
    if times[-1]!=stop:
        times.append(stop)
    check(len(times)<=1024,"proof exceeds point cap")
    summary=dict(frames=len(times),vertex_checks=0,scalar_checks=0,max_world=0.,max_local=0.,max_channel=0.,
                 max_bind_rest=0.,endpoint_time=stop,motion={},textures=packed)
    baseline={}
    for t in times:
        at=start+t*fps; i=math.floor(at)
        scene.frame_set(i,subframe=at-i)
        dg=bpy.context.evaluated_depsgraph_get()
        posed,W=state(ref,t)
        for uid,props in posed.items():
            o=controllers[uid].evaluated_get(dg)
            for field,want in props.items():
                if field=="rotation":
                    got=tuple(o.rotation_quaternion)
                    want=np.array([want[3],-want[0],-want[2],-want[1]])
                    if np.dot(got,want)<0:want=-want
                else:
                    got=tuple(o.location if field=="position" else o.scale)
                    want=np.array(want)[[0,2,1]]
                e=close(got,want,f"{stage} {uid} {field} frame {at:.9g}",CHANNEL_LIMIT)
                summary["max_channel"]=max(summary["max_channel"],e)
                summary["scalar_checks"]+=len(want)
        for rid,r in selected.items():
            o=meshes[rid].evaluated_get(dg)
            need_world,need_local=predict(r,arrays[rid],W)
            n=len(o.data.vertices)
            check(n==len(need_world),"evaluated mesh lost vertices")
            got=np.empty(n*3,np.float32)
            o.data.vertices.foreach_get("co",got)
            got=got.reshape(-1,3).astype(float)
            mx=np.array(o.matrix_world)
            coords=got@mx[:3,:3].T+mx[:3,3]
            summary["max_world"]=max(summary["max_world"],close(coords,need_world,f"{stage} {rid} world frame {at:.9g}",WORLD_LIMIT))
            summary["max_local"]=max(summary["max_local"],close(got,need_local,f"{stage} {rid} mesh-local frame {at:.9g}",LOCAL_LIMIT))
            if rid not in baseline:baseline[rid]=coords
            summary["motion"][rid]=max(summary["motion"].get(rid,0),error(coords,baseline[rid]))
            summary["vertex_checks"]+=n
        if t==0:
            for rid,(o,rig,bones) in transforms.items():
                skin=selected[rid]["skin"]
                bbase=np.linalg.inv(np.array(o.evaluated_get(dg).matrix_world))@np.array(rig.evaluated_get(dg).matrix_world)
                for uid,B in zip(skin["bones"],skin["bind"],strict=True):
                    # Blender bone edit matrices are rigid. If reviewed bind has a
                    # uniform authored scale, the worker compensates on the copy
                    # target; LBS above checks the total native effect.
                    expected=SWAP@np.linalg.inv(np.asarray(B))@SWAP
                    axis_scale=np.linalg.norm(expected[:3,:3],axis=0)
                    close(axis_scale,[axis_scale[0]]*3,"nonuniform source bind",1e-5)
                    expected[:3,:3]/=axis_scale[0]
                    summary["max_bind_rest"]=max(summary["max_bind_rest"],close(bbase@np.array(bones[uid].matrix_local),
                        expected,f"{stage} bind/rest {uid}",1.5e-4))
    check(all(v>1e-4 for v in summary["motion"].values()),"animated file is frozen")
    summary["whole_source_frames"]=math.floor(stop*fps)+1
    summary["half_source_frames"]=math.floor(2*fps*stop)+1-summary["whole_source_frames"]
    return summary


def main(bpy=None):
    cmd=argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("native",type=Path);cmd.add_argument("spec",type=Path)
    cmd.add_argument("blend",type=Path,nargs="?");cmd.add_argument("--lod",type=int,choices=(0,1),default=0)
    cmd.add_argument("--start",type=int,default=1)
    argv=sys.argv
    a=cmd.parse_args(argv[argv.index("--")+1:] if "--" in argv else argv[1:])
    ref=json.loads(a.native.read_bytes());spec=json.loads(a.spec.read_bytes())
    selected=source_gate(ref,spec,a.lod)
    print("QA_SPEC",sorted(selected),flush=True)
    if a.blend is None:return
    check(bpy is not None and bpy.app.background and bpy.app.version==(5,3,0)
          and {"--factory-startup","--disable-autoexec"}<=set(argv[:argv.index("--")])
          and not {"--enable-autoexec","-y"}&set(argv[:argv.index("--")]),"strict Blender 5.3 scripts-off invocation")
    p=a.blend.resolve(strict=True)
    expected=digest(p)
    check(bpy.ops.wm.open_mainfile(filepath=str(p),load_ui=True,use_scripts=False)=={"FINISHED"},"exact blend reopen")
    cols=[k for k in bpy.data.collections if k.asset_data is not None and k.get("unity_id")==ref["model"]["id"]]
    c,=cols
    check(bpy.context.scene.frame_start==a.start and bpy.context.scene.frame_end>=math.floor(a.start+ref["clip"]["stop"]*ref["clip"]["rate"]),
          "saved timeline doesn't play source interval")
    reopen=playback_scene(c,ref,spec,selected,bpy,a.start,"reopen")
    name=c.name
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.use_scripts_auto_execute=False
    scene=bpy.context.scene;scene.render.fps=int(ref["clip"]["rate"]);scene.render.fps_base=1.
    folder=str(p)+"/Collection/"
    check(bpy.ops.wm.append(directory=folder,filename=name,link=False)=={"FINISHED"},"fresh collection Append")
    c,=[k for k in bpy.data.collections if k.get("unity_id")==ref["model"]["id"] and k.asset_data is not None]
    if scene.collection.children.get(c.name) is None:scene.collection.children.link(c)
    bpy.context.view_layer.update()
    appended=playback_scene(c,ref,spec,selected,bpy,a.start,"append")
    check(digest(p)==expected,"saved artifact bytes changed during proof")
    print("QA_CHAR",json.dumps(dict(status="SOURCE_SCOPED_PREVIEW",runtime_verified=False,stage=["scripts_off_reopen","fresh_collection_append"],
        lod="serialized-active (no LODGroup)", animator_apply_root_motion=True, native_sha256=digest(a.native),spec_sha256=digest(a.spec),blend_sha256=expected,source_sha256=ref["source_files"],
        renderers=sorted(selected),reopen=reopen,append=appended),allow_nan=False,separators=(",",":")))


if __name__=="__main__":
    try:
        import bpy
    except ModuleNotFoundError:
        bpy=None
    main(bpy)
