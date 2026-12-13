import pytest

from scripts.creator_hold_census import census


def row(uid, reasons, *, cls="GameObject", status="HOLD", diagnostics=()):
    return {"id": uid, "source": {"id": uid, "class": cls}, "status": status, "reasons": reasons,
            "diagnostics": [{"code": code, "disposition": disp} for code, disp in diagnostics]}


def test_hold_census_counts_by_distinct_original_id():
    rows = [
        row("a", ["Root uses CanvasRenderer", "Mesh X needs authored UV2"],
            diagnostics=[("unsupported_feature", "hold"), ("unsupported_feature", "hold"),
                         ("mesh_attributes", "review")]),
        row("b", ["Clip X requires Unity root-motion evaluation"], diagnostics=[("animation_binding", "hold")]),
        row("c", ["Mesh X has repeated triangles and no source normals"])
        | {"static_preview_error": "No reconstructable source mesh"},
        row("d", ["x"], cls="Texture2D"),
        row("preview", ["x"], status="SOURCE_PASS"),
    ]
    result = census({"entries": rows})
    assert result["held_gameobjects"] == 3
    assert result["primary"] == {"canvas_renderer": ["a"], "repeated_triangles_without_normals": ["c"], "root_motion": ["b"]}
    assert result["static_draft_refusals"] == {"no_recoverable_mesh": ["c"]}
    assert result["diagnostic_ids"] == {"animation_binding": ["b"], "unsupported_feature": ["a"]}


def test_duplicate_ids_fail_closed():
    duplicate = row("a", ["Root uses CanvasRenderer"])
    with pytest.raises(ValueError, match="duplicate"):
        census({"entries": [duplicate, duplicate]})
