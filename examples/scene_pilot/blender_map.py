"""Write or verify one scripts-off portable static scene subroot from its pinned stage."""
import argparse
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from mathutils import Quaternion,Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from scope import *
P=np.eye(4)[[0,2,1,3],:]

def sha(b):return hashlib.sha256(b).hexdigest()
def digest(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def fit(col):
    pts=[o.matrix_world @ Vector(v) for o in col.all_objects if o.type=="MESH" for v in o.bound_box]
    ll=Vector(map(min,zip(*pts)));hh=Vector(map(max,zip(*pts)))
    center=(ll+hh)*.5
    angle=Vector((.95,-.52,.45)).normalized()
    quat=(-angle).to_track_quat("-Z","Y")
    width=max(abs((quat.inverted()@(p-center)).x) for p in pts)*2
    height=max(abs((quat.inverted()@(p-center)).y) for p in pts)*2
    require(min(width,height)>0,"real authored scene span")
    return center,quat,max(width,height*1.55),angle,(hh-ll).length

def thumbnail(col,scene,dst,center,quat,span,angle):
    temporary=[]
    def light(name,loc,energy,size):
        dat=bpy.data.lights.new(name,"AREA");dat.energy=energy;dat.shape="DISK";dat.size=size
        obj=bpy.data.objects.new(name,dat);obj.location=center+Vector(loc)
        obj.rotation_euler=(center-obj.location).to_track_quat("-Z","Y").to_euler()
        scene.collection.objects.link(obj);temporary.append(obj)
    cam=bpy.data.cameras.new("Temporary presentation camera")
    cam.type="ORTHO";cam.ortho_scale=span*1.2
    eye=bpy.data.objects.new("Temporary presentation camera",cam)
    eye.location=center+angle*max(45,span*1.8);eye.rotation_euler=quat.to_euler()
    scene.collection.objects.link(eye);scene.camera=eye;temporary.append(eye)
    light("Temporary key",(16,-4,22),12500,19)
    light("Temporary fill",(-12,-16,13),8000,20)
    world=bpy.data.worlds.new("Temporary presentation background")
    world.use_nodes=True
    bg=world.node_tree.nodes.get("Background");bg.inputs[0].default_value=(.22,.24,.29,1);bg.inputs[1].default_value=.55
    scene.world=world
    scene.render.engine="CYCLES";scene.cycles.device="CPU";scene.cycles.samples=8
    scene.cycles.use_denoising=True;scene.render.film_transparent=False
    scene.render.resolution_x=512;scene.render.resolution_y=330;scene.render.resolution_percentage=100
    scene.render.image_settings.file_format="PNG";scene.render.image_settings.color_mode="RGB"
    scene.render.filepath=str(dst)
    try:
        require("FINISHED" in bpy.ops.render.render(write_still=True),"actual object color thumbnail")
        with bpy.context.temp_override(id=col):
            require("FINISHED" in bpy.ops.ed.lib_id_load_custom_preview(filepath=str(dst)),"catalog thumbnail")
    finally:
        scene.camera=None
        for o in temporary:bpy.data.objects.remove(o,do_unlink=True)
        bpy.data.cameras.remove(cam)
        for l in list(bpy.data.lights):bpy.data.lights.remove(l)
        scene.world=None;bpy.data.worlds.remove(world)
        scene.render.filepath="x"*1023
        scene.render.filepath="//"
        for i in list(bpy.data.images):
            if i.type=="RENDER_RESULT":bpy.data.images.remove(i)

def make(spec,staged,src_sha,output,thumb):
    require(not output.exists() and not thumb.exists(),"new final/thumbnail paths")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene;scene.name=TITLE;scene.frame_start=scene.frame_end=1
    col=bpy.data.collections.new(TITLE);scene.collection.children.link(col);col.asset_mark()
    col.asset_data.description=("Four exact authored TrainStation static renderer placements: "
                        "two poles and two cables. Original world coordinates; packed source RGB and emission. "
                        "No physics, landscape or Unity runtime.")
    for n in ("Environment","Static","TrainStation","Source RGB"):col.asset_data.tags.new(n)
    for k in ("source_commit","source_scene","root_transform","root_go","scope"):
        col[k]=spec[k]
    col["source_stage_sha256"]=src_sha
    col["renderer_count"]=4
    maps=bw.load_images(spec,staged)
    for id,image in maps.items():
        rel="//Packed/"+id+".png"; data=(staged/spec["images"][id]["path"]).read_bytes()
        require(sha(data)==spec["texture_evidence"][id]["png_sha256"],"exact stage png")
        image.filepath_raw="x"*1023
        image.filepath_raw=rel;image.pack(data=data,data_len=len(data))
        image.filepath_raw=rel
        pf,=image.packed_files;pf.filepath=rel;image["source_texture_id"]=id
        require(sha(pf.packed_file.data)==spec["texture_evidence"][id]["png_sha256"],"native packed bytes")
    material=bw.assign_material(spec["materials"][MID],maps,spec["images"])
    bw.verify_material(material,spec["materials"][MID],spec["images"])
    mesh={}
    for mid,m in spec["meshes"].items():
        obj=bw.create_mesh(m); obj.materials.append(material); mesh[mid]=obj
        for poly,slot in zip(obj.polygons,m["slots"],strict=True):poly.material_index=slot
    nodes={}
    def stage_node(tid):
        if tid not in nodes:
            row=spec["hierarchy"][str(tid)];n=bpy.data.objects.new(row["name"]+" T"+str(tid),None)
            nodes[tid]=n;col.objects.link(n);n.empty_display_size=.15
            n["source_transform_path_id"]=tid;n["source_game_object_path_id"]=row["owner"]
            n["source_transform_sha256"]=row["transform_sha256"]
            if row["parent"]:n.parent=stage_node(row["parent"])
            n.rotation_mode="QUATERNION";n.location=bw.axes(row["position"]);n.scale=bw.axes(row["scale"])
            x,y,z,w=row["rotation"];n.rotation_quaternion=Quaternion((w,-x,-z,-y)).normalized()
        return nodes[tid]
    for r in spec["rows"]:
        co=stage_node(r["transform"])
        name=spec["hierarchy"][str(r["transform"])]["name"]
        o=bpy.data.objects.new(name,mesh[r["mesh_id"]]);col.objects.link(o);o.parent=co
        o["source_renderer_path_id"]=r["renderer"];o["source_filter_path_id"]=r["filter"]
        o["source_renderer_sha256"]=r["renderer_sha256"];o["source_mesh_path_id"]=r["mesh"]
    view=bpy.context.view_layer
    view.update()
    center,quat,span,angle,diagonal=fit(col)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type!="VIEW_3D":continue
            sp=area.spaces.active;sp.overlay.show_overlays=False
            sp.shading.color_type="TEXTURE";sp.shading.type="MATERIAL"
            sp.shading.use_scene_world=False;sp.shading.use_scene_lights=False
            sp.clip_start=.01;sp.clip_end=3000
            reg=sp.region_3d;reg.view_location=center;reg.view_rotation=quat
            reg.view_distance=diagonal*1.45;reg.view_perspective="ORTHO"
    view.objects.active=nodes[4866]
    nodes[4866].select_set(True)
    thumbnail(col,scene,thumb,center,quat,span,angle)
    require(not bpy.data.cameras and not bpy.data.lights and len(bpy.data.images)==2,"no thumbnail debris")
    bpy.context.preferences.filepaths.save_version=0
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        path=Path(temp)/"static-scene.blend"
        require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path),compress=True,relative_remap=False),
                "private portable .blend")
        os.link(path,output)
    print("MAP_BUILT",output.stat().st_size,digest(output))

