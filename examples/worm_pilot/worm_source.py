"""Stage one exact CityOfSun authored Worm prefab and local source locomotion.

The source graph, direct material already bound to the renderer, and existing
reviewed surface recipe must agree. Neither archived Blend nor material donor
is an input. No controller state, gameplay scripts, root motion or loop claim.
"""
from bisect import bisect_right
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
from pathlib import Path
import json
import math
import struct
from zlib import crc32

A = "mognol/StreamingAssets/Standalone/Bundles/"
BUNDLES = {
    "base": "77a9289c3490000ae01ba021c74b5794588313956ece3207c8357bba4287dbbb",
    "basecityofsun": "d9a34e9faf13cd0437a2cc15ed2059811471d776758268144c3163413ce554cf",
    "basespringfield": "845f9c24cec418baaf1bfd71782285a9edefaa69d1cb1c3575d045fcc2500dec",
    "aldaengine": "d5e0fe2374d0a1f0af018e82d8129021488df7b31419cccdd5086f3d6938a9d2",
    "nonsceneenemiescityofsun": "af2d65c7e875ca7c3beac3522cf3b614ac30993169b0dc49d0621f961a4b8bc8",
}
SERIAL = {
    "base": "CAB-402b8a2afe05cda8cb99607455efc87b",
    "basecityofsun": "CAB-6c8ca290717211f4e29460929bba8cb9",
    "basespringfield": "CAB-203946be00d5f24b28079829844d81ec",
    "aldaengine": "CAB-7045c99615e466a3a6cd2ede34fcf05f",
    "nonsceneenemiescityofsun": "CAB-6e775b8e51749402fec05c7c80d7493b",
}
PREFAB = "nonsceneenemiescityofsun"
ASSET = "5fb3ed7c27d52be52fb38682"
ROOT_TR = "5df1f26c33d9aabc3faae56a"
RIG_TR = "80149ce4eeee06d11825c56c"
CLIP = "53bed5bb94b1fc9bc3324898"
RENDERER = "8a9a9e147f5e2d32ac0f9a88"
SHADOW = "b38e03e498d8f4b195aecf23"
MESH = "174727af76a00eb6ee0e61b6"
MAT = "75d1ddc369f2e946e133bd76"
SOURCE_PATH = "assets/bundles/enemiesbundle/percity/enemies/moving/basiccrawling/e-zombieworm.prefab"
LEGACY_DIGEST = "7d87834c1bb23e865855dab3e5ebf377662de51e84d62b815497ee1603ff1ce5"
FILENAME = "Worm-CityOfSun-Source-Walk.blend"
DATA_FILES = ("spec.json", "action-oracle.json", "source-evidence.json", "native-rig.json")
FPS, LENGTH = 30, 0.5
ATTRS = {1: ("location", 3), 2: ("rotation_quaternion", 4), 3: ("scale", 3)}
SENTINEL = -3.4028234663852886e38

