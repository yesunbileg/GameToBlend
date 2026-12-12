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


def test_exact_batch_keeps_missing_ids_visible_and_reuses_duplicate_selections(tmp_path, required_blender):
    from gametoblend.cli import parser

    src = make_fixture(tmp_path / "input")
    roots = {e["name"]: e["id"] for e in source_index(src)["entries"]}
    a, b = roots["Survey Beacon"], roots["Calibration Beacon"]
    missing = "f" * 24
    args = parser().parse_args(["run", str(src), "--permission-note", "fixture",
                                "--asset-id", a, "--asset-id", b, "--asset-id", a, "--asset-id", missing])
    task = (src, tmp_path / "out", tmp_path / "db", "fixture")
    lib, data = run(*task, asset_id=args.asset_id)
    assert data["profile"]["asset_id"] == sorted([a, b, missing])
    assert {e["id"] for e in data["entries"] if e["status"] == "READY"} == {a, b}
    assert data["summary"] == {"READY": 2, "FILE": 0, "PREVIEW": 0, "HOLD": 1}
    held, = [e for e in data["entries"] if e["status"] == "HOLD"]
    assert missing in str(held["reasons"]) and (lib / held["report"]).is_file()
    assert run(*task, asset_id=[missing, b, a])[0] == lib


@pytest.mark.parametrize("values", [[], ["f" * 24, ""], ["a" * 24, None], ["A" * 24], 12])
def test_empty_or_invalid_batch_never_selects_the_full_library(tmp_path, values):
    with pytest.raises(ValueError, match="asset-id"):
        run(tmp_path / "input", tmp_path / "out", tmp_path / "db", "fixture", asset_id=values)
    assert not (tmp_path / "out").exists()
