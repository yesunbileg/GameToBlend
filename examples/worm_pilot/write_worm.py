"""Write native source assets to a new private script-disabled Blender candidate."""
import json
from pathlib import Path
import sys
import bpy

sys.path.insert(0,str(Path(__file__).resolve().parent))
from worm_source import ASSET, CLIP, FILENAME, FPS, LENGTH, require, hash_file
from worm_stage import reopen_gate,sha

CATALOG="278f4864-d264-4b0b-a754-a01cff27ced1"

def pack_relative(spec):
    expected={v["sha256"] for v in spec["images"].values()}
    seen=set()
    for image in list(bpy.data.images):
        # The Workbench thumbnail creates one transient VIEWER datablock.
        # Drop only the observed unreferenced, pathless render result.
        if (image.name=="Render Result" and image.source=="VIEWER" and image.users==0
                and not image.filepath and not image.packed_files):
            bpy.data.images.remove(image)
            continue
        require(image.source=="FILE" and len(image.packed_files)==1,"unpacked or extra image")
        raw=bytes(image.packed_files[0].packed_file.data)
        proof=sha(raw)
        require(proof in expected and proof not in seen,"unexpected packed texture bytes")
        seen.add(proof)
        relative="//"+proof+".png"
        image.filepath_raw="x"*1023
        image.filepath_raw=relative
        image.pack(data=raw,data_len=len(raw))
        content,=image.packed_files
        require(content.filepath==relative and sha(bytes(content.packed_file.data))==proof,
                "packed filename or content changed")
    require(seen==expected and len(seen)==3,"exact three source textures must be packed")

def activate_exact(lib,clip):
    acts=[a for a in bpy.data.actions if a.get("unity_role")!="rest_action"]
    require(len(bpy.data.actions)==2 and len(acts)==1 and acts[0].get("unity_id")==CLIP
            and clip["sample_rate"]==FPS and clip["duration"]==LENGTH
            and clip["wrap"]==1,"unexpected authoring Action set or time")
    found=set()
    for obj in lib.all_objects:
        a=obj.animation_data
        if a:
            for t in a.nla_tracks:
                for s in t.strips:
                    if s.action==acts[0]:
                        require(s.mute and not t.mute and not s.use_animated_time and s.repeat==s.scale==1.,
                                "not original parked source data")
                        s.mute=False
                        found.add(obj.get("unity_id"))
    require(found=={row["node"] for row in clip["curves"]} and len(found)==11,"incomplete Action active binding")
    scene=bpy.context.scene
    require(scene.render.fps==FPS and scene.render.fps_base==1.,"wrong saved playback speed")
    scene.frame_start,scene.frame_end=1,16
    scene.timeline_markers.new("Source start",frame=1)
    scene.timeline_markers.new("Source end (single pass)",frame=16)
    scene.frame_set(1)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=="VIEW_3D":
                view=area.spaces.active
                view.shading.type="MATERIAL"
                view.shading.use_scene_lights=False
                view.shading.use_scene_world=False
                view.overlay.show_overlays=False

def main():
    sep=sys.argv.index("--")
    require(bpy.app.background and bpy.app.version[:2]==(5,3) and {"--disable-autoexec","--factory-startup"} <= set(sys.argv[:sep])
            and not {"--enable-autoexec","-y"} & set(sys.argv[:sep]),"Blender 5.3 scripts-disabled run required")
    stage,legacy=[Path(p).resolve(strict=True) for p in sys.argv[sep+1:]]
    spec,oracle,evidence,native=reopen_gate(stage,legacy)
    sys.path.insert(0,str(legacy))
    from gametoblend import blender_worker as worker
    bpy.context.preferences.filepaths.use_scripts_auto_execute=False
    final,parked=stage/FILENAME,stage/"parked-local-verification.blend"
    require(all(not p.exists() and not p.is_symlink() for p in [parked,final]),"output already exists")
    worker.build(spec,stage,parked,CATALOG,"pack-images-v1")
    witness=worker.validate(spec,parked,CATALOG)
    real_graph=[k for k in witness if k=="source_shader_rgb_layer_mapping"]
    require(len(real_graph)==1,"source RGB layer was not verified")
    lib,=[c for c in bpy.data.collections if c.get("unity_id")==ASSET]
    activate_exact(lib,spec["actions"][0])
    pack_relative(spec)
    scene=bpy.context.scene
    scene.render.filepath="x"*1023
    scene.render.filepath="//"
    # Blender persists inactive file browser modal settings to the saved
    # workspace, even in a background save. These are not asset provenance.
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type=="FILE_BROWSER" and space.params:
                    space.params.directory=b"x"*2048
                    space.params.directory=b"//"
    lib["gdatb_pilot"]="AUTHORED_WORM_COLOR_RIG_LOCAL_ACTION_PREVIEW"
    lib["gdatb_ready"]=False
    lib["gdatb_runtime_verified"]=False
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(final),compress=True)
    print("WORM_BLEND_CANDIDATE "+json.dumps(dict(sha256=hash_file(final),file=FILENAME,precheck=witness)))

if __name__=="__main__":
    main()
