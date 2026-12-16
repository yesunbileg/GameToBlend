"""Run in a clean scripts-off Blender on private producer assets and receipts.

Use -- DIR [DIR...], each containing asset.blend, proof.json and (for a
diffuse asset, not a supplemental typed asset) evidence.json.
"""
import json
import os
from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapters.blender import material_ready as checker


def mutation(check, getter, setter, value):
    saved = getter()
    setter(value)
    try:
        check()
    except ValueError:
        pass
    else:
        raise ValueError("accepted a changed shader or UV")
    finally:
        setter(saved)
    check()


def run(folder):
    asset = folder / "asset.blend"
    before = checker._hash(asset)
    proof = json.loads((folder / "proof.json").read_bytes())
    assert proof["sha256"] == before
    bpy.ops.wm.open_mainfile(filepath=str(asset), load_ui=False, use_scripts=False)
    name = bpy.context.scene.objects[0].name
    diffuse = proof["material"]["mapping"] == "wzdiffuse-v1"
    if diffuse:
        evidence = json.loads((folder / "evidence.json").read_bytes())

    def inspect(path=None):
        obj, = bpy.context.scene.objects
        if diffuse:
            checker.verify_diffuse_object(obj, evidence, path)
        else:
            checker.inspect_typed_object(obj, proof, path)
        return obj

    inspect()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.append(directory=str(asset / "Object") + os.sep, filename=name,
                      link=False, do_reuse_local_id=False, use_recursive=True)
    bpy.context.view_layer.update()
    obj = inspect(asset)
    mat = obj.active_material
    nodes = mat.node_tree.nodes
    shader, = [n for n in nodes if n.type == "BSDF_PRINCIPLED"]
    back, = [n for n in nodes if n.type == "BSDF_TRANSPARENT"]
    count = 0

    def change(getter, setter, value):
        nonlocal count
        mutation(lambda: inspect(asset), getter, setter, value)
        count += 1

    def prop(target, key, value):
        change(lambda: getattr(target, key), lambda v: setattr(target, key, v), value)

    def axis(target, key, value):
        change(lambda: target[key], lambda v: target.__setitem__(key, v), value)

    axis(nodes.active.image, "gdatb_texture_id", "1" * 64)
    axis(back.inputs["Color"].default_value, 1, .25)
    axis(mat.diffuse_color, 0, .03125)
    prop(shader.inputs["Alpha"], "default_value", .125)
    prop(nodes.active, "extension", "EXTEND")
    for node in nodes:
        if node.type == "UVMAP":
            prop(node, "uv_map", "UV1" if node.uv_map == "UV0" else "UV0")
        elif node.type == "MIX_RGB" and not node.inputs[2].is_linked:
            axis(node.inputs[2].default_value, 1, .125)
        elif node.type == "SEPARATE_COLOR":
            prop(node, "mode", "HSV")
        elif node.type == "MATH":
            prop(node.inputs[1], "default_value", .125)
    for layer in obj.data.uv_layers:
        uv = layer.data[0].uv
        axis(uv, 1, uv.y + .125)
    if diffuse:
        prop(shader.inputs["Specular IOR Level"], "default_value", .5)
        if "prefab_root" in proof:
            axis(obj.rotation_quaternion, 1, 0.)
    assert checker._hash(asset) == before
    print("MATERIAL_NEGATIVE_PASS", folder.name, count, flush=True)


if __name__ == "__main__":
    import bpy
    index = sys.argv.index("--")
    assert bpy.app.background and "--disable-autoexec" in sys.argv[:index]
    assert "--factory-startup" in sys.argv[:index] and not bpy.context.preferences.filepaths.use_scripts_auto_execute
    folders = sys.argv[index + 1:]
    assert folders
    for folder in folders:
        run(Path(folder).resolve(strict=True))
