"""Unity external references resolve by authored identity, never by a namesake elsewhere."""
import pytest

from gametoblend.unity import extract
from tests.fixture import bundle, filled, game_object, material, model, ptr, serialize, transform, version_tree

ROOT_CAB = "CAB-0b1c2d3e4f5a69788796a5b4c3d2e1f0"
DEP_CAB = "CAB-dep"
BUILTIN = "unity default resources"


def mesh_file(label):
    return serialize({5: ("Mesh", model(label))})


def root_objects():
    shader = filled(version_tree("Shader"))
    shader["m_ParsedForm"]["m_Name"] = "Standard"
    return {
        1: ("GameObject", game_object("Synthetic Tomato", 2, 3, 4)),
        2: ("Transform", transform(1)),
        3: ("MeshFilter", {"m_GameObject": ptr(1), "m_Mesh": ptr(5, 1)}),
        4: ("MeshRenderer", {"m_GameObject": ptr(1), "m_Enabled": True,
                             "m_Materials": [ptr(7), ptr(7)],
                             "m_LightmapIndex": 65535, "m_LightmapIndexDynamic": 65535}),
        7: ("Material", material("Synthetic material", (1, 1, 1, 1))),
        40: ("Shader", shader),
    }


def mesh_row(tmp_path, external, files, *, root="Data/level0", members=None):
    """Index one GameObject whose MeshFilter points at PathID 5 through `external`."""
    payload = serialize(root_objects(), [external])
    if members is not None:
        payload = bundle({ROOT_CAB: (payload, 4), **members})
    files = {root: payload, **files}
    for relative, data in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    stage = tmp_path / "stage"
    stage.mkdir()
    result = extract(tmp_path, stage, {"unity-native": list(files)}, only="Synthetic Tomato", index_only=True)
    assert not result["errors"] and not result["input_diagnostics"]
    row, = result["entries"]
    return row


def assert_mesh(row, file, chain=()):
    assert row["status"] == "SOURCE_PASS", row
    ref, = (ref for ref in row["dependencies"].values() if ref["class"] == "Mesh")
    assert (ref["file"], ref["container_chain"], ref["path_id"]) == (file, list(chain), "5")


def assert_hold(row, external, code):
    assert row["status"] == "HOLD", row
    reason, = row["reasons"]
    assert external in reason and "PathID 5" in reason
    issue, = row["reference_issues"]
    assert issue["code"] == code and issue["authored_external"] == external
    return issue


@pytest.mark.parametrize("external", ["Library/unity default resources", r"Library\unity default resources"])
def test_loose_player_file_uses_its_data_folder_builtin_resources(tmp_path, external):
    row = mesh_row(tmp_path, external, {
        f"Data/Resources/{BUILTIN}": mesh_file("built-in"),
        f"Resources/{BUILTIN}": mesh_file("another player's built-in"),
        f"Data/Library/{BUILTIN}": mesh_file("editor path decoy"),
    })
    assert_mesh(row, f"Data/Resources/{BUILTIN}")


def test_loose_builtin_extra_is_data_folder_relative(tmp_path):
    row = mesh_row(tmp_path, "Resources/unity_builtin_extra", {
        "Data/Resources/unity_builtin_extra": mesh_file("extra"),
        "Resources/unity_builtin_extra": mesh_file("other extra"),
    })
    assert_mesh(row, "Data/Resources/unity_builtin_extra")


def test_loose_builtin_resources_of_another_data_folder_are_rejected(tmp_path):
    external = "Library/unity default resources"
    row = mesh_row(tmp_path, external, {
        f"Resources/{BUILTIN}": mesh_file("parent folder"),
        f"Other/Resources/{BUILTIN}": mesh_file("sibling player"),
    })
    assert "candidates" not in assert_hold(row, external, "missing_external")


def test_bundle_uses_builtin_resources_of_its_enclosing_data_folder(tmp_path):
    row = mesh_row(tmp_path, "Library/unity default resources", {
        f"Data/Resources/{BUILTIN}": mesh_file("built-in"),
        f"Other/Resources/{BUILTIN}": mesh_file("unrelated player"),
    }, root="Data/StreamingAssets/root.bundle", members={})
    assert_mesh(row, f"Data/Resources/{BUILTIN}")


