"""Compiled Unity renderer shadow modes are not interchangeable."""
import json
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from gametoblend.analyzer import analyze
from gametoblend.pipeline import run
from gametoblend.unity import extract
from tests.fixture import make_fixture
from tests.test_renderer_visibility import set_renderer_options


@pytest.mark.parametrize(("path_id", "name"), [(4, "Survey Beacon"), (12, "Calibration Beacon")])
def test_compiled_shadow_off_is_preserved_in_spec(tmp_path, monkeypatch, path_id, name):
    set_renderer_options(monkeypatch, path_id, m_CastShadows=0)
    source = make_fixture(tmp_path / "input")
    _, root, probe = analyze(source)
    stage = tmp_path / "stage"
    stage.mkdir()
    result = extract(root, stage, probe["files"], selected_file=probe["selected_file"], only=name)
    entry, = [entry for entry in result["entries"] if entry["name"] == name]
    assert entry["status"] == "BUILD", entry
    spec = json.loads((stage / entry["spec"]).read_text())
    renderer, = [renderer for node in spec["nodes"] for renderer in node["renderers"]
                 if spec["dependencies"][renderer["id"]]["path_id"] == str(path_id)]
    assert renderer["cast_shadows_mode"] == 0


def test_shadow_off_through_isolated_pipeline(tmp_path, monkeypatch):
    set_renderer_options(monkeypatch, 4, m_CastShadows=0)
    source = make_fixture(tmp_path / "input", hidden_child=True)
    library, index = run(source, tmp_path / "out", tmp_path / "history.db", "Shadows",
                         only="Survey Beacon")
    entry, = [entry for entry in index["entries"] if entry["name"] == "Survey Beacon"]
    assert entry["status"] == "READY", entry
    assert "source_shadow_cast_off" in entry["qa"]
    assert (library / entry["file"]).is_file()