PINS = {
    # name: (bundle, signed PathID, class, stable ID, raw serialized SHA-256).
    "prefab": (PREFAB,-8860596164607388248,"GameObject",ASSET,"71178db688709229a54c44c3bf42f5b0ab3cb57b29b24ea29fa02804edd1daeb"),
    "prefab_transform": (PREFAB,-1821691796792568600,"Transform",ROOT_TR,"b9917d893b83334139e5335d0d1756d60fa4ce3b5f840a38572cb23f18bc1f9c"),
    "animator_owner": (PREFAB,2927813998398692232,"GameObject","7681906519a2b5001d6448f4","c239bc4910f2d2371a61eef3eea2af6710848c763bf08e4a966ce5bf837ca314"),
    "animator_transform": (PREFAB,2928147647592854876,"Transform",RIG_TR,"0fc243546591abf1adb290e52103c00c2bd4119309176b8a062a5ce2555374e4"),
    "animator": (PREFAB,-3924447513013784342,"Animator","635455006d4e629512608b7c","aff9ce7530258be64086c057662f619042ef5f21bd6b74adbeedbba5920837ff"),
    "avatar": ("basecityofsun",-4560228223149875950,"Avatar","74726b88c278ac112c2d6845","ff8afa9bbf13cd0ee8516353c99a065d52d48846b3081af1e81f88725262b36b"),
    "override": (PREFAB,1122595767215881923,"AnimatorOverrideController","da7129e6d66d9336259b7301","5a1b160d82c527de937fe4bb1204374a8af0a63c8949fd571b4680402b6d4ff4"),
    "controller": (PREFAB,-3438085922032227908,"AnimatorController","f4704ad44d40d6471932fb4d","7f9ef15a60fe88ecbf780ecff546f484613aa18633b35ecaf2845a6452e30e32"),
    "clip": (PREFAB,-2080061739177405686,"AnimationClip",CLIP,"09283955014d663e57c8ad175f483bf7aac73fbeed123216fdf2d62a6534e605"),
    "renderer": (PREFAB,3697294442300071851,"SkinnedMeshRenderer",RENDERER,"05832bdd9df7d46d1cbaa677fa7ec5253b5a85790243fae0ce10943bb7a95e55"),
    "mesh": ("basecityofsun",-4215437478270852668,"Mesh",MESH,"4a9e51cb73eb63b3191e2a1ab94946ae14990346c687e18e2923eb601bdb4dee"),
    "material": ("basespringfield",5533978163424259440,"Material",MAT,"fc846671a6c93cd8492a1dd829f27bfbe171c612bf3bebd14e0627e93df500cf"),
    "shader": ("aldaengine",-939487836902917091,"Shader","92bbc8aafd57d0e255f6288d","91a04edceab258590cec963cb8e0c53e0ce81a46fc021a97749d3f2d4af1dabe"),
    "decorative": (PREFAB,7896009119681635014,"MeshRenderer",SHADOW,"d6a5c2aef5c5dc0ad70952eeb0115b8797b1d6a60a446bdfb4972a880a78765d"),
    "shadow_material": ("base",-2435722053037345947,"Material","fc98dc0f718f320fa34a5e9f","f49689c1fc4e22c21c15af74e5237ac6ccca239702f42793a54919d17240e3cc"),
    "shadow_shader": ("aldaengine",-3619652885227877224,"Shader","b99b946c60fe2a3692f192b0","12edb09996745bd035e53428178ea883f1cc7eed6bb94b4f128a9085a6ea2c65"),
}
CONTROL_LINKS = (
    ("d681ce490e6d388d5a1f7614","1d3ded8d7ff07542b7db34e6"),
    ("df7c9def7798e3d116ea5c04",CLIP),
    ("df7c9def7798e3d116ea5c04",CLIP),
    ("8663aff36ec54d064e759a6f","b325434f1187f7af8d000b1d"),
)


def require(ok, why):
    if not ok:
        raise ValueError("Worm source gate: " + why)


def hash_file(path):
    require(path.is_file() and path.resolve(strict=True) == path, "invalid source file type")
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def fingerprint(g, r):
    return g.reference(r) | {"sha256": sha256(r.get_raw_data()).hexdigest()}


def verify_bundles(root):
    for b, want in BUNDLES.items():
        require(hash_file(root/(A+b)) == want, "bundle digest: " + b)


def read_scope(root):
    import UnityPy
    from gametoblend.unity import UnityGraph
    require(UnityPy.__version__ == "1.25.4", "wrong approved UnityPy decoder")
    verify_bundles(root)
    g = UnityGraph(root, [A+b for b in BUNDLES])
    require(not g.errors, "source bundle intake")
    r = {}
    for key, (b, pid, kind, asset, checksum) in PINS.items():
        serial, = [s for s in g.sources if g.sources[s] == (A+b, SERIAL[b])]
        row = serial.objects[pid]
        d = fingerprint(g, row)
        require((d["class"],d["id"],d["sha256"]) == (kind,asset,checksum), "raw source pin: "+key)
        r[key] = row
    require(sorted(g.containers[ASSET]) == [SOURCE_PATH], "not exact source prefab container")
    return g, r