def readback(col,s,src_sha,our_file,mode):
    scene=bpy.context.scene;bpy.context.view_layer.update()
    require(col.asset_data and col.preview and min(col.preview.image_size)>32, "native collection asset thumbnail")
    require(all(col[k]==s[k] for k in ("source_scene","source_commit","root_transform","root_go","scope"))
            and col["source_stage_sha256"]==src_sha,"exact source scope metadata")
    require(not bpy.data.actions and not bpy.data.texts and not bpy.data.cameras and not bpy.data.lights
            and not scene.camera,"no scripts/actions or preview helper objects")
    require(all(not x.material_override for x in scene.view_layers),"no material display overrides")
    paths=bpy.utils.blend_paths(absolute=True,packed=False)
    allowed={our_file.resolve()} if mode=="append" else set()
    require(all(Path(v).resolve() in allowed for v in paths)
            and all(Path(l.filepath).resolve() in allowed for l in bpy.data.libraries)
            and all(id.library is None and not id.is_library_indirect for id in bpy.data.user_map()),
            "no external render dependencies")
    if mode=="reopen":
        views=[a.spaces.active for screen in bpy.data.screens for a in screen.areas if a.type=="VIEW_3D"]
        require(views and all(sp.shading.type=="MATERIAL" and sp.shading.color_type=="TEXTURE"
                 and not sp.shading.use_scene_world and not sp.shading.use_scene_lights
                 and sp.region_3d.view_perspective=="ORTHO" and not sp.local_view for sp in views),
                "opens in framed colored Material preview")
    objs=[o for o in col.all_objects if o.type=="MESH"]; empties=[o for o in col.all_objects if o.type=="EMPTY"]
    By={o["source_renderer_path_id"]:o for o in objs}
    Hier={str(o["source_transform_path_id"]):o for o in empties}
    require(len(By)==len(objs)==4 and len(Hier)==len(empties)==len(s["hierarchy"])
            and set(Hier)==set(s["hierarchy"]) and set(By)=={r["renderer"] for r in s["rows"]}
            and len(col.all_objects)==len(bpy.data.objects)==len(empties)+len(objs)
            and len(bpy.data.meshes)==3 and len(bpy.data.materials)==1 and len(bpy.data.images)==2,
            "exact four renderer instances and transform-only ancestors")
    require(all(not id.animation_data for id in (
          [scene]+list(bpy.data.objects)+list(bpy.data.meshes)+list(bpy.data.materials))),
          "unanimated scene")
    @lru_cache(None)
    def U(tid):
        tr=s["hierarchy"][tid]
        a,b,c,w=np.asarray(tr["rotation"],dtype="f8");d=a*a+b*b+c*c+w*w
        R=np.eye(3)+2/d*np.asarray([[-b*b-c*c,a*b-c*w,a*c+b*w],
                   [a*b+c*w,-a*a-c*c,b*c-a*w],[a*c-b*w,b*c+a*w,-a*a-b*b]])
        M=np.eye(4,dtype="f8");M[:3,:3]=R@np.diag(tr["scale"]);M[:3,3]=tr["position"]
        return U(str(tr["parent"]))@M if tr["parent"] else M
    mx=0.;vx=0.;vcount=0;faces=0;uv_count=0; expected={}
    for tid,ob in Hier.items():
        tr=s["hierarchy"][tid]
        require(ob["source_game_object_path_id"]==tr["owner"] and ob.parent==Hier.get(str(tr["parent"]))
                and ob["source_transform_sha256"]==tr["transform_sha256"],"native hierarchy association")
        e=float(np.max(np.abs(np.asarray(ob.matrix_world,dtype="f8")-P@U(tid)@P)))
        mx=max(mx,e)
    for r in s["rows"]:
        o=By[r["renderer"]];d=o.data;g=s["meshes"][r["mesh_id"]];tid=str(r["transform"])
        require(o.parent==Hier[tid] and o["source_filter_path_id"]==r["filter"]
                and o["source_renderer_sha256"]==r["renderer_sha256"] and o["source_mesh_path_id"]==r["mesh"]
                and o.visible_get() and not o.hide_viewport and not o.hide_render and not o.modifiers
                and not o.constraints and not d.shape_keys and d["unity_id"]==r["mesh_id"],
                "exact enabled static renderer")
        require(all(o.visible_get(view_layer=l) for l in scene.view_layers),"visible in each view layer")
        xyz=np.empty(3*len(d.vertices),dtype="f4");d.vertices.foreach_get("co",xyz);xyz=xyz.reshape(-1,3)
        source=np.asarray(g["vertices"],dtype="f8")
        require(np.array_equal(xyz,source[:,[0,2,1]].astype("f4"))
                and [list(poly.vertices)[::-1] for poly in d.polygons]==g["faces"]
                and [poly.material_index for poly in d.polygons]==g["slots"],"all native positions/triangle and slot order")
        bw.verify_source_uvs(d,g);bw.verify_source_normals(d,g["normals"])
        A=U(tid); B=np.asarray(o.matrix_world,dtype="f8")
        want=(source@A[:3,:3].T+A[:3,3])[:,[0,2,1]]
        give=xyz.astype("f8")@B[:3,:3].T+B[:3,3]
        vx=max(vx,float(np.max(np.abs(want-give))))
        mx=max(mx,float(np.max(np.abs(P@A@P-B))))
        slot,=o.material_slots
        material=slot.material
        require(slot.link=="DATA" and material["unity_id"]==MID and r["material_id"]==MID,
                "exact one used shader slot")
        vcount+=len(xyz);faces+=len(d.polygons);uv_count+=len(d.uv_layers)*len(d.loops)
        expected[r["renderer"]]=dict(visible=True,material=MID,g=g,palette=None)
    require(mx<2e-5 and vx<5e-5,"Unity world matrix/vertex error")
    material,=bpy.data.materials
    bw.verify_material(material,s["materials"][MID],s["images"])
    inputs={}
    for n in material.node_tree.nodes:
        if n.type!="TEX_IMAGE":continue
        id=n["unity_image_id"];image=n.image
        pf,=image.packed_files
        expected_path="//Packed/"+id+".png"
        path_ok=(image.filepath==expected_path and pf.filepath==expected_path) if mode=="reopen" else (
                 image.filepath.endswith("/Packed/"+id+".png") and pf.filepath.endswith("/Packed/"+id+".png"))
        require(path_ok and image["source_texture_id"]==id and tuple(image.size)==(2048,2048)
                and image.colorspace_settings.name=="sRGB" and image.alpha_mode=="CHANNEL_PACKED"
                and sha(pf.packed_file.data)==s["texture_evidence"][id]["png_sha256"],
                "exact authored relative packed material RGB")
        inputs[id]=s["texture_evidence"][id]["png_sha256"]
    require(set(inputs)=={BASE_IMAGE,EMIT_IMAGE},"both and only complete source image branches")
    return dict(vertices=vcount,triangles=faces,loop_uv_values=uv_count,world_matrix_error=mx,world_vertex_error=vx,
                renderers=len(By),transforms=len(Hier),unique_meshes=len(bpy.data.meshes),packed_textures=inputs),expected,material

