"""Explicit loose Unity external paths must not bind a same-basename decoy."""
import pytest

from gametoblend.unity import extract
from tests.fixture import filled, game_object, material, model, ptr, serialize, transform, version_tree


@pytest.mark.parametrize(
    ("external", "target"),
    [
        ("../b/dep.assets", "b/dep.assets"),
        ("./nested/dep.assets", "a/nested/dep.assets"),
        ("..\\b\\dep.assets", "b/dep.assets"),
        ("nested/dep.assets", "a/nested/dep.assets"),
        (r"nested\dep.assets", "a/nested/dep.assets"),
        ("missing/dep.assets", None),
        ("/dep.assets", None),
        (r"C:\dep.assets", None),
        ("../missing/dep.assets", None),
        ("../../dep.assets", None),
        ("dep.assets", "a/dep.assets"),
        # An archive alias names a bundle member; a loose namesake is not that member.
        ("archive:/logical/dep.assets", None),
        ("archive:/dep.assets/dep.assets", None),
    ],
)
def test_loose_external_mesh_identity(tmp_path, external, target):
    shader = filled(version_tree("Shader"))
    shader["m_ParsedForm"]["m_Name"] = "Standard"
    root = {
        1: ("GameObject", game_object("Synthetic Tomato", 2, 3, 4)),
        2: ("Transform", transform(1)),
        3: ("MeshFilter", {"m_GameObject": ptr(1), "m_Mesh": ptr(5, 1)}),
        4: ("MeshRenderer", {"m_GameObject": ptr(1), "m_Enabled": True,
                             "m_Materials": [ptr(7), ptr(7)],
                             "m_LightmapIndex": 65535, "m_LightmapIndexDynamic": 65535}),
        7: ("Material", material("Synthetic material", (1, 1, 1, 1))),
        40: ("Shader", shader),
    }
    files = {
        "a/root.assets": serialize(root, [external]),
        "a/dep.assets": serialize({5: ("Mesh", model("same-basename sibling"))}),
        "b/dep.assets": serialize({5: ("Mesh", model("other directory"))}),
        "a/nested/dep.assets": serialize({5: ("Mesh", model("nested directory"))}),
    }
    for relative, payload in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    stage = tmp_path / "stage"
    stage.mkdir()
    result = extract(tmp_path, stage, {"unity-native": list(files)}, only="Synthetic Tomato", index_only=True)
    assert not result["errors"] and not result["input_diagnostics"]
    row, = result["entries"]
    if target is None:
        assert row["status"] == "HOLD", row
        reason, = row["reasons"]
        assert external in reason and "PathID 5" in reason
    else:
        assert row["status"] == "SOURCE_PASS", row
        ref, = (ref for ref in row["dependencies"].values() if ref["class"] == "Mesh")
        assert (ref["file"], ref["path_id"]) == (target, "5")
