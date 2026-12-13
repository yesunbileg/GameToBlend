import json
from collections import defaultdict
from types import SimpleNamespace

import pytest

from gametoblend.common import Hold
from gametoblend.pipeline import install_outputs
from gametoblend.reference_evidence import MAX_CANDIDATES, MAX_ISSUES, ReferenceTrace
from gametoblend.unity import UnityGraph, extract

from .fixture import make_fixture


def test_unresolved_texture_gets_structured_evidence_in_index_and_hold_report(tmp_path):
    source = make_fixture(tmp_path / "input")
    stage = tmp_path / "stage"
    stage.mkdir()
    found = extract(source, stage, {"unity-native": ["beacons.bundle"]}, index_only=True)
    rows = {row["name"]: row for row in found["entries"]}
    row = rows["Incomplete Beacon"]
    assert row["status"] == "HOLD" and row["reasons"]
    evidence, = row["reference_issues"]
    assert evidence["code"] == "missing_path_id"
    assert evidence["origin"]["file"] == "beacons.bundle"
    assert evidence["origin"]["path_id"] == "43"
    assert evidence["pointer"] == {"file_id": 0, "path_id": "999"}
    assert evidence["expected_class"] == "Texture2D"
    assert evidence["relation"] == "_MainTex"
    assert "file" not in row and "spec" not in row
    assert "reference_issues" not in rows["Calibration Beacon"]
    report_root = tmp_path / "out"
    (report_root / "HOLD").mkdir(parents=True)
    install_outputs([row], report_root, stage)
    report = json.loads((report_root / row["report"]).read_text())
    assert report["reference_issues"] == [evidence]


class Serial:
    def __init__(self, parent, *, external=None):
        self.parent = parent
        self.externals = [SimpleNamespace(path=external)] if external is not None else []
        self.objects = {}


def graph_for(external):
    graph = object.__new__(UnityGraph)
    graph.env = object()
    source = Serial(graph.env, external=external)
    graph.sources = {source: ("deep/origin.assets",)}
    graph.serialized = defaultdict(list)
    graph.reference_trace = ReferenceTrace(graph.sources)
    return graph, source


def pointer(source, file_id, path_id):
    return SimpleNamespace(assetsfile=source, m_FileID=file_id, m_PathID=path_id)


def test_ambiguity_reports_sorted_qualified_candidates_and_caps_list():
    graph, source = graph_for("archive:/CAB/duplicate.assets")
    names = [f"group-{i:02}/b.bundle" for i in range(MAX_CANDIDATES + 3)]
    for name in reversed(names):
        # Each bundle mounts an archive named CAB that also holds duplicate.assets.
        parent = object()
        serial, mount = Serial(parent), Serial(parent)
        graph.sources[serial] = (name, "duplicate.assets")
        graph.sources[mount] = (name, "CAB")
        graph.serialized["duplicate.assets"].append(serial)
        graph.serialized["cab"].append(mount)
    decoy = Serial(object())
    graph.sources[decoy] = ("unmounted.bundle", "duplicate.assets")
    graph.serialized["duplicate.assets"].append(decoy)
    token = pointer(source, 1, -9007199254740997)
    with pytest.raises(Hold, match="Missing or ambiguous"):
        graph.resolve(token, "Mesh")
    issue, = graph.reference_trace.records.values()
    assert issue["code"] == "ambiguous_external"
    assert issue["pointer"] == {"file_id": 1, "path_id": "-9007199254740997"}
    assert issue["authored_external"] == "archive:/CAB/duplicate.assets"
    assert issue["candidate_count"] == len(names) and issue["candidates_truncated"]
    assert issue["candidates"] == [
        {"file": name, "container_chain": ["duplicate.assets"]} for name in names[:MAX_CANDIDATES]
    ]


def test_relative_resolution_keeps_exact_preference_and_separates_failure_types():
    graph, source = graph_for("../select/dep.assets")
    exact, namesake = Serial(graph.env), Serial(graph.env)
    graph.sources.update({exact: ("select/dep.assets",), namesake: ("else/dep.assets",)})
    graph.serialized["dep.assets"] = [namesake, exact]
    mesh = SimpleNamespace(type=SimpleNamespace(name="Mesh"))
    exact.objects[7] = mesh
    assert graph.resolve(pointer(source, 1, 7), "Mesh") is mesh
    for token, expected in [
        (pointer(source, 1, 7), "Texture2D"),
        (pointer(source, 1, 8), "Mesh"),
        (pointer(source, 2, 7), "Mesh"),
    ]:
        with pytest.raises(Hold):
            graph.resolve(token, expected)
    assert [issue["code"] for issue in graph.reference_trace.records.values()] == [
        "class_mismatch", "missing_path_id", "invalid_external_index",
    ]
    first = next(iter(graph.reference_trace.records.values()))
    assert first["actual_class"] == "Mesh"
    assert first["candidates"] == [{"file": "select/dep.assets", "container_chain": []}]


def test_reference_audit_keeps_unique_records_only_and_bounds_per_asset():
    graph, source = graph_for("absent.assets")
    for _ in range(MAX_ISSUES + 5):
        with pytest.raises(Hold):
            graph.resolve(pointer(source, 1, 1), "Mesh")
    assert len(graph.reference_trace.records) == 1 and not graph.reference_trace.truncated
    for path_id in range(2, MAX_ISSUES + 5):
        with pytest.raises(Hold):
            graph.resolve(pointer(source, 1, path_id), "Mesh")
    entries = [{"status": "HOLD"}]
    graph.reference_trace.attach(entries, 0)
    assert len(entries[0]["reference_issues"]) == MAX_ISSUES
    assert entries[0]["reference_issues_truncated"]


def test_candidate_identity_with_overlarge_chain_is_bounded_and_json_safe():
    graph, _ = graph_for("absent.assets")
    parent = object()
    origin, serial = Serial(parent, external="absent.assets"), Serial(parent)
    source_name = "a" * 800 + "\udcff"
    chain = tuple("\udcff" * 260 for _ in range(10))
    # The candidate is a sibling in the same nested container as the referencing member.
    graph.sources[origin] = (source_name, *chain, "origin.assets")
    graph.sources[serial] = (source_name, *chain, "absent.assets")
    graph.serialized["absent.assets"] = [serial]
    with pytest.raises(Hold):
        graph.resolve(pointer(origin, 1, 6), "Mesh")
    issue, = graph.reference_trace.records.values()
    candidate, = issue["candidates"]
    assert candidate["identity_truncated"]
    assert len(candidate["file"]) <= 240 and len(candidate["container_chain"]) == 6
    assert all(len(name) <= 240 for name in candidate["container_chain"])
    assert len(json.dumps(candidate, ensure_ascii=False).encode()) < 1800
