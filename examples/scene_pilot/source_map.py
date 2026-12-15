"""Bounded PPtr proof and read-only extraction of exact authored TrainStation poles."""
import argparse
from collections import defaultdict
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
import re
from struct import pack
import sys

import UnityPy
from PIL import Image,ImageChops

from scope import *
REL="mognol/StreamingAssets/Standalone/Bundles/"
PIN="7434ed26b262e759e3f68fed759dfc77f2ca73c0"
SCENE="cityofsuntrainstation"
BASE_CAB="CAB-402b8a2afe05cda8cb99607455efc87b"
SPR_CAB="CAB-203946be00d5f24b28079829844d81ec"
ENGINE_CAB="CAB-7045c99615e466a3a6cd2ede34fcf05f"
PINNED={
 SCENE:"993ab77253b2deedd1cd3f2ec69fdc00e059dd8a911de6d03eaa2db88604c142",
 SCENE+".manifest":"c427050a1bcfa6475759485aec4dc3c8e89a1fc2b1072ba98d0befa392cb8d08",
 "Bundles.manifest":"945ab4623b523a2c3c79a6b0cfa9f5105b3577254cb107970bf8df63783588d2",
 "aldaengine":"d5e0fe2374d0a1f0af018e82d8129021488df7b31419cccdd5086f3d6938a9d2",
 "base":"77a9289c3490000ae01ba021c74b5794588313956ece3207c8357bba4287dbbb",
 "basespringfield":"845f9c24cec418baaf1bfd71782285a9edefaa69d1cb1c3575d045fcc2500dec",
}
SHADER="16fe9617da4d53deab56f7e0afc60afe4dc7e066e10298f3796af8a0f9dc202a"
MAT="f963d05d9a240204b6af50234fffb15111f291fa88dd3a9ec327008169658473"
TEXTURES={
 "_MainTex":(-2047153420212936802,BASE_IMAGE,
 "0d9719d1b7e1e41776e3494a688bd5cc1764d8af939e4114273686eba465ff39",
 "a4e368757d00c848bada4a39d684c45878561f8a2d696572253a2fe808c1fac6",
 "b5ad16bafa9f8ee79d96c568ab26364463794cc917552a6146cb52e442e0658b"),
 "_EmissivieTexture":(3128297040671629246,EMIT_IMAGE,
 "5eb8271a3316c4db30d1ea7785422ac36da180804ad33c696c768def47fe23e4",
 "4e50fba2d3427440d103e46b3c5a7ff8e67c6c4df89e5eb585eb32b608f2d249",
 "d3fb27b2bfd921e4b04e9e7f5a87601ee7e9ab2872786954557f8920a032ec9f"),
}
def sha(b):return hashlib.sha256(b).hexdigest()
def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()
def vec(v, fields):return [float(getattr(v,c)) for c in fields]
def write(p,value):p.write_text(json.dumps(value,separators=(",",":"),sort_keys=True,allow_nan=False)+"\n")

def exact_graph(root,names):
    class BoundedGraph(UnityGraph):
        def resolve(self,pointer,expected=None,**kw):
            if pointer and pointer.m_FileID:
                file=pointer.assetsfile
                fid=pointer.m_FileID
                require(0<fid<=len(file.externals),"invalid exact PPtr external")
                ext=file.externals[fid-1]
                if ext.path.startswith("archive:/"):
                    require(bytes(ext.guid)==bytes(16),"nonzero authored archive GUID")
            return super().resolve(pointer,expected,**kw)
    return BoundedGraph(root,names)

