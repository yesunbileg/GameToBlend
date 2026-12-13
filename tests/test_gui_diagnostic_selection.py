from types import SimpleNamespace
from unittest.mock import Mock

from gametoblend import gui

RENDERER = "a" * 24
OTHER_RENDERER = "b" * 24
MATERIAL = "c" * 24
OTHER_MATERIAL = "d" * 24
TEXTURE = "e" * 24


def _asset(n, *, class_name="GameObject", renderer=None, texture=None):
    return {"id": f"{n:024x}", "name": "Same name", "status": "HOLD",
            "source": {"class": class_name},
            "renderer_slot_errors": [renderer] if renderer else [],
            "texture_slots": [texture] if texture else []}


def _renderer(**overrides):
    return {"renderer_id": RENDERER, "renderer_path": "Shared/Renderer", "slot_index": 0,
            "material_id": MATERIAL, "error": "Missing source UV1"} | overrides


def _texture(**overrides):
    return {"material_id": MATERIAL, "material": "Shared material", "slot": "_SecondTex",
            "texture_id": TEXTURE, "result": "unresolved", "error": "Cannot read texture"} | overrides


def _window(entries, selected=("0",)):
    window = object.__new__(gui.Window)
    window.entries = {str(i): entry for i, entry in enumerate(entries)}
    window.running = False
    window.lookup_source = "/source"
    window.database = "/db"
    window.source = SimpleNamespace(get=lambda: "/source")
    window.output = SimpleNamespace(get=lambda: "/output")
    window.note = SimpleNamespace(get=lambda: "authorized")
    window.only = SimpleNamespace(get=lambda: "unrelated name")
    window.recovery = SimpleNamespace(get=lambda: True)
    window.static_preview = SimpleNamespace(get=lambda: True)
    window.material_preview = SimpleNamespace(get=lambda: True)
    window.source_files = SimpleNamespace(get=lambda: "")
    window.status = SimpleNamespace(set=Mock())
    window.tree = SimpleNamespace(selection=Mock(return_value=selected), selection_set=Mock(),
                                  focus=Mock(), see=Mock(), focus_set=Mock())
    window.submit = Mock()
    window.root = object()
    return window


def test_exact_renderer_slot_selects_only_affected_native_ids():
    origin = _asset(1, renderer=_renderer())
    window = _window([origin, _asset(2, renderer=_renderer()), _asset(3, renderer=_renderer(slot_index=1)),
                      _asset(4, renderer=_renderer(renderer_id=OTHER_RENDERER)),
                      _asset(5, renderer=_renderer(material_id=OTHER_MATERIAL)),
                      _asset(6, class_name="FBX", renderer=_renderer()),
                      _asset(7, renderer=_renderer(error="Other failure"))])
    key, label = next(gui.diagnostic_rows(origin))
    assert "Shared/Renderer" in label and "Missing source UV1" in label

    assert window.select_diagnostic_assets(origin, key)
    window.tree.selection_set.assert_called_once_with("0", "1")
    window.tree.see.assert_called_once_with("0")
    window.submit.assert_not_called()


def test_texture_issue_matches_exact_binding_and_not_successful_shared_uses():
    origin = _asset(1, texture=_texture())
    window = _window([origin, _asset(2, texture=_texture(material="Different display label")),
                      _asset(3, texture=_texture(result="mapped", error=None)),
                      _asset(4, texture=_texture(material_id=OTHER_MATERIAL)),
                      _asset(5, texture=_texture(slot="_MainTex")),
                      _asset(6, texture=_texture(texture_id=None)),
                      _asset(7, texture=_texture(error="Other failure"))])
    key, label = next(gui.diagnostic_rows(origin))
    assert "_SecondTex" in label and "Cannot read texture" in label

    assert window.select_diagnostic_assets(origin, key)
    window.tree.selection_set.assert_called_once_with("0", "1")


def test_texture_uv_issue_stays_renderer_specific_even_for_same_material():
    origin = _asset(1, texture=_texture(result="mapped", missing_uv_renderers=[RENDERER],
                                        uv_map="UV1", error="missing UV"))
    same = _asset(2, texture=_texture(missing_uv_renderers=[RENDERER, OTHER_RENDERER],
                                      uv_map="UV1", error="missing UV on both"))
    other_renderer = _asset(3, texture=_texture(missing_uv_renderers=[OTHER_RENDERER], uv_map="UV1"))
    other_uv = _asset(4, texture=_texture(missing_uv_renderers=[RENDERER], uv_map="UV2"))
    window = _window([origin, same, other_renderer, other_uv])

    key, label = next(gui.diagnostic_rows(origin))
    assert RENDERER in label and "UV1" in label
    assert window.select_diagnostic_assets(origin, key)
    window.tree.selection_set.assert_called_once_with("0", "1")


