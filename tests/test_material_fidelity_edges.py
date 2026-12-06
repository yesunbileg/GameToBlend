"""Source shader inputs must not be multiplied by inspector-only controls."""

import json
import os
from pathlib import Path
import subprocess

import pytest

from gametoblend.materials import URP_LIT, plan_material


HDR_COLOR = (0.25, 4.0, 0.5, 1.0)


def urp_emission_plan(with_map):
    slots = {"_EmissionMap": {"reference": [0, "1"], "scale": [2, 2], "offset": [0.1, 0.1]}} if with_map else {}

    def resolve(slot, usage):
        return {"image": f"{slot}-{usage}", "scale": [2, 2], "offset": [0.1, 0.1]}

    return plan_material(
        "material", "Fixture Panel", URP_LIT, "shader",
        textures=slots, floats={"_EmissionIntensity": 3.0, "_UseEmissionIntensity": 1.0},
        ints={"_EmissionIntensityUnit": 1}, colors={"_EmissionColor": HDR_COLOR, "_EmissionColorLDR": (1, 1, 1, 1)},
        keywords=["_EMISSION"], render_queue=-1, preview=True, resolve_texture=resolve,
    )


@pytest.mark.parametrize("with_map", [False, True])
def test_urp_lit_emission_uses_already_resolved_hdr_color(with_map):
    # Lit.shader declares the white default map. Emission.hlsl multiplies
    # its RGB by _EmissionColor, not by the Inspector intensity control.
    spec = urp_emission_plan(with_map)
    assert spec["emission"]["color"] == HDR_COLOR
    assert spec["emission"]["strength"] == 1.0
    assert spec["approximation"]["emission"]["strength_property"] is None
    assert spec["original"]["floats"]["_EmissionIntensity"] == 3.0
    if with_map:
        assert spec["emission"]["texture"]["image"] == "_EmissionMap-packed"
        assert spec["approximation"]["emission"]["preview_texture_alpha"] == "not_sampled"
    else:
        assert spec["emission"]["texture"] is None


def test_urp_lit_emission_hdr_product_after_blender_reopen(tmp_path, required_blender):
    (tmp_path / "material.json").write_text(json.dumps(urp_emission_plan(False)), encoding="utf-8")
    script = """
import json
import sys
from pathlib import Path

import bpy

root, temp = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, root)
from gametoblend.blender_worker import assign_material

temp = Path(temp)
material = assign_material(json.loads((temp / "material.json").read_text()), {}, {})
material.use_fake_user = True
name = material.name
path = str(temp / "fixture.blend")
bpy.ops.wm.save_as_mainfile(filepath=path)
bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
material = bpy.data.materials[name]
shader = material.node_tree.nodes["GameToBlend Shader"]
color = shader.inputs["Emission Color"].default_value
strength = shader.inputs["Emission Strength"].default_value
actual = tuple(c * strength for c in color[:3])
assert actual == (0.25, 4.0, 0.5), actual
assert json.loads(material["unity_parameters"])["floats"]["_EmissionIntensity"] == 3.0
"""
    run = subprocess.run(
        [str(required_blender), "-b", "--factory-startup", "--disable-autoexec", "-t", "1",
         "--python-exit-code", "73", "--python-expr", script, "--",
         str(Path(__file__).resolve().parents[1]), str(tmp_path)],
        env={**os.environ, "HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache"),
             "XDG_CONFIG_HOME": str(tmp_path / "config")},
        capture_output=True, text=True, timeout=60,
    )
    assert run.returncode == 0, run.stdout + run.stderr
