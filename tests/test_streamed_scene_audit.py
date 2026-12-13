import copy

import pytest

from gametoblend.unity import STREAMED_SCENE_MARKER
from scripts import audit_streamed_scenes as audit


def pair():
    return [
        {
            "chain": ["opaque-primary"], "marker": None,
            "types": {"RenderSettings": 1, "GameObject": 10},
            "externals": ["archive:/opaque-primary/opaque-companion", "archive:/CAB-z/CAB-z"],
            "scene_entries": [], "main_asset": None,
        },
        {
            "chain": ["opaque-companion"], "marker": True,
            "types": {"AssetBundle": 1, "PreloadData": 1, "Mesh": 10},
            "externals": [], "main_asset": [0, 0],
            "scene_entries": [{"asset_path": "Assets/Maps/Springfield.unity", "pointer": [0, 0]}],
        },
    ]


def test_exact_serialized_scene_link_with_no_ordinary_root():
    assert audit.classify(pair()) == {
        "classification": "scene_linked_no_ordinary_root",
        "scene_asset_path": "Assets/Maps/Springfield.unity",
        "scene_member": ["opaque-primary"],
        "companion_member": ["opaque-companion"],
        "companion_external_file_id": 1,
        "companion_external_path": "archive:/opaque-primary/opaque-companion",
    }


@pytest.mark.parametrize(("field", "value"), [
    ("externals", ["archive:/other-owner/opaque-companion"]),
    ("externals", ["archive:/opaque-primary/opaque-companion"] * 2),
    ("types", {"GameObject": 10}),
])
def test_name_similarity_or_ambiguous_link_is_not_ownership(field, value):
    members = pair()
    members[0][field] = value
    assert audit.classify(members)["classification"] == "mixed_unverified"


@pytest.mark.parametrize("alter", [
    {"main_asset": [0, 99]},
    {"scene_entries": [{"asset_path": "Assets/Door.prefab", "pointer": [0, 7]}]},
    {"scene_entries": [{"asset_path": "Assets/Maps/Springfield.unity", "pointer": [0, 8]}]},
    {"types": {"AssetBundle": 2, "Mesh": 10}},
])
def test_competing_or_missing_container_metadata_is_not_a_scene_only_proof(alter):
    members = pair()
    members[1].update(alter)
    assert audit.classify(members)["classification"] == "mixed_unverified"


def test_extra_member_keeps_ownership_unverified():
    members = pair()
    extra = copy.deepcopy(members[0])
    extra["chain"] = ["additional"]
    assert audit.classify([*members, extra])["classification"] == "mixed_unverified"


def test_observed_marker_evidence_must_match_frozen_input():
    members = pair()
    recorded = [
        {"container_chain": m["chain"], "field": STREAMED_SCENE_MARKER, "value": m["marker"]}
        for m in members
    ]
    audit.verify_frozen_evidence(members, recorded)
    recorded[0]["value"] = False
    with pytest.raises(ValueError, match="Frozen"):
        audit.verify_frozen_evidence(members, recorded)


def test_direct_pptr_witness_requires_exact_non_null_file_and_path_ids():
    from types import SimpleNamespace as Obj

    values = [
        {"m_FileID": 2, "m_PathID": 200},  # wrong external file even though PathID exists
        {"m_FileID": 1, "m_PathID": 0},    # null
        {"m_FileID": 1, "m_PathID": 999},  # dangling target
        {"m_FileID": 1, "m_PathID": 200},  # concrete typed target
    ]
    owner = Obj(
        objects={
            17: Obj(type=Obj(name="MeshRenderer"), path_id=17,
                    parse_as_dict=lambda: {"m_Materials": values}),
        },
    )
    target = Obj(objects={200: Obj(type=Obj(name="Material"), path_id=200)})
    assert audit.direct_witness(owner, target, 1) == {
        "scene_object_class": "MeshRenderer", "scene_object_path_id": "17", "field": "m_Materials",
        "array_index": 3, "file_id": 1,
        "companion_object_class": "Material", "companion_object_path_id": "200",
    }
    target.objects[200].type.name = "Mesh"
    assert audit.direct_witness(owner, target, 1) is None
    values.pop()
    assert audit.direct_witness(owner, target, 1) is None


def test_checked_source_rejects_relative_escape(tmp_path):
    with pytest.raises(ValueError, match="normalized"):
        audit.checked_source(tmp_path, "../other-bundle")
    with pytest.raises(ValueError, match="POSIX"):
        audit.checked_source(tmp_path, r"other\file")


def test_script_fallback_uses_only_the_engine_header_reference():
    from types import SimpleNamespace as Obj

    parsed = {"m_Script": {"m_FileID": 1, "m_PathID": 7}, "customField": {"m_FileID": 1, "m_PathID": 7}}
    owner = Obj(objects={46: Obj(type=Obj(name="MonoBehaviour"), path_id=46, parse_as_dict=lambda: parsed)})
    target = Obj(objects={7: Obj(type=Obj(name="MonoScript"), path_id=7)})
    assert audit.direct_witness(owner, target, 1)["field"] == "m_Script"
    parsed.pop("m_Script")
    assert audit.direct_witness(owner, target, 1) is None
