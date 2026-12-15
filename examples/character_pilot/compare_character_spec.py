"""Compare an independently regenerated character proof with a private builder spec.

Both input files must be trusted local outputs. This checks exact handoff
identity, hierarchy, skin/morph and Action targets, not evaluated Blender poses,
shader pixels, or full Unity gameplay.
"""
import argparse
import hashlib
import json
from pathlib import Path

IDENTITY = dict(position=[0.,0.,0.],rotation=[0.,0.,0.,1.],scale=[1.,1.,1.])
CHANNEL = {1:"location",2:"rotation_quaternion",3:"scale"}


def require(v, label):
    if not v:
        raise ValueError(label)


def unique(items, key):
    out={}
    for row in items:
        k=key(row)
        require(k not in out, "duplicate staged identity")
        out[k]=row
    return out


def uid(ref):
    pid=int(ref["path_id"])
    require(str(pid)==ref["path_id"] and pid!=0 and -(1<<63)<=pid<(1<<63),
            "expected signed source PathID string")
    x=[[ref["source"],ref["member"]],pid,ref["type"]]
    return hashlib.sha256(json.dumps(x,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()[:24]


def compare(proof,spec):
    require(proof["schema"]=="gdatb.next-character-source.v1" and proof["ready"] is False
            and proof["runtime_verified"] is False and spec["asset"]["id"]==uid(proof["model"]),
            "mixed or non-scoped source proof")
    require(all(x["active_self"] is True and x["transform_values"]==IDENTITY for x in proof["parent_chain"]),
            "a nonidentity or inactive scene ancestor was omitted")
    source_nodes=proof["nodes"]
    nn=unique(spec["nodes"],lambda x:x["id"])
    require(set(nn)=={uid(x["transform"])for x in source_nodes.values()},
            "staged Transform set differs")
    for row in source_nodes.values():
        out=nn[uid(row["transform"])]
        parent=uid(source_nodes[row["parent"]]["transform"]) if row["parent"] else None
        require(out["name"]==row["name"] and out["game_object"]==uid(row["owner"]) and out["parent"]==parent
                and out["active"] is row["active"] and out["active_self"] is row["active_self"]
                and all(out[k]==row["transform_values"][k]for k in IDENTITY),
                "staged Transform parent, state, or TRS differs")
    ids=unique(proof["renderers"],lambda r:uid(r["renderer"]))
    flat=[(n["id"],r)for n in nn.values() for r in n["renderers"]]
    out=unique(flat,lambda pair:pair[1]["id"])
    require(set(out)==set(ids),"staged renderer set differs")
    weights=binds=morphs=0
    mats=set()
    for k,row in ids.items():
        owner,r=out[k]
        require(owner==uid(source_nodes[row["node"]]["transform"])
                and r["mesh"]==uid(row["mesh"]) and r["enabled"] is row["enabled"] is True
                and row["active_in_source"] is True and r["materials"]==[uid(f) for f in row["material_slots"]],
                "staged renderer, mesh, owner, or material pointer differs")
        m=spec["meshes"][r["mesh"]]
        require(len(m["vertices"])==row["vertex_count"] and len(m["faces"])==sum(row["submesh_triangles"])
                and len(m["faces"])==len(m["slots"])
                and [m["slots"].count(j)for j in range(len(r["materials"]))]==row["submesh_triangles"],
                "staged geometry counts or occupied slots differ")
        mats.update(r["materials"])
        a=row.get("skin")
        if a is None:
            require(r["skin"] is None and not m["blend_shapes"],
                    "rigid source attachment changed deformation type")
            continue
        sk=r["skin"]
        expected=a["serialized_morph_weights"] or [0.]*len(a["source_morph_shapes"])
        require(sk["bones"]==[uid(source_nodes[i]["transform"])for i in a["ordered_joints"]]
                and sk["bind"]==a["inverse_bind"] and sk["weights"]==a["positive_weights"]
                and r["blend_weights"]==expected and m["blend_shapes"]==a["source_morph_shapes"],
                "staged bind order, weights, or morph data differs")
        weights+=len(sk["weights"]);binds+=len(sk["bind"]);morphs+=len(m["blend_shapes"])
    a=proof["action"]
    action,=spec["actions"]
    expect={(uid(source_nodes[k]["transform"]),CHANNEL[t])for k,t in a["source_tracks"]}
    observed={(b["node"],b["path"])for b in action["curves"]}
    require(action["id"]==uid(a["clip"]) and action["owner"]==uid(proof["root_transform"])
            and action["duration"]==a["stop"] and action["sample_rate"]==a["sample_rate"] and action["wrap"]==1
            and len(expect)==len(a["source_tracks"])==len(action["curves"]) and expect==observed,
            "staged Action has mismatched scope, timing, or target pairs")
    return dict(mode="PRIVATE_STAGE_SOURCE_MATCH",nodes=len(nn),active_renderers=len(ids),materials=len(mats),
                positive_weight_rows=weights,bind_matrices=binds,morph_shapes=morphs,
                transform_targets=len(observed),ready=False,runtime_verified=False)


def read(path):
    require(path.is_file() and not path.is_symlink() and 0<path.stat().st_size<=16<<20,"not a bounded local packet")
    with path.open("rb") as f: buf=f.read((16<<20)+1)
    require(0<len(buf)<=16<<20,"source stage packet exceeds read cap")
    def constant(_):raise ValueError("non-finite stage number")
    def pairs(seq):
        out=dict(seq)
        require(len(out)==len(seq),"duplicate stage field")
        return out
    return json.loads(buf,parse_constant=constant,object_pairs_hook=pairs),hashlib.sha256(buf).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("proof",type=Path)
    p.add_argument("spec",type=Path)
    a=p.parse_args()
    try:
        o,s=read(a.proof); stage,t=read(a.spec)
        print(json.dumps(dict(compare(o,stage),proof_sha256=s,stage_sha256=t),separators=(",",":")))
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError) as e:
        p.exit(1,f"HOLD: {e}\n")


if __name__=="__main__":
    main()
