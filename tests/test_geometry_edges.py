"""Per-vertex Unity data with no face corner in the Blender mesh."""
import json
import struct
import subprocess
from pathlib import Path

from tests import test_extended_uv


def test_tiny_offset_parent_preserves_renderer_pivot_after_append(tmp_path, required_blender):
    from gametoblend.pipeline import run
    from tests import fixture
    from tests.test_native_payload_integrity import scene

    objects = scene()
    objects[2][1].update(m_LocalScale=fixture.vec(.0006, .0006, .0006),
                         m_LocalPosition=fixture.vec(-8.217, -6.059, 2.31757))
    source = tmp_path / "tiny.assets"
    source.write_bytes(fixture.serialize(objects))
    _, report = run(source, tmp_path / "out", tmp_path / "history", "fixture", only="Painted panel")
    entry, = report["entries"]
    assert entry["status"] == "READY", entry.get("reasons")
    assert {"unity_transforms", "collection_append"} <= set(entry["qa"])


def test_loose_vertex_uv_survives_blend_reopen_and_asset_append(tmp_path, required_blender, monkeypatch):
    model = test_extended_uv.model

    def model_with_loose_vertex(name):
        mesh = model(name)
        data = mesh["m_VertexData"]
        data["m_VertexCount"] += 1
        # Unique UV values on a vertex that no submesh references.
        data["m_DataSize"] += struct.pack("<10f", .125, .5, .125, 0, 1, 0, -.75, 1.25, .625, -.875)
        return mesh

    monkeypatch.setattr(test_extended_uv, "model", model_with_loose_vertex)
    entry, stage, expected = test_extended_uv.authored_fixture(tmp_path)
    assert entry["status"] == "BUILD", entry
    specpath = stage / entry["spec"]
    mesh, = json.loads(specpath.read_text())["meshes"].values()
    assert mesh["uvs"] == expected
    assert max(index for face in mesh["faces"] for index in face) == len(mesh["vertices"]) - 2
    assert expected["UV0"][-1][:2] == [-.75, 1.25]
    probe = tmp_path / "probe.py"
    probe.write_text("""
import json
import sys
from pathlib import Path
import bpy

repo, stage, specpath, out = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, repo)
from gametoblend.blender_worker import build, validate, verify_source_uvs
from gametoblend.common import Hold

stage, out = Path(stage), Path(out)
spec = json.loads(Path(specpath).read_text())
source, = spec["meshes"].values()
catalog = "8ec20130-d3f2-5c36-b9b5-9758a3c43fdc"
build(spec, stage, out, catalog, "pack-images-v1")
checks = validate(spec, out, catalog)
assert "uv_layers" in checks
print("Reopen verifier returned uv_layers PASS", flush=True)

def assert_point_uv(mesh):
    last = len(mesh.vertices) - 1
    assert all(loop.vertex_index != last for loop in mesh.loops)
    for name, rows in source["uvs"].items():
        layer = mesh.attributes.get(name + "_PointXY")
        assert layer is not None, f"{name}: authored loose-vertex UV lost despite uv_layers PASS"
        assert layer.domain == "POINT" and layer.data_type == "FLOAT_VECTOR"
        assert list(layer.data[last].vector) == (rows[last][:2] + [0.0])
        assert all(tuple(uv.vector) == tuple(rows[loop.vertex_index][:2])
                   for uv, loop in zip(mesh.uv_layers[name].uv, mesh.loops, strict=True))

mesh, = [obj.data for obj in bpy.context.scene.objects if obj.type == "MESH"]
assert_point_uv(mesh)

bpy.ops.wm.read_factory_settings(use_empty=True)
with bpy.data.libraries.load(str(out), assets_only=True) as (src, dst):
    dst.collections = list(src.collections)
asset, = dst.collections
bpy.context.scene.collection.children.link(asset)
mesh, = [obj.data for obj in asset.all_objects if obj.type == "MESH"]
assert_point_uv(mesh)
verify_source_uvs(mesh, source)
mesh.attributes["UV0_PointXY"].data[len(mesh.vertices) - 1].vector.x = 0.0
try:
    verify_source_uvs(mesh, source)
except Hold as exc:
    assert "UV0 point XY values changed" in str(exc), exc
else:
    raise AssertionError("Loose vertex UV corruption went undetected")
print("Exact loose-vertex UV XY after reopen and asset-only Append")
""")
    result = subprocess.run(
        [str(required_blender), "--background", "--factory-startup", "--disable-autoexec", "--threads", "2",
         "--python-exit-code", "90", "--python", str(probe), "--", str(Path(__file__).resolve().parents[1]),
         str(stage), str(specpath), str(tmp_path / "out.blend")],
        capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Exact loose-vertex UV XY after reopen and asset-only Append" in result.stdout
