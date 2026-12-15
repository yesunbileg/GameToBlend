"""Independent GenericMan_A source-data witness. No exporter import or Blender dependency."""
from pathlib import Path
from hashlib import sha256
from collections import Counter
import argparse, json, math, struct, zlib
import UnityPy

PFX = "mognol/StreamingAssets/Standalone/Bundles/"
PIN = {
    "base": "CAB-402b8a2afe05cda8cb99607455efc87b",
    "basecityofsun": "CAB-6c8ca290717211f4e29460929bba8cb9",
    "aldaengine": "CAB-7045c99615e466a3a6cd2ede34fcf05f",
    "basespringfield": "CAB-203946be00d5f24b28079829844d81ec",
}
BUILD = "938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549"
COMMIT = "7434ed26b262e759e3f68fed759dfc77f2ca73c0"
ROOT = -750620414108137809
BODY = (6078151150677369583,)
HAIR = 7093301148379970586
MASK = -3599934489235736250
SHADOW = 2260851172674192347
PALETTE_COMPONENT = 155308465621496193
PALETTE_COMPONENT_SHA = "bf24d7658ff8544bff89f9dd8a315be0ed379ef51908527df8a0bf87d67d5a6f"
PALETTE_SHADER = "cff963c666121db2432acf4fd5bb9b534680dfcfd4c867e746232b2ae9601e59"
CLIP = -6228981631371845295
SHADER = "4f36bb1446bfe49c86dbde5e8768ca7c6474dfba26353302ab93616cb89721ac"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return sha256(data).hexdigest()


def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def xyz(q, order="xyz"):
    return [getattr(q, k) for k in order]


def streams(data, count):
    """Direct serialized cubic coefficients, NOT normalized exporter keyframes."""
    out = [[] for _ in range(count)]
    words = struct.pack(f"<{len(data)}I", *data)
    pos = 0
    prev = -math.inf
    while pos < len(words):
        t, n = struct.unpack_from("<fi", words, pos)
        pos += 8
        require(0 <= n <= count and t > prev, "non-monotone source frame")
        if t == math.inf:
            require(n == 0 and pos == len(words), "bad terminal source frame")
        else:
            require(math.isfinite(t) and (t >= 0 or t == -3.4028234663852886e38), "source time encoding")
        seen = set()
        prev = t
        for _ in range(n):
            ch, a, b, c, value = struct.unpack_from("<i4f", words, pos)
            pos += 20
            require(0 <= ch < count and ch not in seen and all(map(math.isfinite, (a,b,c,value))), "bad channel")
            seen.add(ch)
            out[ch].append([t, a if t>=0 else 0., b if t>=0 else 0., c if t>=0 else 0., value])
    require(pos == len(words) and prev == math.inf and all(out), "incomplete stream")
    return out


