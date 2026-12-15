"""Blender 5.3 corner storage quantization regression, using generated triangles."""
from math import cos, sin, tau, sqrt, dist, hypot
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "adapters/blender"))
from preview_mesh import build_geometry
from verify_geometry import verify_geometry

n=2048
verts, normals, faces, uvs = [], [], [], []
for i in range(n):
    x,y=i%64,i//64
    start=i*3
    verts.extend([(x,y,0),(x+.5,y,0),(x,y+.5,0)])
    uvs.extend([(0,0),(1,0),(0,1)])
    faces.append((start,start+1,start+2))
    for j in range(3):
        z=2*(start+j+.5)/(3*n)-1
        a=tau*(start+j)*.6180339887498949
        xy=sqrt(1-z*z)
        normals.append((cos(a)*xy,sin(a)*xy,z))
row={'name':'precision fixture','source':'owned/test.bundle','container':'CAB-fixture',
     'path_id':'-8','source_sha256':'f'*64,'result':
     {'sha256':'a'*64,'vertices':n*3,'triangles':n,'submeshes':1,'normals':True,'uv0':True}}
parsed=(verts,uvs,normals,faces,[0]*n)
bpy.ops.wm.read_factory_settings(use_empty=True)
obj=build_geometry(row,parsed)
verify_geometry(obj,row,parsed)
attr=obj.data.attributes.get("custom_normal")
assert attr is not None and attr.domain=="CORNER" and attr.data_type=="FLOAT_VECTOR"
assert max(dist(c.vector,tuple(x/hypot(*q) for x in q))
           for c,q in zip(obj.data.corner_normals,normals,strict=True)) <= 2e-4
attr.data[0].vector=(1,0,0)
obj.data.update()
try:
    verify_geometry(obj,row,parsed)
except ValueError as error:
    assert "normal[0]" in str(error), str(error)
else:
    raise AssertionError("a replaced normal passed source verification")
print("Float corner fallback preserves strict directions; wrong vector rejected.")
