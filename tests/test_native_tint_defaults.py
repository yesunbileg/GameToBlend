"""Native materials must not turn a missing serialized color override into white."""
import json
from pathlib import Path
import subprocess

import pytest

from gametoblend.materials import URP_LIT, URP_UNLIT
from tests import fixture
from tests.test_native_payload_integrity import run_scene, scene

TINT = [.125, .25, .5, 1.]
OVERRIDE = [.75, .625, .375, 1.]


def color_property(slot="_Color", rgba=TINT, kind=0):
    node = fixture.version_tree("Shader")
    for name in ("m_ParsedForm", "m_PropInfo", "m_Props", "Array", "data"):
        node = next(child for child in node.m_Children if child.m_Name == name)
    return fixture.filled(node, {
        "m_Name": slot, "m_Type": kind, **{f"m_DefValue[{i}]": value for i, value in enumerate(rgba)},
    })


def native_material(root, shader, properties, *, saved=None, preview=False, index_only=False, textured=False):
    data = scene()
    parsed = data[40][1]["m_ParsedForm"]
    parsed["m_Name"] = shader
    parsed["m_PropInfo"]["m_Props"] = properties
    fields = data[41][1]["m_SavedProperties"]
    fields["m_Colors"] = [(key, dict(zip("rgba", value, strict=True))) for key, value in (saved or {}).items()]
    if not textured:
        fields["m_TexEnvs"] = []
        del data[100]
    if shader in (URP_LIT, URP_UNLIT):
        fields["m_Floats"].append(("_Cull", 0.))
    entry = run_scene(root, data, preview=preview, index_only=index_only)["GameObject"]
    if "spec" not in entry:
        return entry, None
    spec = json.loads((root / "stage" / entry["spec"]).read_text())
    material, = spec["materials"].values()
    return entry, material


@pytest.mark.parametrize(("shader", "slot"), [
    ("Standard", "_Color"), ("Unlit/Color", "_Color"),
    (URP_LIT, "_BaseColor"), (URP_UNLIT, "_BaseColor"),
])
def test_native_tint_inherits_only_its_typed_shader_color(tmp_path, shader, slot):
    saved = {"_Color": OVERRIDE} if slot == "_BaseColor" else {}
    entry, material = native_material(tmp_path, shader, [color_property(slot)], saved=saved)
    assert entry["status"] == "BUILD", entry
    assert material["tint"] == TINT
    assert material["original"]["colors"] == saved
    assert material["original"]["shader_color_defaults"] == {slot: TINT}


def test_saved_tint_wins_and_texture_only_shader_never_inherits_a_color(tmp_path):
    _, explicit = native_material(tmp_path / "explicit", "Standard", [color_property()], saved={"_Color": OVERRIDE})
    assert explicit["tint"] == OVERRIDE
    assert explicit["original"]["colors"] == {"_Color": OVERRIDE}
    _, texture = native_material(tmp_path / "texture", "Unlit/Texture", [color_property()], textured=True)
    assert texture["base"] and texture["tint"] == [1, 1, 1, 1]


def test_legacy_shader_without_a_property_table_keeps_existing_admission(tmp_path):
    _, panel = native_material(tmp_path / "panel", "Standard", [], textured=True)
    assert panel and panel["base"] and not panel["original"].get("shader_color_defaults")
    _, slate = native_material(tmp_path / "slate", URP_LIT, [], saved={"_Color": OVERRIDE}, preview=True)
    assert slate and slate["tint"] != OVERRIDE and not slate["original"].get("shader_color_defaults")


@pytest.mark.parametrize("preview,index_only", [(False, False), (True, True)])
@pytest.mark.parametrize("case", ["wrong-type", "duplicate", "nonfinite"])
def test_unprovable_color_declaration_cannot_become_a_white_model(tmp_path, case, preview, index_only):
    props = {
        "wrong-type": [color_property(kind=1)],
        "duplicate": [color_property(), color_property(rgba=OVERRIDE)],
        "nonfinite": [color_property(rgba=[.125, .25, .5, float("nan")])],
    }[case]
    entry, material = native_material(tmp_path, "Unlit/Color", props, preview=preview, index_only=index_only)
    assert entry["status"] == "HOLD" and material is None, entry
    assert any("_Color" in reason and "Paint" in reason for reason in entry["reasons"])


def test_inherited_tint_reopens_and_appends_as_the_serialized_value(tmp_path, required_blender):
    entry, _ = native_material(tmp_path, "Unlit/Color", [color_property()])
    assert entry["status"] == "BUILD", entry
    probe = tmp_path / "probe.py"
    probe.write_text("""
from pathlib import Path
import json
import sys

import bpy

repo, stage, specpath = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, repo)
from gametoblend.blender_worker import build, validate, validate_append

stage = Path(stage)
spec = json.loads((stage / specpath).read_text())
destination = stage / "panel.blend"
catalog = "8ec20130-d3f2-5c36-b9b5-9758a3c43fdc"
build(spec, stage, destination, catalog, "pack-images-v1")
for verify in (validate, validate_append):
    verify(spec, destination, catalog)
    material, = [m for m in bpy.data.materials if m.get("unity_shader") == "Unlit/Color"]
    assigned = list(material.node_tree.nodes["GameToBlend Shader"].inputs["Color"].default_value)
    assert assigned == [.125, .25, .5, 1.], (verify.__name__, assigned)
""")
    result = subprocess.run(
        [str(required_blender), "--background", "--factory-startup", "--disable-autoexec", "--threads", "1",
         "--python-exit-code", "90", "--python", str(probe), "--", str(Path(__file__).resolve().parents[1]),
         str(tmp_path / "stage"), entry["spec"]], capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
