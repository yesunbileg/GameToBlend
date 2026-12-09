"""Treat a serialized shader default and an explicit material override consistently."""

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from PIL import Image
import pytest

from gametoblend.materials import URP_LIT, URP_UNLIT
from gametoblend.unity import extract
from tests import fixture
from tests.test_urp_cull_edges import BLENDER_SCRIPT


def _child(node, name):
    return next(item for item in node.m_Children if item.m_Name == name)


def _element(node, name):
    return _child(_child(_child(node, name), "Array"), "data")


def _render_state(parsed, *, binding, default, conflicting_pass, fixed_cull=0.0, state_light_mode="UniversalForward",
                  pass_light_mode="UniversalForward"):
    shader_tree = _child(fixture.version_tree("Shader"), "m_ParsedForm")
    prop_tree = _element(_child(shader_tree, "m_PropInfo"), "m_Props")
    if default is not None:
        parsed["m_PropInfo"]["m_Props"] = [
            fixture.filled(prop_tree, {"m_Name": "_Cull", "m_Type": 2, "m_DefValue[0]": default})
        ]

    subshader_tree = _element(shader_tree, "m_SubShaders")
    pass_tree = _element(subshader_tree, "m_Passes")
    forward = fixture.filled(pass_tree)
    forward["m_Name"] = "ForwardLit"
    forward["m_Tags"]["tags"] = [("LightMode", pass_light_mode)] if pass_light_mode else []
    forward["m_State"]["m_Tags"]["tags"] = [("LightMode", state_light_mode)] if state_light_mode else []
    forward["m_State"]["culling"] = {"val": fixed_cull, "name": binding}
    passes = [forward]
    if conflicting_pass is not None:
        other_pass = deepcopy(forward)
        other_pass["m_Name"] = "AdditionalPass"
        tags = [("LightMode", conflicting_pass)] if conflicting_pass else []
        other_pass["m_Tags"]["tags"] = tags
        other_pass["m_State"]["m_Tags"]["tags"] = tags
        other_pass["m_State"]["culling"] = {"val": 0.0, "name": "_DifferentCull"}
        passes.append(other_pass)
    subshader = fixture.filled(subshader_tree, {"m_Passes": passes})
    parsed["m_SubShaders"] = [subshader]


def _extract(tmp_path, monkeypatch, *, override, preview, binding="_Cull", default=2.0,
             conflicting_pass=None, fixed_cull=0.0, state_light_mode="UniversalForward",
             pass_light_mode="UniversalForward", shader=URP_LIT):
    serialize = fixture.serialize

    def authored_shader(objects, *args, **kwargs):
        if 40 in objects:
            _render_state(
                objects[40][1]["m_ParsedForm"], binding=binding, default=default,
                conflicting_pass=conflicting_pass, fixed_cull=fixed_cull, state_light_mode=state_light_mode,
                pass_light_mode=pass_light_mode,
            )
            for path_id in (41, 42):
                props = objects[path_id][1]["m_SavedProperties"]
                if override is not None:
                    props["m_Floats"].append(("_Cull", float(override)))
                props["m_TexEnvs"] = []
                props["m_Colors"] = [("_BaseColor", data) for _, data in props["m_Colors"]]
        return serialize(objects, *args, **kwargs)

    with monkeypatch.context() as edits:
        edits.setattr(fixture, "serialize", authored_shader)
        source = fixture.make_fixture(tmp_path / "input", shader_name=shader)

    stage = tmp_path / "stage"
    stage.mkdir()
    names = sorted(file.name for file in source.glob("*.bundle"))
    result = extract(source, stage, {"unity-native": names}, only="Survey Beacon", material_preview=preview)
    entry, = result["entries"]
    spec = json.loads((stage / entry["spec"]).read_text()) if entry["status"] == "BUILD" else None
    return entry, spec


@pytest.mark.parametrize("override", [2, None], ids=["material-back", "inherited-back"])
def test_serialized_back_holds_in_strict_mode(tmp_path, monkeypatch, override):
    entry, spec = _extract(tmp_path, monkeypatch, override=override, preview=False)
    assert entry["status"] == "HOLD", entry
    assert any("_Cull Back" in reason for reason in entry["reasons"])
    assert spec is None


@pytest.mark.parametrize(("override", "default"), [(0, 2.0), (None, 0.0)], ids=["override", "inherited"])
def test_effective_off_builds_without_preview(tmp_path, monkeypatch, override, default):
    entry, spec = _extract(tmp_path, monkeypatch, override=override, preview=False, default=default)
    assert entry["status"] == "BUILD", entry
    assert {mat["cull"] for mat in spec["materials"].values()} == {"Off"}
    assert all(not mat["approximation"] for mat in spec["materials"].values())


@pytest.mark.parametrize("preview", [False, True])
@pytest.mark.parametrize("default", [None, 1.5], ids=["missing", "unsupported"])
def test_bound_but_unverified_shader_default_holds(tmp_path, monkeypatch, preview, default):
    entry, spec = _extract(tmp_path, monkeypatch, override=None, preview=preview, default=default)
    assert entry["status"] == "HOLD", entry
    assert any("_Cull" in reason for reason in entry["reasons"])
    assert spec is None