def open_source(root):
    require(UnityPy.__version__=="1.25.4","pinned UnityPy reader version")
    b=root/REL
    for filename,expected in PINNED.items():
        f=b/filename
        require(f.resolve(strict=True)==f and f.is_file() and digest(f)==expected,"changed or linked source input "+filename)
    rows=(b/(SCENE+".manifest")).read_text()
    assets,deps=rows.split("Assets:\n")[-1].split("Dependencies:\n")
    require(assets.strip()=="- "+PATH,"authored scene manifest identity")
    deps={i.rsplit("/",1)[-1] for i in deps.splitlines() if i.startswith("- ")}
    top=(b/"Bundles.manifest").read_text().split("Name: "+SCENE+"\n",1)[1].split("Info_",1)[0]
    require(deps==set(re.findall(r"Dependency_\d+: (\w+)",top))
            and {"aldaengine","base","basespringfield"}<=deps,"declared scene dependency closure")
    graph=exact_graph(root,[REL+n for n in ("aldaengine","base","basespringfield")])
    require(set(t[-1] for t in graph.sources.values())=={ENGINE_CAB,BASE_CAB,SPR_CAB},
            "missing or ambiguous ordinary source archive")
    require(graph._admit_input(REL+SCENE),"source scene header")
    loaded=graph.env.load_file(str(b/SCENE))
    require({k for k,v in loaded.files.items() if hasattr(v,"objects")}=={MEMBER,MEMBER+".sharedAssets"},
            "two exact scene members")
    shared=loaded.files[MEMBER+".sharedAssets"]
    bundles=[r.parse_as_object() for r in shared.objects.values() if r.type.name=="AssetBundle"]
    require(len(bundles)==1 and bundles[0].m_Name==SCENE and bundles[0].m_IsStreamedSceneAssetBundle
            and [key for key,_ in bundles[0].m_Container]==[PATH],"streamed scene metadata identity")
    graph._index_file(loaded,REL+SCENE)
    return graph,loaded.files[MEMBER]

def texture_check(graph,material,plan,stage):
    specs=dict(material.parse_as_object().m_SavedProperties.m_TexEnvs)
    require({k for k,v in specs.items() if v.m_Texture}==set(TEXTURES)
            and "_texcoord" in specs and vec(specs["_texcoord"].m_Scale,"xy")==[1,1]
            and vec(specs["_texcoord"].m_Offset,"xy")==[0,0],"two exact RGB branches, no extra maps")
    evidence={}
    for slot,(pid,uid,want_mip,want_png,want_rgba) in TEXTURES.items():
        spec=specs[slot]
        reader=graph.resolve(spec.m_Texture,"Texture2D")
        tex=graph.get(reader);s=tex.m_TextureSettings
        require(spec.m_Texture.m_FileID==0 and reader.path_id==pid
                and reader.assets_file.name==BASE_CAB
                and vec(spec.m_Scale,"xy")==[1,1] and vec(spec.m_Offset,"xy")==[0,0]
                and (tex.m_Width,tex.m_Height,int(tex.m_TextureFormat),tex.m_MipCount,tex.m_ColorSpace)
                ==(2048,2048,25,1,1) and (s.m_FilterMode,s.m_WrapU,s.m_WrapV,s.m_WrapW)==(1,0,0,0),
                "exact native BC7/color-space/sampler")
        st=tex.m_StreamData
        raw,source=graph.stream(reader,st.path,st.offset,st.size)
        require(len(raw)==2048**2 and sha(raw)==want_mip,"independent BC7 source mip hash")
        require(plan[uid]["sha256"]==want_png and digest(stage/plan[uid]["path"])==want_png,
                "exact staged PNG from original texture")
        # Independent Pillow BC7 decode. Header only; source blocks unchanged.
        dds=pack("<31I",124,0x81007,2048,2048,len(raw),0,1,*([0]*11),32,4,
                 int.from_bytes(b"DX10","little"),0,0,0,0,0,0x1000,0,0,0,0)
        pixels=Image.open(BytesIO(b"DDS "+dds+pack("<5I",98,3,0,1,0)+raw)).convert("RGBA")
        pixels=pixels.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        with Image.open(stage/plan[uid]["path"]) as png:
            error=tuple(hi for _,hi in ImageChops.difference(pixels,png.convert("RGBA")).getextrema())
        require(error==(0,0,0,0) and sha(pixels.tobytes())==want_rgba,
                "all independently decoded texture pixels agree")
        evidence[uid]=dict(source=source,path_id=str(pid),slot=slot,source_mip_sha256=want_mip,
                           offset=st.offset,bytes=st.size,decoded_rgba_sha256=want_rgba,
                           png_sha256=want_png,pixel_byte_error=error,texels=2048**2)
    return evidence