def test_stale_or_unscoped_diagnostic_never_changes_selection():
    origin = _asset(1, renderer=_renderer())
    window = _window([_asset(2, renderer=_renderer())])
    key, _ = next(gui.diagnostic_rows(origin))

    assert not window.select_diagnostic_assets(origin, key)
    window.tree.selection_set.assert_not_called()
    window.submit.assert_not_called()
    assert not list(gui.diagnostic_rows(_asset(3, renderer=_renderer(renderer_id=None))))


def test_recheck_dispatches_exact_ids_with_explicit_rebuild_and_without_filters():
    window = _window([_asset(1), _asset(2), _asset(3)], selected=("0", "1"))

    window.convert_selection(rebuild=True)

    convert = window.submit.call_args.args[0]
    assert convert.keywords == {"asset_id": [f"{n:024x}" for n in (1, 2)],
                                "only": None, "recovery": False, "rebuild": True,
                                "material_preview": True, "static_preview": True, "source_files": None}


def test_recheck_refuses_empty_or_unactionable_selection(monkeypatch):
    window = _window([_asset(1), {"report": "asset_index.json"},
                      _asset(3) | {"id": "incomplete"}])
    for rows in ((), ("0", "1"), ("0", "2"), ("0", "deleted")):
        window.tree.selection.return_value = rows
        window.convert_selection(rebuild=True)
    window.submit.assert_not_called()

    window.tree.selection.return_value = ("0",)
    window.source = SimpleNamespace(get=lambda: "/different")
    message = Mock()
    monkeypatch.setattr(gui.messagebox, "showinfo", message)
    window.convert_selection(rebuild=True)
    window.submit.assert_not_called()
    message.assert_called_once()


def test_recheck_preserves_draft_identity_and_requires_static_preview_switch():
    draft = _asset(2) | {"static_preview": {"source_id": f"{1:024x}"}}
    window = _window([_asset(1), draft], selected=("1",))
    window.static_preview = SimpleNamespace(get=lambda: False)

    window.convert_selection(rebuild=True)
    window.submit.assert_not_called()
    window.static_preview = SimpleNamespace(get=lambda: True)
    window.convert_selection(rebuild=True)
    assert window.submit.call_args.args[0].keywords["asset_id"] == [draft["id"]]


def test_details_action_uses_chosen_diagnostic_not_first_entry_issue(monkeypatch):
    origin = _asset(1, renderer=_renderer(), texture=_texture())
    window = _window([origin, _asset(2, renderer=_renderer()), _asset(3, texture=_texture())])
    window.library = None
    widgets = {}

    def combobox(parent, *, values, state):
        widgets["issues"] = SimpleNamespace(current=Mock(return_value=1), pack=Mock())
        assert state == "readonly"
        assert len(values) == 2
        return widgets["issues"]

    def button(parent, *, text, command):
        widgets[text] = command
        return Mock()

    details = Mock()
    monkeypatch.setattr(gui.tk, "Toplevel", lambda root: details)
    monkeypatch.setattr(gui.tk, "Text", Mock())
    monkeypatch.setattr(gui.ttk, "Frame", Mock())
    monkeypatch.setattr(gui.ttk, "Label", Mock())
    monkeypatch.setattr(gui.ttk, "Combobox", combobox)
    monkeypatch.setattr(gui.ttk, "Button", button)
    # Minimal display-only fields are distinct from the selection evidence.
    origin["texture_slots"][0]["pointer"] = {"file_id": 0, "path_id": 1}

    window.show_details()
    widgets["Хамаарах загваруудыг сонгох"]()

    window.tree.selection_set.assert_called_once_with("0", "2")
    details.destroy.assert_called_once()
    window.submit.assert_not_called()


def test_recheck_has_no_unfiltered_fallback():
    window = _window([_asset(1)])
    window.start(rebuild=True)
    window.submit.assert_not_called()
