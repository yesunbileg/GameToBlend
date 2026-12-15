"""Read-only rig provenance for one pinned, authorized Rusty prefab.

No simulation, Unity runtime, remote access, or user-supplied executable.
The output describes local serialized transforms and weights; it is not a
complete game appearance, nor a Blender playback or READY receipt.
"""
import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
import struct
import zlib

SOURCE = "mognol/StreamingAssets/Standalone/Bundles/"
BASE = "CAB-402b8a2afe05cda8cb99607455efc87b"
CITY = "CAB-6c8ca290717211f4e29460929bba8cb9"
PINS = {
    "CAB-7045c99615e466a3a6cd2ede34fcf05f": ("aldaengine", 1623429, "d5e0fe2374d0a1f0af018e82d8129021488df7b31419cccdd5086f3d6938a9d2"),
    BASE: ("base", 64061143, "77a9289c3490000ae01ba021c74b5794588313956ece3207c8357bba4287dbbb"),
    CITY: ("basecityofsun", 23483563, "d9a34e9faf13cd0437a2cc15ed2059811471d776758268144c3163413ce554cf"),
}
ROOT, TRANSFORM, ANIMATOR = 1947668777166322497, 3942642451820247161, 198550115063189095
CONTROLLER, CLIP = 8128061466599590128, -6228981631371845295
LOD, BODY, MASK, LOD1, SHADOW = (2078986898519338950, 4288727846603495043, 8052934426957541951,
                                   2444247883335449041, -2553319947927617744)
BODY_MESH, MASK_MESH = -2162981036631115842, 6216682438287556847
BODY_MAT, MASK_MAT = 8885349752935848732, 6713345880020016182


def check(ok, what):
    if not ok:
        raise ValueError(what)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def path_id(value):
    check(type(value) is int and -(1 << 63) <= value < (1 << 63) and value != 0,
          "nonzero signed int64 PathID required")
    return str(value)


def influence_rows(raw, count, joints):
    check(0 < count <= 20000 and 0 < joints <= 128 and len(raw) == count * 32,
          "unexpected RGBAFloat/UInt32 skin byte count")
    rows = []
    for *weights, j0, j1, j2, j3 in struct.iter_unpack("<4f4I", raw):
        check(all(math.isfinite(v) and 0.0 <= v <= 1.0 for v in weights), "invalid skin weight")
        check(abs(math.fsum(weights) - 1.0) <= 3e-7, "skin weights not normalized in Source")
        row = [[j,w] for j,w in zip((j0,j1,j2,j3), weights, strict=True) if w]
        ids = {j for j,_ in row}
        check(len(row) == len(ids) and all(j < joints for j in ids), "invalid positive skin index")
        rows.append(row)
    return rows


class Source:
    def __init__(self, root):
        import UnityPy
        from UnityPy.files import SerializedFile
        check(UnityPy.__version__ == "1.25.4", "use the pinned UnityPy version 1.25.4")
        self.members = {}
        self.links = []
        root = Path(root).resolve(strict=True)
        for cab, (name, size, digest) in PINS.items():
            path = root / (SOURCE + name)
            check(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root),
                  "source path is not a regular file within Source")
            with path.open("rb") as f:
                raw = f.read(size + 1)
            check(len(raw) == size and sha(raw) == digest, "source bundle does not match SHA/length pin")
            e = UnityPy.load(raw)
            core = [v for v in e.cabs.values() if isinstance(v, SerializedFile)]
            check(len(core) == 1 and core[0].name == cab and core[0].unity_version == "2019.4.26f1",
                  "unexpected source CAB layout or Unity version")
            self.members[cab] = core[0]
        self.cache = {}

    def row(self, cab, value, class_name=None):
        r = self.members[cab].objects[int(path_id(value))]
        member = r.assets_file.name
        check(member == cab and r.path_id == value and (class_name is None or r.type.name == class_name),
              "typed object identity mismatch")
        return r

    def key(self, r):
        check(self.members[r.assets_file.name] is r.assets_file, "wrong source member")
        return r.assets_file.name, path_id(r.path_id)

    def object(self, r):
        k = self.key(r)
        if k not in self.cache:
            self.cache[k] = r.parse_as_object()
        return self.cache[k]

    def ref(self, r):
        cab, pid = self.key(r)
        name, _, file_sha = PINS[cab]
        raw = r.get_raw_data()
        check(0 < r.byte_size == len(raw) <= 8 << 20, "unexpected serialized object size")
        return dict(path_id=pid, class_id=int(r.type), member=cab, source=SOURCE+name,
                    source_sha256=file_sha, sha256=sha(raw))

    def resolve(self, origin, ptr, relation, class_name=None, record=True):
        cab, aid = self.key(origin)
        check(ptr.assetsfile is origin.assets_file and 0 <= ptr.m_FileID <= len(origin.assets_file.externals),
              "pointer origin or file ID")
        archive = None
        target = cab
        if ptr.m_FileID:
            ext = origin.assets_file.externals[ptr.m_FileID - 1]
            check(ext.guid == bytes(16) and ext.type == 0, "unsupported external GUID or type")
            dest = [m for m in self.members if ext.path == f"archive:/{m}/{m}"]
            check(len(dest) == 1, "external path not pinned")
            archive, target = ext.path, dest[0]
        row = self.row(target, ptr.m_PathID, class_name)
        if record:
            self.links.append(dict(origin=aid, origin_cab=cab, target=path_id(row.path_id),
                                   target_cab=target, file_id=ptr.m_FileID, archive=archive, relation=relation))
        return row


