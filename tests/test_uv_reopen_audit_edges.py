"""Audit point source channels when Blender has no corner for a loose vertex."""
import json
import struct
import subprocess
from pathlib import Path

from gametoblend.unity import extract
from tests.fixture import CAB, asset_info, bundle, filled, game_object, material, model, ptr, serialize, transform, version_tree


def test_loose_vertex_normal_and_tangent_roundtrip(tmp_path, required_blender):
    mesh = model("Source channels")
    data = mesh["m_VertexData"]
    rows = list(struct.iter_unpack("<10f", data["m_DataSize"]))
    rows.append((.125, .5, .125, .6, .8, 0., -.75, 1.25, .625, -.875))
    data["m_Channels"][2].update(offset=40, dimension=4)
    data["m_VertexCount"] = len(rows)
    data["m_DataSize"] = b"".join(struct.pack("<14f", *row, *((0., 0., 1., -1.) if i == len(rows) - 1
                                                              else (1., 0., 0., 1.)))
                                  for i, row in enumerate(rows))
    shader = filled(version_tree("Shader"))
    shader["m_ParsedForm"]["m_Name"] = "Standard"
    objects = {
        1: ("GameObject", game_object("Source channels", 2, 3, 4)),
        2: ("Transform", transform(1)),
        3: ("MeshFilter", {"m_GameObject": ptr(1), "m_Mesh": ptr(5)}),
        4: ("MeshRenderer", {"m_GameObject": ptr(1), "m_Enabled": True, "m_Materials": [ptr(7), ptr(7)],
                              "m_LightmapIndex": 65535, "m_LightmapIndexDynamic": 65535}),
        5: ("Mesh", mesh),
        7: ("Material", material("Fixture Standard", (.2, .8, .3, 1))),
        8: ("AssetBundle", {"m_Container": [("assets/channels.prefab", asset_info(1))]}),
        40: ("Shader", shader),
    }
    source = tmp_path / "mesh.bundle"
    source.write_bytes(bundle({CAB: (serialize(objects), 4)}))
    stage = tmp_path / "stage"
    stage.mkdir()
    result = extract(tmp_path, stage, {"unity-native": [source.name]}, selected_file=source.name)
    row = next(entry for entry in result["entries"] if entry["name"] == "Source channels")
    assert row["status"] == "BUILD", row
    specfile = stage / row["spec"]
    mesh, = json.loads(specfile.read_text())["meshes"].values()
    assert mesh["normals"][-1] == list(struct.unpack("<3f", struct.pack("<3f", .6, .8, 0.)))
    assert mesh["tangents"][-1] == [0., 0., 1., -1.]
    assert all(len(rows) - 1 not in face for face in mesh["faces"])

    probe = tmp_path / "probe.py"
    probe.write_text("""
import json
import sys
from pathlib import Path
import bpy
from mathutils import Vector

repo, stage, specfile, output = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, repo)
from gametoblend.blender_worker import build, validate
from gametoblend.common import Hold

stage, output = Path(stage), Path(output)
spec = json.loads(Path(specfile).read_text())
source, = spec["meshes"].values()
catalog = "8ec20130-d3f2-5c36-b9b5-9758a3c43fdc"
build(spec, stage, output, catalog, "pack-images-v1")
assert "geometry" in validate(spec, output, catalog)
print("Saved-file validator returned geometry PASS", flush=True)

def assert_channels(mesh):
    last = len(mesh.vertices) - 1
    assert all(loop.vertex_index != last for loop in mesh.loops)
    normal = mesh.attributes.get("UnityNormal")
    assert normal is not None, "Source loose-vertex normal was discarded despite geometry PASS"
    assert (normal.domain, normal.data_type) == ("POINT", "FLOAT_VECTOR")
    assert (normal.data[last].vector - Vector((.6, 0., .8))).length < 1e-6
    tangent = mesh.attributes["UnityTangent"]
    assert (tangent.domain, tangent.data_type) == ("POINT", "FLOAT_VECTOR")
    assert tuple(tangent.data[last].vector) == (0., 1., 0.)
    sign = mesh.attributes["UnityTangentSign"]
    assert (sign.domain, sign.data_type) == ("POINT", "FLOAT")
    assert sign.data[last].value == 1.
    assert tuple(mesh.attributes["UV0_PointXY"].data[last].vector) == (-.75, 1.25, 0.)

mesh, = [obj.data for obj in bpy.context.scene.objects if obj.type == "MESH"]
assert_channels(mesh)
mesh.attributes["UnityNormal"].data[len(mesh.vertices) - 1].vector = (1., 0., 0.)
bad = output.with_name("corrupt.blend")
bpy.ops.wm.save_as_mainfile(filepath=str(bad))
try:
    validate(spec, bad, catalog)
except Hold as exc:
    assert "Source point vertex normals changed" in str(exc), exc
else:
    raise AssertionError("Corrupted loose normal received a geometry PASS")

bpy.ops.wm.read_factory_settings(use_empty=True)
with bpy.data.libraries.load(str(output), assets_only=True, link=False) as (src, dst):
    assert len(src.collections) == 1
    dst.collections = list(src.collections)
asset, = dst.collections
bpy.context.scene.collection.children.link(asset)
mesh, = [obj.data for obj in asset.all_objects if obj.type == "MESH"]
assert_channels(mesh)
print("Loose normal, tangent, handedness and UV survive reopen and asset-only Append")
""")
    result = subprocess.run(
        [str(required_blender), "--background", "--factory-startup", "--disable-autoexec", "--threads", "2",
         "--python-exit-code", "90", "--python", str(probe), "--", str(Path(__file__).resolve().parents[1]),
         str(stage), str(specfile), str(tmp_path / "output.blend")],
        capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Loose normal, tangent, handedness and UV survive reopen and asset-only Append" in result.stdout
