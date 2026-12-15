"""Independently read ordered source geometry from a pinned, authorized build.

Deliberately limited to the chosen Rusty LOD demonstrator and uncompressed,
inline little-endian triangle meshes. Does not import or run GameToBlend's
mesh decoder, run the Unity player, or render. Keep the generated oracle local.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import UnityPy

BASE = "CAB-402b8a2afe05cda8cb99607455efc87b"
CITY = "CAB-6c8ca290717211f4e29460929bba8cb9"
PREFIX = "mognol/StreamingAssets/Standalone/Bundles/"
PINNED = {
    BASE: (PREFIX + "base", 64061143, "77a9289c3490000ae01ba021c74b5794588313956ece3207c8357bba4287dbbb"),
    CITY: (PREFIX + "basecityofsun", 23483563, "d9a34e9faf13cd0437a2cc15ed2059811471d776758268144c3163413ce554cf"),
}
ROOT_PID = 1947668777166322497
LOD_PID = 2078986898519338950
LOD0 = 4288727846603495043
LOD1 = 2444247883335449041
MASK = 8052934426957541951
SHADOW = -2553319947927617744
RENDERERS = {
    LOD0: (CITY, -2162981036631115842, 5331, [2450], 8885349752935848732, True),
    LOD1: (CITY, 4005356113517347477, 2498, [2450], 8885349752935848732, False),
    MASK: (BASE, 6216682438287556847, 242, [112], 6713345880020016182, True),
}
SHADOW_MATERIAL_PID = -2435722053037345947

def require(ok, message):
    if not ok:
        raise ValueError(f"source geometry: {message}")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def decode_triangles(raw, width, submeshes, vertices):
    """Use firstByte/indexCount/baseVertex directly, rather than a mesh helper."""
    require(width in (2, 4) and len(raw) % width == 0, "index width/alignment")
    faces, slots, counts, intervals, seen = [], [], [], [], set()
    fmt = "<H" if width == 2 else "<I"
    for sid, sub in enumerate(submeshes):
        offset, count, topo, base = sub
        end = offset + count * width
        require(topo == 0 and offset >= 0 and offset % width == 0 and count > 0
                and count % 3 == 0 and end <= len(raw) and base >= 0, "index window/topology")
        require(all(not(offset < b and a < end) for a,b in intervals), "overlapping index windows")
        intervals.append((offset, end))
        indices = [base + value for value, in struct.iter_unpack(fmt, raw[offset:end])]
        for i in range(0, count, 3):
            f = tuple(indices[i:i+3])
            require(0 <= min(f) and max(f) < vertices and len(set(f)) == 3,
                    "out-of-range or repeated corner")
            key = tuple(sorted(f))
            require(key not in seen, "repeated source triangle")
            seen.add(key)
            faces.append(f)
            slots.append(sid)
        counts.append(count // 3)
    require(faces and slots, "nonempty geometry")
    return faces, slots, counts

def decode_vertex_channels(raw, n, channels):
    """Calculate aligned stream windows independently; preserve all source UV channels."""
    # This pinned layout's selected meshes use Float32 positions/normals/UV
    # and may have UInt32 bone index data adjacent to Float32 weights.
    require(0 < n <= 10000 and 1 <= len(channels) <= 14, "finite demo dimensions")
    descriptors, stream_widths, ranges = {}, {}, {}
    for index,(stream, off, fmt, dim) in enumerate(channels):
        if dim == 0:
            continue
        require(fmt in (0, 10) and 0 <= stream < 4 and 0 <= off and off % 4 == 0 and 1 <= dim <= 4,
                "unsupported source vertex channel")
        end = off + dim * 4
        require(all(not(off < b and a < end) for a,b in ranges.get(stream, [])), "overlapping vertex fields")
        ranges.setdefault(stream, []).append((off,end))
        stream_widths[stream] = stream_widths.get(stream, 0) + dim * 4
        descriptors[index] = (stream,off,fmt,dim)
    require(stream_widths and sorted(stream_widths) == list(range(len(stream_widths))), "dense streams")
    require(all(max(b for _,b in ranges[s]) == w for s,w in stream_widths.items()), "tight stride")
    offsets, offset = {}, 0
    for i in range(len(stream_widths)):
        offsets[i] = offset
        offset += n * stream_widths[i]
        if i+1 < len(stream_widths):
            offset = (offset + 15) & ~15
    require(offset <= len(raw) <= ((offset + 15) & ~15), "vertex extent")
    def read(index,d):
        stream,k,fmt,dim=descriptors[index]
        require(dim == d and fmt == 0, "expected Float32 geometry channel")
        values = [struct.unpack_from("<"+"f"*dim,raw,offsets[stream]+j*stream_widths[stream]+k) for j in range(n)]
        require(all(math.isfinite(x) for v in values for x in v), "nonfinite source vertex attribute")
        return values
    require(0 in descriptors and 1 in descriptors and 4 in descriptors, "positions/normals/UV0")
    verts, normals = read(0,3), read(1,3)
    require(all(math.hypot(*v)>0 for v in normals), "zero-length normal")
    uvs={f"UV{i-4}":read(i,2) for i in range(4,12) if i in descriptors}
    return verts,normals,uvs

class PinnedSource:
    def __init__(self, root):
        self.files = {}
        for member,(relative,size,sha) in PINNED.items():
            file = root
            for part in Path(relative).parts:
                file /= part
                require(not file.is_symlink(),"source symlink")
            require(file.is_file() and file.stat().st_size==size,"source file size")
            raw = file.read_bytes()
            require(len(raw)==size and digest(raw)==sha,"source SHA-256")
            env = UnityPy.load(raw)
            matches = {id(o.assets_file):o.assets_file for o in env.objects if o.assets_file.name==member}
            require(len(matches)==1,"exact archive member")
            self.files[member]=next(iter(matches.values()))
        self.cache={}
    def ref(self, o):
        serial=o.assets_file.name
        return dict(file=PINNED[serial][0],container=serial,path_id=str(o.path_id), class_name=o.type.name,
                    source_sha256=PINNED[serial][2],payload_sha256=digest(bytes(o.get_raw_data())))
    def read(self, o):
        if id(o) not in self.cache:
            self.cache[id(o)]=o.read()
        return self.cache[id(o)]
    def get(self, member,pid,kind=None):
        o=self.files[member].objects.get(pid)
        require(o is not None and (kind is None or o.type.name==kind),"typed serialized reference")
        return o
    def resolve(self,p,kind=None):
        require(p.path_id != 0,"nonnull renderer/material/mesh PPtr")
        serial=p.assetsfile
        member=serial.name
        if p.file_id:
            require(0 < p.file_id <= len(serial.externals),"external file index")
            dep=serial.externals[p.file_id-1]
            external=dep.path.removeprefix("archive:/").split("/")
            require(dep.path.startswith("archive:/") and len(external)==2 and external[0]==external[1]
                    and external[0] in self.files and dep.guid==bytes(16),"unique declared archive member")
            member=external[1]
        return self.get(member,p.path_id,kind)
    def components(self,go):
        return [self.resolve(c.component) for c in self.read(go).m_Component]
    def transform(self,go):
        candidates=[c for c in self.components(go) if c.type.name=="Transform"]
        require(len(candidates)==1,"one owner transform")
        return candidates[0]
    def in_scope_renderers(self,root):
        pending=[(self.transform(root),None)]
        visited, results = set(), {}
        while pending:
            node,parent=pending.pop()
            require(node.assets_file.name==CITY and node.path_id not in visited,"acyclic local authoring tree")
            visited.add(node.path_id)
            t=self.read(node)
            if parent is not None:
                observed=self.resolve(t.m_Father, "Transform")
                require(observed is parent,"bidirectional ancestry")
            owner=self.resolve(t.m_GameObject,"GameObject")
            if not self.read(owner).m_IsActive:
                continue
            require(self.transform(owner) is node,"bidirectional transform")
            for o in self.components(owner):
                if o.type.name in ("MeshRenderer","SkinnedMeshRenderer") and self.read(o).m_Enabled:
                    require(self.resolve(self.read(o).m_GameObject,"GameObject") is owner,"exact renderer owner")
                    require(o.path_id not in results,"one renderer occurrence")
                    results[o.path_id]=(o, owner,node)
            pending.extend((self.resolve(q,"Transform"),node) for q in t.m_Children)
        return results

def mesh_geometry(index, o):
    m=index.read(o)
    require(o.assets_file.header.endian=="<" and m.m_MeshCompression==0 and not m.m_StreamData.path
            and not m.m_StreamData.size,"uncompressed inline LE geometry")
    require(all(getattr(m.m_CompressedMesh,key).m_NumItems==0 for key in
                ("m_Vertices","m_Normals","m_UV","m_Triangles")),"no packed override")
    require(m.m_IndexFormat in (0,1),"unsigned index encoding")
    v=m.m_VertexData
    buf=bytes(v.m_DataSize)
    ni=bytes(m.m_IndexBuffer)
    vertices,normals,uvs=decode_vertex_channels(buf,v.m_VertexCount,
                    [(c.stream,c.offset,c.format,c.dimension) for c in v.m_Channels])
    faces,slots,counts=decode_triangles(ni,2 if m.m_IndexFormat==0 else 4,
                        [(s.firstByte,s.indexCount,int(s.topology),s.baseVertex) for s in m.m_SubMeshes],
                        len(vertices))
    return dict(vertices=vertices,normals=normals,uvs=uvs,faces=faces,slots=slots,counts=counts,
                vertex_stream_sha256=digest(buf),index_stream_sha256=digest(ni))

def build(root):
    index=PinnedSource(root)
    owner=index.get(CITY,ROOT_PID,"GameObject")
    lod=index.get(CITY,LOD_PID,"LODGroup")
    require(lod in index.components(owner),"exact source LOD group")
    require([[index.resolve(r.renderer).path_id for r in level.renderers] for level in index.read(lod).m_LODs]
            == [[LOD0],[LOD1]],"authored LOD0/1 renderer order")
    visible=index.in_scope_renderers(owner)
    require(set(visible)==set(RENDERERS)|{SHADOW},"all enabled renderers declared")
    rows=[]
    for pid,(member,mesh_id,n,faces,mat_id,shown) in RENDERERS.items():
        r,target,transform=visible[pid]
        renderer=index.read(r)
        if r.type.name=="SkinnedMeshRenderer":
            mesh_ref=renderer.m_Mesh
        else:
            filters=[c for c in index.components(target) if c.type.name=="MeshFilter"]
            require(len(filters)==1,"exact MeshFilter")
            mesh_ref=index.read(filters[0]).m_Mesh
        mesh=index.resolve(mesh_ref,"Mesh")
        require((mesh.assets_file.name,mesh.path_id)==(member,mesh_id),"selected mesh identity")
        mats=[index.resolve(q,"Material") for q in renderer.m_Materials]
        require([(m.assets_file.name,m.path_id) for m in mats]==[(BASE,mat_id)],"ordered material identity")
        src=mesh_geometry(index,mesh)
        require(len(src["vertices"])==n and src["counts"]==faces==[len(src["faces"])],
                "exact visible source face counts")
        rows.append(dict(renderer=index.ref(r), owner=index.ref(target), transform=index.ref(transform),
                         mesh=index.ref(mesh),materials=[index.ref(m) for m in mats],visible_lod0=shown,
                         g=src))
    shadow,shadow_owner,shadow_transform=visible[SHADOW]
    shadow_mat=[index.resolve(q,"Material") for q in index.read(shadow).m_Materials]
    require(len(shadow_mat)==1 and shadow_mat[0] is index.get(BASE,SHADOW_MATERIAL_PID,"Material"),
            "exact omitted shadow material")
    return dict(schema="gdatb.rusty.geometry-source.v1", source_basis="unity-local-f32",
                root=index.ref(owner), lod_group=index.ref(lod), rows=rows,
                omitted_shadow=dict(renderer=index.ref(shadow), owner=index.ref(shadow_owner),
                                    transform=index.ref(shadow_transform), material=index.ref(shadow_mat[0])))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    root=args.source.resolve(strict=True)
    dest=args.output.parent.resolve(strict=True)/args.output.name
    require(not dest.is_relative_to(root),"geometry output must be outside source")
    proof=build(root)
    with dest.open("x",encoding="utf-8") as f:
        json.dump(proof,f,separators=(",",":"),allow_nan=False)
    print(json.dumps({"rows":[dict(renderer=r["renderer"]["path_id"],mesh=r["mesh"]["path_id"],
                 vertices=len(r["g"]["vertices"]), triangles=r["g"]["counts"],
                 uv_layers=list(r["g"]["uvs"]), visible_lod0=r["visible_lod0"],
                 source_mesh_payload_sha256=r["mesh"]["payload_sha256"]) for r in proof["rows"]],
                 "omitted_shadow":proof["omitted_shadow"]},separators=(",",":")))
if __name__=="__main__":
    main()
