"""Check evaluated materials in a clean scene with the input image removed."""
from pathlib import Path
import json
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gametoblend.blender_worker import assign_material, load_images, verify_material
from gametoblend.common import Hold
from tests.blender_render import set_probe_engine

root = Path(sys.argv[-1])
specs, metadata = json.loads((root / "specs.json").read_text())
bpy.ops.wm.read_factory_settings(use_empty=True)
images = load_images({"images": metadata}, root)
for source in set(images.values()):
    source.pack()
for spec in specs:
    material = assign_material(spec, images, metadata)
    material.use_fake_user = True
library = str(root / "surfaces.blend")
bpy.ops.wm.save_as_mainfile(filepath=library)
(root / "test.png").unlink()
bpy.ops.wm.read_factory_settings(use_empty=True)
with bpy.data.libraries.load(library, link=False) as (available, loaded):
    loaded.materials = available.materials
materials = {item["unity_id"]: item for item in loaded.materials}
for spec in specs:
    mat = materials[spec["id"]]
    verify_material(mat, spec, metadata)
    nodes = mat.node_tree.nodes
    for name in ("Source Vertex Color Multiply", "Diffuse Ceiling", "Source Layer Channels",
                 "Source Emission Texture", "Below Source Alpha Cutoff", "Unlit Cutout"):
        if name in nodes:
            nodes[name].mute = True
            try:
                verify_material(mat, spec, metadata)
            except Hold:
                pass
            else:
                raise AssertionError((spec["id"], name))
            finally:
                nodes[name].mute = False
scene = bpy.context.scene
set_probe_engine(scene, "CYCLES")
scene.cycles.samples = 2
scene.render.resolution_x = scene.render.resolution_y = 64
scene.render.resolution_percentage = 100
scene.render.film_transparent = True
scene.render.image_settings.color_mode = "RGBA"
bpy.ops.mesh.primitive_plane_add(size=2)
bpy.context.object.data.uv_layers[0].name = "UV0"
bpy.context.object.data.materials.append(materials["unlit-cutout-v1"])
bpy.ops.object.camera_add(location=(0, 0, 2))
scene.camera = bpy.context.object
scene.camera.data.type = "ORTHO"
scene.camera.data.ortho_scale = 2
scene.render.filepath = str(root / "clipped.png")
bpy.ops.render.render(write_still=True)
