"""Package FBX categorization follows authored folders and stable asset IDs."""
import pytest

from gametoblend.common import read
from gametoblend.unitypackage import prepare
from tests.test_unitypackage import MODEL, pack


@pytest.mark.parametrize("index_only", (True, False))
def test_package_and_companion_use_authored_folder_before_model_name(tmp_path, index_only):
    archive = pack(tmp_path / "Buildings.unitypackage", include_list=False, assets={
        MODEL: ("Assets/Animals/Models/House.fbx", b"synthetic package model"),
    })
    companions = tmp_path / "SourceFiles"
    (companions / "Nature").mkdir(parents=True)
    (companions / "Nature" / "Architecture.fbx").write_bytes(b"synthetic companion model")
    (companions / "Oak Tree.fbx").write_bytes(b"synthetic name-only companion model")
    stage = tmp_path / "stage"
    stage.mkdir()
    entries, _ = prepare(tmp_path, stage, archive.name, external=companions, index_only=index_only, preview=True)
    models = {entry["name"]: entry for entry in entries if entry["source"]["class"] == "FBX"}
    for name, category, basis in [("House", "Animals", "source_path"),
                                  ("Architecture", "Nature", "source_path"),
                                  ("Oak Tree", "Nature", "name")]:
        entry = models[name]
        assert (entry["category"], entry["category_basis"]) == (category, basis)
        assert entry["status"] == ("INDEXED" if index_only else "BUILD")
        if not index_only:
            spec = read(stage / entry["spec"])
            assert (spec["asset"]["category"], spec["asset"]["category_basis"]) == (category, basis)
            assert entry["preview_reasons"] == ["FBX import with Unity editor material mapping"]


def test_package_override_preserves_stable_identity_and_existing_alias(tmp_path):
    payload = b"synthetic exact model bytes"
    archive = pack(tmp_path / "Pack.unitypackage", include_list=False, assets={
        MODEL: ("Assets/Animals/Model.fbx", payload),
    })
    companions = tmp_path / "SourceFiles"
    (companions / "Buildings").mkdir(parents=True)
    (companions / "Buildings" / "Model.fbx").write_bytes(payload)
    stage = tmp_path / "stage"
    stage.mkdir()
    before, _ = prepare(tmp_path, stage, archive.name, external=companions, index_only=True, preview=True)
    original, = [entry for entry in before if entry["source"]["class"] == "FBX"]
    assert original["category"] == "Animals"
    stage = tmp_path / "stage_override"
    stage.mkdir()
    after, _ = prepare(tmp_path, stage, archive.name, external=companions, preview=True,
                       category_overrides={original["id"]: "Nature"})
    model, = [entry for entry in after if entry["source"]["class"] == "FBX"]
    assert model["id"] == original["id"]
    assert model["source_aliases"] == original["source_aliases"]
    assert (model["category"], model["category_basis"], model["status"]) == ("Nature", "override", "BUILD")
    spec = read(stage / model["spec"])
    assert (spec["asset"]["category"], spec["asset"]["category_basis"]) == ("Nature", "override")
    assert {entry["source"]["class"]: entry["category"] for entry in before if entry is not original} == {
        entry["source"]["class"]: entry["category"] for entry in after if entry is not model
    }