def gate_controller(actual, expected, clip):
    require(tuple(actual) == tuple(expected), "controller ordering or effective override differs")
    hits = [i for i, (_, selected) in enumerate(actual) if selected == clip]
    require(hits == [1,2], "two exact controller refs must resolve to one selected source clip")
    return hits


def track_shape(bindings):
    shape = []
    for b in bindings:
        require(b.typeID == 4 and b.path and b.attribute in ATTRS
                and b.customType == 0 and not (b.script or b.isIntCurve or b.isPPtrCurve),
                "unknown, opaque or root Transform binding")
        shape.append((b.path & 0xffffffff,b.attribute))
    require(len(shape)==len(set(shape))==33 and len({x for x,_ in shape})==11
            and all({p for h,p in shape if h==k}=={1,2,3} for k,_ in shape),
            "expected exactly 11 complete local TRS owners")


def decode_source_clip(clip):
    m=clip.m_MuscleClip
    require(clip.m_Name == "Worm_walk" and clip.m_SampleRate == FPS
            and m.m_StartTime == 0. and m.m_StopTime == LENGTH and clip.m_MuscleClipSize
            and not clip.m_Legacy and not clip.m_HasGenericRootTransform
            and not clip.m_HasMotionFloatCurves and not clip.m_Events
            and m.m_LoopTime and not (m.m_LoopBlend or m.m_Mirror or m.m_CycleOffset),
            "source clip header or unsupported runtime channels")
    p = m.m_Clip.data
    can = list(p.m_ConstantClip.data)
    stream = p.m_StreamedClip
    raw_bindings = list(clip.m_ClipBindingConstant.genericBindings)
    require(stream.curveCount==70 and not getattr(stream,"discreteCurveCount",0)
            and p.m_DenseClip.m_CurveCount==0 and len(can)==47 and len(raw_bindings)==40,
            "wrong native stream dimensions")
    local, opaque = raw_bindings[:33], raw_bindings[33:]
    track_shape(local)
    for i,b in enumerate(opaque):
        require((b.typeID,b.path,b.attribute,b.customType) == (95,0,7+i,8)
                and not (b.script or b.isIntCurve or b.isPPtrCurve)
                and can[40+i] == float(i==6), "opaque class95 constants differ")
    require(all(map(math.isfinite, can)), "nonfinite source constants")
    # Independent of the worker's Bezier reconstruction. The sentinel establishes
    # each channel, and the raw polynomial coefficients drive every actual time.
    data = struct.pack(f"<{len(stream.data)}I", *stream.data)
    terms = [[] for _ in range(70)]
    initial = set()
    previous, cursor = -math.inf,0
    while cursor < len(data):
        require(len(data)-cursor >= 8, "truncated native stream frame")
        t, n = struct.unpack_from("<fi",data,cursor)
        cursor += 8
        require(t > previous and 0 <= n <= 70 and cursor+20*n <= len(data),
                "invalid native stream frame")
        require(t == SENTINEL or 0. <= t <= LENGTH
                or (t == math.inf and n == 0 and cursor == len(data)), "unexpected native times")
        previous = t
        seen = set()
        for _ in range(n):
            channel,a,b,c,v = struct.unpack_from("<i4f",data,cursor)
            cursor += 20
            require(0 <= channel < 70 and channel not in seen and all(map(math.isfinite,(a,b,c,v))),
                    "invalid native streamed coefficient")
            seen.add(channel)
            if t == SENTINEL:
                initial.add(channel)
            else:
                terms[channel].append((t,a,b,c,v))
    require(previous == math.inf and len(initial) == 70 and all(len(t)==16 and t[0][0]==0.
            and t[-1][0]==LENGTH for t in terms), "wrong native endpoints or sample count")
    return local, terms, can[:40]


