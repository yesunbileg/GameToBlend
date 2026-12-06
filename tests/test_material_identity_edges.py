"""Verified Unity shader paths must not use irrelevant saved properties."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from gametoblend.common import Hold
from gametoblend.materials import URP_LIT, plan_material


def plan_urp_lit(*, workflow, keywords, preview=True, with_maps=True):
    textures = {
        slot: {"reference": [0, str(idx)], "scale": [1, 1], "offset": [0, 0]}
        for idx, slot in enumerate(("_BaseMap", "_SpecGlossMap", "_MetallicGlossMap"), 1)
    }

    def resolve(slot, usage="color"):
        return {"image": f"{slot}-{usage}", "scale": [1, 1], "offset": [0, 0]}

    return plan_material(
        "material", "Fixture Panel", URP_LIT, "shader",
        textures=textures if with_maps else {}, floats={"_Metallic": .87, "_Smoothness": .55},
        ints={"_WorkflowMode": workflow}, colors={"_BaseColor": (.1, .4, .7, 1), "_SpecColor": (.2, .3, .4, 1)},
        keywords=keywords, render_queue=-1, preview=preview, resolve_texture=resolve,
    )


@pytest.mark.parametrize(
    ("workflow", "keywords"),
    [
        (0, ["_SPECULAR_SETUP", "_METALLICSPECGLOSSMAP"]),
        (0, []),
        (1, ["_SPECULAR_SETUP"]),
    ],
)
def test_urp_lit_specular_preview_does_not_apply_stale_metallic(workflow, keywords):
    spec = plan_urp_lit(workflow=workflow, keywords=keywords)
    assert spec["metallic"] == 0
    assert spec["metallic_map"] is None
    assert spec["tint"] == (.1, .4, .7, 1)
    assert spec["base"]["image"] == "_BaseMap-packed"
    assert spec["original"]["floats"]["_Metallic"] == .87
    assert spec["original"]["colors"]["_SpecColor"] == (.2, .3, .4, 1)
    assert set(spec["retained_textures"]) == {"_MetallicGlossMap", "_SpecGlossMap"}
    assert any("specular" in reason and "not mapped" in reason for reason in spec["approximation"]["reasons"])
    with pytest.raises(Hold, match="Shader keywords or surface mode require review"):
        plan_urp_lit(workflow=workflow, keywords=keywords, preview=False)


def test_urp_lit_metallic_preview_keeps_expected_metallic_inputs():
    spec = plan_urp_lit(workflow=1, keywords=["_METALLICSPECGLOSSMAP"])
    assert spec["metallic"] == .87
    assert spec["metallic_map"]["image"] == "_MetallicGlossMap-packed"
    assert set(spec["retained_textures"]) == {"_SpecGlossMap"}


def test_urp_lit_specular_fallback_survives_blender_reopen(tmp_path, required_blender):
    spec = plan_urp_lit(workflow=0, keywords=["_SPECULAR_SETUP"], with_maps=False)
    (tmp_path / "material.json").write_text(json.dumps(spec), encoding="utf-8")
    script = """
import json
import sys
from pathlib import Path

import bpy

root, temp = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, root)
from gametoblend.blender_worker import assign_material

temp = Path(temp)
spec = json.loads((temp / "material.json").read_text())
material = assign_material(spec, {}, {})
material.use_fake_user = True
name = material.name
path = str(temp / "fixture.blend")
bpy.ops.wm.save_as_mainfile(filepath=path)
bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
material = bpy.data.materials[name]
assert material.node_tree.nodes["GameToBlend Shader"].inputs["Metallic"].default_value == 0
assert json.loads(material["unity_parameters"])["floats"]["_Metallic"] == .87
assert "non-metallic preview" in material["material_approximation"]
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