def test_shadow_off_after_reopen_and_append(tmp_path, required_blender):
    probe = tmp_path / "probe_shadow.py"
    probe.write_text("""
import bpy
import json
import sys
from pathlib import Path
from mathutils import Vector

project, results = map(Path, sys.argv[sys.argv.index("--") + 1:])
sys.path.insert(0, str(project))
from gametoblend.blender_worker import shadow_off_material
from tests.blender_render import set_probe_engine

# Exercise Blender shader helper with original synthetic geometry, not asset decoders.
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
collection = bpy.data.collections.new("Shadow Fixture")
scene.collection.children.link(collection)
base = bpy.data.materials.new("Shared Source Material")
base.use_nodes = True
base["unity_id"] = "source-mat"
base.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (.7, .01, .01, 1)
variant = shadow_off_material(base)
for mode, material, location in [(0, variant, (0, 0, .8)), (1, base, (12, 0, .8)),
                                 (1, base, (15, 0, .8))]:
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    caster = bpy.context.object
    caster.data.materials.append(material)
    caster["unity_cast_shadows_mode"] = mode
    caster.visible_shadow = mode != 0
    for old_collection in list(caster.users_collection):
        old_collection.objects.unlink(caster)
    collection.objects.link(caster)
input = results / "shadow-fixture.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(input))
bpy.ops.wm.open_mainfile(filepath=str(input), use_scripts=False)
renderer = next(obj for obj in bpy.data.objects if obj.get("unity_cast_shadows_mode") == 0)
check = lambda obj: [obj["unity_cast_shadows_mode"], obj.visible_shadow, obj.visible_camera, obj.hide_render]
def check_shared_material_scope():
    other_renderers = [obj for obj in bpy.data.objects if obj.get("unity_cast_shadows_mode") == 1]
    assert len(other_renderers) == 2
    for on in other_renderers:
        assert on.visible_shadow
        for on_slot, off_slot in zip(on.material_slots, renderer.material_slots, strict=True):
            assert on_slot.material["unity_id"] == off_slot.material["unity_id"]
            assert on_slot.material != off_slot.material
            assert on_slot.material.node_tree.nodes.get("Source Shadow Off Switch") is None

check_shared_material_scope()
reopened = check(renderer)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
with bpy.data.libraries.load(str(input)) as (available, incoming):
    incoming.collections = ["Shadow Fixture"]
scene.collection.children.link(incoming.collections[0])
renderer = next(obj for obj in bpy.data.objects if obj.get("unity_cast_shadows_mode") == 0)
check_shared_material_scope()
(results / "shadow.json").write_text(json.dumps([reopened, check(renderer)]))
scene.cycles.samples = 32
scene.render.resolution_x = scene.render.resolution_y = 80
scene.render.resolution_percentage = 100
scene.render.film_transparent = True
scene.world = bpy.data.worlds.new("Dark")
scene.world.use_nodes = True
scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0
bpy.context.view_layer.update()
center = sum((renderer.matrix_world @ Vector(corner) for corner in renderer.bound_box), Vector()) / 8
floor_z = min((renderer.matrix_world @ Vector(corner)).z for corner in renderer.bound_box) - .01
bpy.ops.mesh.primitive_plane_add(size=20, location=(center.x, center.y, floor_z))
receiver = bpy.context.object
bpy.ops.object.camera_add(location=(center.x + 1, center.y, center.z + 8))
scene.camera = bpy.context.object
scene.camera.data.type = "ORTHO"
scene.camera.data.ortho_scale = 5
bpy.ops.object.light_add(type="SUN")
light = bpy.context.object
light.data.energy = 3
light.data.angle = 0
light.rotation_euler = Vector((1,0,-1)).to_track_quat("-Z","Y").to_euler()
def render(name):
    scene.render.filepath = str(results / (engine + "-" + name + ".png"))
    bpy.ops.render.render(write_still=True)
for engine in ("BLENDER_EEVEE", "CYCLES"):
    set_probe_engine(scene, engine)
    render("source-off")
    # Bypass the Off switch only in this comparison render, leaving camera shading intact.
    for slot in renderer.material_slots:
        tree = slot.material.node_tree
        surface = tree.get_output_node("ALL").inputs["Surface"]
        original = tree.nodes["Source Shadow Off Switch"].inputs[1].links[0].from_socket
        tree.links.new(original, surface)
    renderer.visible_shadow = True
    render("control-on")
    for slot in renderer.material_slots:
        tree = slot.material.node_tree
        tree.links.new(tree.nodes["Source Shadow Off Switch"].outputs[0],
                       tree.get_output_node("ALL").inputs["Surface"])
    renderer.visible_shadow = False
    receiver.hide_render = True
    render("source-camera")
    receiver.hide_render = False
""", encoding="utf-8")
    proc = subprocess.run(
        [str(required_blender), "-b", "--threads", "2", "--factory-startup", "--disable-autoexec",
         "--python-exit-code", "92", "--python", str(probe), "--", str(Path(__file__).resolve().parents[1]), str(tmp_path)],
        capture_output=True, text=True, timeout=220,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads((tmp_path / "shadow.json").read_text()) == [[0, False, True, False]] * 2

    def pixels(path):
        with Image.open(path) as rendered:
            rgba = rendered.convert("RGBA")
            # get_flattened_data replaced getdata in Pillow 12.1.
            return rgba.get_flattened_data() if hasattr(rgba, "get_flattened_data") else rgba.getdata()

    for engine in ("BLENDER_EEVEE", "CYCLES"):
        off, on, camera = (pixels(tmp_path / f"{engine}-{label}.png")
                           for label in ("source-off", "control-on", "source-camera"))
        # The source object remains visibly opaque even with its shadow rays disabled.
        assert sum(alpha > 245 for _, _, _, alpha in camera) > 60, engine
        # The receiver, outside the caster silhouette, is darker only in the forced-On control.
        differences = [sum(a[:3]) - sum(b[:3]) for a, b, mask in zip(off, on, camera, strict=True)
                       if mask[3] == 0]
        assert sum(diff > 100 for diff in differences) > 40, engine
