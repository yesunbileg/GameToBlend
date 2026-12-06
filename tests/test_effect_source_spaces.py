"""Source geometry and flags for ordinary static Unity lines."""
import json
from pathlib import Path
import subprocess

import pytest

from gametoblend.unity import extract
from tests import fixture as unity_fixture
from tests.fixture import CAB, bundle, filled, game_object, material, ptr, serialize, transform, vec, version_tree
from tests.test_effects import color


def line_fixture(tmp_path, monkeypatch, version, uv_scale):
    monkeypatch.setattr(unity_fixture, "VERSION", version)
    raw = filled(version_tree("LineRenderer"), {
        "m_GameObject": ptr(1), "m_Enabled": True, "m_Materials": [ptr(4)],
        "m_Positions": [vec(1, 2, 0), vec(4, 2, 0)],
    })
    params = raw["m_Parameters"]
    params.update(alignment=1, widthMultiplier=0.5)
    if uv_scale is not None:
        assert "textureScale" in params
        params["textureScale"] = dict(zip("xy", uv_scale, strict=True))
    params["widthCurve"]["m_Curve"] = [
        dict(time=0, value=0.5, inSlope=0, outSlope=0, weightedMode=0, inWeight=0, outWeight=0),
        dict(time=1, value=0.5, inSlope=0, outSlope=0, weightedMode=0, inWeight=0, outWeight=0),
    ]
    params["colorGradient"].update(key0=color(0.25, 0.5, 0.75, 1), m_NumColorKeys=1, m_NumAlphaKeys=1)
    shader = filled(version_tree("Shader"))
    shader["m_ParsedForm"]["m_Name"] = "Unlit/Color"
    records = {
        1: ("GameObject", game_object("Synthetic Source Line", 2, 3)),
        2: ("Transform", transform(1, (10, 2, 20))),
        3: ("LineRenderer", raw),
        4: ("Material", material("Original Finish", (0.375, 0.625, 0.125, 1)) | {"m_Shader": ptr(5)}),
        5: ("Shader", shader),
    }
    source = tmp_path / "line.bundle"
    source.write_bytes(bundle({CAB: (serialize(records), 0)}))
    return source


@pytest.mark.parametrize("version,scale", [
    ("2021.3.34f1", None),
    ("2023.2.0f1", (2.5, 0.375)),
])
def test_stretch_line_keeps_serialized_uv_scale(tmp_path, monkeypatch, version, scale):
    source = line_fixture(tmp_path, monkeypatch, version, scale)
    stage = tmp_path / "stage"
    stage.mkdir()
    result = extract(source.parent, stage, {"unity-native": [source.name]}, only="Synthetic Source Line")
    entry, = result["entries"]
    effect, = entry["effects"]
    assert effect["status"] == "SUPPORTED", effect["reasons"]
    spec = json.loads((stage / entry["spec"]).read_text())
    mesh, = spec["meshes"].values()
    u, v = scale or (1.0, 1.0)
    assert mesh["uvs"]["UV0"] == [[0, 0], [u, 0], [u, v], [0, v]]
    if scale is not None:
        assert effect["source_properties"]["texture_scale"] == list(scale)
    assert effect["source_properties"]["positions"] == [[1, 2, 0], [4, 2, 0]]


def test_nonfinite_line_uv_scale_holds_with_source_evidence(tmp_path, monkeypatch):
    source = line_fixture(tmp_path, monkeypatch, "2023.2.0f1", (float("inf"), 0.375))
    stage = tmp_path / "stage"
    stage.mkdir()
    result = extract(source.parent, stage, {"unity-native": [source.name]}, only="Synthetic Source Line")
    entry, = result["entries"]
    effect, = entry["effects"]
    assert entry["status"] == effect["status"] == "HOLD"
    assert effect["source_properties"]["texture_scale"] == ["Infinity", 0.375]
    assert "spec" not in entry
    assert any("texture scale is not finite" in reason for reason in effect["reasons"])


def test_modern_line_uv_scale_after_reopen(tmp_path, monkeypatch, required_blender):

    source = line_fixture(tmp_path, monkeypatch, "2023.2.0f1", (2.5, 0.375))
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "candidates").mkdir()
    result = extract(source.parent, stage, {"unity-native": [source.name]}, only="Synthetic Source Line")
    entry, = result["entries"]
    (stage / "jobs.json").write_text(json.dumps([{
        "id": entry["id"], "spec": entry["spec"], "catalog": "297e167d-044c-4c3b-b84b-2aa8228139a6",
        "recipe": "pack-images-v1",
    }]))
    # Call the worker only on this test's own synthetic spec. Production still uses isolation.
    worker = Path(__file__).resolve().parents[1] / "gametoblend" / "blender_worker.py"
    command = [required_blender, "-b", "--threads", "2", "--factory-startup", "--disable-autoexec"]
    built = subprocess.run([*command, "--python-exit-code", "90", "--python", worker,
                            "--", stage, "jobs.json", "results.json"],
                           capture_output=True, text=True, timeout=90)
    assert built.returncode == 0, built.stdout + built.stderr
    outcome, = json.loads((stage / "results.json").read_text())
    assert "file" in outcome, outcome
    assert "line_centerline" in outcome["checks"]
    sample = """
import bpy
line, = [obj for obj in bpy.context.scene.objects if obj.type == 'MESH']
layer = line.data.uv_layers['UV0']
assert {tuple(datum.uv) for datum in layer.data} == {(0, 0), (2.5, 0), (2.5, 0.375), (0, 0.375)}
"""
    reopened = subprocess.run([*command, stage / outcome["file"],
                               "--python-exit-code", "90", "--python-expr", sample],
                              capture_output=True, text=True, timeout=90)
    assert reopened.returncode == 0, reopened.stdout + reopened.stderr
