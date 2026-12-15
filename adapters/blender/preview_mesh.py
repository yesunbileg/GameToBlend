"""Explicit Blender boundary: geometry-only samples; no material/rig invention."""
import bpy
import sys,json,hashlib
from pathlib import Path
def parse_obj(path):
    v=[];uv=[];normals=[];faces=[];groups=[];group=0
    for line in path.open():
        a=line.split()
        if not a:continue
        if a[0]=="v":v.append(tuple(map(float,a[1:])))
        elif a[0]=="vt":uv.append(tuple(map(float,a[1:])))
        elif a[0]=="vn":normals.append(tuple(map(float,a[1:])))
        elif a[0]=="g":group=int(a[1].removeprefix("submesh_"))
        elif a[0]=="f":
            faces.append(tuple(int(x.split("/")[0])-1 for x in a[1:]))
            groups.append(group)
    return v,uv,normals,faces,groups

def main():
    mode,selection,source_dir,output=sys.argv[sys.argv.index("--")+1:]
    selection=json.loads(Path(selection).read_text())
    source_dir=Path(source_dir).resolve(); output=Path(output).resolve()
    if mode=="export":output.mkdir(exist_ok=False)
    reports=[]
    for r in selection:
        f=source_dir/r["result"]["file"]; assert f.is_file()
        assert hashlib.sha256(f.read_bytes()).hexdigest()==r["result"]["sha256"]
        dst=output/(f.stem+".blend")
        verts,uv,norms,faces,groups=parse_obj(f)
        assert len(verts)==r["result"]["vertices"] and len(faces)==r["result"]["triangles"]
        if mode=="export":
            assert not dst.exists()
            bpy.ops.wm.read_factory_settings(use_empty=True)
            name=r["name"] or f.stem
            mesh=bpy.data.meshes.new(name)
            mesh.from_pydata(verts,[],faces)
            mesh.update()
            obj=bpy.data.objects.new(name,mesh)
            bpy.context.collection.objects.link(obj)
            if uv:
                layer=mesh.uv_layers.new(name="UV0")
                for loop in mesh.loops:layer.data[loop.index].uv=uv[loop.vertex_index]
            if norms:
                for polygon in mesh.polygons:polygon.use_smooth=True
                mesh.normals_split_custom_set_from_vertices(norms)
            # Keep exact submesh membership without fabricating material slots.
            attr=mesh.attributes.new(name="unity_submesh",type="INT",domain="FACE")
            for i,g in enumerate(groups):attr.data[i].value=g
            obj["gda_state"]="GEOMETRY_PREVIEW"
            obj["gda_source"]=r["source"]
            obj["gda_container"]=r["container"]
            obj["gda_path_id"]=str(r["path_id"])
            obj["gda_source_sha256"]=r["source_sha256"]
            obj["gda_obj_sha256"]=r["result"]["sha256"]
            bpy.context.view_layer.objects.active=obj;obj.select_set(True)
            bpy.ops.wm.save_as_mainfile(filepath=str(dst),compress=True)
        elif mode=="verify":
            bpy.ops.wm.open_mainfile(filepath=str(dst))
            objects=list(bpy.context.scene.objects);assert len(objects)==1
            obj=objects[0];mesh=obj.data
            assert obj["gda_state"]=="GEOMETRY_PREVIEW" and obj["gda_path_id"]==str(r["path_id"])
            assert obj["gda_source_sha256"]==r["source_sha256"] and obj["gda_obj_sha256"]==r["result"]["sha256"]
            assert len(mesh.vertices)==len(verts) and len(mesh.polygons)==len(faces)
            assert all(abs(a-b)<=1e-6*max(1,abs(b)) for v,ref in zip(mesh.vertices,verts) for a,b in zip(v.co,ref))
            assert all(tuple(p.vertices)==f for p,f in zip(mesh.polygons,faces))
            if uv:
                layer=mesh.uv_layers["UV0"]
                assert all(abs(a-b)<=1e-6*max(1,abs(b)) for loop in mesh.loops for a,b in zip(layer.data[loop.index].uv,uv[loop.vertex_index]))
            assert [a.value for a in mesh.attributes["unity_submesh"].data]==groups
            reports.append(dict(name=r["name"],file=dst.name,vertices=len(verts),faces=len(faces),sha256=hashlib.sha256(dst.read_bytes()).hexdigest(),status="GEOMETRY_REOPEN_PASS",limitations="No prefab assembly, materials, skinning, animation or transform conversion"))
        else:raise ValueError(mode)
    if mode=="verify":
        with (output/"verification.json").open("x") as f:json.dump(reports,f,indent=2)
        print("VERIFIED",len(reports))
if __name__=="__main__":main()