@pytest.mark.parametrize(
    ("binding", "conflicting_pass"),
    [("_DifferentCull", None), ("_Cull", "UniversalGBuffer"), ("_Cull", "")],
    ids=["wrong-forward-binding", "conflicting-gbuffer", "conflicting-untagged-pass"],
)
def test_unverified_shader_pass_binding_holds(tmp_path, monkeypatch, binding, conflicting_pass):
    entry, spec = _extract(
        tmp_path, monkeypatch, override=None, preview=True, binding=binding, conflicting_pass=conflicting_pass
    )
    assert entry["status"] == "HOLD", entry
    assert any("_Cull" in reason for reason in entry["reasons"])
    assert spec is None


@pytest.mark.parametrize(("binding", "fixed_cull"), [("", 2.0), ("_DifferentCull", 0.0)],
                         ids=["fixed-back", "different-property"])
@pytest.mark.parametrize("preview", [False, True])
def test_explicit_off_holds_when_serialized_color_pass_disproves_it(
    tmp_path, monkeypatch, binding, fixed_cull, preview,
):
    entry, spec = _extract(tmp_path, monkeypatch, override=0, preview=preview, binding=binding,
                           fixed_cull=fixed_cull)
    assert entry["status"] == "HOLD", entry
    assert any("_Cull" in reason for reason in entry["reasons"])
    assert spec is None


def test_explicit_off_holds_for_fixed_back_in_pass_with_disagreeing_color_tags(tmp_path, monkeypatch):
    entry, spec = _extract(tmp_path, monkeypatch, override=0, preview=False, binding="",
                           fixed_cull=2.0, state_light_mode="UniversalGBuffer")
    assert entry["status"] == "HOLD", entry
    assert any("_Cull override conflicts" in reason for reason in entry["reasons"])
    assert spec is None


@pytest.mark.parametrize("other_pass", ["UniversalGBuffer", ""], ids=["gbuffer", "untagged"])
def test_explicit_off_holds_if_only_one_color_pass_conflicts(tmp_path, monkeypatch, other_pass):
    entry, spec = _extract(tmp_path, monkeypatch, override=0, preview=False, conflicting_pass=other_pass)
    assert entry["status"] == "HOLD", entry
    assert spec is None


def test_explicit_off_does_not_need_shader_default_or_matching_shadow_pass(tmp_path, monkeypatch):
    entry, spec = _extract(tmp_path, monkeypatch, override=0, preview=False,
                           default=None, conflicting_pass="ShadowCaster")
    assert entry["status"] == "BUILD", entry
    assert {mat["cull"] for mat in spec["materials"].values()} == {"Off"}


@pytest.mark.parametrize("override", [2, None], ids=["explicit", "inherited"])
@pytest.mark.parametrize("preview", [False, True])
def test_urp_unlit_back_authoring_remains_unlit_in_preview(tmp_path, monkeypatch, override, preview):
    entry, spec = _extract(tmp_path, monkeypatch, override=override, preview=preview,
                           shader=URP_UNLIT, state_light_mode="", pass_light_mode="")
    if not preview:
        assert entry["status"] == "HOLD", entry
        assert any("_Cull Back" in reason for reason in entry["reasons"])
    else:
        assert entry["status"] == "BUILD", entry
        assert all(mat["unlit"] and mat["cull"] == "Back" for mat in spec["materials"].values())
        assert all(mat["approximation"]["cull"] == {"mode": "Back", "scope": "rendered_surface_only"}
                   for mat in spec["materials"].values())


def test_urp_unlit_effective_off_still_builds_strict(tmp_path, monkeypatch):
    entry, spec = _extract(tmp_path, monkeypatch, override=0, preview=False,
                           shader=URP_UNLIT, state_light_mode="", pass_light_mode="")
    assert entry["status"] == "BUILD", entry
    assert all(mat["unlit"] and mat["cull"] == "Off" and mat["approximation"] is None
               for mat in spec["materials"].values())


@pytest.mark.parametrize("shader", [URP_LIT, URP_UNLIT], ids=["lit", "unlit"])
def test_serialized_inherited_and_explicit_back_render_identically(tmp_path, monkeypatch, required_blender, shader):
    candidates = []
    for name, override, expected in (("explicit", 2, "Back"), ("inherited", None, "Back"), ("off", 0, "Off")):
        work = tmp_path / name
        work.mkdir()
        light_mode = "" if shader == URP_UNLIT else "UniversalForward"
        entry, spec = _extract(work, monkeypatch, override=override, preview=True, shader=shader,
                               pass_light_mode=light_mode, state_light_mode=light_mode)
        assert entry["status"] == "BUILD", entry
        assert {mat["cull"] for mat in spec["materials"].values()} == {expected}
        planned = next(iter(spec["materials"].values()))
        assert planned["unlit"] == (shader == URP_UNLIT)
        if override is None:
            assert "_Cull" not in planned["original"]["floats"]
            assert "_Cull" not in planned["original"]["ints"]
        if expected == "Back":
            assert planned["approximation"]["cull"] == {"mode": "Back", "scope": "rendered_surface_only"}
        candidates.append(planned)
    (tmp_path / "material-specs.json").write_text(json.dumps(candidates), encoding="utf-8")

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
            rgba = rendered.convert("RGBA")
            assert [rgba.getpixel((x, y))[3] for y in (10, 30, 50) for x in (20, 40)] == [
                255, 0, 255, 0, 255, 255,
            ], engine
