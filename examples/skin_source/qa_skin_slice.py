"""Independent skinny Rust decoder witness from exact, authorized Unity Mesh objects.
'source' writes metadata and digests only (never raw game data). 'compare' checks
repacked candidate values bit-for-bit, including all four padded weight lanes.
"""
import argparse, hashlib,json,math,struct
from pathlib import Path

PREFIX="mognol/StreamingAssets/Standalone/Bundles/"
BUILD="938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549"
PIN={
"ruby":("basespringfield",26057679,
    "845f9c24cec418baaf1bfd71782285a9edefaa69d1cb1c3575d045fcc2500dec",
    "CAB-203946be00d5f24b28079829844d81ec",405341088720657556,"Ruby_LOD0",
    "0cd9aae9184f0662c6f0cba443de93262deaca758b35cdcc4ab0240c891dbead",7367,25),
"generic-a":("base",64061143,
    "77a9289c3490000ae01ba021c74b5794588313956ece3207c8357bba4287dbbb",
    "CAB-402b8a2afe05cda8cb99607455efc87b",3547654836310425599,"GenericMan_A",
    "589e78bccfb334481ef80da33f4fcb2f44b189c8a20c11a1cd3d2a02bca8d38f",3315,26),
}


def need(t,msg):
    if not t:
        raise ValueError(msg)


def hash_bytes(x):
    return hashlib.sha256(x).hexdigest()


def pack_float(v):
    need(type(v) in (float,int) and math.isfinite(v),"invalid finite f32 input")
    return struct.pack("<f",v)


