"""Exercise Blender's two custom-normal storage formats on source geometry."""
import subprocess
from pathlib import Path


def test_recover_normal_encoding_without_relaxing_comparison(tmp_path, required_blender):
    blender = required_blender
    probe = tmp_path / "probe.py"
    probe.write_text("""
import sys

import bpy
from mathutils import Vector

repo, build = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, repo)
from gametoblend.blender_worker import axes, close_flat, create_mesh, verify_source_normals
from gametoblend.common import Hold

def spec(name, vertices, normals):
    return dict(name=name, id=name, vertices=[axes(v) for v in vertices], faces=[[2, 1, 0]],
                normals=[axes(n) for n in normals], uvs={}, colors=[], tangents=[])

slender = spec(
    "Precision",
    [(0, 0, 0), (0, 0, 1), (0.00020786379995581337, 0, 1.56230262803799)],
    [(-0.8090561628341675, 0.5593818426132202, -0.18033310770988464),
     (-0.011925950646400452, -0.16374439001083374, 0.9864306449890137),
     (0.9457936882972717, 0.3185197412967682, -0.06339956820011139)],
)

def assert_result(mesh, source, encoding):
    verify_source_normals(mesh, source["normals"])
    assert mesh.has_custom_normals
    # Blender 4.3 stores its legacy layer outside the generic attribute API.
    if bpy.app.version >= (5, 1, 2) or "custom_normal" in mesh.attributes:
        assert mesh.attributes["custom_normal"].domain == "CORNER"
        assert mesh.attributes["custom_normal"].data_type == encoding
    assert list(mesh.polygons[0].vertices) == [0, 1, 2]
    for normal, loop in zip(mesh.corner_normals, mesh.loops, strict=True):
        expected = Vector(axes(source["normals"][loop.vertex_index])).normalized()
        assert close_flat(normal.vector, expected, tol=0.0012)

standard = spec("Standard", [(0,0,0), (1,0,0), (0,1,0)], [(0,0,1), (.6,0,.8), (0,.6,.8)])
padded = standard | {"name": "Padded", "normals": [(*n, 0.) for n in standard["normals"]]}
cases = [(standard, "INT16_2D"), (padded, "INT16_2D")]
if bpy.app.version >= (5, 1, 2):
    cases.append((slender, "FLOAT_VECTOR"))
else:
    try:
        create_mesh(slender)
    except Hold as exc:
        message = str(exc)
        assert "Precision" in message and "corner 1 (vertex 1)" in message, message
        assert "tolerance 0.0012" in message and bpy.app.version_string in message, message
        assert "Blender 5.1.2 or newer" in message and "float corner normals" in message, message
    else:
        raise AssertionError("Accepted legacy normal encoding outside tolerance")

for malformed in ([slender["normals"][0]], [(0, 0, 0)] * 3, [(1, 0, 0, 1)] * 3,
                  [(1, 0, 0), (1, 0, 0, 0), (1, 0, 0)],
                  [(float("nan"), 1, 0)] * 3, [(1, 0)] * 3):
    try:
        create_mesh(slender | {"normals": malformed})
    except Hold:
        pass
    else:
        raise AssertionError("Malformed normals accepted")

asset = bpy.data.collections.new("Precision")
asset.asset_mark()
for source, encoding in cases:
    mesh = create_mesh(source)
    assert_result(mesh, source, encoding)
    asset.objects.link(bpy.data.objects.new(source["name"], mesh))
bpy.context.scene.collection.children.link(asset)
bpy.ops.wm.save_as_mainfile(filepath=build)
bpy.ops.wm.open_mainfile(filepath=build, use_scripts=False)
for source, encoding in cases:
    assert_result(bpy.data.objects[source["name"]].data, source, encoding)
bpy.ops.wm.read_factory_settings(use_empty=True)
with bpy.data.libraries.load(build, link=False, assets_only=True) as (src, dst):
    assert "Precision" in src.collections
    dst.collections = ["Precision"]
asset, = dst.collections
bpy.context.scene.collection.children.link(asset)
bpy.context.view_layer.update()
for source, encoding in cases:
    obj = asset.objects[source["name"]]
    assert_result(obj.data, source, encoding)
    assert_result(obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data, source, encoding)
    try:
        verify_source_normals(obj.data, [(1, 0, 0)] * 3)
    except Hold as exc:
        assert "Source vertex normals changed" in str(exc), str(exc)
    else:
        raise AssertionError("Accepted changed normals after Append")
print("normal precision: reopened and appended without tolerance change")
""")
    result = subprocess.run(
        [str(blender), "--background", "--threads", "2", "--factory-startup", "--disable-autoexec",
         "--python-exit-code", "90", "--python", str(probe), "--",
         str(Path(__file__).resolve().parents[1]), str(tmp_path / "precision.blend")],
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "normal precision: reopened and appended" in result.stdout
