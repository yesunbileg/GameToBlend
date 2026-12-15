"""Read only the pinned Unity records for two exact character candidates.

Creates source metadata for the independent offline Blender gate, not a .blend.
It does not execute scripts, simulate the game, or infer active material overrides.
Run with the pinned UnityPy 1.25.4 in the authorized source environment.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import struct
import zlib

PREFIX = "mognol/StreamingAssets/Standalone/Bundles/"
BASE = "CAB-402b8a2afe05cda8cb99607455efc87b"
CITY = "CAB-6c8ca290717211f4e29460929bba8cb9"
SPRING = "CAB-203946be00d5f24b28079829844d81ec"
ENGINE = "CAB-7045c99615e466a3a6cd2ede34fcf05f"
WORLD = "BuildPlayer-Springfield"
CLIP_ID = -6228981631371845295
CLIP_SHA = "2aeaa81d337c0b3d9d28d7c7990558a4bdccd8ad5e295e7142912026c5a39899"
CONTROL = 8128061466599590128
BUNDLES = {
    "base": (64061143,"77a9289c3490000ae01ba021c74b5794588313956ece3207c8357bba4287dbbb", (BASE,)),
    "basecityofsun": (23483563,"d9a34e9faf13cd0437a2cc15ed2059811471d776758268144c3163413ce554cf", (CITY,)),
    "basespringfield": (26057679,"845f9c24cec418baaf1bfd71782285a9edefaa69d1cb1c3575d045fcc2500dec", (SPRING,)),
    "aldaengine": (1623429,"d5e0fe2374d0a1f0af018e82d8129021488df7b31419cccdd5086f3d6938a9d2", (ENGINE,)),
    "springfield": (13373790,"3b96e90072266f182c0fe4b362c81fec5d5f02091272939afe6686b8a98f7dc2",
                    (WORLD,WORLD+".sharedAssets")),
}
PROFILES = {
    "generic-man-a": dict(bundle="basecityofsun", member=CITY, root=-750620414108137809,
                          animator=-6605347065447170739, lod=None, shadow=2260851172674192347,
                          body=6078151150677369583, attachments=(7093301148379970586,-3599934489235736250),
                          vertices=3315,bones=26,morph=7,mat_ids=(-2243208199434059662,6713345880020016182),
                          clip=CLIP_ID, name="GenericMan_A_RIG"),
    "ruby-springfield": dict(bundle="springfield",member=WORLD, root=2401,animator=20905,
                            lod=([21364],[21365]),shadow=14111, body=21364,
                            attachments=(15583,15471,15494),vertices=7367,bones=25,morph=7,
                            mat_ids=(3635747343032837672,6713345880020016182),clip=CLIP_ID, name="Ruby_RIG"),
}


def require(condition, why):
    if not condition:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def signed(n):
    require(type(n) is int and -(1<<63)<=n<(1<<63) and n!=0, "unexpected signed PathID")
    return str(n)


def vec(x, fields):
    v=[getattr(x,k) for k in fields]
    require(all(math.isfinite(f) for f in v), "nonfinite source transform")
    return v


def raw_shape_prefix(data, vertex_count):
    """Read actual class-43 morph bytes and inverse binds independently from UnityPy.

    Supported scope: the verified Unity 2019.4.26f1 Mesh prefix only.
    Do not infer absent meshes or morph channels from convenient display names.
    """
    at=0

    def read(fmt):
        nonlocal at
        n=struct.calcsize(fmt)
        require(at+n<=len(data), "truncated mesh morph prefix")
        r=struct.unpack_from(fmt,data,at)
        at+=n
        return r

    def count(maximum):
        n,=read("<I")
        require(0 <= n <= maximum, "oversized mesh morph array")
        return n

    def string():
        nonlocal at
        n=count(512)
        require(at+n <= len(data) and (at+n+3)&~3 <= len(data), "truncated mesh string")
        val=data[at:at+n].decode("utf8")
        at=(at+n+3)&~3
        return val

    _=string()
    submeshes=count(128)
    at+=48*submeshes
    delta=[]
    for _ in range(count(150_000)):
        *f,v=read("<9fI")
        require(v<vertex_count and all(math.isfinite(n) for n in f), "invalid authored shape delta")
        delta.append([v,f[:3],f[3:6],f[6:9]])
    frames=[]
    for _ in range(count(512)):
        start,size,n,t=read("<II2B2x")
        require(start+size<=len(delta) and n in (0,1) and t in (0,1), "invalid shape subset/flags")
        rows=delta[start:start+size]
        require(len({r[0] for r in rows})==size, "duplicate vertex inside a morph frame")
        frames.append((bool(n),bool(t),rows,start,size))
    channels=[]
    for _ in range(count(128)):
        name=string()
        digest,first,num=read("<Iii")
        require(name and num>0 and 0<=first<=len(frames)-num,"invalid named morph channel")
        channels.append((name,digest,first,num))
    weights=[read("<f")[0] for _ in range(count(512))]
    require(len(frames)==len(weights) and all(math.isfinite(w) and w>0 for w in weights), "invalid morph frame weight")
    require(len({c[0] for c in channels}) == len(channels) == len({c[1] for c in channels}),
            "duplicate morph channel identity")
    out=[]; covered=[]; used=[]
    for name,digest,first,num in channels:
        selected=list(range(first,first+num))
        covered.extend(selected)
        w=[weights[i] for i in selected]
        require(all(w[i-1]<w[i] for i in range(1,len(w))),"nonmonotone morph weights")
        out.append(dict(name=name,hash=digest,frames=[
            dict(weight=weights[i],normal=frames[i][0],tangent=frames[i][1],deltas=frames[i][2])
            for i in selected]))
    for _,_,_,start,size in frames:
        used.extend(range(start,start+size))
    require(sorted(covered)==list(range(len(frames))) and sorted(used)==list(range(len(delta))),
            "extra or overlapping morph data")
    matrices=[]
    for _ in range(count(128)):
        values=read("<16f")
        require(all(math.isfinite(f) for f in values),"nonfinite inverse bind")
        matrices.append([[values[row*4+col] for col in range(4)] for row in range(4)])
    return out, matrices


class Catalog:
    def __init__(self, root, profile):
        import UnityPy
        from UnityPy.files import SerializedFile
        require(UnityPy.__version__=="1.25.4","UnityPy version must match the reviewed decoder")
        root=Path(root).resolve(strict=True)
        self.files={};self.bundles={};self.objects={};self.edges=[]
        for name in dict.fromkeys(("base","basespringfield","aldaengine",profile["bundle"])):
            size,want,ids=BUNDLES[name]
            path=root/(PREFIX+name)
            require(path.is_file() and path.resolve(strict=True)==path, "source file must be original and regular")
            with path.open("rb") as f: raw=f.read(size+1)
            require(len(raw)==size and sha(raw)==want,"source stack hash mismatch: "+name)
            e=UnityPy.load(raw)
            got={x.name:x for x in e.cabs.values() if isinstance(x,SerializedFile)}
            require(set(got)==set(ids) and all(x.unity_version=="2019.4.26f1" for x in got.values()),
                    "unexpected source member or version")
            self.files.update(got)
            self.bundles.update({i:(PREFIX+name,want) for i in ids})

    def select(self, name, pid, kind=None):
        return self.row(self.files[name],pid,kind)

    def row(self, serial, pid, cls=None):
        rid=signed(pid)
        require(self.files.get(serial.name) is serial,"unverified serialized member")
        r=serial.objects.get(pid)
        require(r is not None and r.path_id==int(rid) and (cls is None or r.type.name==cls),
                "typed serialized object missing")
        return r

    def key(self,r):
        return r.assets_file.name,r.path_id

    def get(self,r):
        k=self.key(r)
        if k not in self.objects: self.objects[k]=r.parse_as_object()
        return self.objects[k]

    def ref(self,r):
        name,identity=self.key(r)
        bundle,h=self.bundles[name]
        v=r.get_raw_data()
        require(len(v)==r.byte_size and 0<len(v)<=16<<20,"invalid raw object size")
        return dict(source=bundle,source_sha256=h,member=name,path_id=signed(identity),
                    type=r.type.name,sha256=sha(v),size=len(v))

    def ptr(self, origin, p, rel, cls=None, log=True):
        require(p.m_PathID!=0 and p.assetsfile is origin.assets_file, "null or foreign pointer")
        serial=origin.assets_file
        require(0<=p.m_FileID<=len(serial.externals),"invalid external file ID")
        exact_external=None
        if p.m_FileID!=0:
            x=serial.externals[p.m_FileID-1]
            require(x.guid==bytes(16) and x.type==0,"unproved external pointer GUID")
            allowed={f"archive:/{k}/{k}":k for k in self.files}
            if WORLD+".sharedAssets" in self.files:
                allowed[f"archive:/{WORLD}/{WORLD}.sharedAssets"]=WORLD+".sharedAssets"
            require(x.path in allowed,"unproved archive target")
            exact_external=x.path; serial=self.files[allowed[x.path]]
        target=self.row(serial,p.m_PathID,cls)
        if log:
            self.edges.append(dict(owner=signed(origin.path_id),owner_member=origin.assets_file.name,
                                    target=signed(target.path_id),target_member=serial.name,
                                    file_id=p.m_FileID,archive=exact_external,relation=rel))
        return target


def proof(source, selection):
    profile=PROFILES[selection]
    cat=Catalog(source,profile)
    ref,get,ptr=cat.ref,cat.get,cat.ptr
    root=cat.select(profile["member"],profile["root"],"GameObject")
    go=get(root)
    require(go.m_Name==profile["name"],"named object is not the pinned character")
    nodes={}; rend={}; anim={}; groups={}; filters={}; paths=defaultdict(list)
    def components(r):
        return [ptr(r,c.component,"m_Component",log=False) for c in get(r).m_Component]
    tr,=[r for r in components(root) if r.type.name=="Transform"]
    chain=[]
    cur=tr
    ancestor_active=True
    past={cur.path_id}
    while get(cur).m_Father:
        dad=ptr(cur,get(cur).m_Father,"m_Father","Transform")
        require(len(chain)<32 and dad.path_id not in past,"invalid scene ancestor chain")
        owner=ptr(dad,get(dad).m_GameObject,"m_GameObject","GameObject")
        g=get(owner)
        chain.append(dict(transform=ref(dad),owner=ref(owner),name=g.m_Name,
                          transform_values=pack_transform(get(dad)),active_self=g.m_IsActive))
        ancestor_active &= bool(g.m_IsActive)
        past.add(dad.path_id)
        cur=dad
    require(ancestor_active,"inactive scene ancestor")

    def walk(r,parent,path,active):
        i=r.path_id
        t=get(r)
        require(i not in nodes and len(nodes)<256 and
                (parent is None or ptr(r,t.m_Father,"m_Father","Transform").path_id==parent),
                "cycle or parent mismatch")
        g=ptr(r,t.m_GameObject,"m_GameObject","GameObject")
        obj=get(g)
        require(parent is not None or g==root,"wrong root owner")
        name=obj.m_Name
        addr=(path+"/"+name if path else name) if parent is not None else ""
        now = active and obj.m_IsActive
        vals=pack_transform(t)
        parts=components(g)
        nodes[i]=dict(transform=ref(r),owner=ref(g),name=name,parent=signed(parent) if parent else None,
                      path=addr,active=bool(now),active_self=bool(obj.m_IsActive),transform_values=vals,
                      non_geometry_components=[ref(c) for c in parts if c.type.name not in
                      ("Transform","Animator","Animation","LODGroup","MeshFilter","MeshRenderer","SkinnedMeshRenderer")])
        paths[zlib.crc32(addr.encode("utf8"))].append(i)
        for c in parts:
            name=c.type.name
            if name in ("MeshRenderer","SkinnedMeshRenderer"): rend[c.path_id]=c,i
            if name in ("Animator","Animation"): anim[c.path_id]=c,i
            if name=="LODGroup": groups[c.path_id]=c,i
            if name=="MeshFilter":
                require(i not in filters,"duplicate MeshFilter")
                filters[i]=c
        for p in t.m_Children: walk(ptr(r,p,"m_Children","Transform"),i,addr,now)
    walk(tr,None,"",ancestor_active)
    require(len(anim)>0,"no serialized Animator")
    r,n=anim.pop(profile["animator"])
    a=get(r)
    require(n==tr.path_id and a.m_Enabled and ptr(r,a.m_GameObject,"m_GameObject","GameObject")==root
            and a.m_HasTransformHierarchy,"wrong root Animator")
    ctrl=ptr(r,a.m_Controller,"m_Controller","AnimatorController")
    require(ctrl.path_id==CONTROL and ctrl.assets_file.name==BASE,"controller binding mismatch")
    clip_ptr,=[p for p in get(ctrl).m_AnimationClips if p.m_FileID==0 and p.m_PathID==profile["clip"]]
    cr=ptr(ctrl,clip_ptr,"m_AnimationClips","AnimationClip")
    require(ref(cr)["sha256"]==CLIP_SHA,"selected clip is not the pinned exact take")
    clip=get(cr)
    st=clip.m_MuscleClip
    data=st.m_Clip.data
    require(clip.m_SampleRate==30 and st.m_StartTime==0. and st.m_StopTime==1.3666667938232422
            and not st.m_LoopTime and not st.m_LoopBlend and not clip.m_Events
            and not clip.m_HasGenericRootTransform and not clip.m_HasMotionFloatCurves
            and data.m_StreamedClip.curveCount==71 and data.m_DenseClip.m_CurveCount==0
            and len(data.m_ConstantClip.data)==223,"unreviewed source animation form")
    b=[]
    for g in clip.m_ClipBindingConstant.genericBindings:
        targets=paths[g.path&0xffffffff]
        require(g.path!=0 and g.typeID==4 and g.customType==0 and g.attribute in (1,2,3) and not g.isPPtrCurve
                and not g.isIntCurve and not g.script and len(targets)==1, "ambiguous/unsupported Action binding")
        b.append((targets[0],g.attribute))
    require(len(b)==len(set(b))==88 and sum(4 if k==2 else 3 for i,k in b)==294,"incomplete Action basis")
    bound={i for i,_ in b}
    extras=[]
    for _,(rr,node) in anim.items():
        other=get(rr)
        require(not any(x["parent"]==signed(node) for x in nodes.values()) and node not in bound,
                "other Animator can affect the exact authored Transform scope")
        cid=ptr(rr,other.m_Controller,"m_Controller","AnimatorController") if other.m_Controller else None
        extras.append(dict(source=ref(rr),node=signed(node),enabled=bool(other.m_Enabled),
                           controller=ref(cid) if cid else None,child_count=0))

    levels=[]
    gref=None
    if profile["lod"] is None:
        require(not groups,"unexpected source LOD group")
    else:
        rgroup,gnode=next(iter(groups.values()))
        require(len(groups)==1 and gnode==tr.path_id and get(rgroup).m_Enabled,"wrong LOD owner")
        levels=[[ptr(rgroup,x.renderer,"LOD").path_id for x in lev.renderers]for lev in get(rgroup).m_LODs]
        require(levels==list(profile["lod"]),"wrong LOD authored slots")
        gref=ref(rgroup)
    distinct=set(); rows=[]; omissions=[]
    keep={profile["body"],*profile["attachments"]}
    lower={i for level in levels[1:] for i in level}
    require(set(rend)==keep|lower|{profile["shadow"]},"unexpected renderer or omitted material-bearing object")
    for i,(rr,node) in rend.items():
        o=get(rr)
        skin=rr.type.name=="SkinnedMeshRenderer"
        pr=rr if skin else filters[node]
        mesh=ptr(pr,get(pr).m_Mesh,"m_Mesh","Mesh")
        mo=get(mesh)
        mats=[]; symbols=[]
        for j,p in enumerate(o.m_Materials):
            mr=ptr(rr,p,f"m_Materials[{j}]","Material")
            mat=get(mr)
            sh=ptr(mr,mat.m_Shader,"m_Shader","Shader")
            ss=get(sh)
            mats.append(ref(mr))
            symbols.append(dict(material=mat.m_Name,shader=ss.m_Name or ss.m_ParsedForm.m_Name,source=ref(sh)))
        row=dict(renderer=ref(rr),mesh=ref(mesh),node=signed(node),material_slots=mats,shaders=symbols,
                 enabled=bool(o.m_Enabled),active_in_source=bool(nodes[node]["active"]),
                 vertex_count=mo.m_VertexData.m_VertexCount,
                 submesh_triangles=[a.indexCount//3 for a in mo.m_SubMeshes])
        require(len(mo.m_SubMeshes)==len(mats)==1
                and all(a.topology==0 and a.indexCount>0 and a.indexCount%3==0 for a in mo.m_SubMeshes),
                "rendered face slots not exact")
        if i not in keep:
            require(i in lower or (symbols[0]["material"]=="shadow 1" and nodes[node]["name"]=="ShadowPlane"
                                   and not any(x["parent"]==signed(node) for x in nodes.values())),
                    "unproved renderer omission")
            row["excluded_scope"]="LOD1_VARIANT" if i in lower else "AO_SHADOW_LEAF"
            omissions.append(row)
            continue
        require(row["enabled"] and row["active_in_source"] and o.m_CastShadows!=3
                and not o.m_StaticBatchInfo.subMeshCount and not o.m_StaticBatchRoot,
                "selected renderer not normally active in source")
        distinct.add(int(mats[0]["path_id"]))
        if skin:
            require(i==profile["body"],"unexpected extra skinned renderer")
            row["skin"]=read_skin(cat,rr,o,mesh,mo,bound,nodes,profile)
        else:
            require(not mo.m_BindPose and not mo.m_BoneNameHashes and not o.m_AdditionalVertexStreams,
                    "attachment is not an exact rigid mesh")
            parent=int(nodes[node]["parent"])
            require(parent in bound,"rigid attachment does not follow one verified animated joint")
            row["follows_animated"]=signed(parent)
        rows.append(row)
    require(distinct==set(profile["mat_ids"]), "not exactly two authored visible material identities")
    return dict(schema="gdatb.next-character-source.v1",mode="SERIALIZED_SCENE_ONLY" if chain else "PREFAB_ONLY",
                model=ref(root),root_transform=ref(tr),candidate=selection,parent_chain=chain,
                nodes={signed(k):v for k,v in nodes.items()},renderers=rows,lod_group=gref,
                lod_levels=[[signed(x)for x in level] for level in levels],omitted=omissions,
                action=dict(animator=ref(r),animator_apply_root_motion=bool(a.m_ApplyRootMotion),controller=ref(ctrl),
                            avatar=ref(ptr(r,a.m_Avatar,"m_Avatar","Avatar")),clip=ref(cr),
                            clip_name=clip.m_Name,stop=st.m_StopTime,sample_rate=clip.m_SampleRate,
                            source_tracks=[[signed(k),j]for k,j in b], other_animators=extras),
                pointer_edges=cat.edges,ready=False,runtime_verified=False)


def pack_transform(v):
    return dict(position=vec(v.m_LocalPosition,"xyz"), rotation=vec(v.m_LocalRotation,"xyzw"),
                scale=vec(v.m_LocalScale,"xyz"))


def bind_similarity(b):
    """Report a positive scale, not a modified inverse bind matrix."""
    require(b[3]==[0,0,0,1],"nonaffine source bind")
    factor=math.sqrt(sum(r[0]*r[0] for r in b[:3]))
    require(math.isfinite(factor) and factor>1e-8,"singular source bind")
    u=[[v/factor for v in r[:3]]for r in b[:3]]
    dot=max(abs(sum(a*c for a,c in zip(r,s))-int(i==j))for i,r in enumerate(u)for j,s in enumerate(u))
    det=sum(u[0][i]*(u[1][(i+1)%3]*u[2][(i+2)%3]-u[1][(i+2)%3]*u[2][(i+1)%3])for i in range(3))
    residual=max(dot,abs(det-1))
    require(residual<2e-5,"unsupported shear, anisotropy, or reflection in source bind")
    return factor,residual


def read_skin(cat,renderer,ro,mesh,m,bound,nodes,profile):
    from UnityPy.helpers.MeshHelper import MeshHandler
    v=m.m_VertexData
    n=v.m_VertexCount
    layout=[(i,c.stream,c.offset,c.format,c.dimension) for i,c in enumerate(v.m_Channels) if c.dimension]
    require(n==profile["vertices"] and layout==[
        (0,0,0,0,3),(1,0,12,0,3),(4,1,0,0,2),(5,1,8,0,2),(6,1,16,0,2),(12,2,0,0,4),(13,2,16,10,4)
    ] and not m.m_StreamData.path and not m.m_StreamData.size and not m.m_VariableBoneCountWeights.m_Data
            and not m.m_MeshCompression and not m.m_Skin and m.m_CompressedMesh.m_Weights.m_NumItems==0
            and m.m_CompressedMesh.m_BoneIndices.m_NumItems==0,"unsupported source skin stream format")
    n_align=lambda k:(k+15)&~15
    at=n_align(24*n)*2
    raw=bytes(v.m_DataSize)
    require(len(raw)==at+n_align(32*n),"incomplete vertex payload")
    body=raw[at:at+32*n]
    bones=[cat.ptr(renderer,p,"m_Bones","Transform").path_id for p in ro.m_Bones]
    root_bone=cat.ptr(renderer,ro.m_RootBone,"m_RootBone","Transform").path_id
    declare=profile["bones"]
    require(len(bones)==len(set(bones))==len(m.m_BindPose)==len(m.m_BoneNameHashes)==declare
            and root_bone in nodes and set(bones)<=bound,"source weights do not have exact joint and Action targets")
    influences=[]
    for *f,i,j,k,l in struct.iter_unpack("<4f4I",body):
        require(all(math.isfinite(x) and 0.<=x<=1. for x in f) and abs(sum(f)-1.)<=3e-7,
                "unverified source skin weights")
        row=[[t,w] for t,w in zip((i,j,k,l),f,strict=True)if w]
        kept={t for t,w in row}
        require(all(t<declare for t in kept) and len(kept)==len(row),"invalid positive skin joint index")
        influences.append(row)
    h=MeshHandler(m,mesh.assets_file.version);h.process()
    check=[[ [j,w]for j,w in zip(ii,ww,strict=True)if w ]
           for ii,ww in zip(h.m_BoneIndices,h.m_BoneWeights,strict=True)]
    require(influences==check,"independent vertex skin decoders disagree")
    morph,bind=raw_shape_prefix(mesh.get_raw_data(),n)
    matrix_ref=[[[getattr(r,f"e{i}{j}") for j in range(4)] for i in range(4)]for r in m.m_BindPose]
    require(bind==matrix_ref,"raw inverse bind row-major layout does not match parsed source")
    facts=[bind_similarity(x)for x in bind]
    used=Counter(j for v in influences for j,w in v if w>0)
    scaled=[dict(index=i,path_id=signed(bones[i]),positive_uses=used[i],factor=factor,residual=err)
            for i,(factor,err)in enumerate(facts)if abs(factor-1.)>2e-5]
    if scaled:
        require(profile["name"]=="GenericMan_A_RIG" and len(scaled)==1
                and scaled[0]["path_id"]=="4774432478437602683" and scaled[0]["positive_uses"]==0,
                "unexpected scaled deform joint; no approximation")
    check_morph=[]
    for c in m.m_Shapes.channels:
        frames=[]
        for q in range(c.frameIndex,c.frameIndex+c.frameCount):
            f=m.m_Shapes.shapes[q]
            dd=[[v.index,vec(v.vertex,"xyz"),vec(v.normal,"xyz"),vec(v.tangent,"xyz")]
                for v in m.m_Shapes.vertices[f.firstVertex:f.firstVertex+f.vertexCount]]
            frames.append(dict(deltas=dd,normal=f.hasNormals,tangent=f.hasTangents,weight=m.m_Shapes.fullWeights[q]))
        check_morph.append(dict(name=c.name,hash=c.nameHash&0xffffffff,frames=frames))
    require(morph==check_morph and len(morph)==profile["morph"],"independent source morph readers disagree")
    rest=ro.m_BlendShapeWeights
    require((rest==[] or len(rest)==len(morph)) and all(math.isfinite(x) for x in rest),
            "unresolved authored initial morph weights")
    return dict(root_bone=signed(root_bone),ordered_joints=list(map(signed,bones)),inverse_bind=bind,
                positive_weights=influences,weight_stream_sha256=sha(body),max_positive_similarity_residual=max(err for _,err in facts),scaled_bind_markers=scaled,
                influence_counts=dict(sorted(Counter(map(len,influences)).items())),
                source_morph_shapes=morph,serialized_morph_weights=rest)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("candidate",choices=PROFILES)
    a=p.parse_args()
    try:print(json.dumps(proof(a.source,a.candidate),separators=(",",":"),allow_nan=False))
    except (ValueError, OSError, ImportError, TypeError, AttributeError, KeyError, struct.error) as e:
        p.error(str(e))


if __name__=="__main__":
    main()
