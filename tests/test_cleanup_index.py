"""Preserve index output order and the isolated worker request while refactoring."""

from gametoblend import indexing
from gametoblend.common import dump, read
from tests.fixture import make_fixture


def test_index_worker_request_and_enrichment_keep_existing_contract(tmp_path, monkeypatch):
    source = make_fixture(tmp_path / "input") / "beacons.bundle"
    clip_id = "first-clip"
    receipt = {"source": source.name, "evidence_scope": "unityfs_header_only"}
    traced_issue = {"code": "missing_path_id", "pointer": {"file_id": 0, "path_id": "999"}}
    calls = []

    def isolation(stage, *, source, extras):
        calls.append("check")
        assert stage.is_dir() and source == tmp_path / "input" and extras == ()

    def worker(command, stage, log, *, source, extras, timeout):
        calls.append("worker")
        assert command[-2].name == "extract_worker.py" and command[-1] == stage
        assert stage == log.parent and source == tmp_path / "input" and extras == ()
        assert timeout == 27
        config = read(stage / "input.json")
        assert config["files"]["unity-native"] == ["beacons.bundle"]
        assert {k: v for k, v in config.items() if k != "files"} == {
            "selected_file": "beacons.bundle", "only": "Beacon", "index_only": True,
            "material_preview": True, "source_files": None,
        }
        dump(stage / "extraction.json", {"entries": [
            {"name": "Beacon A", "status": "SOURCE_PASS", "preview_reasons": ["Unity camera transitions"],
             "dependencies": {clip_id: {"class": "AnimationClip"}, "body": {"class": "Mesh"}},
             "material_approximations": [{"shader": "Lit", "material": "Shell", "reasons": ["tint preview"]}]},
            {"name": "Beacon B", "status": "HOLD", "reasons": ["Missing Unity PathID 999"],
             "reference_issues": [traced_issue]},
        ], "input_evidence": [receipt]})
        return 0

    monkeypatch.setattr(indexing, "check_isolation", isolation)
    monkeypatch.setattr(indexing, "worker", worker)
    index = indexing.source_index(source, "Beacon", timeout=27, material_preview=True)

    assert calls == ["check", "worker"]
    assert index["input_evidence"] == [receipt]
    assert index["summary"] == {"SOURCE_PASS": 1, "HOLD": 1}
    assert index["diagnostic_counts"] == {"lod_fidelity": 1, "material_mapping": 1, "source_dependency": 1}
    first, second = index["entries"]
    assert (first["name"], second["name"]) == ("Beacon A", "Beacon B")
    assert first["clip_ids"] == [clip_id] and first["next_tool"] == "Blender"
    assert [(item["code"], item["disposition"]) for item in first["diagnostics"]] == [
        ("lod_fidelity", "preview"), ("material_mapping", "preview"),
    ]
    assert second["clip_ids"] == [] and "next_tool" not in second
    assert second["reference_issues"] == [traced_issue]
    assert second["diagnostics"][0]["disposition"] == "hold"