def pack_u32(v):
    need(type(v) is int and 0<=v<2**32,"expected an exact unsigned u32 word")
    return struct.pack("<I",v)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def jsonbytes(q):
    return json.dumps(q,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()


def reference(root,case):
    import UnityPy
    need(UnityPy.__version__=="1.25.4","reference reader version changed")
    bundle,size,sha_bundle,cab,path_id,name,obj_sha,nverts,joints=PIN[case]
    relative=PREFIX+bundle
    data=(root/relative).read_bytes()
    need(len(data)==size and sha(data)==sha_bundle,"bundle pin changed")
    env=UnityPy.load(data)
    rows=[r for r in env.objects if r.path_id==path_id and r.assets_file.name==cab and r.type.value==43]
    need(len(rows)==1,"source identity duplicate or unavailable")
    r,=rows
    raw=bytes(r.get_raw_data())
    need(sha(raw)==obj_sha,"serialized mesh hash changed")
    m=r.read();v=m.m_VertexData
    need(m.m_Name==name and v.m_VertexCount==nverts and not m.m_MeshCompression
         and not m.m_StreamData.path and not m.m_StreamData.size and not m.m_StreamData.offset and not m.m_VariableBoneCountWeights.m_Data,
         "unsupported source geometry storage")
    channels=("m_Vertices","m_UV","m_Normals","m_Tangents","m_Weights","m_Sign","m_NormalSigns",
              "m_TangentSigns","m_FloatColors","m_BoneIndices","m_Triangles")
    cm=m.m_CompressedMesh
    counts={k:getattr(cm,k).m_NumItems for k in channels if getattr(cm,k,None) is not None}
    need(len(counts)==10 and not any(counts.values()),f"nonempty compressed stream {counts}")
    layout=[(i,x.stream,x.offset,x.format,x.dimension) for i,x in enumerate(v.m_Channels) if x.dimension]
    need(layout==[(0,0,0,0,3),(1,0,12,0,3),(4,1,0,0,2),(5,1,8,0,2),(6,1,16,0,2),(12,2,0,0,4),(13,2,16,10,4)],
         "unsupported ordered vertex-stream layout")
    stride_align=lambda x:(x+15)&~15
    stream2_start=2*stride_align(24*nverts)
    vdata=bytes(v.m_DataSize)
    need(len(vdata)==stream2_start+32*nverts,"vertex slot byte length changed")
    stream2=vdata[stream2_start:]
    pairs=list(struct.iter_unpack("<4f4I",stream2))
    need(len(pairs)==nverts and all(all(math.isfinite(x) and 0<=x<=1 for x in arr[:4])
           and abs(sum(arr[:4])-1)<3e-7 and all(j<joints for w,j in zip(arr[:4],arr[4:]) if w>0) for arr in pairs),
         "weight domains changed")
    # Original order is significant, even for zero-weight padding.
    width=[sum(x>0 for x in q[:4]) for q in pairs]
    bind=[[[getattr(t,f"e{i}{j}") for j in range(4)] for i in range(4)] for t in m.m_BindPose]
    need(len(bind)==len(m.m_BoneNameHashes)==joints,"bind or hash count changed")
    bind_f32=b"".join(pack_float(x) for b in bind for row in b for x in row)
    bone_hashes=list(m.m_BoneNameHashes); root_hash=m.m_RootBoneNameHash
    hash_u32=b"".join(pack_u32(k) for k in bone_hashes)
    # These contiguous, native ordered bytes must be present in the exact pinned object;
    # typed extraction is independently checked against original payload, not an exporter.
    bind_at=raw.find(bind_f32)
    geom_at=raw.find(vdata)
    need(bind_at>=4 and raw.find(bind_f32,bind_at+1)<0 and geom_at>bind_at and raw.find(vdata,geom_at+1)<0
         and raw[bind_at-4:bind_at]==struct.pack("<i",joints)
         and raw[bind_at+len(bind_f32):bind_at+len(bind_f32)+4+joints*4+4]==struct.pack("<i",joints)+hash_u32+pack_u32(root_hash),
         "serialized bind/hashes do not occupy the expected contiguous leaf")
    source_key=dict(game_id="wz2",build_id=BUILD,source_sha256=sha_bundle,serialized_file=cab,path_id=path_id)
    return dict(profile=case,kind="Mesh",schema="gdatb.qa.skin.u32.v1",build=BUILD,source=relative,source_sha256=sha_bundle,
        member=cab,path_id=str(path_id),asset_id=sha(jsonbytes([source_key,None])),raw_mesh_sha256=sha(raw),raw_mesh_bytes=len(raw),packed_stream_counts=counts,
        stream_offset=m.m_StreamData.offset,stream_size=m.m_StreamData.size,stream_path=m.m_StreamData.path,
        name=name,vertex_count=nverts,inverse_bind_count=joints,root_bone_name_hash=root_hash,bone_name_hashes=bone_hashes,
        bind_bytes_offset=bind_at,vertex_bytes_offset=geom_at,weight_bytes_offset=geom_at+stream2_start,
        inverse_bind_sha256=sha(bind_f32),bone_hashes_sha256=sha(hash_u32),weight_stream_sha256=sha(stream2),
        positive_influences={k:width.count(k) for k in range(1,5)},zero_weight_lanes=sum(4-k for k in width),
        weighted_joint_count=len({j for row in pairs for w,j in zip(row[:4],row[4:]) if w>0}),
        max_padded_index=max((j for row in pairs for w,j in zip(row[:4],row[4:]) if w==0),default=0),
        runtime_verified=False,renderer_binding_verified=False)


def compare(expect,candidate):
    native_schema="gdatb.skin-source.v1"
    need(candidate.get("schema")==native_schema,"not an original native skin command result")
    ref=candidate["source"]
    need((ref["path"],ref["sha256"],ref["member"],ref["path_id"],ref["class"],ref["object_sha256"])
         ==(expect["source"],expect["source_sha256"],expect["member"],expect["path_id"],43,expect["raw_mesh_sha256"]),
         "pinned native source/serialized identity differs")
    need((candidate["vertex_count"],candidate["bind_count"],candidate["weighted_joint_count"])
         ==(expect["vertex_count"],expect["inverse_bind_count"],expect["weighted_joint_count"]),
         "native vertex or weighted bind count differs")
    need((candidate["inverse_binds_sha256"],candidate["weights_sha256"])
         ==(expect["inverse_bind_sha256"],expect["weight_stream_sha256"]),"native leaf digests differ")
    need(not any(candidate.get(k,False) for k in ("runtime_verified","renderer_binding_verified","ready")),
         "standalone Mesh command overclaimed runtime or renderer binding")
    raw=candidate["raw"]
    need(raw["bone_name_hashes"]==expect["bone_name_hashes"]
         and raw["root_bone_name_hash"]==expect["root_bone_name_hash"],"native bone-name hash word or order changed")
    binds=raw["inverse_binds_bits"]
    wrows=raw["vertices"]
    bits="f32_bits"
    need(bits in ("f32_value","f32_bits"),"unknown float transport")
    p=pack_u32 if bits=="f32_bits" else pack_float
    need(len(binds)==expect["inverse_bind_count"] and all(len(a)==4 and all(len(b)==4 for b in a) for a in binds),
         "bind shape/size changed")
    need(sha(b"".join(p(x) for a in binds for b in a for x in b))==expect["inverse_bind_sha256"],
         "native inverse-bind words or matrix order differs from source")
    need(len(wrows)==expect["vertex_count"],"native vertex count changed")
    ordered=[]
    for row in wrows:
        w,j=row["weights_bits"],row["joint_indices"]
        need(len(w)==len(j)==4,"native did not preserve all four original lanes")
        ordered.append(b"".join(p(x) for x in w)+b"".join(pack_u32(x) for x in j))
    need(sha(b"".join(ordered))==expect["weight_stream_sha256"],"native vertex lanes out of order or changed")
    return dict(status="SOURCE_WORD_PARITY",mesh_sha256=expect["raw_mesh_sha256"],build=expect["build"],source_path_id=expect["path_id"],
        mesh_id=expect["asset_id"],inverse_bind_fields=16*expect["inverse_bind_count"],weight_lanes=4*expect["vertex_count"],
        uint32_lanes=4*expect["vertex_count"],bone_hashes=len(expect["bone_name_hashes"]),staged_original_sha_verified=True,
        zero_weight_lanes=expect["zero_weight_lanes"],renderer_binding_verified=False,runtime_verified=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    q=p.add_subparsers(dest="mode",required=True)
    r=q.add_parser("source");r.add_argument("root",type=Path);r.add_argument("output",type=Path)
    b=q.add_parser("compare");b.add_argument("witness",type=Path);b.add_argument("case",choices=PIN);b.add_argument("candidate",type=Path)
    args=p.parse_args()
    if args.mode=="source":
        d={c:reference(args.root,c) for c in PIN}
        args.output.open("xb").write(jsonbytes(d)+b"\n")
        print("SOURCE_SKIN_WITNESS",json.dumps(d,separators=(",",":")))
    else:
        d=json.loads(args.witness.read_bytes())[args.case]
        v=json.loads(args.candidate.read_bytes())
        print("NATIVE_MESH_QA",json.dumps(compare(d,v),separators=(",",":")))


if __name__=="__main__":
    main()
