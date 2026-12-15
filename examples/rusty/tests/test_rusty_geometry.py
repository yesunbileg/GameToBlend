"""Synthetic tests for the checker itself, not source/Blender acceptance."""
import copy
import struct
import unittest
from source_geometry import decode_triangles, decode_vertex_channels
from verify_rusty_geometry import audit_packet

def reference(pid,kind):
    return dict(path_id=str(pid),class_name=kind,file="base",container="CAB-fixture")

def unit():
    d,nodes,meshes={},[],{}
    facts=[]
    def add(r):
        uid=f'{r["class_name"]}_{r["path_id"]}'
        d[uid]=dict(id=uid,path_id=r["path_id"], **{"class":r["class_name"]},
                    file=r["file"],container_chain=[r["container"]])
        return uid
    root=reference(3,"GameObject")
    root_id=add(root)
    for i in (80,90,100):
        shown=i!=100
        rr=reference(i,"MeshRenderer" if i==90 else "SkinnedMeshRenderer")
        m=reference(i+1,"Mesh")
        mat=reference(104 if i==100 else i+2,"Material")
        owner=reference(i+3,"GameObject")
        t=reference(i+4,"Transform")
        g=dict(vertices=[[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]],
            faces=[[0,1,2]],normals=[[0.,0.,1.]]*3,
            uvs={"UV0":[[0.,0.],[1.,0.],[0.,1.]]},slots=[0],counts=[1])
        t0,owner_id,r0,m0,mat0=map(add,(t,owner,rr,m,mat))
        meshes[m0]=dict(id=m0,submeshes=1,**copy.deepcopy(g))
        nodes.append(dict(id=t0,game_object=owner_id,renderers=[
            dict(id=r0,mesh=m0,materials=[mat0],enabled=shown,component_enabled=True,lod_visible=shown,
                 skin=dict(bind=True) if i!=90 else None)]))
        facts.append(dict(renderer=rr,transform=t,owner=owner,mesh=m,materials=[mat],visible_lod0=shown,g=g))
    return dict(schema="gdatb.rusty.geometry-source.v1",root=root,rows=facts),dict(asset=dict(id=root_id),
                    dependencies=d,nodes=nodes,meshes=meshes)

class CheckerTests(unittest.TestCase):
    def test_good(self):
        o,s=unit()
        self.assertEqual(len(audit_packet(o,s)),3)
        s["nodes"].pop()
        self.assertEqual(len(audit_packet(o,s)),2)
    def test_missing_actual_body_fails(self):
        o,s=unit()
        s["nodes"].pop(0)
        with self.assertRaisesRegex(ValueError,"LOD0 body"):
            audit_packet(o,s)
    def test_wrong_uv_winding_owner_slots_or_visibility_fail(self):
        for change in ('uvs','faces','owner','slots','material','visibility'):
            with self.subTest(change=change):
                o,s=unit()
                n=s["nodes"][0]; r=n["renderers"][0]
                m=s["meshes"][r["mesh"]]
                if change=="uvs": m["uvs"]["UV0"][0][0]=1.
                elif change=="faces":m["faces"][0][0],m["faces"][0][1]=m["faces"][0][1],m["faces"][0][0]
                elif change=="owner":n["game_object"]=s["nodes"][1]["game_object"]
                elif change=="slots":m["slots"][0]=1
                elif change=="material":r["materials"]=s["nodes"][1]["renderers"][0]["materials"]
                else:r["enabled"]=False
                with self.assertRaisesRegex(ValueError,"independent geometry mismatch"):
                    audit_packet(o,s)
    def test_two_face_used_material_ids_required(self):
        o,s=unit()
        o["rows"][1]["materials"]=o["rows"][0]["materials"]
        s["nodes"][1]["renderers"][0]["materials"]=s["nodes"][0]["renderers"][0]["materials"]
        with self.assertRaisesRegex(ValueError,"two face-used"):
            audit_packet(o,s)

class DecoderTests(unittest.TestCase):
    def test_three_streams_and_bounded_triangle_offsets(self):
        b=struct.pack("<6f",1,2,3,0,0,1)+b"\0"*8+struct.pack("<4f",.25,.5,2,3)
        c=[(0,0,0,3),(0,12,0,3),(0,0,0,0),(0,0,0,0),(1,0,0,2),(1,8,0,2)]
        self.assertEqual(decode_vertex_channels(b,1,c), ([(1.,2.,3.)],[(0.,0.,1.)],
                                                          {"UV0":[(.25,.5)],"UV1":[(2.,3.)]}))
        raw=struct.pack("<6H",0,1,2,0,1,2)
        self.assertEqual(decode_triangles(raw,2,[(0,3,0,0),(6,3,0,3)],6),
                         ([(0,1,2),(3,4,5)],[0,1],[1,1]))
        for sm in [[(1,3,0,0)],[(0,3,0,0),(0,3,0,3)],[(0,3,0,7)],[(0,3,1,0)]]:
            with self.subTest(sm=sm),self.assertRaises(ValueError):
                decode_triangles(raw,2,sm,6)
    def test_reject_nonfinite_and_overlap(self):
        c=[(0,0,0,3),(0,12,0,3),(0,0,0,0),(0,0,0,0),(0,24,0,2)]
        raw=struct.pack("<8f",1,2,3,0,0,1,0,float("nan"))
        with self.assertRaisesRegex(ValueError,"nonfinite"):
            decode_vertex_channels(raw,1,c)
        c[4]=(0,20,0,2)
        with self.assertRaisesRegex(ValueError,"overlap"):
            decode_vertex_channels(raw,1,c)

if __name__=="__main__":
    unittest.main()
