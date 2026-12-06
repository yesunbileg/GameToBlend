import pytest

from gametoblend.common import Hold
from gametoblend.materials import material_approximations, plan_material


@pytest.mark.parametrize("render_queue", [-1, 3000])
def test_unmapped_water_like_shader_is_only_an_image_fallback(render_queue):
    shader = "Synthetic/Water With Runtime Surface"

    def plan(preview):
        return plan_material(
            "material-1", "Pond fixture", shader, "shader-1",
            textures={"_MainTex": {"reference": [0, "1"], "scale": [1, 1], "offset": [0, 0]}},
            floats={}, ints={}, colors={}, keywords=[], render_queue=render_queue, preview=preview,
            resolve_texture=lambda slot: {"image": "base-image", "scale": [1, 1], "offset": [0, 0]},
        )

    with pytest.raises(Hold, match="Unsupported shader"):
        plan(False)
    material = plan(True)
    [published] = material_approximations({"material-1": material})
    assert published["shader"] == shader
    assert published["base_texture_slot"] == "_MainTex"
    assert published["mapping_scope"] == "heuristic_material_fallback"
    assert "no verified shader or runtime effect reproduction" in " ".join(published["reasons"])
    assert material["opacity"] is None
    if render_queue == 3000:
        assert published["surface_preview"] == "opaque_placeholder"
        assert "Opaque placeholder; authored render queue alone does not establish source opacity" in published["reasons"]
    else:
        assert "surface_preview" not in published


def test_opaque_fallback_disclaimer_survives_blender_reopen(required_blender, tmp_path):
    import json
    import os
    from pathlib import Path
    import subprocess

    material = plan_material(
        "placeholder-1", "Pond fixture", "Synthetic/Water With Runtime Surface", "shader-1",
        textures={}, floats={}, ints={}, colors={"_Color": [.2, .35, .45, .2]}, keywords=[],
        render_queue=3000, preview=True, resolve_texture=lambda *_: None,
    )
    spec_path = tmp_path / "placeholder.json"
    spec_path.write_text(json.dumps(material))
    script = tmp_path / "check.py"
    script.write_text(f"""
import json
import sys
from pathlib import Path
import bpy
sys.path.insert(0, {str(Path(__file__).resolve().parents[1])!r})
from gametoblend.blender_worker import assign_material
spec = json.loads(Path({str(spec_path)!r}).read_text())
mat = assign_material(spec, {{}}, {{}})
bpy.ops.mesh.primitive_plane_add()
bpy.context.object.data.materials.append(mat)
target = str(Path({str(tmp_path)!r}) / 'opaque-placeholder.blend')
bpy.ops.wm.save_as_mainfile(filepath=target)
bpy.ops.wm.open_mainfile(filepath=target, load_ui=False)
[mat] = [m for m in bpy.data.materials if m.get('unity_id') == spec['id']]
alpha = mat.node_tree.nodes['GameToBlend Shader'].inputs['Alpha']
assert alpha.default_value == 1 and not alpha.is_linked
fallback = json.loads(mat['material_approximation'])
assert fallback['surface_preview'] == 'opaque_placeholder'
assert json.loads(mat['unity_parameters'])['colors']['_Color'][3] == .2
""")
    result = subprocess.run(
        [str(required_blender), "-b", "--factory-startup", "--disable-autoexec", "-t", "1",
         "--python-exit-code", "73", "--python", str(script)],
        env={**os.environ, "HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache"),
             "XDG_CONFIG_HOME": str(tmp_path / "config")},
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
