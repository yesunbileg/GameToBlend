"""Check the static line adapter against serialized weighted width keys."""
import json

import pytest

from gametoblend.unity import extract
from tests.fixture import CAB, bundle, filled, game_object, material, ptr, serialize, transform, vec, version_tree
from tests.test_effects import color


def weighted_line_fixture(tmp_path, *, out_slope=0, out_weight=.75, mode=3):
    source = tmp_path / "weighted-line.bundle"
    shader = filled(version_tree("Shader"))
    shader["m_ParsedForm"]["m_Name"] = "Unlit/Color"
    line = filled(version_tree("LineRenderer"), {
        "m_GameObject": ptr(1), "m_Enabled": True, "m_Materials": [ptr(4)],
        "m_Positions": [vec(1, 2, 0), vec(4, 2, 0)],
    })
    params = line["m_Parameters"]
    params.update(alignment=1, widthMultiplier=.5)
    params["widthCurve"]["m_Curve"] = [
        {"time": 0, "value": .5, "inSlope": 0, "outSlope": out_slope,
         "weightedMode": mode, "inWeight": .25, "outWeight": out_weight},
        {"time": 1, "value": .5, "inSlope": 0, "outSlope": 0,
         "weightedMode": 1, "inWeight": .125, "outWeight": 0},
    ]
    params["colorGradient"].update(
        key0=color(1, 1, 1, 1), key1=color(1, 1, 1, 1),
        ctime1=65535, atime1=65535, m_NumColorKeys=2, m_NumAlphaKeys=2,
    )
    source.write_bytes(bundle({CAB: (serialize({
        1: ("GameObject", game_object("Weighted Line", 2, 3)),
        2: ("Transform", transform(1)),
        3: ("LineRenderer", line),
        4: ("Material", material("Finish", (1, 1, 1, 1)) | {"m_Shader": ptr(5)}),
        5: ("Shader", shader),
    }), 0)}))
    return source


def extract_line(tmp_path, source, *, index_only):
    stage = tmp_path / "stage"
    stage.mkdir()
    entry, = extract(source.parent, stage, {"unity-native": [source.name]}, only="Weighted Line",
                     index_only=index_only)["entries"]
    return stage, entry


@pytest.mark.parametrize("index_only", [True, False])
def test_constant_weighted_line_width_is_supported(tmp_path, index_only):
    source = weighted_line_fixture(tmp_path)
    stage, entry = extract_line(tmp_path, source, index_only=index_only)
    effect, = entry["effects"]
    assert effect["source"]["path_id"] == "3"
    assert effect["source_properties"]["width_curve"]["keys"][0]["outWeight"] == .75
    assert effect["status"] == "SUPPORTED", effect["reasons"]
    assert entry["status"] != "HOLD"
    if not index_only:
        spec = json.loads((stage / entry["spec"]).read_text())
        renderer, = spec["nodes"][0]["renderers"]
        assert renderer["line"]["width"] == .25
        assert spec["meshes"][renderer["mesh"]]["vertices"] == [
            [1, 1.875, 0], [4, 1.875, 0], [4, 2.125, 0], [1, 2.125, 0],
        ]


@pytest.mark.parametrize("overrides", [{"out_slope": .5}, {"out_weight": 1.25}, {"mode": 4}])
def test_weighting_does_not_admit_unproven_line_width(tmp_path, overrides):
    source = weighted_line_fixture(tmp_path, **overrides)
    stage, entry = extract_line(tmp_path, source, index_only=False)
    effect, = entry["effects"]
    assert entry["status"] == effect["status"] == "HOLD"
    assert any("width is not constant" in reason for reason in effect["reasons"])
    assert not list((stage / "specs").glob("*.json"))