def source_nodes(g, root):
    nodes, readers = {}, {}
    def walk(tr,parent,prefix,parent_active):
        uid=g.identity(tr)
        require(uid not in nodes and len(nodes)<20,"invalid exact hierarchy size")
        x=g.get(tr)
        owner=g.resolve(x.m_GameObject,"GameObject",origin=tr)
        go=g.get(owner)
        objects = [g.resolve(c.component,origin=owner) for c in go.m_Component]
        require([r for r in objects if r.type.name=="Transform"]==[tr],
                "GameObject and Transform ownership differs")
        require(bool(go.m_Name) and "/" not in go.m_Name,"ambiguous source transform path")
        path=go.m_Name if not prefix else prefix+"/"+go.m_Name
        active=bool(go.m_IsActive) and parent_active
        row=dict(id=uid, parent=parent, name=go.m_Name, path=path,
                 active=active, active_self=bool(go.m_IsActive), game_object=g.identity(owner))
        for prop,kind,value in (("position","xyz",x.m_LocalPosition),("rotation","xyzw",x.m_LocalRotation),
                                ("scale","xyz",x.m_LocalScale)):
            row[prop]=[getattr(value,k) for k in kind]
            require(all(map(math.isfinite,row[prop])), "nonfinite source transform")
        nodes[uid],readers[uid]=row,tr
        for ptr in x.m_Children:
            child=g.resolve(ptr,"Transform",origin=tr)
            require(g.resolve(g.get(child).m_Father,"Transform",origin=child) is tr,
                    "nonreciprocal transform ancestry")
            walk(child,uid,path,active)
    require(not g.get(root).m_Father, "unexpected scene or prefab parent")
    walk(root,None,"",True)
    require(len(nodes)==20 and all(n["active"] for n in nodes.values()), "different original hierarchy")
    return nodes,readers


