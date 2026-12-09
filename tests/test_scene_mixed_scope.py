from gametoblend.analyzer import analyze
from gametoblend.unity import extract
from tests import fixture


def test_marked_scene_with_unclassified_ordinary_sibling_is_not_labeled_scene_only(tmp_path, monkeypatch):
    serialize, bundle = fixture.serialize, fixture.bundle

    def strip_bundle_metadata(objects, externals=()):
        ordinary = {key: value for key, value in objects.items() if value[0] != "AssetBundle"}
        return serialize(ordinary, externals)

    def index(source, name):
        _, root, probe = analyze(source)
        stage = tmp_path / name
        stage.mkdir()
        return extract(root, stage, probe["files"], only="Survey Beacon", index_only=True)

    monkeypatch.setattr(fixture, "serialize", strip_bundle_metadata)
    ordinary = fixture.make_fixture(tmp_path / "ordinary")
    assert [(row["name"], row["status"]) for row in index(ordinary, "ordinary-stage")["entries"]] == [
        ("Survey Beacon", "SOURCE_PASS"),
    ]
    scene = serialize({1: ("AssetBundle", {"m_IsStreamedSceneAssetBundle": True})})
    monkeypatch.setattr(fixture, "bundle", lambda members: bundle(members | {"CAB-marked-scene": (scene, 4)}))
    mixed = fixture.make_fixture(tmp_path / "mixed")
    result = index(mixed, "mixed-stage")

    assert result["entries"] == []  # No scene or ambiguously scoped rows enter the dependency graph.
    [diag] = result["input_diagnostics"]
    assert diag["code"] == "unsupported_unity_streamed_scene"
    assert diag["scene_scope"] == "mixed_unverified"
    assert "unverified" in diag["reason"]
    assert {"container_chain": ["CAB-marked-scene"], "field": "m_IsStreamedSceneAssetBundle", "value": True} in diag["evidence"]
    assert {"container_chain": [fixture.CAB], "field": "m_IsStreamedSceneAssetBundle", "value": None} in diag["evidence"]


def test_conflicting_explicit_flags_quarantine_scene_members(tmp_path):
    true_scene = fixture.serialize({1: ("AssetBundle", {"m_IsStreamedSceneAssetBundle": True})})
    ordinary = fixture.serialize({1: ("AssetBundle", {"m_IsStreamedSceneAssetBundle": False})})
    source = tmp_path / "mixed.bundle"
    source.write_bytes(fixture.bundle({"CAB-scene": (true_scene, 4), "CAB-ordinary": (ordinary, 4)}))
    _, root, probe = analyze(source)
    stage = tmp_path / "stage"
    stage.mkdir()
    result = extract(root, stage, probe["files"], selected_file=probe["selected_file"], index_only=True)
    assert result["entries"] == [] and result["inventory"] == {} and result["errors"] == []
    [diag] = result["input_diagnostics"]
    assert diag["code"] == "unsupported_unity_streamed_scene"
    assert diag["scene_scope"] == "mixed_unverified"
    assert [item["value"] for item in diag["evidence"]] == [False, True]