@pytest.mark.parametrize(("files", "code"), [
    ({f"Other/Resources/{BUILTIN}": mesh_file("unrelated player")}, "missing_external"),
    ({f"Data/Resources/{BUILTIN}": mesh_file("inner"), f"Resources/{BUILTIN}": mesh_file("outer")},
     "ambiguous_external"),
])
def test_bundle_builtin_resources_must_be_unique_and_enclosing(tmp_path, files, code):
    external = "Library/unity default resources"
    row = mesh_row(tmp_path, external, files, root="Data/StreamingAssets/root.bundle", members={})
    assert_hold(row, external, code)


def test_archive_alias_matches_archive_and_member_not_loose_namesake(tmp_path):
    external = f"archive:/{DEP_CAB}/{DEP_CAB}"
    row = mesh_row(tmp_path, external, {
        "Data/StreamingAssets/dep.bundle": bundle({DEP_CAB: (mesh_file("archive member"), 4)}),
        f"Data/StreamingAssets/{DEP_CAB}": mesh_file("loose namesake"),
    }, root="Data/StreamingAssets/root.bundle", members={})
    assert_mesh(row, "Data/StreamingAssets/dep.bundle", [DEP_CAB])


def test_archive_alias_prefers_the_referencing_archive(tmp_path):
    external = f"archive:/{ROOT_CAB}/shared.assets"
    row = mesh_row(tmp_path, external, {
        "other.bundle": bundle({ROOT_CAB: (mesh_file("same mount name"), 4),
                                "shared.assets": (mesh_file("other archive"), 4)}),
    }, root="root.bundle", members={"shared.assets": (mesh_file("own archive"), 4)})
    assert_mesh(row, "root.bundle", ["shared.assets"])


@pytest.mark.parametrize(("external", "code"), [
    # The member exists, but no container is mounted under the authored archive name.
    (f"archive:/CAB-other/{DEP_CAB}", "missing_external"),
    (f"archive:/{DEP_CAB}/{DEP_CAB}/extra", "unsupported_external"),
    (f"archive:/{DEP_CAB}", "unsupported_external"),
    # A bundle member's bare name or other path never selects a file outside its container.
    (DEP_CAB, "missing_external"),
    (f"StreamingAssets/{DEP_CAB}", "unsupported_external"),
])
def test_bundle_external_never_falls_back_to_a_namesake(tmp_path, external, code):
    row = mesh_row(tmp_path, external, {
        "Data/StreamingAssets/dep.bundle": bundle({DEP_CAB: (mesh_file("archive member"), 4)}),
    }, root="Data/StreamingAssets/root.bundle", members={})
    assert_hold(row, external, code)


def test_archive_mounted_twice_is_ambiguous(tmp_path):
    external = f"archive:/{DEP_CAB}/{DEP_CAB}"
    row = mesh_row(tmp_path, external, {
        "a/dep.bundle": bundle({DEP_CAB: (mesh_file("first copy"), 4)}),
        "b/dep.bundle": bundle({DEP_CAB: (mesh_file("second copy"), 4)}),
    }, root="root.bundle", members={})
    issue = assert_hold(row, external, "ambiguous_external")
    assert [item["file"] for item in issue["candidates"]] == ["a/dep.bundle", "b/dep.bundle"]


def test_loose_bare_name_needs_a_same_folder_sibling(tmp_path):
    external = "sharedassets0.assets"
    row = mesh_row(tmp_path, external, {"Other/sharedassets0.assets": mesh_file("only namesake")})
    assert_hold(row, external, "missing_external")
    sibling = mesh_row(tmp_path / "sibling", external, {
        "Data/sharedassets0.assets": mesh_file("same folder"),
        "Other/sharedassets0.assets": mesh_file("another folder"),
    })
    assert_mesh(sibling, "Data/sharedassets0.assets")
