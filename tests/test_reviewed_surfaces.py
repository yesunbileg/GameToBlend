"""Proof for individual Unity D3D11 variants, including one-input negative controls."""
from pathlib import Path
import json
import os
import subprocess

import pytest
from PIL import Image

from gametoblend.common import Hold, file_hash
from gametoblend.materials import _FORWARD_PASSES, plan_material, reviewed_forward_pass
from gametoblend.shader_passes import SURFACES, SURFACE_PASSES


def surface_spec(recipe, *, textured=True, preview=True, remove=None):
    rule = SURFACES[recipe]
    inputs = {key: {"reference": [0, str(index)] if textured and not key.startswith("_texcoord") else None,
                    "offset": [.25, .125], "scale": [2, 3]}
              for index, key in enumerate(("_MainTex", "_texcoord", "_texcoord2", "_AOTexture", "_EmissivieTexture"), 1)
              if key.startswith("_texcoord") or key in rule.properties()}
    colors = {"_Color": [1, 0, 0, 1], rule.tint: [.125, .25, .5, .75], "_EmisColor": [0, .8, 0, 1]}
    floats = {"_EmissiveIntensity": 2, "_Cutoff": .5, "_AOIntensity": 1.25, "_LambertWrapHack": 1.1}
    for group in (colors, floats):
        group.pop(remove, None)

    def resolve(slot, usage):
        assert usage == "packed"
        return {"image": slot, "scale": inputs[slot]["scale"], "offset": inputs[slot]["offset"]}

    return plan_material(
        recipe, recipe, rule.name, "shader", textures=inputs, floats=floats, ints={}, colors=colors,
        keywords=["_EMISSION"], render_queue=-1, preview=preview, resolve_texture=resolve,
        shader_properties=rule.properties(), shader_recipe=recipe,
    )


def test_all_digests_are_reachable_and_match_a_single_shader():
    for (name, digest), recipe in _FORWARD_PASSES.items():
        assert len(bytes.fromhex(digest)) == 32
        assert reviewed_forward_pass(name, "2019.4.26f1", digest) == recipe
        assert reviewed_forward_pass(name + "Copy", "2019.4.26f1", digest) is None
        assert reviewed_forward_pass(name, "2020.1.0f1", digest) is None
    assert set(SURFACES) == set(SURFACE_PASSES.values())
    assert reviewed_forward_pass(
        "Custom/Standalone/WzCoreWarNoFog", "2019.4.26f1",
        "5abfbecfcbb3071f1418e77bca5133a4283a3cbc8b1863be1eddf278e59d0482",
    ) == "wzcorewar-nofog-forward-v1"


@pytest.mark.parametrize("recipe", sorted(SURFACES))
def test_surface_contracts_are_preview_only(recipe):
    rule = SURFACES[recipe]
    with pytest.raises(Hold, match="Unsupported shader"):
        surface_spec(recipe, preview=False)
    with pytest.raises(Hold, match="requires saved"):
        surface_spec(recipe, remove=rule.tint)
    spec = surface_spec(recipe)
    plan = spec["approximation"]
    assert plan["reviewed_forward_pass"] == recipe and plan["color_property"] == rule.tint
    assert spec["tint"] == [.125, .25, .5, .75] and spec["cull"] == rule.cull
    assert spec["unlit"] == rule.unlit and bool(spec["emission"]) == rule.emission
    assert not plan["unmapped_texture_slots"]
    if rule.textured:
        expected = {"scaled": ([4, 9], [.5, .375]), "raw": ([1, 1], [0, 0]),
                    "composed": ([4, 9], [.75, .5])}[rule.coordinates]
        assert (spec["base"]["scale"], spec["base"]["offset"]) == expected
    if rule.cutout:
        assert spec["opacity"] == {"texture_alpha": True, "tint_alpha": .75 if rule.unlit else 1., "cutoff": .5}
        with pytest.raises(Hold, match="cutout requires"):
            surface_spec(recipe, remove="_Cutoff")
    if rule.ao:
        assert spec["layer"]["uv_map"] == "UV1" and spec["layer"]["exponent"] == 1.25
        assert spec["layer"]["texture"]["image"] == "_AOTexture"
        assert "Cubemap" in str(plan["reasons"])
    if rule.emission:
        assert spec["emission"]["strength"] == 2 and spec["emission"]["texture"]["image"] == "_EmissivieTexture"
    if rule.vertex_color:
        assert surface_spec(recipe, textured=False)["vertex_color"] == "UnityColor"


def test_surface_graphs_survive_append_and_evaluate_alpha(required_blender, tmp_path):
    path = tmp_path / "test.png"
    image = Image.new("RGBA", (16, 16))
    image.putdata([(255, 255, 255, 0 if x < 8 else 255) for _ in range(16) for x in range(16)])
    image.save(path)
    specs = [surface_spec(key) for key in SURFACES]
    specs.append(surface_spec("unlit-vertex-v1", textured=False) | {"id": "no-texture"})
    images = {slot: {"sha256": file_hash(path), "path": path.name, "name": slot,
                     "color_space": 1, "alpha_mode": "CHANNEL_PACKED", "filter": 0, "wrap": 1, "size": [16, 16]}
              for slot in ("_MainTex", "_AOTexture", "_EmissivieTexture")}
    (tmp_path / "specs.json").write_text(json.dumps([specs, images]))
    run = subprocess.run(
        [str(required_blender), "-b", "--factory-startup", "--disable-autoexec", "-t", "1", "--python-exit-code",
         "73", "--python", str(Path(__file__).with_name("reviewed_surfaces_blender.py")), "--", str(tmp_path)],
        env={**os.environ, "HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache")},
        capture_output=True, text=True, timeout=90,
    )
    assert run.returncode == 0, run.stdout[-3000:] + run.stderr[-1500:]
    with Image.open(tmp_path / "clipped.png") as pixels:
        assert pixels.getpixel((16, 32))[3] == 0
        assert pixels.getpixel((48, 32))[3] == 255