def action_witness(scope):
    g, r = scope
    raw=g.get(r["animator"])
    nodes, _=source_nodes(g,r["prefab_transform"])
    require(nodes[ROOT_TR]["game_object"]==ASSET and nodes[RIG_TR]["parent"]==ROOT_TR
            and nodes[RIG_TR]["game_object"]==g.identity(r["animator_owner"]),
            "wrong exact nested animator transform")
    for value, k, kind, origin in ((raw.m_GameObject,"animator_owner","GameObject",r["animator"]),
            (raw.m_Controller,"override","AnimatorOverrideController",r["animator"]),
            (raw.m_Avatar,"avatar","Avatar",r["animator"]),
            (g.get(r["override"]).m_Controller,"controller","AnimatorController",r["override"])):
        require(g.resolve(value,kind,origin=origin) is r[k], "typed animator edge differs: "+k)
    require(raw.m_Enabled==1 and raw.m_HasTransformHierarchy is True and raw.m_ApplyRootMotion is False,
            "wrong authored Animator flags")
    override={}
    for v in g.get(r["override"]).m_Clips:
        start=g.resolve(v.m_OriginalClip,"AnimationClip",origin=r["override"])
        selected=g.resolve(v.m_OverrideClip,"AnimationClip",origin=r["override"])
        key=g.identity(start)
        require(key not in override,"multiple overrides for an original clip")
        override[key]=g.identity(selected)
    require(len(override)==3 and override==dict(CONTROL_LINKS),"unexpected controller override set")
    originals = [g.identity(g.resolve(p,"AnimationClip",origin=r["controller"]))
                 for p in g.get(r["controller"]).m_AnimationClips]
    table=tuple((h,override.get(h,h)) for h in originals)
    selection=gate_controller(table,CONTROL_LINKS,CLIP)
    raw_clip=g.get(r["clip"])
    local, streams, fixed=decode_source_clip(raw_clip)
    tree=defaultdict(list)
    root_path=nodes[RIG_TR]["path"]+"/"
    for k,row in nodes.items():
        if row["path"].startswith(root_path):
            path=row["path"][len(root_path):]
            tree[crc32(path.encode("utf8"))].append((k,path))
    bindings, off=[],0
    for b in local:
        hits=tree[b.path & 0xffffffff]
        require(len(hits)==1,"ambiguous or missing CRC32 path")
        uid,path=hits[0]
        prop,width=ATTRS[b.attribute]
        bindings.append(dict(node=uid,source_path=path,path=prop,width=width,offset=off))
        off+=width
    require(off==110 and len({b["node"] for b in bindings})==11,"source TRS width")
    times = [i/60 for i in range(31)]
    rows=[]
    for t in times:
        vals=[]
        for s in streams:
            j=bisect_right(s,t,key=lambda row:row[0])-1
            u,a,b,c,v=s[j]
            delta=0. if j==len(s)-1 else t-u
            vals.append(((a*delta+b)*delta+c)*delta+v)
        rows.append(vals+fixed)
    evidence = {k:fingerprint(g,r[k]) for k in ("prefab","prefab_transform","animator",
                 "animator_transform","avatar","override","controller","clip")}
    m=raw_clip.m_MuscleClip
    evidence |= dict(source_apply_root_motion=False,source_loop_time=bool(m.m_LoopTime),
        source_loop_blend=bool(m.m_LoopBlend),source_loop_blend_subflags=dict(
        orientation=bool(m.m_LoopBlendOrientation),height=bool(m.m_LoopBlendPositionY),
        xz=bool(m.m_LoopBlendPositionXZ)),
        selected_controller_positions=selection,streamed_channels=70,constant_transform_channels=40,
        omitted_opaque_channels=7,opaque_kind="constant raw Class95, no Blender semantics asserted")
    oracle=dict(schema="gdatb.worm.native-action.v1",asset_id=ASSET,root_id=RIG_TR,
        clip_id=CLIP,clip_sha256=PINS["clip"][-1],clip_name="Worm_walk",
        sample_rate=FPS,duration=LENGTH,times=times,rows=rows,bindings=bindings,
        runtime_verified=False,stock_gameplay_verified=False)
    return evidence,bindings,oracle