def vec(v, fields):
    out = [getattr(v, name) for name in fields]
    check(all(math.isfinite(w) for w in out), "nonfinite authored transform")
    return out


def bind_matrix(b):
    matrix = [vec(b, [f"e{i}{j}" for j in range(4)]) for i in range(4)]
    check(matrix[-1] == [0, 0, 0, 1], "non-affine bind matrix")
    rot = [r[:3] for r in matrix[:3]]
    ortho = max(abs(sum(a*b for a,b in zip(x,y)) - int(i == j))
                for i,x in enumerate(rot) for j,y in enumerate(rot))
    det = sum(rot[0][i] * (rot[1][(i+1)%3]*rot[2][(i+2)%3] -
                          rot[1][(i+2)%3]*rot[2][(i+1)%3]) for i in range(3))
    check(ortho < 2e-5 and abs(det - 1) < 2e-5, "non-rigid or reflected source bind")
    return matrix, max(ortho, abs(det - 1))


def check_orphan_weights(renderer, mesh, rbytes, mbytes):
    # Independent raw offsets in this exact 2019.4.26f1 class-137 layout:
    # size of named renderer prefix, then optional materials, 68 bytes of
    # renderer fields, bone count and the PPtr array, then blend weights.
    check(len(rbytes) == 524 and sha(rbytes) ==
          "66c409d3052a69b663fe737436c49e104564385878817a85c251f686f91ad016",
          "unexpected shape probe renderer identity")
    check(sha(mbytes) == "9f486fb520018d641917619731ef1fd21d36a40053031281aa33d89c537622b3",
          "unexpected shape probe mesh identity")
    u32 = lambda data, offset: struct.unpack_from("<I",data,offset)[0]
    n = u32(rbytes,64)
    start = 64+4+12*n+4+12*3+8+4+4+12
    bc = u32(rbytes,start)
    ofs = start+4+bc*12
    nw = u32(rbytes,ofs)
    check((n,bc,ofs,nw)==(1,25,452,7) and rbytes[ofs+4:ofs+4+nw*4]==bytes(nw*4)
          and renderer.m_BlendShapeWeights==[0.0]*nw, "unresolved morph may change the visible Rusty mesh")
    # Native Mesh prefix: aligned string, one 48-byte submesh, then
    # counts for shape deltas, shapes, named channels, full weights.
    mi=(4+u32(mbytes,0)+3)&~3
    mi+=4+48*u32(mbytes,mi)
    check(struct.unpack_from("<4I",mbytes,mi)==(0,0,0,0) and
          all(not getattr(mesh.m_Shapes,k) for k in ("vertices","shapes","channels","fullWeights")),
          "morph targets are not empty")
    return dict(raw_weight_offset=ofs,renderer_zero_weight_slots=nw,mesh_shape_counts=[0]*4,
                mesh_shape_count_offset=mi)


