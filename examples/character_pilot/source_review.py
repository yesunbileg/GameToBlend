"""Read-only raw geometry and authored hierarchy proof for three exact source IDs.

Uses the frozen geometry decoder, not the legacy GameToBlend Package. This is a
local oracle, not proof of animation/skin/appearance in Blender or game runtime.
"""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rusty"))
import source_geometry as prior

SPRING = "CAB-203946be00d5f24b28079829844d81ec"
CITY = prior.CITY
BASE = prior.BASE
prior.PINNED[SPRING] = (
    prior.PREFIX + "basespringfield", 26057679,
    "845f9c24cec418baaf1bfd71782285a9edefaa69d1cb1c3575d045fcc2500dec",
)
REVIEW = {
    "Ruby_RIG": dict(member=SPRING, owner=1091537275719233383, transform=6224205672017718776,
        sha="4d801ecdb7add411661435b7e2f7cd9f2d0afa31eb39ff26f4a16cfb83dad67c",
        lod=(-6214934147162436158, [[-9010247504883857849], [8192569479394221085]]),
        shadow=-2296684295055885426, renderers={
            -9010247504883857849: (SPRING,405341088720657556,7367,2868,BASE,6713345880020016182,True),
            8192569479394221085: (SPRING,-3786490941946813485,2511,2868,BASE,6713345880020016182,True),
            6021678322437062231: (SPRING,-215531129202754219,284,154,BASE,3635747343032837672,False),
            -2339298153273364463: (SPRING,-1811477573275391854,288,160,BASE,3635747343032837672,False),
            1577983396969432865: (SPRING,8594168516275475267,293,144,BASE,3635747343032837672,False),
        }),
    "GenericMan_A_RIG": dict(member=CITY, owner=-750620414108137809, transform=-1808023899132302137,
        sha="4fdfba7cfb69a1bd742db0964b60467cc46d801b315c18e9b81ce00aed01545d",
        lod=None, shadow=2260851172674192347, renderers={
            6078151150677369583: (BASE,3547654836310425599,3315,1960,CITY,-2243208199434059662,True),
            -3599934489235736250: (BASE,-8742291937477026835,209,114,BASE,6713345880020016182,True),
            7093301148379970586: (SPRING,-398905764407072385,324,120,CITY,-2243208199434059662,True),
        }),
}
SCENE="BuildPlayer-Springfield"
prior.PINNED[SCENE]=(prior.PREFIX+"springfield",13373790,
    "3b96e90072266f182c0fe4b362c81fec5d5f02091272939afe6686b8a98f7dc2")
REVIEW["Ruby_RIG@Springfield"]=dict(member=SCENE, owner=2401, transform=10316,
    sha="1f10558eb57ee84c6d43191f4f8902018adea623d9af5630cb4a475ff96a3add",
    ancestor_transforms=[7088,7015,7101,6870,6768],
    lod=(21575, [[21364],[21365]]),
    shadow=14111, renderers={
        21364: (SPRING,405341088720657556,7367,2868,BASE,6713345880020016182,True),
        21365: (SPRING,-3786490941946813485,2511,2868,BASE,6713345880020016182,True),
        15583: (SPRING,-215531129202754219,284,154,BASE,3635747343032837672,True),
        15471: (SPRING,-1811477573275391854,288,160,BASE,3635747343032837672,True),
        15494: (SPRING,8594168516275475267,293,144,BASE,3635747343032837672,True),
    })
need=prior.require

def vectors(raw):
    xyz=tuple(getattr(raw,i) for i in "xyz")
    need(all(math.isfinite(x) for x in xyz),"finite mesh morph vector")
    return xyz

def shapes(mesh,renderer,vertex_count):
    source=mesh.m_Shapes
    stored=list(renderer.m_BlendShapeWeights or [])
    need(all(math.isfinite(x) for x in stored),"finite serialized blend values")
    weights=list(source.fullWeights)
    need(len(weights)==len(source.shapes) and all(math.isfinite(x) for x in weights),
        "shape frame weights match")
    covered_l, channels=[],[]
    names=set()
    for curve in source.channels:
        n,start=curve.frameCount,curve.frameIndex
        need(curve.name and curve.name not in names and n>=1 and 0<=start<start+n<=len(weights),
             "unique morph channel and valid frame span")
        names.add(curve.name)
        frames=[]
        for i in range(start,start+n):
            covered_l.append(i)
            f=source.shapes[i]
            lo,hi=f.firstVertex,f.firstVertex+f.vertexCount
            need(0<=lo<=hi<=len(source.vertices),"shape delta array bounds")
            deltas=[]
            idx=set()
            for p in source.vertices[lo:hi]:
                need(0<=p.index<vertex_count and p.index not in idx,"valid unique shape point")
                idx.add(p.index)
                deltas.append([p.index,vectors(p.vertex),vectors(p.normal),vectors(p.tangent)])
            frames.append(dict(frame=i,full_weight=weights[i],has_normals=bool(f.hasNormals),
                             has_tangents=bool(f.hasTangents),deltas=deltas))
        channels.append(dict(name=curve.name,name_hash=int(curve.nameHash),frames=frames))
    need(sorted(covered_l)==list(range(len(weights))),"one source channel assignment per shape frame")
    status="explicit_serialized_values" if len(stored)==len(channels) else "weights_absent_or_different_count"
    return dict(serialized_weights=stored,source_channel_count=len(channels),channels=channels,
                shape_delta_vector_count=len(source.vertices),initial_morph_pose_verified=False,
                initial_weight_evidence=status)

