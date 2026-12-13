"""The source graph keeps shared small records, not every parsed payload object."""
from gametoblend.unity import UNRETAINED_CLASSES, UnityGraph, extract
from tests.fixture import make_fixture


def test_payload_objects_are_parsed_on_demand_and_not_retained(tmp_path):
    source = make_fixture(tmp_path / "input")
    graph = UnityGraph(source, ["beacons.bundle"])
    kinds = {reader.type.name for reader in graph.readers}
    assert {"Mesh", "Texture2D", "AnimationClip"} <= kinds & UNRETAINED_CLASSES
    for reader in graph.readers:
        first, second = graph.get(reader), graph.get(reader)
        if reader.type.name in UNRETAINED_CLASSES:
            assert first is not second and id(reader) not in graph.objects
            assert getattr(first, "m_Name", None) == getattr(second, "m_Name", None)
        else:
            assert first is second and graph.objects[id(reader)] is first


def test_index_and_build_specs_do_not_depend_on_retained_payloads(tmp_path, monkeypatch):
    source = make_fixture(tmp_path / "input")
    results = []
    for retained in (frozenset(), UNRETAINED_CLASSES):
        monkeypatch.setattr("gametoblend.unity.UNRETAINED_CLASSES", retained)
        stage = tmp_path / f"stage-{len(results)}"
        stage.mkdir()
        results.append(extract(source, stage, {"unity-native": ["beacons.bundle"]}))
    assert results[0]["entries"] == results[1]["entries"]
