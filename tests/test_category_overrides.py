"""Override files validate stable IDs and a closed set of 3D labels."""
import json

import pytest

from gametoblend.category_overrides import load_category_overrides


def test_no_file_and_empty_object_are_legal(tmp_path):
    assert load_category_overrides(None) == {}
    path = tmp_path / "overrides.json"
    path.write_text("{}")
    assert load_category_overrides(path) == {}


def test_exact_supported_labels_and_stable_ids_are_preserved(tmp_path):
    labels = ("Characters", "Animals", "Objects", "Buildings", "Environments", "Nature", "VFX", "Unsorted")
    wanted = {f"{i:024x}": label for i, label in enumerate(labels)}
    path = tmp_path / "overrides.json"
    path.write_text(json.dumps(wanted))
    assert load_category_overrides(str(path)) == wanted


@pytest.mark.parametrize(("document", "reason"), [
    ('{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals","aaaaaaaaaaaaaaaaaaaaaaaa":"Objects"}', "duplicate"),
    ('{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals","\\u0061aaaaaaaaaaaaaaaaaaaaaaa":"Animals"}', "duplicate"),
    ('{"aaaaaaaaaaaaaaaaaaaaaaaa":', "JSON"),
    ('["Animals"]', "object"),
    ('null', "object"),
    ('{"AAAAAAAAAAAAAAAAAAAAAAAA":"Animals"}', "stable ID"),
    ('{"aaaaaaaaaaaaaaaaaaaaaaa":"Animals"}', "stable ID"),
    ('{"aaaaaaaaaaaaaaaaaaaaaaa*":"Animals"}', "stable ID"),
    ('{"folder/Chicken":"Animals"}', "stable ID"),
    ('{"aaaaaaaaaaaaaaaaaaaaaaaa":"animals"}', "category"),
    ('{"aaaaaaaaaaaaaaaaaaaaaaaa":"Textures"}', "category"),
    ('{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals "}', "category"),
    ('{"aaaaaaaaaaaaaaaaaaaaaaaa":["Animals"]}', "category"),
])
def test_rejected_files_name_the_file_and_problem(tmp_path, document, reason):
    path = tmp_path / "overrides.json"
    path.write_text(document)
    with pytest.raises(ValueError) as error:
        load_category_overrides(path)
    assert str(path) in str(error.value)
    assert reason in str(error.value)


def test_invalid_utf8_is_rejected_with_filename(tmp_path):
    path = tmp_path / "overrides.json"
    path.write_bytes(b'{"aaaaaaaaaaaaaaaaaaaaaaaa":"\xff"}')
    with pytest.raises(ValueError, match="UTF-8") as error:
        load_category_overrides(path)
    assert str(path) in str(error.value)


def test_even_whitespace_only_oversize_is_rejected(tmp_path):
    path = tmp_path / "overrides.json"
    path.write_bytes(b" " * (1024 * 1024 + 1) + b"{}")
    with pytest.raises(ValueError, match="too large") as error:
        load_category_overrides(path)
    assert str(path) in str(error.value)


def test_missing_file_is_an_os_error_with_filename(tmp_path):
    path = tmp_path / "missing.json"
    with pytest.raises(OSError) as error:
        load_category_overrides(path)
    assert str(path) in str(error.value)


def test_directory_is_rejected_as_not_a_regular_config_file(tmp_path):
    path = tmp_path / "override-directory.json"
    path.mkdir()
    with pytest.raises(ValueError, match="regular file") as error:
        load_category_overrides(path)
    assert str(path) in str(error.value)
