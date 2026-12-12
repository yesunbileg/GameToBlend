"""Exact native selection keeps same-name roles distinct even across hierarchy matches."""
import pytest

from gametoblend.analyzer import analyze
from gametoblend.extract_worker import extract_inputs
from gametoblend.indexing import source_index
from gametoblend.pipeline import run
from tests.fixture import make_fixture


def test_asset_id_selects_only_one_root(tmp_path):
    src = make_fixture(tmp_path / "input")
    report = source_index(src)
    uid = next(e["id"] for e in report["entries"] if e["name"] == "Survey Beacon")
    stage = tmp_path / "stage"
    stage.mkdir()
    result = extract_inputs(src, stage, {"files": analyze(src)[2]["files"], "asset_id": uid})
    assert not result["errors"]
    assert [(e["id"], e["status"]) for e in result["entries"]] == [(uid, "BUILD")]
    assert len(list((stage / "specs").iterdir())) == 1
    assert not list((stage / "files").iterdir())


def test_unknown_root_is_never_a_broad_build(tmp_path):
    source = make_fixture(tmp_path / "input")
    args = (source, tmp_path / "out", tmp_path / "db", "fixture")
    with pytest.raises(ValueError, match="asset-id"):
        run(*args, asset_id="invalid")
    with pytest.raises(ValueError, match="asset-id"):
        run(*args, only="test", asset_id="0" * 24)
    path, manifest = run(*args, asset_id="0" * 24)
    assert manifest["summary"]["HOLD"] == 1 and not list(path.rglob("*.blend"))
    assert not manifest["summary"]["FILE"]
