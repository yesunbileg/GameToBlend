"""Discovery must not confuse unreadable inputs with a clean empty search."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from gametoblend import gui


def discover(monkeypatch, *, entries=(), errors=(), diagnostics=(), owners=False, cached=False):
    report = {"entries": list(entries), "summary": {}, "errors": list(errors),
              "input_diagnostics": list(diagnostics), "cache_hit": cached}
    monkeypatch.setattr(gui, "source_index", lambda *args, **kwargs: report)
    window = SimpleNamespace(
        running=False, source=Mock(get=lambda: "source"), only=Mock(get=lambda: "Beacon"),
        source_files=Mock(get=lambda: ""), material_preview=Mock(get=lambda: False),
        static_preview=Mock(get=lambda: False), database=None, submit=Mock(),
    )
    gui.Window.discover(window, owners=owners)
    lookup = window.submit.call_args.args[0]
    library, index = lookup(lambda message: None)
    return gui._summary(library, index), list(gui.result_rows(index))


@pytest.mark.parametrize("owners,cached", [(False, False), (True, True)])
def test_clean_empty_search_is_explicit_even_on_cache_hit(monkeypatch, owners, cached):
    status, rows = discover(monkeypatch, owners=owners, cached=cached)
    assert rows == [] and "олдсонгүй" in status
    assert "алдаа" not in status and ("Кэш" in status) == cached


def test_error_only_discovery_shows_source_instead_of_no_match(monkeypatch):
    error = {"source": "fixture.assets", "reason": "Source unavailable"}
    status, rows = discover(monkeypatch, errors=[error])
    assert "алдаа" in status and "олдсонгүй" not in status
    (values, entry), = rows
    assert values[:2] == ("fixture.assets", "INPUT") and "Source unavailable" in values[2]
    assert "Source unavailable" in gui.diagnostic_text(entry)
    assert not list(gui.diagnostic_rows(entry))


def test_partial_discovery_preserves_valid_models_and_all_distinct_failures(monkeypatch):
    model = {"name": "Beacon", "status": "SOURCE_PASS", "id": "a" * 24,
             "source": {"class": "GameObject"},
             "variant": {"kind": "Prefab", "image_count": 1, "mapped_image_count": 1}}
    error = {"source": "other.bundle", "reason": "Read failed"}
    second = {"source": "other.bundle", "reason": "Missing dependency"}
    status, rows = discover(monkeypatch, entries=[model], errors=[error, second],
                            diagnostics=[error | {"code": "intake_unverified"}])
    assert "SOURCE_PASS 1" in status and "INPUT 2" in status and "2 алдаа" in status
    assert "HOLD" not in status and "олдсонгүй" not in status
    assert [values[1] for values, _ in rows] == ["SOURCE_PASS", "INPUT", "INPUT"]
    assert "intake_unverified" in rows[1][0][2] and "Missing dependency" in rows[2][0][2]


def test_input_details_and_copy_preserve_source_reason_and_code(monkeypatch):
    diagnostic = {"source": "scene.bundle", "reason": "Scene excluded", "code": "unsupported_scene"}
    status, rows = discover(monkeypatch, diagnostics=[diagnostic])
    assert "INPUT 1" in status and "алдаа" not in status
    (_, entry), = rows
    assert entry["report"] == "asset_index.json"
    clipboard = []
    window = SimpleNamespace(selected_entry=lambda: entry, root=Mock(clipboard_append=clipboard.append), status=Mock())
    gui.Window.copy_details(window)
    assert clipboard == [gui.diagnostic_text(entry)]
    assert all(value in clipboard[0] for value in diagnostic.values())


def test_scene_exclusion_does_not_hide_an_empty_model_search(monkeypatch):
    diagnostic = {"source": "scene.bundle", "reason": "Scene excluded", "code": "unsupported_scene"}
    status, _ = discover(monkeypatch, diagnostics=[diagnostic])
    assert "олдсонгүй" in status and "INPUT 1" in status
