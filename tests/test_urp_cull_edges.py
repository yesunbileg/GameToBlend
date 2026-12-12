"""Authored Unity URP Lit face visibility may not silently become READY."""

import json
import os
from pathlib import Path
import subprocess

from PIL import Image
import pytest

from gametoblend.common import Hold
from gametoblend.materials import URP_LIT, plan_material
from gametoblend.unity import extract
from tests import fixture


def make_plan(floats=None, ints=None, *, preview=False, shader=URP_LIT):
    def no_texture(*_):
        pytest.fail("the synthetic culling material has no source texture")

    return plan_material(
        "id", "Cull Surface", shader, "shader", textures={},
        floats=floats or {}, ints=ints or {}, colors={"_BaseColor": (1, 1, 1, 1)},
        keywords=[], render_queue=-1, preview=preview, resolve_texture=no_texture,
    )


@pytest.mark.parametrize("value, mode", [(1, "Front"), (2, "Back")])
def test_urp_directional_cull_requires_explicit_preview(value, mode):
    with pytest.raises(Hold, match=rf"_Cull {mode}.*requires review"):
        make_plan({"_Cull": value})
    spec = make_plan(ints={"_Cull": value}, preview=True)
    assert spec["approximation"]["cull"] == {"mode": mode, "scope": "rendered_surface_only"}
    assert spec["original"]["ints"]["_Cull"] == value


@pytest.mark.parametrize("floats, ints", [
    ({"_Cull": 1.5}, {}), ({"_Cull": 3}, {}), ({"_Cull": -1}, {}),
    ({"_Cull": 1}, {"_Cull": 2}),
])
@pytest.mark.parametrize("preview", [False, True])
def test_unverified_cull_values_are_held(floats, ints, preview):
    with pytest.raises(Hold, match="_Cull"):
        make_plan(floats, ints, preview=preview)


def test_off_unset_and_standard_do_not_gain_directional_preview():
    for kwargs in ({"floats": {"_Cull": 0}, "ints": {"_Cull": 0}},
                   {}, {"floats": {"_Cull": 2}, "shader": "Standard"}):
        assert make_plan(**kwargs)["approximation"] is None


@pytest.mark.parametrize("value, preview, expected", [
    (0, False, "BUILD"), (1, False, "HOLD"), (2, False, "HOLD"),
    (1, True, "BUILD"), (2, True, "BUILD"),
])
def test_authored_native_unity_cull_extract_policy(tmp_path, monkeypatch, value, preview, expected):
    serialize = fixture.serialize

    def authored_cull(objects, *args, **kwargs):
        for path in (41, 42):
            if path in objects:
                props = objects[path][1]["m_SavedProperties"]
                props["m_Floats"] = props["m_Floats"] + [("_Cull", float(value))]
                props["m_TexEnvs"] = [("_BaseMap", data) for _, data in props["m_TexEnvs"]]
                props["m_Colors"] = [("_BaseColor", data) for _, data in props["m_Colors"]]
        return serialize(objects, *args, **kwargs)

    monkeypatch.setattr(fixture, "serialize", authored_cull)
    source = fixture.make_fixture(tmp_path / "input", shader_name=URP_LIT)
    stage = tmp_path / "stage"
    stage.mkdir()
    native = sorted(path.name for path in source.glob("*.bundle"))
    result = extract(source, stage, {"unity-native": native}, only="Survey Beacon", material_preview=preview)
    asset, = result["entries"]
    assert asset["status"] == expected, asset
    if expected == "BUILD":
        candidate = json.loads((stage / asset["spec"]).read_text())
        assert {mat["original"]["floats"]["_Cull"] for mat in candidate["materials"].values()} == {value}
        assert {mat["cull"] for mat in candidate["materials"].values()} == {("Off", "Front", "Back")[value]}
        assert all(bool(mat["approximation"]) == preview for mat in candidate["materials"].values())


# Convert opposite authored Unity winding through the real mesh worker. After
# reopening, render the actual material output (no replacement shader) from
# the same camera onto a transparent world in both material-aware engines.
BLENDER_SCRIPT = """
import json
from pathlib import Path
import sys

import bpy

root, temporary = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, root)
from gametoblend.blender_worker import assign_material, create_mesh, verify_material
from tests.blender_render import set_probe_engine

tmp = Path(temporary)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
specs = json.loads((tmp / "material-specs.json").read_text())
for row, spec in enumerate(specs):
    spec["id"] = str(row)
    material = assign_material(spec, {}, {})
    y = 2 - 2 * row
    for x, front in ((-1, True), (1, False)):
        vertices = [(x+dx, 0, y+dy) for dx, dy in ((-.7,-.7), (.7,-.7), (.7,.7), (-.7,.7))]
        face = [3, 2, 1, 0] if front else [0, 1, 2, 3]
        mesh = create_mesh(dict(name="Authored surface", id=f"{row}:{x}", vertices=vertices,
                                faces=[face], normals=[], colors=[], tangents=[], uvs={}))
        assert (mesh.polygons[0].normal.z > 0) == front
        mesh.materials.append(material)
        scene.collection.objects.link(bpy.data.objects.new(mesh.name, mesh))

camera = bpy.data.objects.new("Probe Camera", bpy.data.cameras.new("Probe Camera"))
scene.collection.objects.link(camera)
camera.location = (0, 0, 6)
camera.data.type = "ORTHO"
camera.data.ortho_scale = 6
scene.camera = camera
scene.render.resolution_x = scene.render.resolution_y = 60
scene.render.resolution_percentage = 100
scene.render.film_transparent = True
scene.render.image_settings.color_mode = "RGBA"
archive = str(tmp / "cull-fixture.blend")
bpy.ops.wm.save_as_mainfile(filepath=archive)
bpy.ops.wm.open_mainfile(filepath=archive, load_ui=False, use_scripts=False)
for spec in specs:
    material = next(m for m in bpy.data.materials if m.get("unity_id") == spec["id"])
    verify_material(material, spec, {})

scene = bpy.context.scene
for engine in ("CYCLES", "BLENDER_EEVEE"):
    set_probe_engine(scene, engine)
    scene.cycles.samples = 4
    scene.eevee.taa_render_samples = 8
    scene.render.filepath = str(tmp / f"{engine}.png")
    bpy.ops.render.render(write_still=True)
"""


def test_reopened_materials_render_only_the_source_facing_sides(tmp_path, required_blender):
    specs = [make_plan({"_Cull": v}, preview=True) for v in (0, 1, 2)]
    (tmp_path / "material-specs.json").write_text(json.dumps(specs), encoding="utf-8")
    result = subprocess.run(
        [str(required_blender), "-b", "--factory-startup", "--disable-autoexec", "-t", "1",
         "--python-exit-code", "73", "--python-expr", BLENDER_SCRIPT, "--",
         str(Path(__file__).resolve().parents[1]), str(tmp_path)],
        env={**os.environ, "HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache"),
             "XDG_CONFIG_HOME": str(tmp_path / "config")},
        capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stdout[-5000:] + result.stderr[-3000:]
    for engine in ("CYCLES", "BLENDER_EEVEE"):
        with Image.open(tmp_path / f"{engine}.png") as rendered:
            strip = [rendered.convert("RGBA").getpixel((x, y))[3] for y in (10, 30, 50) for x in (20, 40)]
        assert strip == [255, 255, 0, 255, 255, 0], (engine, strip)