def raw_weights(mesh, rust_y):
    from UnityPy.helpers.MeshHelper import MeshHandler
    v = mesh.m_VertexData
    n = v.m_VertexCount
    expected = [(0,0,0,0,3),(1,0,12,0,3),(4,1,0,0,2),(5,1,8,0,2),(6,1,16,0,2),
                (12,2,0,0,4),(13,2,16,10,4)]
    check([(i,c.stream,c.offset,c.format,c.dimension) for i,c in enumerate(v.m_Channels) if c.dimension]
          == expected, "source weights are not the reviewed inline F32[4]+U32[4] layout")
    check(n == 5331 and not mesh.m_Skin and not mesh.m_VariableBoneCountWeights.m_Data
          and not mesh.m_StreamData.path and not mesh.m_StreamData.size and not mesh.m_MeshCompression
          and mesh.m_CompressedMesh.m_Weights.m_NumItems == mesh.m_CompressedMesh.m_BoneIndices.m_NumItems == 0,
          "source weights require a different decoder")
    align16 = lambda x: (x + 15) & ~15
    start = align16(24*n)*2
    blob = bytes(v.m_DataSize)
    check(len(blob) == start+align16(32*n), "unexpected vertex stream length")
    raw = blob[start:start+32*n]
    rows = influence_rows(raw, n, len(mesh.m_BindPose))
    helper = MeshHandler(mesh, rust_y.assets_file.version)
    helper.process()
    h = [[[j,w] for j,w in zip(jj,ww,strict=True) if w]
         for jj,ww in zip(helper.m_BoneIndices,helper.m_BoneWeights,strict=True)]
    check(rows == h, "raw and UnityPy helper skin decoding differ")
    return rows, sha(raw)