def native_rig(scope, binding_ids):
    g,r=scope
    nodes,_=source_nodes(g,r["prefab_transform"])
    source=g.get(r["renderer"])
    owner=g.resolve(source.m_GameObject,"GameObject",origin=r["renderer"])
    direct,gid=g.get(owner),g.identity(owner)
    owner_uids=[k for k,v in nodes.items() if v["game_object"]==gid]
    require(len(owner_uids)==1 and nodes[owner_uids[0]]["active"] and source.m_Enabled
            and len(source.m_Materials)==1 and not source.m_BlendShapeWeights
            and any(g.resolve(c.component,origin=owner) is r["renderer"] for c in direct.m_Component)
            and g.resolve(source.m_Mesh,"Mesh",origin=r["renderer"]) is r["mesh"]
            and g.resolve(source.m_Materials[0],"Material",origin=r["renderer"]) is r["material"]
            and g.resolve(g.get(r["material"]).m_Shader,"Shader",origin=r["material"]) is r["shader"],
            "renderer, mesh, direct material or exact shader reference changed")
    bones=[g.identity(g.resolve(p,"Transform",origin=r["renderer"])) for p in source.m_Bones]
    mesh=g.get(r["mesh"])
    require(len(bones)==len(set(bones))==len(mesh.m_BindPose)==10
            and set(bones) <= binding_ids, "not all original weighted Transform owners are bound")
    d=mesh.m_VertexData
    n=d.m_VertexCount
    channels=[(i,x.format,x.dimension,x.offset,x.stream) for i,x in enumerate(d.m_Channels) if x.dimension]
    want=[(0,0,3,0,0),(1,0,3,12,0),(4,0,2,0,1),(5,0,2,8,1),(6,0,2,16,1),
          (12,0,4,0,2),(13,10,4,16,2)]
    require(channels==want and n==4217 and len(d.m_DataSize)==337376 and not mesh.m_StreamData.path
            and mesh.m_IndexFormat==0 and len(mesh.m_IndexBuffer)==23388 and len(mesh.m_SubMeshes)==1
            and not mesh.m_Shapes.channels and r["mesh"].assets_file.header.endian=="<",
            "native mesh storage changed")
    sub=mesh.m_SubMeshes[0]
    require((sub.firstByte,sub.indexCount,sub.topology,sub.baseVertex)==(0,11694,0,0),
            "wrong mesh topology source")
    data=d.m_DataSize
    start=[0,101216,202432]
    stride=[24,24,32]
    values={i:[list(struct.unpack_from(f"<{width}"+("f" if f==0 else "I"),data,start[s]+j*stride[s]+o))
               for j in range(n)] for i,f,width,o,s in channels}
    require(all(math.isfinite(v) for i in (0,1,4,5,6,12) for row in values[i] for v in row),
            "nonfinite native geometry or skin")
    faces=[list(t) for t in struct.iter_unpack("<3H",bytes(mesh.m_IndexBuffer))]
    require(len(faces)==3898 and all(len(set(t))==3 and 0 <= min(t) <= max(t) < n for t in faces),
            "invalid native face indices")
    weights=[]
    for inds,val in zip(values[13],values[12],strict=True):
        row=[[b,w] for b,w in zip(inds,val,strict=True) if w>0.]
        require(all(w>=0. for w in val) and abs(sum(val)-1.)<1e-6
                and len({b for b,_ in row})==len(row) and all(0<=b<10 for b,_ in row),
                "native per-vertex weights do not close")
        weights.append(row)
    inverse=[[[getattr(m,f"e{x}{y}") for y in range(4)] for x in range(4)] for m in mesh.m_BindPose]
    return dict(schema="gdatb.worm.native-rig.v1",asset_id=ASSET,nodes=nodes,
                renderer=dict(id=RENDERER,node=owner_uids[0],mesh_id=MESH,material_id=MAT,
                              vertices=values[0],normals=values[1],faces=faces,
                              uvs={f"UV{i-4}":values[i] for i in (4,5,6)},
                              skin=dict(bones=bones,inverse_bind=inverse,weights=weights)))