def inspect_source(root,stage):
    g,s=open_source(root)
    require(str(s.unity_version)=="2019.4.26f1","authored Unity version")
    p=Package(g,UnityCache(g,stage,material_preview=True),{})
    def local(ptr,expected):
        require(ptr.m_FileID==0 and ptr.assetsfile is s,"cross-member scene owner")
        return g.resolve(ptr,expected)
    def row(tr):
        t=g.get(tr);o=local(t.m_GameObject,"GameObject");owner=g.get(o)
        cc=p.cache.components(o)
        require(all(x.assets_file is s for x in cc) and [x for x in cc if x.type.name=="Transform"]==[tr],
                "scene GameObject component routes")
        r=dict(transform=tr.path_id,owner=o.path_id,name=owner.m_Name,active=owner.m_IsActive,
               parent=t.m_Father.m_PathID,position=vec(t.m_LocalPosition,"xyz"),
               rotation=vec(t.m_LocalRotation,"xyzw"),scale=vec(t.m_LocalScale,"xyz"),
               transform_sha256=sha(tr.get_raw_data()),owner_sha256=sha(o.get_raw_data()),
               components=[[x.type.name,x.path_id] for x in cc])
        if t.m_Father:
            f=local(t.m_Father,"Transform")
            require(sum(k.m_FileID==0 and k.m_PathID==tr.path_id for k in g.get(f).m_Children)==1,
                    "authoritative reciprocal transform parent")
        require(r["active"] is True and all(map(math.isfinite,r["position"]+r["rotation"]+r["scale"]))
                and .9999<=sum(v*v for v in r["rotation"])<=1.0001 and min(r["scale"])>0,
                "active finite positive-determinant source transform")
        require(not {k for k,i in r["components"]}&{"Animator","Animation","Light","LODGroup"},
                "authored runtime-driven parent or unexpected lights/LOD")
        return r,cc,o

    lod=defaultdict(list)
    for rr in s.objects.values():
        if rr.type.name!="LODGroup":continue
        q=g.get(rr)
        if q.m_Enabled:
            for i,l in enumerate(q.m_LODs):
                for item in l.renderers:
                    if item.renderer:
                        require(item.renderer.m_FileID==0,"unresolved scene LOD declaration")
                        lod[item.renderer.m_PathID].append([rr.path_id,i])

    start=s.objects[4866]
    require(start.type.name=="Transform","signed subroot type")
    top,_,_=row(start)
    require(top["owner"]==196 and top["name"]=="Power_poles","signed subroot")
    hierarchy={};excluded={};rows=[];bound=[];seen=set()
    def walk(tr):
        r,cc,o=row(tr);tid=tr.path_id
        require(tid not in seen,"cyclic/shared scene child")
        seen.add(tid); hierarchy[tid]=r
        rr=[x for x in cc if x.type.name.endswith("Renderer") or x.type.name in ("Canvas","Terrain")]
        if rr:
            require(len(rr)==1 and rr[0].type.name=="MeshRenderer","nonstatic subtree renderer")
            rdr=rr[0];ren=p.require_owner(rdr,o)
            filters=[x for x in cc if x.type.name=="MeshFilter"];require(len(filters)==1,"unique MeshFilter")
            f=filters[0]; mf=p.require_owner(f,o)
            mesh=g.resolve(mf.m_Mesh,"Mesh")
            mats=[g.resolve(x,"Material") for x in ren.m_Materials]
            records=dict(renderer=rdr.path_id,transform=tid,owner=o.path_id,mesh=str(mesh.path_id),
                active=r["active"],enabled=ren.m_Enabled,lightmap=ren.m_LightmapIndex,
                dynamic_lightmap=ren.m_LightmapIndexDynamic,shadow=ren.m_CastShadows,
                extra_stream=bool(ren.m_AdditionalVertexStreams or ren.m_EnlightenVertexStream),
                static_batch=bool(ren.m_StaticBatchInfo.subMeshCount or ren.m_StaticBatchRoot or ren.m_SubsetIndices),
                lod=lod[rdr.path_id],slots=[str(m.path_id) for m in mats],
                filter=f.path_id, renderer_sha256=sha(rdr.get_raw_data()),filter_sha256=sha(f.get_raw_data()))
            rows.append(records); bound.append((rdr,f,mesh,mats,records))
        else:
            excluded[tid]=r
        for child in g.get(tr).m_Children:
            t=local(child,"Transform")
            require(g.get(t).m_Father.m_PathID==tid,"child owner inconsistent")
            walk(t)
    walk(start)
    admit(4866,196,rows)
    while top["parent"]:
        prev=top["parent"]
        require(prev not in seen,"cyclic parent chain")
        seen.add(prev);top,cc,_=row(s.objects[prev]); hierarchy[prev]=top
        require(not any(k.endswith("Renderer") for k,i in top["components"]),"parent renderer would be omitted")

    ancestor_transforms=set()
    for r in rows:
        t=r["transform"]
        while t:
            ancestor_transforms.add(t);t=hierarchy[t]["parent"]
    static_hierarchy={k:v for k,v in hierarchy.items() if k in ancestor_transforms}
    excluded={k:v for k,v in excluded.items() if k not in ancestor_transforms}
    require({k for x in excluded.values() for k,i in x["components"]}
            <= {"Transform","BoxCollider","CapsuleCollider","MonoBehaviour"},"nonphysics-only excluded descendants")

    oracle_meshes={}
    material_reader=None
    for rdr,f,mesh,mats,r in bound:
        require(mesh.assets_file.name==(BASE_CAB if r["renderer"] in (9792,9799) else SPR_CAB),
                "exact source mesh archive")
        slot,=mats
        require(slot.assets_file.name==BASE_CAB and slot.path_id==int(MAT_PID)
                and sha(slot.get_raw_data())==MAT,"exact tested shared WzCoreWar material")
        material_reader=slot
        uid=p.link(f,"mesh",mesh); mid=p.link(rdr,"material[0]",slot);p.material(slot)
        require(mid==MID,"exact material identity")
        geo=p.mesh(mesh)
        p.check_material_inputs(p.materials[MID],geo)
        # Independent byte-range and primitive-order witness.
        original=mesh.parse_as_object();native=MeshHandler(original,endianess=mesh.assets_file.header.endian)
        native.process(); tri,=original.m_SubMeshes
        require(tri.topology==tri.firstByte==tri.baseVertex==0 and tri.indexCount%3==0
                and not original.m_StreamData.size and not geo["blend_shapes"]
                and not any(geo["skin_data"].values()) and not geo.get("repeated_triangles"),
                "source mesh is static ordered native triangles")
        require([i for face in geo["faces"] for i in face]==list(native.m_IndexBuffer[:tri.indexCount])
                and geo["slots"]==[0]*len(geo["faces"]) and len(geo["faces"])==tri.indexCount//3
                and bool(geo["normals"]) and bool(geo["uvs"].get("UV0"))
                and [tuple(x) for x in geo["vertices"]]==[tuple(x) for x in native.m_Vertices],
                "independent native vertex/index/UV0 proof")
        for key,uv in geo["uvs"].items():
            plain=getattr(native,"m_"+key)
            require([tuple(x) for x in uv]==[tuple(x) for x in plain],"independent source "+key)
        r["mesh_id"]=uid;r["material_id"]=mid
        oracle_meshes[uid]={"source":g.reference(mesh),"sha256":sha(mesh.get_raw_data()),
                            "vertices":len(geo["vertices"]),"triangles":len(geo["faces"]),
                            "uv_layers":sorted(geo["uvs"])}

    m=p.materials[MID];raw_mat=g.get(material_reader)
    shader=g.resolve(raw_mat.m_Shader,"Shader"); raw_shader=g.get(shader)
    require(shader.assets_file.name==ENGINE_CAB and shader.path_id==-8123546032519442327
            and sha(shader.get_raw_data())==SHADER
            and m["approximation"]["reviewed_forward_pass"]=="wzcorewar-forward-v1","exact reviewed shader")
    passes=[i.m_State for sub in raw_shader.m_ParsedForm.m_SubShaders for i in sub.m_Passes]
    cull=[dict(mode=dict(i.m_Tags.tags)["LIGHTMODE"], value=float(i.culling.val),
               name=i.culling.name) for i in passes]
    require([i["mode"] for i in cull]==["FORWARDBASE","FORWARDADD","PREPASSBASE",
                "PREPASSFINAL","DEFERRED","SHADOWCASTER"]
            and all(i["value"]==2 and i["name"]=="<noninit>" for i in cull),
            "shader literal Back cull in all serialized passes")
    require(m["base"]==dict(image=BASE_IMAGE,scale=[1,1],offset=[0,0])
            and m["tint"]==[.4627451002597809]*3+[1]
            and m["emission"]==dict(color=[1,1,1,1],strength=1.7999999523162842,
                    texture=dict(image=EMIT_IMAGE,scale=[1,1],offset=[0,0]))
            and not m["opacity"] and not m["retained_textures"] and not m.get("normal")
            and not m.get("layer") and not m.get("vertex_color") and not m.get("diffuse_clamp")
            and not m["approximation"]["unmapped_texture_slots"]
            and set(p.images)=={BASE_IMAGE,EMIT_IMAGE},"reviewed exact RGB-only, no guessed surface channels")
    m["cull"]="Back";m["approximation"]["cull"]=dict(mode="Back",scope="rendered_surface_only")
    tex=texture_check(g,material_reader,p.images,stage)
    output=dict(schema="gdatb.poles-static-snapshot.v1",source_commit=PIN,source_pins=PINNED,source_scene=PATH,legacy_package_sha256=LEGACY_PACKAGE,
         container=MEMBER,root_transform=4866,root_go=196,collection=TITLE,rows=rows,hierarchy=static_hierarchy,
         excluded_physics_nodes=excluded,meshes=p.meshes,mesh_evidence=oracle_meshes,materials=p.materials,
         images=p.images,texture_evidence=tex,shader_sha256=SHADER,material_sha256=MAT,
         shader_passes=cull,scope="static authored mesh projection only; no Unity lighting, physics, terrain, quest or runtime effects")
    write(stage/"source-stage.json",output)
    print("MAP_SOURCE_PASS",json.dumps(dict(source=PATH,root=4866,rows=len(rows),authored_transforms=len(static_hierarchy),
          omitted_physics_nodes=len(excluded),meshes=oracle_meshes,textures=tex),
          separators=(",",":"),allow_nan=False))

if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("stage",type=Path)
    a.add_argument("--source",type=Path,required=True);a.add_argument("--legacy",type=Path,required=True)
    q=a.parse_args(); source=q.source.resolve(strict=True);legacy=q.legacy.resolve(strict=True)
    work=q.stage.resolve()
    require(not work.is_relative_to(source) and not work.is_relative_to(legacy),"stage overlaps read-only inputs")
    check_legacy(legacy)
    sys.path.insert(0,str(legacy))
    from gametoblend.unity import MeshHandler,Package,UnityCache,UnityGraph
    work.mkdir(mode=0o700);inspect_source(source,work)