def proof(root):
    s = Source(root)
    owner = s.row(CITY, ROOT, "GameObject")
    nodes, paths, renderers, rigid_filters, anims, lods, scripts = {}, {}, {}, {}, {}, {}, []
    res = s.resolve

    def walk(t, parent, expected_go=None, base=""):
        p = path_id(t.path_id)
        check(len(nodes) < 128 and p not in nodes, "source transform cycle or unexpected hierarchy size")
        tr = s.object(t)
        gr = res(t, tr.m_GameObject, "m_GameObject", "GameObject")
        if expected_go is not None:
            check(s.key(gr) == s.key(expected_go), "wrong Transform owner")
        g = s.object(gr)
        check(g.m_IsActive, "inactive hierarchy needs separate proof")
        check(bool(tr.m_Father) == (parent is not None), "wrong root/child status")
        if parent:
            check(path_id(res(t,tr.m_Father,"m_Father","Transform").path_id) == parent, "wrong Transform parent")
        addr = base if parent is None else (base+"/" if base else "")+g.m_Name
        check(addr not in paths.values(), "duplicate authored transform path")
        paths[p] = addr
        nodes[p] = dict(source=s.ref(t), game_object=s.ref(gr), parent=parent, path=addr, name=g.m_Name,
                        position=vec(tr.m_LocalPosition,"xyz"),rotation=vec(tr.m_LocalRotation,"xyzw"),
                        scale=vec(tr.m_LocalScale,"xyz"))
        for c in g.m_Component:
            r = res(gr, c.component, "m_Component", record=False)
            match r.type.name:
                case "Animator":
                    anims[r.path_id]=(r,p)
                case "LODGroup":
                    lods[r.path_id]=(r,p)
                case "MeshFilter":
                    check(p not in rigid_filters, "ambiguous source MeshFilter")
                    rigid_filters[p]=r
                case "MeshRenderer" | "SkinnedMeshRenderer":
                    renderers[r.path_id]=(r,p)
                case "MonoBehaviour":
                    scripts.append(dict(node=p, component=s.ref(r)))
                case "Transform" | "CapsuleCollider" | "SphereCollider" | "BoxCollider" | "NavMeshObstacle":
                    pass
                case name:
                    raise ValueError("unreviewed Rusty object component: "+name)
        for pptr in tr.m_Children:
            walk(res(t,pptr,"m_Children","Transform"),p,base=addr)

    go = s.object(owner)
    root_components = [res(owner,c.component,"m_Component",record=False) for c in go.m_Component]
    rt, = [r for r in root_components if r.type.name == "Transform"]
    check(rt.path_id == TRANSFORM and go.m_Name == "Rusty", "wrong standalone asset")
    walk(rt,None,owner)
    check(set(renderers) == {BODY,MASK,LOD1,SHADOW}, "unexpected renderer set")
    check(set(lods) == {LOD}, "unexpected LOD owner")
    lod=s.object(lods[LOD][0])
    check(lods[LOD][1] == path_id(TRANSFORM) and lod.m_Enabled, "ambiguous LOD scope")
    levels = [[res(lods[LOD][0],p.renderer,"LOD", "SkinnedMeshRenderer").path_id for p in lev.renderers]
              for lev in lod.m_LODs]
    check(levels==[[BODY],[LOD1]], "unexpected LOD0/LOD1 renderer mapping")
    check(ANIMATOR in anims and anims[ANIMATOR][1] == path_id(TRANSFORM)
          and any(r.path_id == ANIMATOR for r in root_components), "Animator not authored on Rusty root")
    ar,node=anims[ANIMATOR]
    a = s.object(ar)
    check(res(ar,a.m_GameObject,"m_GameObject","GameObject").path_id == ROOT and a.m_Enabled
          and a.m_HasTransformHierarchy and not a.m_ApplyRootMotion, "unsupported Animator state")
    anim_proof = dict(source=s.ref(ar),node=node,root_motion=bool(a.m_ApplyRootMotion),
                      avatar=s.ref(res(ar,a.m_Avatar,"m_Avatar","Avatar")))
    cr=res(ar,a.m_Controller,"m_Controller","AnimatorController")
    check(cr.path_id==CONTROLLER, "controller mismatch")
    controller=s.object(cr)
    cp, = [p for p in controller.m_AnimationClips if p.m_FileID==0 and p.m_PathID==CLIP]
    clip=res(cr,cp,"m_AnimationClips","AnimationClip")
    c=s.object(clip)
    muscle=c.m_MuscleClip
    channels=muscle.m_Clip.data
    check(c.m_Name=="Male_walkWithGun" and c.m_SampleRate==30 and not c.m_Legacy and not c.m_Events
          and muscle.m_StartTime==0 and muscle.m_StopTime==1.3666667938232422
          and not muscle.m_LoopTime and not muscle.m_LoopBlend and not c.m_HasGenericRootTransform
          and not c.m_HasMotionFloatCurves and channels.m_StreamedClip.curveCount==71
          and channels.m_DenseClip.m_CurveCount==0 and len(channels.m_ConstantClip.data)==223,
          "unsupported selected Action timing/layout")
    by_crc = collections.defaultdict(list)
    for k,p in paths.items():
        by_crc[zlib.crc32(p.encode("utf8"))].append(k)
    tracks = []
    for b in c.m_ClipBindingConstant.genericBindings:
        check(b.typeID==4 and b.customType==0 and b.attribute in (1,2,3) and not b.script
              and not b.isPPtrCurve and not b.isIntCurve and len(by_crc[b.path & 0xffffffff])==1,
              "unmapped or non-Transform Action path")
        tracks.append((by_crc[b.path & 0xffffffff][0],b.attribute))
    check(len(tracks)==88 and len(set(tracks))==88 and sum(4 if k==2 else 3 for _,k in tracks)==294,
          "duplicate or omitted source binding")
    animated_paths={p for p,k in tracks}

    drawn = []
    mats = set()
    for rid,mid,mtid in ((BODY,BODY_MESH,BODY_MAT),(MASK,MASK_MESH,MASK_MAT)):
        rr,n = renderers[rid]
        o=s.object(rr)
        check(o.m_Enabled and not o.m_StaticBatchInfo.subMeshCount and not o.m_StaticBatchRoot,
              "static batch or missing active renderer")
        mrow=rr if rid==BODY else rigid_filters[n]
        mesh=res(mrow,s.object(mrow).m_Mesh,"m_Mesh","Mesh")
        matp,=o.m_Materials
        mat=res(rr,matp,"m_Materials[0]","Material")
        check(mesh.path_id==mid and mat.path_id==mtid, "unexpected renderer dependency")
        raw=s.object(mesh)
        sm,=raw.m_SubMeshes
        check(sm.topology==0 and sm.indexCount>0 and sm.indexCount%3==0, "slot has no source triangles")
        shader=res(mat,s.object(mat).m_Shader,"m_Shader","Shader")
        shape=raw.m_Shapes
        check(not (shape.vertices or shape.shapes or shape.channels or shape.fullWeights),
              "unexpected blendshapes")
        mat_ref=s.ref(mat)
        mats.add(s.key(mat))
        row=dict(source=s.ref(rr),mesh=s.ref(mesh),node=n,material_slots=[mat_ref],shader=s.ref(shader),
                 vertex_count=raw.m_VertexData.m_VertexCount,triangle_count=sm.indexCount//3,skin=None)
        if rid==BODY:
            bones = [path_id(res(rr,p,"m_Bones","Transform").path_id) for p in o.m_Bones]
            root_pin=path_id(res(rr,o.m_RootBone,"m_RootBone","Transform").path_id)
            check(len(bones)==len(set(bones))==len(raw.m_BindPose)==len(raw.m_BoneNameHashes)==25
                  and root_pin in nodes and all(b in nodes for b in bones),
                  "invalid source skin bone or inverse bind count")
            row["orphan_blendshape_slots"] = check_orphan_weights(
                o, raw, rr.get_raw_data(), mesh.get_raw_data())
            positive,raw_sha=raw_weights(raw,mesh)
            bind,mat_err=list(zip(*[bind_matrix(b) for b in raw.m_BindPose],strict=True))
            used=sorted({j for row in positive for j,_ in row})
            check(used==list(range(len(bones))), "an advertised bone never has source weight")
            check(all(bones[j] in animated_paths for j in used), "a positive-weight bone lacks exact Action path")
            row["skin"]=dict(root_bone=root_pin,bones=bones,inverse_bind=bind,weights=positive,
                             weight_stream_sha256=raw_sha,max_rigidity_error=max(mat_err),
                             influence_counts=dict(sorted(collections.Counter(map(len,positive)).items())))
        else:
            check(not raw.m_BindPose and not raw.m_BoneNameHashes, "mask is not rigid")
            check(nodes[n]["parent"] in animated_paths and nodes[n]["path"].endswith("Bip001 Head/Mask_F"),
                  "mask does not follow the verified animated head")
            row["follows_animated"]=nodes[n]["parent"]
        drawn.append(row)
    check(len(mats)==2,"no genuinely distinct drawn authored material")
    om=[]
    for rid,reason in ((LOD1,"excluded LOD1 variant in fixed LOD0 export"),(SHADOW,"excluded Unity AO shadow effect")):
        rr,n=renderers[rid]
        r=s.object(rr)
        entry=dict(source=s.ref(rr),node=n,enabled=bool(r.m_Enabled),reason=reason)
        matp,=r.m_Materials
        mat=res(rr,matp,"m_Materials[0]","Material")
        sh=res(mat,s.object(mat).m_Shader,"m_Shader","Shader")
        entry.update(material=s.ref(mat),shader=s.ref(sh))
        if rid==SHADOW:
            entry["mesh"]=s.ref(res(rigid_filters[n],s.object(rigid_filters[n]).m_Mesh,"m_Mesh","Mesh"))
            entry["game_object"]=nodes[n]["game_object"]
            entry["scripts"]=[x for x in scripts if x["node"]==n]
        om.append(entry)
    extra=[]
    for aid,(r,n) in anims.items():
        if aid==ANIMATOR:continue
        other=s.object(r)
        extra.append(dict(source=s.ref(r),node=n,path=nodes[n]["path"],enabled=bool(other.m_Enabled)))
    return dict(schema="gdatb.source-rig-rusty.v1", coordinates="original Unity left-handed Y-up",
                mode="SERIALIZED_SCOPE_ONLY",ready=False,runtime_verified=False,
                owner=s.ref(owner), root_transform=path_id(TRANSFORM),nodes=nodes,renderers=drawn,
                omissions=om, scripts=scripts, animator=anim_proof, other_animators=extra,
                selected_clip=dict(controller=s.ref(cr),clip=s.ref(clip),name=c.m_Name,
                                   controller_clip_count=len(controller.m_AnimationClips),
                                   local_bindings=tracks,sample_rate=c.m_SampleRate,stop=muscle.m_StopTime),
                pointer_edges=s.links)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    a=p.parse_args()
    try:
        print(json.dumps(proof(a.source),separators=(",",":"),allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError) as err:
        p.error(str(err))


if __name__=="__main__":
    main()
