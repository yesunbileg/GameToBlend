"""Artist-facing source selection, diagnostics and exact native retries."""
from types import SimpleNamespace
from unittest.mock import Mock

from gametoblend import gui
from gametoblend.library import find_owners
from gametoblend.indexing import source_index
from tests import fixture
from tests.test_native_payload_integrity import scene


def test_held_first_slot_does_not_hide_owner_of_a_later_texture(tmp_path):
    objects = scene()
    objects[4][1]["m_Materials"] = [fixture.ptr(999), fixture.ptr(41)]
    source = tmp_path / "missing.assets"
    source.write_bytes(fixture.serialize(objects))
    report = source_index(source)
    entry, = find_owners(report["entries"], "Paint image")
    assert entry["status"] == "HOLD"
    assert [s["slot_index"] for s in entry["owner_matches"]] == [1]
    error, = entry["renderer_slot_errors"]
    assert error["slot_index"] == 0 and "999" in error["error"] and error["renderer_path"] == "Painted panel"
    text = gui.diagnostic_text(entry)
    assert "999" in text and "UV0" in text and "Base Color" in text and "Дараагийн шалгалт" in text


def test_multiple_missing_materials_report_each_slot(tmp_path):
    objects = scene()
    objects[4][1]["m_Materials"] = [fixture.ptr(998), fixture.ptr(999)]
    source = tmp_path / "missing.assets"
    source.write_bytes(fixture.serialize(objects))
    entry, = source_index(source, only="Painted panel")["entries"]
    assert entry["status"] == "HOLD"
    assert [s["slot_index"] for s in entry["renderer_slot_errors"]] == [0, 1]
    assert all(str(p) in gui.diagnostic_text(entry) for p in (998, 999))


def control(value):
    return SimpleNamespace(get=lambda: value)


def test_source_lookup_honors_user_material_setting(monkeypatch):
    lookup = Mock(return_value={"entries": [], "summary": {}})
    monkeypatch.setattr(gui, "source_index", lookup)
    window = SimpleNamespace(running=False, source=control("origin"), only=control("name"), source_files=control(""),
                             material_preview=control(False), static_preview=control(False), database="history",
                             submit=lambda callback: callback(lambda progress: None))
    gui.Window.discover(window)
    assert lookup.call_args.kwargs["material_preview"] is False
    assert lookup.call_args.kwargs["static_preview"] is False


def test_multiple_selected_models_never_start_a_broad_build():
    first, second = "a" * 24, "b" * 24
    rows = {"a": {"id": first, "source": {"class": "GameObject"}},
            "b": {"id": second, "source": {"class": "GameObject"}, "static_preview": {"source_id": "c" * 24}}}
    window = SimpleNamespace(running=False, entries=rows, source=control("origin"), lookup_source="origin",
                             tree=SimpleNamespace(selection=lambda: tuple(rows)), static_preview=control(False),
                             status=Mock(), start=Mock())
    gui.Window.convert_selection(window)
    window.start.assert_not_called()
    window.static_preview = control(True)
    gui.Window.convert_selection(window)
    window.start.assert_called_once_with(asset_id=[first, second], rebuild=False)
    rows["file"] = {"source": {"class": "Texture2D"}}
    gui.Window.convert_selection(window)
    assert window.start.call_count == 1


def test_result_shows_connected_count_and_keeps_disconnected_reason():
    entry = {"name": "sample", "id": "xyz", "status": "PREVIEW",
             "variant": {"kind": "Static", "image_count": 2, "mapped_image_count": 1},
             "texture_slots": [{"material": "Mat", "slot": "_SecondTex", "texture_id": "img",
                                "result": "retained_only"}]}
    (row, _), = gui.result_rows({"entries": [entry]})
    assert "1/2" in row[2] and "Хадгалсан, холбоогүй" in gui.diagnostic_text(entry)
