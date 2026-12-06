"""Verify MaterialList ownership when an exact FBX companion is renamed."""
import pytest

from gametoblend.common import read
from gametoblend.unitypackage import prepare
from tests.test_unitypackage import MODEL, ORDER, SLOTS, pack


@pytest.mark.parametrize("different_order", [False, True])
@pytest.mark.parametrize("index_only", [False, True])
def test_case_renamed_exact_companion_with_shared_material_list(tmp_path, different_order, index_only):
    assets = {MODEL: ("Assets/Nested/TrialScanner.fbx", b"identical synthetic FBX")}
    if different_order:
        conflicting_order = ORDER.replace("TrialScanner", "trialscanner").replace("Lit Panel (Panel Atlas)", "Casing")
        assets[SLOTS] = ("Assets/Fixture/MaterialList.txt", (ORDER + "\n" + conflicting_order).encode())
    archive = pack(tmp_path / "Pack.unitypackage", assets=assets)
    companions = tmp_path / "SourceFiles"
    nested = companions / "Model"
    nested.mkdir(parents=True)
    (nested / "trialscanner.FBX").write_bytes(assets[MODEL][1])
    stage = tmp_path / "stage"
    stage.mkdir()

    entries, _ = prepare(tmp_path, stage, archive.name, external=companions, index_only=index_only, preview=True)
    models = [row for row in entries if row["source"]["class"] == "FBX"]
    if different_order:
        assert len(models) == 2
        assert all(row["status"] == "HOLD" and "different MaterialList assignments" in row["reasons"][0] for row in models)
    else:
        [primary] = models
        assert primary["status"] == ("INDEXED" if index_only else "BUILD")
        assert primary["source"]["guid"] == MODEL
        assert primary["material_list"]["slots"] == {"ScannerSurface": ["Lit Panel (Panel Atlas)", "Casing (Uses custom shader)"]}
        [alias] = primary["source_aliases"]
        assert alias["asset_path"] == "Model/trialscanner.FBX"
        assert alias["sha256"] == primary["source"]["sha256"]

        if not index_only:
            spec = read(stage / primary["spec"])
            assert (stage / spec["fbx"]).read_bytes() == assets[MODEL][1]
            assert spec["asset"]["material_list"] == primary["material_list"]
            assert spec["features"]["explicit_slots"] is True
