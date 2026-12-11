import pytest

from gametoblend import common


@pytest.mark.parametrize(("name", "expected"), [
    ("ChickenWhite", "Animals"),
    ("01_AtlanticSalmon-LOD2", "Animals"),
    ("BirdBlue", "Animals"),
    ("VFXSmoke2", "VFX"),
    ("NPCGuard07", "Characters"),
    ("ShedDoor", "Objects"),
    ("OakTree2", "Nature"),
    ("Experimental_001", "Unsorted"),
    ("ChairChicken", "Unsorted"),
    ("Sunfishery", "Unsorted"),
    ("Cathedral", "Unsorted"),
])
def test_asset_names_use_whole_tokens(name, expected):
    assert common.classify_asset(name) == (expected, "unsorted" if expected == "Unsorted" else "name")


def test_closest_exact_directory_wins_over_name_and_outer_directory():
    path = r"Assets\CHARACTERS\Nesting\ANIMALS\Meshes\Door.prefab"
    assert common.classify_asset("Door", [path]) == ("Animals", "source_path")
    assert common.classify_asset("Door", path) == ("Animals", "source_path")


def test_path_basename_and_similar_segments_are_not_category_evidence():
    assert common.classify_asset("Unknown", ["Assets/NotAnimals/Animals.prefab"]) == ("Unsorted", "unsorted")


def test_path_alias_conflict_is_order_independent_and_not_resolved_by_name():
    paths = ["Assets/Animals/Chicken.prefab", "Assets/Props/Chicken.prefab"]
    assert common.classify_asset("ChickenWhite", paths) == ("Unsorted", "unsorted")
    assert common.classify_asset("ChickenWhite", paths[::-1]) == ("Unsorted", "unsorted")


def test_agreeing_path_aliases_win_over_name():
    paths = ["assets/animals/sparrows/a.prefab", "ASSETS/Wildlife/a.prefab", "Assets/Unknown/a.prefab"]
    assert common.classify_asset("Door", paths) == ("Animals", "source_path")


def test_explicit_override_wins_even_on_conflicting_paths():
    paths = ["Assets/Animals/Chicken.prefab", "Assets/Objects/Chicken.prefab"]
    assert common.classify_asset("ChickenWhite", paths, override="Objects") == ("Objects", "override")
    assert common.classify_asset("ChickenWhite", paths, override="Unsorted") == ("Unsorted", "override")


@pytest.mark.parametrize("override", ["Not a category", "objects", "Textures"])
def test_invalid_explicit_override_is_not_ignored(override):
    with pytest.raises(ValueError, match="category"):
        common.classify_asset("ChickenWhite", override=override)


def test_compatibility_wrapper_returns_category_without_basis():
    assert common.category("ChickenWhite") == "Animals"
    assert common.category("Unrecognized") == "Unsorted"
    assert common.CATEGORIES == (
        "Characters", "Animals", "Objects", "Buildings", "Environments", "Nature",
        "VFX", "Textures", "Audio", "UI", "Fonts", "Unsorted",
    )