def mesh_data(m):
    d = m.m_VertexData
    data = d.m_DataSize
    fmt = [(i,c.format,c.dimension,c.offset,c.stream) for i,c in enumerate(d.m_Channels) if c.dimension]
    normal = [(0,0,3,0,0),(1,0,3,12,0)]
    rigid = normal + [(4+i,0,2,24+i*8,0) for i in range(3)]
    skin = normal + [(4+i,0,2,i*8,1) for i in range(3)] + [(12,0,4,0,2),(13,10,4,16,2)]
    n = d.m_VertexCount
    require(0 < n <= 100000 and fmt in (rigid, skin), f"unsupported vertex layout {fmt}")
    stride = (24,24,32) if fmt == skin else (48,)
    starts = [0]
    for w in stride[:-1]:
        starts.append((starts[-1] + n*w + 15) & ~15)
    require(starts[-1]+stride[-1]*n == len(data), "mesh byte count")
    values = {
        i:[list(struct.unpack_from("<"+str(k)+("f" if f==0 else "I"),data,starts[s]+j*stride[s]+o))
           for j in range(n)] for i,f,k,o,s in fmt
    }
    require(m.m_IndexFormat in (0,1), "unsupported index format")
    width, tag = (4,"I") if m.m_IndexFormat else (2,"H")
    ib = bytes(m.m_IndexBuffer)
    faces, slots = [], []
    for slot, sub in enumerate(m.m_SubMeshes):
        require(sub.topology == 0 and sub.indexCount % 3 == 0 and sub.firstByte >= 0
                and sub.firstByte+sub.indexCount*width <= len(ib), "nontriangle or truncated submesh")
        ix = [x[0]+int(sub.baseVertex or 0) for x in struct.iter_unpack("<"+tag,ib[sub.firstByte:sub.firstByte+sub.indexCount*width])]
        require(all(0 <= i < n for i in ix), "face index outside source vertex array")
        faces.extend([list(ix[j:j+3]) for j in range(0,len(ix),3)])
        slots.extend([slot]*(len(ix)//3))
    require(len(faces)>0 and all(len(set(f))==3 for f in faces), "missing or repeated-corner triangles")
    geometry=dict(vertices=values[0], normals=values[1], uvs={f"UV{i-4}":v for i,v in values.items() if 4<=i<=6},
                  faces=faces, slots=slots, submeshes=len(m.m_SubMeshes))
    if fmt == skin:
        ws,ix = values[12],values[13]
        # Keep all nonzero weights, including any quantization drift; never silently renormalize.
        require(all(all(math.isfinite(w) and w>=0 for w in w4) and abs(sum(w4)-1)<1e-5 for w4 in ws), "unusable blend weights")
        geometry["weights"]=[[[b,w] for b,w in zip(i4,w4) if w>0] for i4,w4 in zip(ix,ws)]
    return geometry


def morph_data(s, n):
    channels=[]
    for a in s.channels:
        require(a.frameCount==1 and 0<=a.frameIndex<len(s.shapes)==len(s.fullWeights),"generic source shape frame identity")
        f=s.shapes[a.frameIndex]
        require(s.fullWeights[a.frameIndex]==100 and 0<=f.firstVertex<=f.firstVertex+f.vertexCount<=len(s.vertices),"source shape delta range")
        p=s.vertices[f.firstVertex:f.firstVertex+f.vertexCount]
        require(len({v.index for v in p})==len(p) and all(0<=v.index<n for v in p),"source shape delta indices")
        channels.append(dict(name=a.name,hash=int(a.nameHash),points={v.index:xyz(v.vertex) for v in p}))
    require(len({a["name"] for a in channels})==len(channels)==7,"source morph channel closure")
    return channels


def native(source, baseline):
    require(UnityPy.__version__ == "1.25.4", "reference decoder version changed")
    pin = {f["path"]:(f["size"], f["sha256"]) for f in json.loads(baseline.read_bytes())["files"]}
    cabs={}; path_by={}; parsed={}
    for folder, name in PIN.items():
        rel = PFX+folder
        p = source / rel
        blob=p.read_bytes()
        require(pin[rel]==(len(blob),sha(blob)), "source file pin")
        env=UnityPy.load(blob)
        found={r.assets_file.name:r.assets_file for r in env.objects}
        require(set(found)=={name}, "serialization member pin")
        cabs[name] = found[name]
        path_by[name] = rel
    base, area = (cabs[PIN[n]] for n in ("base","basecityofsun"))

    def ref(r):
        member=r.assets_file.name; rel=path_by[member]
        full=[dict(game_id="wz2",build_id=BUILD,source_sha256=pin[rel][1],serialized_file=member,path_id=r.path_id),None]
        stable=sha(json.dumps(full,separators=(",",":"),ensure_ascii=False).encode())
        return dict(id=sha(encode([[rel,member],r.path_id,r.type.name]))[:24], gdatb_id=stable, bundle=rel, bundle_sha=pin[rel][1],
                    name=getattr(read(r),"m_Name",""), path_id=str(r.path_id), kind=r.type.name, member=member, sha256=sha(r.get_raw_data()))

    def read(r):
        k=(r.assets_file.name,r.path_id)
        if k not in parsed:
            parsed[k]=r.read()
        return parsed[k]

    def target(p,kind=None):
        require(p.path_id != 0,"unexpected null reference")
        local=p.assetsfile
        if p.file_id:
            require(0 < p.file_id <= len(local.externals),"bad external reference")
            name=local.externals[p.file_id-1].path.rsplit("/",1)[-1]
            local=cabs[name]
        r=local.objects[p.path_id]
        require(kind is None or r.type.name==kind,f"wanted {kind}; source is {r.type.name}")
        return r

    def tr(g):
        returns=[target(p.component) for p in g.m_Component]
        return next(q for q in returns if q.type.name=="Transform"),returns

    owner=area.objects[ROOT]
    nodes={}; children={}; hidden=[]; transforms={}; hashed={}; lod_node=None; root_animator=None
    def walk(gor,parent,path,active):
        nonlocal lod_node,root_animator
        g=read(gor);trr,comps=tr(g);p=read(trr);key=ref(trr)["id"]
        require(key not in nodes and path not in children,"duplicate source transform")
        require(target(p.m_GameObject,"GameObject").path_id == gor.path_id, "wrong owner")
        active=active and bool(g.m_IsActive)
        nodes[key]=dict(id=key,parent=parent,path=path,position=xyz(p.m_LocalPosition),rotation=xyz(p.m_LocalRotation,"xyzw"),
                         scale=xyz(p.m_LocalScale),active=active,active_self=bool(g.m_IsActive))
        children[path]=key;transforms[trr.path_id]=key
        h=zlib.crc32(path.encode())
        require(h not in hashed,"ambiguous path hash")
        hashed[h]=key
        for c in comps:
            cr=read(c) if c.type.name in ("MeshRenderer","SkinnedMeshRenderer","Animator","LODGroup") else None
            if c.type.name in ("MeshRenderer","SkinnedMeshRenderer") and active and cr.m_Enabled:
                hidden.append((c.path_id,key))
            if not path and c.type.name=="Animator" and cr.m_Enabled:
                require(root_animator is None,"duplicate active root animator")
                root_animator=c
            if not path and c.type.name=="LODGroup" and cr.m_Enabled:
                require(lod_node is None,"duplicate LOD policy")
                lod_node=c
        for ch in p.m_Children:
            c=target(ch,"Transform");child=read(c)
            require(target(child.m_Father,"Transform").path_id == trr.path_id,"broken child-parent relation")
            cg=target(child.m_GameObject,"GameObject")
            walk(cg,key,path+("/" if path else "")+read(cg).m_Name,active)

    require(owner.type.name=="GameObject" and read(owner).m_Name=="GenericMan_A_RIG","wrong target")
    walk(owner,None,"",True)
    require({i for i,k in hidden} == {*BODY,HAIR,MASK,SHADOW},"active renderer set differs")
    require(lod_node is None,"source LOD changed")
    sr=area.objects[PALETTE_COMPONENT]
    require(sr.type.name=="MonoBehaviour" and sha(sr.get_raw_data())==PALETTE_COMPONENT_SHA
            and sum(target(p.component).path_id==PALETTE_COMPONENT for p in read(owner).m_Component)==1,
            "wrong source palette or owner")
    palette_data=sr.read_typetree()
    require(palette_data["m_GameObject"]==dict(m_FileID=0,m_PathID=ROOT)
            and palette_data["m_Enabled"]==palette_data["useAwake"]==palette_data["debugMode"]==1,
            "inactive or different palette setter")
    script=area.objects[palette_data["m_Script"]["m_PathID"]].read()
    require(script.m_ClassName=="CWzCustomColorsSetter" and script.m_Namespace=="WalkingZombie",
            "source palette script identity")
    palette=[[r[x] for x in "rgba"] for r in palette_data["data"]]
    require(len(palette)==16 and all(q[3]==1 and all(math.isfinite(v) and 0<=v<=1 for v in q) for q in palette),
            "palette data domain changed")
    a=read(root_animator)
    require(bool(a.m_ApplyRootMotion) and target(a.m_GameObject).path_id==owner.path_id,"pinned Animator root-motion flag or owner changed")
    con=target(a.m_Controller,"AnimatorController")
    cr=base.objects[CLIP]
    require(sum(target(p,"AnimationClip")==cr for p in read(con).m_AnimationClips)==1,"unbound source clip")
    cl=read(cr);mc=cl.m_MuscleClip;pk=mc.m_Clip.data
    require(mc.m_StartTime==0 and math.isfinite(mc.m_StopTime) and mc.m_StopTime>0 and not mc.m_LoopTime
            and not mc.m_LoopBlend and not cl.m_Events and not cl.m_Legacy and not cl.m_HasGenericRootTransform
            and not cl.m_HasMotionFloatCurves and pk.m_DenseClip.m_CurveCount==0, "unsupported clip behavior")
    chan=streams(pk.m_StreamedClip.data,pk.m_StreamedClip.curveCount)
    chan.extend([[[0.,0.,0.,0.,v]] for v in pk.m_ConstantClip.data])
    bindings=[];start=0
    for b in cl.m_ClipBindingConstant.genericBindings:
        require(b.typeID==4 and not b.customType and not b.isPPtrCurve and b.attribute in (1,2,3), "nontransform animation")
        prop, width={1:("position",3),2:("rotation",4),3:("scale",3)}[b.attribute]
        bindings.append(dict(node=hashed[b.path & 0xffffffff], property=prop, channels=chan[start:start+width]))
        start+=width
    require(start==len(chan)==294 and len(bindings)==88 and len({(b["node"],b["property"]) for b in bindings})==len(bindings),"source channels incomplete")
    mr=[];materials={};tx={}
    for selected in [*BODY,HAIR,MASK]:
        rr=area.objects[selected];r=read(rr);go=target(r.m_GameObject,"GameObject");gr,cs=tr(read(go))
        require(transforms[gr.path_id] == dict(hidden)[selected],"renderer parent mismatch")
        mesh=target(r.m_Mesh,"Mesh") if selected in BODY else target(read(next(c for c in cs if c.type.name=="MeshFilter")).m_Mesh,"Mesh")
        m=read(mesh); geo=mesh_data(m)
        ids=[]
        require(len(r.m_Materials)==geo["submeshes"],"used source slot mismatch")
        for pp in r.m_Materials:
            material=target(pp,"Material");mref=ref(material);md=read(material);ids.append(mref["id"])
            if mref["id"] in materials:
                continue
            shader=ref(target(md.m_Shader,"Shader"))
            require(shader["sha256"] in (SHADER,PALETTE_SHADER), "unknown shader recipe")
            te=dict(md.m_SavedProperties.m_TexEnvs)
            require({k for k,v in te.items() if v.m_Texture.path_id}=={"_MainTex"}
                    and all(xyz(v.m_Scale,"xy")==[1.,1.] and xyz(v.m_Offset,"xy")==[0.,0.]
                            for k,v in te.items() if k in ("_MainTex","_texcoord","_texcoord3")),
                    "other channels or UV transforms not supported")
            image=target(te["_MainTex"].m_Texture,"Texture2D")
            iref=ref(image);im=read(image)
            if iref["id"] not in tx:
                orig=im.image.convert("RGBA")
                tx[iref["id"]]=dict(source=iref,rgba_sha256=sha(orig.tobytes()),size=list(orig.size),color_space=im.m_ColorSpace)
            c=dict(md.m_SavedProperties.m_Colors)["_TintColorHack"]
            fs=dict(md.m_SavedProperties.m_Floats)
            materials[mref["id"]]=dict(source=mref,shader=shader,image=iref["id"],tint=xyz(c,"rgba"),
                                        wrap=fs["_LambertWrapHack"],keywords=md.m_ShaderKeywords,
                                        palette=palette if shader["sha256"]==PALETTE_SHADER else None)
        z=dict(source=ref(rr),node=transforms[gr.path_id],mesh=ref(mesh),geometry=geo,materials=ids,skin=None)
        if selected in BODY:
            bind=[[[getattr(b,f"e{i}{j}") for j in range(4)] for i in range(4)] for b in m.m_BindPose]
            bones=[ref(target(p,"Transform"))["id"] for p in r.m_Bones]
            used={b for w in geo["weights"] for b,value in w}
            require(len(set(bones))==len(bones)==len(bind)==26 and used<=set(range(len(bind))) and set(bones)<nodes.keys(),"skin index/joint closure")
            require(set(bones)<=set(b["node"] for b in bindings),"unbound skin transform")
            z["morph"]=morph_data(m.m_Shapes,len(geo["vertices"]))
            z["skin"]=dict(bind=bind,bones=bones,root_bone=ref(target(r.m_RootBone,"Transform"))["id"] if r.m_RootBone.path_id else None,
                           morph_count=len(m.m_Shapes.channels) if m.m_Shapes else 0, serialized_morph_weights=list(r.m_BlendShapeWeights or []),
                           indices_used=sorted(used))
        mr.append(z)
    return dict(schema="gdatb.char.qa.generic.v1",source_commit=COMMIT,build=BUILD,source_files={p:pin[p][1] for p in path_by.values()},
                baseline_sha256=sha(baseline.read_bytes()),model=ref(owner),root=children[""],nodes=nodes,renderers=mr,materials=materials,textures=tx,
                lod={"0":[ref(area.objects[p])["id"] for p in (*BODY,HAIR,MASK)]},
                lod_source=None,shadow_excluded=ref(area.objects[SHADOW]),
                palette_source={"path_id":str(PALETTE_COMPONENT),"sha256":PALETTE_COMPONENT_SHA,
                                "palette_sha256":sha(b"".join(struct.pack("<4f",*r) for r in palette))},
                clip=dict(source=ref(cr),animator=ref(root_animator),controller=ref(con),owner=children[""],
                          rate=float(cl.m_SampleRate),stop=mc.m_StopTime, bindings=bindings,
                          channel_count=len(chan),root_animator_apply_motion=True,rt_motion_verified=False))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path);p.add_argument("baseline",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args()
    witness=native(a.source,a.baseline)
    with a.output.open("xb") as out:
        out.write(encode(witness)+b"\n")
    result=dict(model=witness["model"]["id"],clip=witness["clip"]["source"]["id"],parts=[
        (r["source"]["path_id"],len(r["geometry"]["vertices"]),len(r["geometry"]["faces"]),r["skin"] and r["skin"]["serialized_morph_weights"])
        for r in witness["renderers"]],sha256=sha(a.output.read_bytes()))
    print("NATIVE_QA",json.dumps(result,separators=(",",":")))


if __name__=="__main__":
    main()
