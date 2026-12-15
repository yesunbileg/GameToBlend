"""Source-vs-stage rejects changes to original skin, shape and scene placement."""
import copy
import hashlib
import json
import unittest
from compare_character_spec import compare

def ref(i,kind):
    return {"source":"mognol/input","member":"CAB-test","path_id":str(i),"type":kind}

def uid(row):
    return hashlib.sha256(json.dumps([[row["source"],row["member"]],int(row["path_id"]),row["type"]],
                                     separators=(",",":")).encode()).hexdigest()[:24]

def fixture():
    go,tr,ren,mesh,mat,clip=ref(-1,"GameObject"),ref(2,"Transform"),ref(3,"SkinnedMeshRenderer"),ref(4,"Mesh"),ref(5,"Material"),ref(6,"AnimationClip")
    t={"position":[0.,0.,0.],"rotation":[0.,0.,0.,1.],"scale":[1.,1.,1.]}
    bind=[[[int(a==b) for a in range(4)]for b in range(4)]]
    ws=[[[0,1.]]for _ in range(3)]
    shapes=[{"name":"chin","hash":1,"frames":[{"deltas":[[0,[0,0,1],[0,0,0],[0,0,0]]],"normal":False,"tangent":False,"weight":100.}]}]
    body=dict(renderer=ren,mesh=mesh,material_slots=[mat],node="2",enabled=True,active_in_source=True,
              vertex_count=3,submesh_triangles=[1],
              skin=dict(ordered_joints=["2"],inverse_bind=bind,positive_weights=ws,
                        source_morph_shapes=shapes,serialized_morph_weights=[]))
    p=dict(schema="gdatb.next-character-source.v1",ready=False,runtime_verified=False,
           model=go,root_transform=tr,parent_chain=[dict(active_self=True,transform_values=t)],
           nodes={"2":dict(transform=tr,owner=go,name="Fixture",parent=None,transform_values=t,active=True,active_self=True)},
           renderers=[body],action=dict(clip=clip,sample_rate=30,stop=0.5,source_tracks=[["2",1]]))
    v=dict(id=uid(ren),mesh=uid(mesh),materials=[uid(mat)],enabled=True,blend_weights=[0.],
           skin={"bones":[uid(tr)],"bind":bind,"weights":ws})
    press=dict(id=uid(tr),game_object=uid(go),name="Fixture",parent=None,active=True,active_self=True,**t,renderers=[v])
    q=dict(asset=dict(id=uid(go)),nodes=[press],
           meshes={uid(mesh):dict(vertices=[[0,0,0],[1,0,0],[0,1,0]],faces=[[0,1,2]],slots=[0],blend_shapes=shapes)},
           actions=[dict(id=uid(clip),owner=uid(tr),sample_rate=30,duration=0.5,wrap=1,
                         curves=[dict(node=uid(tr),path="location")])])
    return copy.deepcopy(p),copy.deepcopy(q)

class CrossGate(unittest.TestCase):
    def test_exact_stage(self):
        a,b=fixture()
        self.assertEqual(compare(a,b)["positive_weight_rows"],3)

    def test_nonidentity_cannot_be_dropped(self):
        a,b=fixture()
        a["parent_chain"][0]["transform_values"]["position"]=[1.,0.,0.]
        with self.assertRaises(ValueError): compare(a,b)

    def test_morph_and_skin_changes_hold(self):
        a,b=fixture()
        r=b["nodes"][0]["renderers"][0]
        r["skin"]["weights"][0][0][1]=.5
        with self.assertRaises(ValueError): compare(a,b)
        a,b=fixture()
        next(iter(b["meshes"].values()))["blend_shapes"][0]["frames"][0]["deltas"][0][1][2]=100.
        with self.assertRaises(ValueError): compare(a,b)

    def test_no_guessed_or_duplicate_targets(self):
        a,b=fixture()
        b["actions"][0]["curves"].append(copy.copy(b["actions"][0]["curves"][0]))
        with self.assertRaises(ValueError): compare(a,b)
        a,b=fixture()
        b["actions"][0]["curves"][0]["path"]="scale"
        with self.assertRaises(ValueError): compare(a,b)