def source_stage(root, stage, scope=None, *, write_files=True):
    from gametoblend.unity import Package, UnityCache
    from gametoblend import reviewed_worm
    scope=scope or read_scope(root)
    g,r=scope
    act,bindings,oracle=action_witness(scope)
    native=native_rig(scope,{b["node"] for b in bindings})
    stage.mkdir(mode=0o700)
    cache=UnityCache(g,stage,material_preview=True)
    entry=g.object_record(r["prefab"]) | {"category":"Characters","category_basis":"pinned_worm_sample"}

    class ReviewedTransforms:
        @staticmethod
        def verify_transforms(decoded):
            track_shape([row[0] for row in decoded])

    class WormPackage(Package):
        omitted=False

        def material(self, reader):
            require(reader is r["material"], "no material transfer or substitute allowed")
            g.reviewed_masked_material=reviewed_worm
            try:
                return super().material(reader)
            finally:
                del g.reviewed_masked_material

        def renderer(self, reader, node, game_object, components, renderer_id, **kwargs):
            if reader is r["decorative"]:
                obj=self.require_owner(reader,game_object)
                tr=g.resolve(g.get(game_object).m_Component[0].component,"Transform",origin=game_object)
                mat=g.resolve(obj.m_Materials[0],"Material",origin=reader)
                q=g.get(mat)
                require(renderer_id==SHADOW and node["name"]=="ShadowPlane"
                        and node["parent"]==RIG_TR and node["id"] not in {b["node"] for b in bindings}
                        and len(obj.m_Materials)==1 and not g.get(tr).m_Children
                        and mat is r["shadow_material"]
                        and g.resolve(q.m_Shader,"Shader",origin=mat) is r["shadow_shader"]
                        and g.get(r["shadow_shader"]).m_ParsedForm.m_Name=="Custom/AO shadow",
                        "decorative omission cannot cover real or animated geometry")
                self.omitted=True
                return
            require(reader is r["renderer"], "unreviewed source renderer inside exact prefab")
            return super().renderer(reader, node, game_object, components, renderer_id, **kwargs)

        def original_animations(self):
            require(self.animators==[(r["animator"],RIG_TR)] and not self.legacy,
                    "changed exact original animation ownership")
            self.link(r["animator"],"avatar",r["avatar"])
            self.link(r["animator"],"controller",r["override"])
            self.link(r["override"],"base_controller",r["controller"])
            self.link(r["override"],"effective_clip:controller_slots[1,2]",r["clip"])
            g.reviewed_action_profile=ReviewedTransforms
            try:
                self.packed_action(g.get(r["clip"]),CLIP,RIG_TR,r["animator"],reviewed_child=True)
            finally:
                del g.reviewed_action_profile
            require(len(self.actions)==1 and self.actions[0]["wrap"]==2
                    and self.actions[0]["duration"]==LENGTH,"changed exact decoded source Action")
            # Honest one-shot presentation, not Unity runtime repeat/root blend.
            self.actions[0]["wrap"]=1
            targets={(x["node"],x["path"]):len(x["channels"]) for x in self.actions[0]["curves"]}
            require(targets=={(x["node"],x["path"]):x["width"] for x in bindings},
                    "portable Action did not retain all 110 scalars")

    engine=WormPackage(g,cache,entry)
    spec=engine.extract(r["prefab_transform"])
    require(not engine.issues and engine.omitted and not spec.get("lod_groups")
            and len(spec["nodes"])==20 and not spec.get("color_review"),
            "source gate reported HOLD: "+"; ".join(engine.issues))
    q=native["renderer"]
    only,=[(node,item) for node in spec["nodes"] for item in node["renderers"]]
    n,item=only
    require(n["id"]==q["node"] and item["id"]==RENDERER and item["enabled"] is True
            and item["mesh"]==MESH and item["materials"]==[MAT] and item["skin"]
            and set(spec["materials"])=={MAT} and len(spec["images"])==3,
            "exact renderer/skin/material closure")
    mesh=spec["meshes"][MESH]
    require([list(v) for v in mesh["vertices"]]==q["vertices"]
            and [list(f) for f in mesh["faces"]]==q["faces"]
            and all([list(t) for t in mesh["uvs"][k]]==v for k,v in q["uvs"].items()),
            "mesh worker differs from independent raw geometry")
    ss,native_skin=item["skin"],q["skin"]
    require(ss["bones"]==native_skin["bones"] and ss["bind"]==native_skin["inverse_bind"]
            and ss["weights"]==native_skin["weights"],"mesh worker differs from raw native skin")
    spec["preview_reasons"].extend([
        "Scoped active CityOfSun prefab geometry with authored Worm_walk local Transform Action, one pass.",
        "Separate Custom/AO shadow leaf omitted; no scripts, runtime game motion, or Unity lighting were modeled.",
        "Seven raw invariant Animator controls have no Blender semantics; not mapped into curves.",
    ])
    witness=dict(schema="gdatb.worm.source.v1",action=act,bundles=BUNDLES,ready=False,runtime_verified=False,
                 omitted_renderer=fingerprint(g,r["decorative"]),
                 source_render={k:fingerprint(g,r[k]) for k in ("renderer","mesh","material","shader")})
    verify_bundles(root)
    if write_files:
        for name,doc in zip(DATA_FILES,(spec,oracle,witness,native),strict=True):
            with (stage/name).open("xb") as f:
                f.write(json.dumps(doc,sort_keys=True,separators=(",",":"),allow_nan=False).encode())
    return spec,oracle,witness,native
