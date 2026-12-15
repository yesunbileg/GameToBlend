"""Scripts-off Ruby/GenericMan_A material proof, never saves scene edits."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
import tempfile

import bpy
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "rusty")]
from awake_palette_a import PALETTE_SHA, ATTRIBUTE, MATERIAL as AW, palette_points
from rusty_material_contract import color_of, digest, require
from verify_rusty_material import sample_reference,load_pixels
from profiles import LEGACY_PACKAGE
from stage_manifest import legacy_digest

HUMAN="9cc6b21458749a303a94693f"
BRACE="e75c6cd8ea3015f32f8e3b9f"
HATLAS="086708ba0a8e750242b85f5c-packed"
WATLAS="62413e2c8cb16d8b130e2da3-packed"
GATLAS="dbd4b53b6e62fb8fa33120e5-packed"
TEXTURES={
 HATLAS:("a8e86afa11b9a169385e1e6df70feea28aad31fd2a281ed33a8914fd919b5fcb",
         "5810bea8ff49f6985b0fdcbb34d5ee9288bb4d68fb466f6111c2c06500d89f47"),
 WATLAS:("a4e368757d00c848bada4a39d684c45878561f8a2d696572253a2fe808c1fac6",
         "b5ad16bafa9f8ee79d96c568ab26364463794cc917552a6146cb52e442e0658b"),
 GATLAS:("4e50fba2d3427440d103e46b3c5a7ff8e67c6c4df89e5eb585eb32b608f2d249",
         "d3fb27b2bfd921e4b04e9e7f5a87601ee7e9ab2872786954557f8920a032ec9f"),
}
PROFILES={
 "Ruby_RIG@Springfield": {"pid":"2401", "root":"7312f7f8057fe1f17440c92b",
     "visible":{"21364":(HUMAN,2868),"15583":(BRACE,154),"15471":(BRACE,160),"15494":(BRACE,144)}},
 "GenericMan_A_RIG": {"pid":"-750620414108137809","root":"6cf4532c582f1a9fa6172ab3",
     "visible":{"6078151150677369583":(AW,1960),"7093301148379970586":(AW,120),
                "-3599934489235736250":(HUMAN,114)}},
}
REVIEW={
 HUMAN:("4f36bb1446bfe49c86dbde5e8768ca7c6474dfba26353302ab93616cb89721ac",
        "5d5408606130e0bf0cf918ff9fd320b61551f347b3b13fae18f454233f6bd901",HATLAS,
        0.8509804010391235, 0.8999999761581421),
 BRACE:("16fe9617da4d53deab56f7e0afc60afe4dc7e066e10298f3796af8a0f9dc202a",
        "f963d05d9a240204b6af50234fffb15111f291fa88dd3a9ec327008169658473",WATLAS,
        0.4627451002597809,None),
 AW:("cff963c666121db2432acf4fd5bb9b534680dfcfd4c867e746232b2ae9601e59",
     "f3cfd00182df77cc5b76f2cfd38d1c451f59bc14c8aa8c406b8279ff9d662b0c",HATLAS,
     1.,0.8999999761581421),
}


def source_state(profile, spec, raw):
    p=PROFILES[profile]
    # Exact member/path from independent raw oracle, not name-only selection.
    require(spec["asset"]["source"]["path_id"] == p["pid"] == raw["root"]["path_id"]
            and spec["asset"]["source"]["container_chain"][-1]==raw["root"]["container"],
            "same authored owner")
    refs={s["renderer"]["path_id"]:s for s in raw["rows"]}
    expected={}; palette=None
    if profile=="GenericMan_A_RIG":
        palette=spec["materials"][AW]["authored_awake_palette"]["palette"]
        require(hashlib.sha256(struct.pack("<64f",*(v for row in palette for v in row))).hexdigest()
                ==PALETTE_SHA, "exact own Awake palette")
    for node in spec["nodes"]:
        for r in node["renderers"]:
            pid=spec["dependencies"][r["id"]]["path_id"]
            sr=refs[pid]; g=sr["geometry"]
            require(r["id"] not in expected and r["enabled"] is sr["visible_at_lod0"],
                    "authored LOD and object visibility")
            require(len(r["materials"])==len(sr["materials"])==1, "ordered face material slot")
            mid,=r["materials"]; m=spec["materials"][mid]; d=REVIEW[mid]
            require(m["base"]==dict(image=d[2],scale=[1,1],offset=[0,0])
                    and m["tint"][:3]==[d[3]]*3 and m["cull"]=="Back"
                    and sr["materials"][0]["payload_sha256"]==d[1],
                    "independent material bytes, texture and source tint")
            if mid==BRACE:
                require(m["emission"] == dict(color=[1,1,1,1],strength=1.7999999523162842,
                    texture=dict(image=GATLAS,scale=[1,1],offset=[0,0]))
                    and not m.get("diffuse_clamp"), "exact brace emission channel")
            else:
                require(m["diffuse_clamp"]==dict(scale=d[4],min=.1,max=3.) and not m["emission"],
                        "exact RGB clamp, no invented emission")
            planned=spec["meshes"][r["mesh"]]
            require(planned["faces"]==g["faces"] and planned["slots"]==g["slots"]==[0]*len(g["faces"])
                    and planned["uvs"]==g["uvs"],"native topology, UV sets, source face assignments")
            rows,_=palette_points(g["uvs"]["UV2"],g["faces"],palette) if mid==AW else (None,None)
            expected[r["id"]]=dict(pid=pid,material=mid,mesh=r["mesh"],g=g,visible=r["enabled"],palette=rows)
    require({v["pid"]:(v["material"],len(v["g"]["faces"])) for v in expected.values() if v["visible"]}
             == p["visible"],"all exact visible face-used slots")
    return expected


def inspect(asset, spec, expected, verify_material):
    coll=[x for x in asset.all_objects if x.get("unity_role")=="renderer"]
    by_id={x["unity_id"]:x for x in coll}
    require(len(by_id)==len(coll)==len(expected) and set(by_id)==set(expected),"exact rendered object set")
    require(all(l.material_override is None for l in bpy.context.scene.view_layers),"no view-layer override")
    mats={}
    for rid,r in expected.items():
        o=by_id[rid]; d=o.data; g=r["g"]
        require(d.get("unity_id")==r["mesh"] and o.visible_get() is r["visible"]
                and o.hide_render is (not r["visible"]) and len(o.material_slots)==1
                and o.material_slots[0].link=="DATA","retained source mesh, visible slot")
        require([list(p.vertices)[::-1] for p in d.polygons]==g["faces"]
                and [p.material_index for p in d.polygons]==g["slots"],"exact ordered topology/material map")
        require(set(d.uv_layers.keys())==set(g["uvs"]),"all native UV layers")
        lp=[l.vertex_index for l in d.loops]
        for name,src in g["uvs"].items():
            got=np.empty(2*len(lp),dtype="f4")
            d.uv_layers[name].data.foreach_get("uv",got)
            require(np.array_equal(got.reshape(-1,2),np.asarray(src,dtype="f4")[lp]),"unchanged source loop UV")
        if r["palette"] is not None:
            a=d.color_attributes.get(ATTRIBUTE)
            require(a is not None and a.domain=="POINT" and a.data_type=="FLOAT_COLOR"
                    and len(a.data)==len(r["palette"]), "separate point palette attribute")
            actual=np.empty(4*len(a.data),dtype="f4"); a.data.foreach_get("color",actual)
            require(np.array_equal(actual.reshape(-1,4), np.asarray(r["palette"],dtype="f4")),
                    "exact palette RGB on source mesh")
        m=o.material_slots[0].material
        require(m and m.library is None and m.get("unity_id")==r["material"],"exact own material")
        verify_material(m,spec["materials"][r["material"]], spec["images"])
        for n in m.node_tree.nodes:
            if n.type!="TEX_IMAGE":continue
            ident=n.get("unity_image_id")
            require(ident in TEXTURES and len(n.image.packed_files)==1
                    and n.image.packed_files[0].filepath.startswith("//")
                    and hashlib.sha256(n.image.packed_file.data).hexdigest()==TEXTURES[ident][0],
                    "relative packed exact RGB, base and emission")
        mats[r["material"]]=m
    return mats


def get_samples(expected):
    out=[]
    for r in expected.values():
        if not r["visible"]:continue
        mid=r["material"]; g=r["g"]
        uv=g["uvs"]["UV0"]
        for f in g["faces"]:
            point=tuple(sum(uv[i][k] for i in f)/3 for k in (0,1))
            out.append(((mid,"base"),point,r["palette"][f[0]] if r["palette"] else None,False))
            if mid==BRACE: out.append(((mid,"emission"),point,None,False))
    select = {}
    for key,uv,palette,flag in out: select.setdefault(key,(uv,palette))
    out += [(k,u,p,True) for k,(u,p) in select.items()]
    return out,select


def diagnostic(asset, spec, mats, expected, stage):
    points,modes=get_samples(expected)
    n=math.ceil(math.sqrt(len(points)))
    grid=bpy.data.meshes.new("Verified source UV witnesses")
    verts=[]; faces=[]
    for i,(_,_,_,reverse) in enumerate(points):
        x,y=i%n,i//n
        f=list(range(len(verts),len(verts)+4))
        faces.append(f[::-1] if reverse else f)
        verts.extend(((x,y,0),(x+1,y,0),(x+1,y+1,0),(x,y+1,0)))
    grid.from_pydata(verts,[],faces);grid.update()
    probe=bpy.data.objects.new("Material witness grid",grid)
    scene=bpy.context.scene;scene.collection.objects.link(probe)
    uv=grid.uv_layers.new(name="UV0")
    attribute=grid.color_attributes.new(name=ATTRIBUTE,type="FLOAT_COLOR",domain="POINT") if AW in mats else None
    indices={}; pixels={}
    for i, ((mid,role),_) in enumerate(modes.items()):
        indices[(mid,role)]=i
        m=mats[mid].copy();grid.materials.append(m); tree=m.node_tree
        bsdf=tree.nodes["GameToBlend Shader"]
        signal=bsdf.inputs["Base Color" if role=="base" else "Emission Color"].links[0].from_socket
        target=tree.nodes["Source Face Culling"].inputs[1]
        emitter=tree.nodes.new("ShaderNodeEmission")
        tree.links.new(signal,emitter.inputs["Color"])
        emitter.inputs["Strength"].default_value=1 if role=="base" else bsdf.inputs["Emission Strength"].default_value
        tree.links.new(emitter.outputs["Emission"],target)
    for aid,image in spec["images"].items():
        filename=stage/image["path"]
        png,rgba=TEXTURES[aid]
        require(digest(filename)==png,"independently decoded stage atlas bytes")
        pixels[aid]=load_pixels(dict(path=str(filename)),rgba)
    goals=[]
    for poly,(key,xy,pal,rev) in zip(grid.polygons,points,strict=True):
        poly.material_index=indices[key]
        for j in poly.loop_indices:
            uv.data[j].uv=xy
            if pal is not None: attribute.data[grid.loops[j].vertex_index].color=pal
        if rev:
            goals.append(None);continue
        mid,role=key
        dat=spec["materials"][mid]
        aid=dat["base"]["image"] if role=="base" else dat["emission"]["texture"]["image"]
        s=sample_reference(pixels[aid],uv.data[poly.loop_start].uv)
        if mid in (HUMAN,AW):
            expected_tint=dat["tint"] if pal is None else [a*b for a,b in zip(dat["tint"],pal,strict=True)]
            goals.append(color_of(s,dict(scale=dat["diffuse_clamp"]["scale"],tint=expected_tint)))
        else:
            decoded=[c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4 for c in s]
            factor=dat["tint"][:3] if role=="base" else [dat["emission"]["strength"]]*3
            goals.append(tuple(a*b for a,b in zip(factor,decoded,strict=True)))
    del pixels
    asset.hide_render=True
    c=bpy.data.cameras.new("Color witness");c.type="ORTHO";c.ortho_scale=n
    eye=bpy.data.objects.new("Color witness",c);eye.location=(n/2,n/2,4)
    scene.collection.objects.link(eye);scene.camera=eye
    scene.render.engine="CYCLES";scene.cycles.device="CPU";scene.cycles.samples=1
    scene.cycles.use_denoising=False
    scene.render.film_transparent=True
    scene.render.resolution_x=scene.render.resolution_y=8*n;scene.render.resolution_percentage=100
    scene.render.image_settings.file_format="OPEN_EXR";scene.render.image_settings.color_mode="RGBA"
    scene.render.image_settings.color_depth="32"
    with tempfile.TemporaryDirectory() as t:
        scene.render.filepath=str(Path(t)/"witness.exr")
        require("FINISHED" in bpy.ops.render.render(write_still=True),"CPU source RGB")
        image=bpy.data.images.load(scene.render.filepath,check_existing=False)
        rgba=np.empty(4*(8*n)**2,dtype="f4");image.pixels.foreach_get(rgba)
    rgba=rgba.reshape((8*n,8*n,4))
    report={":".join(k):dict(samples=0,chromatic=0,nonwhite=0,nonzero=0,max_rgb_error=0.,backface=0)
            for k in modes}
    for i, (row, ref) in enumerate(zip(points,goals,strict=True)):
        k,_,_,reverse=row; obs=rgba[8*(i//n)+4,8*(i%n)+4];proof=report[":".join(k)]
        require(all(map(math.isfinite,obs)), "finite shading")
        if reverse:
            require(abs(obs[3])<1e-5,"source backface visibility");proof["backface"]+=1;continue
        require(abs(obs[3]-1)<1e-5,"unmasked authored surface")
        e=float(max(abs(a-b) for a,b in zip(obs[:3],ref,strict=True)))
        proof["samples"]+=1;proof["chromatic"]+=int(max(obs[:3])-min(obs[:3])>1e-3)
        proof["nonwhite"]+=int(any(abs(x-1)>1e-3 for x in obs[:3]))
        proof["nonzero"]+=int(max(obs[:3])>1e-3)
        proof["max_rgb_error"]=max(proof["max_rgb_error"],e)
    require(all(v["max_rgb_error"]<1e-3 and v["backface"]==1 for v in report.values()),
            f"source color or emission sample differs: {report!r}")
    return report


def main():
    pos=sys.argv.index("--")
    require(bpy.app.background and "--factory-startup" in sys.argv[:pos]
            and "--disable-autoexec" in sys.argv[:pos]
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute,"scripts disabled")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("profile",choices=PROFILES)
    p.add_argument("geometry",type=Path)
    p.add_argument("spec",type=Path)
    p.add_argument("blend",type=Path)
    p.add_argument("--legacy", type=Path, required=True, help="trusted legacy package root")
    args=p.parse_args(sys.argv[pos+1:])
    legacy = args.legacy.resolve(strict=True)
    require(legacy_digest(legacy) == LEGACY_PACKAGE, "unreviewed legacy package")
    sys.path.insert(0, str(legacy))
    from gametoblend.blender_worker import verify_material
    raw=json.loads(args.geometry.read_bytes())["assets"][args.profile]
    spec=json.loads(args.spec.read_bytes())
    before=digest(args.blend)
    expected=source_state(args.profile,spec,raw)
    bpy.ops.wm.open_mainfile(filepath=str(args.blend.resolve()),load_ui=False,use_scripts=False)
    col,=[c for c in bpy.data.collections if c.asset_data]
    title=col.name; inspect(col,spec,expected,verify_material)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(str(args.blend.resolve()),link=False,assets_only=True) as (src,dst):
        require(src.collections==[title],"one asset-marked collection");dst.collections=[title]
    col,=dst.collections;bpy.context.scene.collection.children.link(col);bpy.context.view_layer.update()
    mats=inspect(col,spec,expected,verify_material)
    proof=diagnostic(col,spec,mats,expected,args.spec.parent)
    require(digest(args.blend)==before,"unchanged final blend")
    print("CHARACTER_MATERIAL_PASS",json.dumps(
        dict(profile=args.profile,sha256=before,checks=["scripts_off_reopen","fresh_collection_append"],
             scope="RGB/packed texture and culling witness only; no Unity lighting or runtime behavior.",
             native_faces=sum(len(r["g"]["faces"]) for r in expected.values() if r["visible"]),materials=proof),
        allow_nan=False))


if __name__=="__main__":
    main()
