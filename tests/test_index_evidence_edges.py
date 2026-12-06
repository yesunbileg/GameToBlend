"""Check source-index recommendations against compiled synthetic Unity evidence."""
from gametoblend import indexing
from gametoblend.common import dump, read
from gametoblend.unity import extract
from tests.fixture import make_fixture
from tests.test_lod import lod_fixture


def use_authored_native_fixture(monkeypatch, authored_root):
    # Exercise actual Unity extraction and source-index postprocessing independently
    # of OS sandbox startup. The test owns every byte under authored_root.
    monkeypatch.setattr(indexing, "check_isolation", lambda *args, **kwargs: None)

    def extract_fixture(command, stage, log, *, source, extras, timeout):
        assert source == authored_root and not extras
        request = read(stage / "input.json")
        dump(stage / "extraction.json", extract(
            source, stage, request["files"], request["only"], request["selected_file"],
            index_only=request["index_only"], material_preview=request["material_preview"],
        ))
        return 0

    monkeypatch.setattr(indexing, "worker", extract_fixture)


def test_index_routes_static_lod_as_preview_evidence(tmp_path, monkeypatch):
    source = lod_fixture(tmp_path)
    use_authored_native_fixture(monkeypatch, tmp_path)
    index = indexing.source_index(source, only="Verified LOD")
    row, = index["entries"]
    assert row["status"] == "SOURCE_PASS"
    reason, = row["preview_reasons"]
    assert "LODGroup PathID 102" in reason and "cross-fading and culling" in reason
    issue, = row["diagnostics"]
    assert (issue["code"], issue["disposition"], issue["evidence"]) == ("lod_fidelity", "preview", reason)
    assert index["diagnostic_counts"] == {"lod_fidelity": 1}
    assert "preview" in row["next_check"].lower()


def test_index_routes_material_and_animation_previews_without_reclassifying_holds(tmp_path, monkeypatch):
    source = make_fixture(tmp_path / "input", extra_maps=True, legacy_rotation=True)
    use_authored_native_fixture(monkeypatch, source)
    index = indexing.source_index(source, material_preview=True)
    rows = {row["name"]: row for row in index["entries"]}
    survey, animation, held = (rows[name] for name in ("Survey Beacon", "Calibration Beacon", "Incomplete Beacon"))
    assert survey["status"] == animation["status"] == "SOURCE_PASS"
    diagnostic = next(issue for issue in survey["diagnostics"] if issue["code"] == "material_mapping")
    assert diagnostic["disposition"] == "preview"
    assert "Panel Finish" in diagnostic["evidence"] and "_CustomMask" in diagnostic["evidence"]
    rotation = next(issue for issue in animation["diagnostics"] if issue["code"] == "animation_binding")
    assert rotation["disposition"] == "preview" and "Legacy quaternion source keys" in rotation["evidence"]
    assert animation["clip_ids"] == [rows["Lift Signal"]["id"]]
    assert held["status"] == "HOLD"
    assert held["diagnostics"][0]["code"] == "source_dependency"
    assert held["diagnostics"][0]["disposition"] == "hold"
    assert index["diagnostic_counts"]["animation_binding"] >= 1
    assert index["diagnostic_counts"]["material_mapping"] >= 1


def test_index_keeps_clean_source_pass_without_preview_diagnostic(tmp_path, monkeypatch):
    source = make_fixture(tmp_path / "input")
    use_authored_native_fixture(monkeypatch, source)
    row, = indexing.source_index(source, only="Survey Beacon")["entries"]
    assert row["status"] == "SOURCE_PASS"
    assert not row["diagnostics"]
    assert row["next_tool"] == "Blender" and "exported file" in row["next_check"]