def scan(index,row):
    root=index.get(row["member"],row["owner"],"GameObject")
    source_root=index.ref(root)
    tr0=index.transform(root)
    need(source_root["payload_sha256"]==row["sha"] and tr0.path_id==row["transform"],"exact source actor")
    ancestor_receipts,prefix_ids,seen_above=[],[],{tr0.path_id}
    parent_ref=index.read(tr0).m_Father
    while parent_ref.path_id:
        parent=index.resolve(parent_ref,"Transform")
        need(parent.assets_file.name==row["member"] and parent.path_id not in seen_above,"unique actor scene ancestor")
        seen_above.add(parent.path_id)
        upstream=index.read(parent)
        owner=index.resolve(upstream.m_GameObject,"GameObject")
        need(index.transform(owner) is parent and bool(index.read(owner).m_IsActive),
             "bidirectional and effectively active scene ancestors")
        prefix_ids.append(parent.path_id)
        ancestor_receipts.append(dict(owner=index.ref(owner),transform=index.ref(parent),
                                      name=index.read(owner).m_Name,active=True))
        parent_ref=upstream.m_Father
    need(prefix_ids[::-1]==row.get("ancestor_transforms",[]),"exact active actor ancestor chain")
    ancestor_receipts.reverse()
    lod_ordinals={}
    for comp in index.components(root):
        if comp.type.name=="LODGroup":
            g=index.read(comp)
            levels=[[index.resolve(q.renderer).path_id for q in a.renderers] for a in g.m_LODs]
            need(comp.path_id not in lod_ordinals and bool(g.m_Enabled),"unique enabled LOD record")
            lod_ordinals[comp.path_id]=levels
    planned={row["lod"][0]:row["lod"][1]} if row["lod"] else {}
    need(lod_ordinals==planned,"exact authored LOD membership")
    lod_index={p:i for levels in lod_ordinals.values() for i,l in enumerate(levels) for p in l}
    seen, renders, animators=set(), {}, []
    def visit(tr,parent,path):
        t=index.read(tr)
        if parent is not None:
            need(index.resolve(t.m_Father,"Transform") is parent,"bidirectional Transform hierarchy")
        need(tr.path_id not in seen and tr.assets_file.name==row["member"],"unique local Transform")
        seen.add(tr.path_id)
        go=index.resolve(t.m_GameObject,"GameObject")
        g=index.read(go)
        need(index.transform(go) is tr,"exact GameObject / Transform attachment")
        ancestor=path+[dict(name=g.m_Name,go=str(go.path_id),transform=str(tr.path_id),active=bool(g.m_IsActive))]
        for r in index.components(go):
            if r.type.name=="Animator":
                item=index.read(r)
                animators.append(dict(renderer=index.ref(r),owner=index.ref(go),enabled=bool(item.m_Enabled),
                    controller=index.ref(index.resolve(item.m_Controller))))
            if r.type.name not in ("MeshRenderer","SkinnedMeshRenderer"):
                continue
            need(r.path_id not in renders and index.resolve(index.read(r).m_GameObject,"GameObject") is go,
                 "unique renderer and exact owner")
            renders[r.path_id]=(r,go,tr,ancestor)
        for q in t.m_Children:
            visit(index.resolve(q,"Transform"),tr,ancestor)
    visit(tr0,None,[])
    need(set(renders)==set(row["renderers"])|{row["shadow"]},"every source renderer accounted for")
    proof=[]
    for rp,(member,mp,nv,nt,mat_member,mat_id,active) in row["renderers"].items():
        renderer,go,tr,ancestors=renders[rp]
        r=index.read(renderer)
        effective_active=bool(r.m_Enabled) and all(x["active"] for x in ancestors)
        need(effective_active is active,"exact authored active state")
        if renderer.type.name=="SkinnedMeshRenderer":
            mesh_ref=r.m_Mesh
        else:
            flt=[c for c in index.components(go) if c.type.name=="MeshFilter"]
            need(len(flt)==1,"exact MeshFilter")
            mesh_ref=index.read(flt[0]).m_Mesh
        mesh=index.resolve(mesh_ref,"Mesh")
        need(mesh.assets_file.name==member and mesh.path_id==mp,"exact source mesh")
        mats=[index.resolve(q,"Material") for q in r.m_Materials]
        need([(m.assets_file.name,m.path_id) for m in mats]==[(mat_member,mat_id)],"exact ordered source material")
        geom=prior.mesh_geometry(index,mesh)
        need(len(geom["vertices"])==nv and geom["counts"]==[nt],"expected bounded mesh shape")
        model=index.read(mesh)
        info=None
        if renderer.type.name=="SkinnedMeshRenderer":
            bones=[index.resolve(q,"Transform") for q in r.m_Bones]
            need(len(bones)==len(model.m_BindPose)>0 and len({b.path_id for b in bones})==len(bones)
                 and all(b.path_id in seen and b.assets_file.name==row["member"] for b in bones),
                 "exact count and local owned bone paths")
            info=dict(bone_paths=[str(b.path_id) for b in bones],
                    inverse_bind_count=len(model.m_BindPose),morphs=shapes(model,r,nv))
            if row["member"]==SCENE and rp==21364:
                need(len(info["morphs"]["channels"])==len(info["morphs"]["serialized_weights"])==7
                     and info["morphs"]["serialized_weights"]==[0.]*7,
                     "seven explicit matching neutral morph defaults on visible Ruby body")
        proof.append(dict(renderer=index.ref(renderer),mesh=index.ref(mesh),owner=index.ref(go),
                          transform=index.ref(tr), authored_ancestry=ancestors,
                          component_enabled=bool(r.m_Enabled),author_active_hierarchy=effective_active,
                          lod_ordinal=lod_index.get(rp),
                          visible_at_lod0=effective_active and lod_index.get(rp,0)==0,geometry=geom,skin=info,
                          materials=[index.ref(m) for m in mats]))
    shadow,shgo,shtr,shances=renders[row["shadow"]]
    need(index.read(shgo).m_Name=="ShadowPlane" and index.read(shadow).m_Enabled
         and len(index.read(shadow).m_Materials)==1
         and index.resolve(index.read(shadow).m_Materials[0],"Material").path_id==-2435722053037345947,
         "exact decorative shadow exclusion")
    used={(x["container"],x["path_id"]) for r in proof if r["visible_at_lod0"] for x in r["materials"]}
    absent=[r["renderer"]["path_id"] for r in proof if r["skin"] is not None and
            r["skin"]["morphs"]["initial_weight_evidence"]=="weights_absent_or_different_count"]
    return dict(root=source_root,root_transform=index.ref(tr0),actor_ancestors=ancestor_receipts,
                author_lod_groups=lod_ordinals,
                transform_count=len(seen),animators=animators,rows=proof,
                visible_distinct_non_ao_materials=len(used),runtime_verified=False,ready=False,
                holds=(["Initial blend shape values not serialized on signed renderer PathIDs "+",".join(absent)]
                       if absent else []) + ["Runtime appearance unverified"],
                separated_shadow=dict(renderer=index.ref(shadow),owner=index.ref(shgo),
                transform=index.ref(shtr),authored_ancestry=shances))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    root=args.source.resolve(strict=True)
    dest=args.output.parent.resolve(strict=True)/args.output.name
    need(not dest.is_relative_to(root),"new oracle must not modify source")
    index=prior.PinnedSource(root)
    reports={}
    for label,row in REVIEW.items():
        p=scan(index,row);reports[label]=p
        details=[dict(renderer=r["renderer"]["path_id"],mesh=r["mesh"]["path_id"],active=r["author_active_hierarchy"],
                    visible_at_lod0=r["visible_at_lod0"],vertices=len(r["geometry"]["vertices"]),
                    triangles=r["geometry"]["counts"],uvs=list(r["geometry"]["uvs"]),
                    bones=len(r["skin"]["bone_paths"]) if r["skin"] else 0,
                    blend=dict(weights=len(r["skin"]["morphs"]["serialized_weights"]),
                               channels=r["skin"]["morphs"]["source_channel_count"])
                        if r["skin"] else None) for r in p["rows"]]
        print(json.dumps(dict(asset=label,source_renderers=details,
                              visible_distinct_non_ao_materials=p["visible_distinct_non_ao_materials"]),
                         separators=(",",":")),flush=True)
    with dest.open("x",encoding="utf-8") as fh:
        json.dump(dict(schema="gdatb.next-characters-geometry-source.v1",assets=reports),
                  fh,separators=(",",":"),allow_nan=False)

if __name__=="__main__":
    main()