def verify(s,staged,src_sha,asset,receipt):
    before=digest(asset)
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(asset),load_ui=True,use_scripts=False),
            "scripts-disabled standalone reopen")
    col,=bpy.data.collections
    reopen,_,_=readback(col,s,src_sha,asset,"reopen")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    require(not bpy.data.objects and not bpy.data.images and not bpy.data.materials,"fresh studio")
    require("FINISHED" in bpy.ops.wm.append(directory=str(asset/"Collection")+os.sep,filename=TITLE,
                                            link=False,do_reuse_local_id=False,use_recursive=True),
            "fresh native Collection Append")
    col,=bpy.data.collections
    appended,expected,material=readback(col,s,src_sha,asset,"append")
    require(reopen==appended,"reopen and append identical geometry/appearance")
    rgb=diagnostic(col,s,{MID:material},expected,staged)
    require(digest(asset)==before and digest(staged/"source-stage.json")==src_sha,"unchanged final bytes and source proof")
    out=dict(schema="gdatb.poles-static-receipt.v1",status="VERIFIED_STATIC_COLLECTION",
          runtime_verified=False,full_scene=False,blender=bpy.app.version_string,sha256=before,
          size=asset.stat().st_size,source_stage_sha256=src_sha,collection=TITLE,
          checks=["scripts_off_relocated_reopen","fresh_collection_append","all_face_centroid_Cycles_CPU_base_emission_and_backface"],
          rgb=rgb,**reopen)
    with receipt.open("x") as f:json.dump(out,f,sort_keys=True,indent=2,allow_nan=False);f.write("\n")
    print("MAP_VERIFIED",json.dumps(out,sort_keys=True,allow_nan=False))

