"""Serialized prop clip binding must resolve to a structural source pivot."""
import json
from zlib import crc32

import pytest

from gametoblend.unity import extract
from tests.fixture import (
    CAB, asset_info, bundle, filled, game_object, material, model, ptr, serialize, transform, version_tree,
)


def door_source(path, mode="nested"):
    path.mkdir()
    nested = mode != "literal"

    def euler_clip(name, angles):
        clip = filled(version_tree("AnimationClip"))
        clip.update(m_Name=name, m_SampleRate=30, m_MuscleClipSize=1)
        muscle = clip["m_MuscleClip"]
        muscle["m_StopTime"] = 1.
        muscle["m_Clip"]["data"]["m_DenseClip"].update(
            m_CurveCount=3, m_FrameCount=3, m_SampleRate=2.,
            m_SampleArray=[axis for angle in angles for axis in (0., angle, 0.)],
        )
        clip["m_ClipBindingConstant"]["genericBindings"] = [
            {"path": crc32(b"Hinge" if mode == "empty" else b"Frame/Hinge"), "attribute": 4, "script": ptr(), "typeID": 4,
             "customType": 0, "isPPtrCurve": 0},
        ]
        return clip

    shader = filled(version_tree("Shader"))
    shader["m_ParsedForm"]["m_Name"] = "Standard"
    objects = {
        1: ("GameObject", game_object("Fixture Door", 2, 3)),
        2: ("Transform", transform(1, children=[5] if nested else [7])),
        3: ("Animator", {"m_GameObject": ptr(1), "m_Enabled": True, "m_Controller": ptr(10),
                         "m_HasTransformHierarchy": True}),
        6: ("GameObject", game_object("Hinge" if nested else "Frame/Hinge", 7)),
        7: ("Transform", transform(6, (.4, 0, 0), parent=5 if nested else 2, children=[9])),
        8: ("GameObject", game_object("Panel", 9, 13, 14)),
        9: ("Transform", transform(8, (1, 0, 0), parent=7)),
        10: ("AnimatorController", {"m_Name": "Door Controller", "m_AnimationClips": [ptr(11), ptr(12)]}),
        11: ("AnimationClip", euler_clip("Open", (0., 45., 90.))),
        12: ("AnimationClip", euler_clip("Close", (90., 45., 0.))),
        13: ("MeshFilter", {"m_GameObject": ptr(8), "m_Mesh": ptr(15)}),
        14: ("MeshRenderer", {"m_GameObject": ptr(8), "m_Enabled": True, "m_Materials": [ptr(21), ptr(21)],
                              "m_LightmapIndex": 65535, "m_LightmapIndexDynamic": 65535}),
        15: ("Mesh", model("Door Geometry")),
        20: ("Shader", shader),
        21: ("Material", material("Finish", (.2, .3, .4, 1)) | {"m_Shader": ptr(20)}),
        200: ("AssetBundle", {"m_Container": [("assets/fixture/door.prefab", asset_info(1))]}),
    }
    if nested:
        objects[4] = ("GameObject", game_object("" if mode == "empty" else "Frame", 5))
        objects[5] = ("Transform", transform(4, parent=2, children=[7]))
    (path / "door.bundle").write_bytes(bundle({CAB: (serialize(objects), 4)}))
    return path


@pytest.mark.parametrize("index_only", [False, True])
def test_paired_packed_door_actions_bind_to_exact_hinge(tmp_path, index_only):
    stage = tmp_path / "stage"
    stage.mkdir()
    result = extract(door_source(tmp_path / "input"), stage, {"unity-native": ["door.bundle"]},
                     only="Fixture Door", index_only=index_only)
    entry = next(e for e in result["entries"] if e["name"] == "Fixture Door")
    assert entry["status"] == ("SOURCE_PASS" if index_only else "BUILD"), entry
    refs = entry["dependencies"]
    assert [(refs[e["from"]]["path_id"], refs[e["to"]]["path_id"]) for e in entry["edges"]
            if e["link"] == "rotation_euler:Frame/Hinge"] == [("11", "7"), ("12", "7")]
    assert [(refs[e["from"]]["path_id"], refs[e["to"]]["path_id"]) for e in entry["edges"]
            if e["link"] == "controller_clip"] == [("10", "11"), ("10", "12")]
    if not index_only:
        spec = json.loads((stage / entry["spec"]).read_text())
        assert [(a["name"], refs[a["owner"]]["path_id"]) for a in spec["actions"]] == [
            ("Open", "2"), ("Close", "2"),
        ]
        assert [[key[1] for key in a["curves"][0]["channels"][1]] for a in spec["actions"]] == [
            [0., 45., 90.], [90., 45., 0.],
        ]


@pytest.mark.parametrize("mode", ["literal", "empty"])
def test_packed_hinge_path_cannot_bind_aliased_name_segments(tmp_path, mode):
    stage = tmp_path / "stage"
    stage.mkdir()
    result = extract(door_source(tmp_path / "input", mode), stage, {"unity-native": ["door.bundle"]},
                     only="Fixture Door", index_only=True)
    entry = next(e for e in result["entries"] if e["name"] == "Fixture Door")
    assert entry["status"] == "HOLD", entry
    for path_id in (11, 12):
        assert any(f"PathID {path_id}:" in reason and "ambiguous hierarchy path segments" in reason
                   for reason in entry["reasons"]), entry
    assert not entry.get("source_actions")