if __name__=="__main__":
    pos=sys.argv.index("--")
    require(bpy.app.background and bpy.app.version[:2]==(5,3)
            and "--factory-startup" in sys.argv[:pos] and "--disable-autoexec" in sys.argv[:pos]
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute,"fresh scripts-off Blender 5.3")
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("make","verify"))
    p.add_argument("stage",type=Path);p.add_argument("asset",type=Path);p.add_argument("evidence",type=Path)
    p.add_argument("--legacy",type=Path,required=True)
    p.add_argument("--character-witness",type=Path,required=True,
                   help="trusted existing GameToBlend GDATB examples/character_pilot directory")
    a=p.parse_args(sys.argv[pos+1:]);source=a.stage/"source-stage.json"
    legacy=a.legacy.resolve(strict=True); check_legacy(legacy)
    character=a.character_witness.resolve(strict=True)
    require(character.name=="character_pilot" and (character/"verify_next_materials.py").is_file(),
            "trusted character witness from the GDATB examples")
    sys.path[:0]=[str(legacy),str(character)]
    from gametoblend import blender_worker as bw
    from verify_next_materials import diagnostic,BRACE
    require(BRACE==MID,"same exact reviewed WzCoreWar")
    s=json.loads(source.read_bytes());h=digest(source)
    require(s["schema"]=="gdatb.poles-static-snapshot.v1" and s["collection"]==TITLE
            and s["source_scene"]==PATH and s["legacy_package_sha256"]==LEGACY_PACKAGE
            and a.asset.suffix==".blend","exact stage/output type")
    admit(s["root_transform"],s["root_go"],s["rows"])
    if a.mode=="make":make(s,a.stage.resolve(),h,a.asset.resolve(),a.evidence.resolve())
    else:verify(s,a.stage.resolve(),h,a.asset.resolve(),a.evidence.resolve())
