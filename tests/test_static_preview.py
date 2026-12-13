"""Static drafts keep the original HOLD and visible omission evidence."""
from pathlib import Path

import pytest

from gametoblend import unity
from gametoblend.analyzer import analyze
from gametoblend.common import Hold, read
from gametoblend.indexing import source_index
from gametoblend.pipeline import run
from gametoblend.static_preview import StaticDraft, draft_id
from tests import fixture as f
from tests.test_native_payload_integrity import scene


def light_fixture(tmp_path, *, missing=False):
    data = scene()
    data[1] = ("GameObject", f.game_object("Panel and lamp", 2, 3, 4, 6))
    data[6] = ("Light", f.filled(f.version_tree("Light"), {
        "m_GameObject": f.ptr(1), "m_Enabled": True, "m_Type": 2, "m_Intensity": 2.0, "m_Range": 3.5,
    }))
    if missing:
        data.pop(100)
    path = tmp_path / "panel.assets"
    path.write_bytes(f.serialize(data))
    return path


def test_static_preview_has_distinct_identity_and_survives_append(tmp_path, required_blender):
    src = light_fixture(tmp_path)
    db = tmp_path / "store"
    original, = source_index(src, only="Panel and lamp", cache_db=db)["entries"]
    assert original["status"] == "HOLD" and "static_preview_id" not in original
    result = source_index(src, only="Panel and lamp", cache_db=db, static_preview=True)
    held, draft = result["entries"]
    assert held["id"] == original["id"] and held["reasons"] == original["reasons"]
    assert draft["id"] == held["static_preview_id"] == draft_id(held["id"])
    assert draft["variant"]["kind"] == "Static" and draft["status"] == "SOURCE_PASS"
    assert "Light PathID 6" in str(draft["static_preview"]["omissions"])
    library, index = run(src, tmp_path / "out", db, "synthetic", asset_id=draft["id"], static_preview=True)
    assert index["summary"] == {"READY": 0, "HOLD": 1, "PREVIEW": 1, "FILE": 0}, index
    old, new = index["entries"]
    assert read(library / old["report"])["id"] == held["id"]
    assert Path(new["file"]).parts[0] == "PREVIEW"
    assert new["static_preview"]["source_id"] == old["id"]
    assert {"static_preview_omissions", "collection_append", "live_material_graph"} <= set(new["qa"])


def test_missing_base_still_holds_even_with_omittable_light(tmp_path):
    src = light_fixture(tmp_path, missing=True)
    held, = source_index(src, static_preview=True)["entries"]
    assert held["status"] == "HOLD" and "100" in held["static_preview_error"]
    assert "static_preview_id" not in held
    assert len(held["reference_issues"]) == 1


def test_shared_material_cannot_lose_a_valid_uv_layer():
    draft = StaticDraft("test")
    source = {"id": "paint", "name": "Paint", "layer": {"uv_map": "UV2"},
              "approximation": {"reviewed_forward_pass": "wzterrain-forward-v1"}}
    draft.check_inputs(source, {"uvs": {"UV0": []}})
    with pytest.raises(Hold, match="inconsistent inputs"):
        draft.check_inputs(source, {"uvs": {"UV0": [], "UV2": []}})
    assert source["layer"]["uv_map"] == "UV2"


def test_uv2_omission_keeps_packed_texture_and_does_not_copy_uv0(tmp_path, monkeypatch):
    data = scene()
    shader = data[40][1]["m_ParsedForm"]
    shader["m_Name"] = "Custom/Standalone/WzTerrain"
    saved = data[41][1]["m_SavedProperties"]
    saved["m_TexEnvs"].append(("_SecondTex", {"m_Texture": f.ptr(101), "m_Scale": f.vec(2, 3),
                                               "m_Offset": f.vec(.5, 0)}))
    saved["m_Colors"].append(("_StandaloneColor", dict.fromkeys("rgba", 1.)))
    data[101] = ("Texture2D", data[100][1] | {"m_Name": "Layer"})
    node = next(item for item in f.version_tree("Shader").m_Children if item.m_Name == "m_ParsedForm")
    props = next(item for item in node.m_Children if item.m_Name == "m_PropInfo")
    item = next(item for item in props.m_Children if item.m_Name == "m_Props").m_Children[0].m_Children[1]
    shader["m_PropInfo"]["m_Props"] = [
        f.filled(item, {"m_Name": name, "m_Type": typ}) for name, typ in unity.TYPED_PREVIEW_PROPERTIES[shader["m_Name"]].items()
    ]
    src = tmp_path / "panel.assets"
    src.write_bytes(f.serialize(data))
    monkeypatch.setattr(unity, "reviewed_forward_pass", lambda *_: "wzterrain-forward-v1")
    stage = tmp_path / "stage"
    stage.mkdir()
    result = unity.extract(tmp_path, stage, analyze(src)[2]["files"], only="Painted panel", static_preview=True)
    original, draft = result["entries"]
    assert "needs UV2" in str(original["reasons"])
    second = next(s for s in original["texture_slots"] if s["slot"] == "_SecondTex")
    assert second["result"] == "unresolved" and "UV2" in second["error"]
    assert second["source_scale"] == [2., 3.] and second["source_offset"] == [.5, 0.]
    assert second["source_sampler"]["mip_count"] == 1 and "planned_sampler" not in second
    assert second["missing_uv_renderers"] == [original["renderer_slots"][0]["renderer_id"]]
    assert draft["status"] == "BUILD"
    spec = read(stage / draft["spec"])
    surface, = spec["materials"].values()
    assert not surface.get("layer")
    assert surface["retained_textures"]["_SecondTex"]["scale"] == [2., 3.]
    assert surface["approximation"]["omitted_inputs"]["layer"]["uv_map"] == "UV2"
    assert "UV2" not in spec["features"]["uv_layers"]
    assert "unmapped_source_textures" in draft["features"]["material_checks"]
    assert "surface_layer_mapping" not in draft["features"]["material_checks"]
    assert len(spec["images"]) == 2
    assert {row["slot"]: row["result"] for row in draft["texture_slots"]} == {
        "_MainTex": "mapped", "_SecondTex": "retained_only",
    }
    draft_second = next(s for s in draft["texture_slots"] if s["slot"] == "_SecondTex")
    assert draft_second["texture_id"] == second["texture_id"]
    assert draft_second["scale"] == [2., 3.] and draft_second["offset"] == [.5, 0.]
    assert draft_second["source_sampler"] == second["source_sampler"]
    assert "planned_sampler" not in draft_second


@pytest.mark.parametrize("reverse", [True, False])
def test_repeated_triangles_preserve_both_draws_on_append(tmp_path, required_blender, reverse):
    import struct

    data = scene()
    mesh = data[5][1]
    raw = mesh["m_IndexBuffer"]
    triangle = struct.unpack_from("<3H", raw)
    mesh["m_IndexBuffer"] = raw[:6] + struct.pack("<3H", *(triangle[::-1] if reverse else triangle)) + raw[12:]
    src = tmp_path / "panel.assets"
    src.write_bytes(f.serialize(data))
    _, report = run(src, tmp_path / "out", tmp_path / "db", "fixture", only="Painted panel", static_preview=True)
    held, draft = report["entries"]
    assert held["status"] == "HOLD" and "repeated triangle" in str(held["reasons"])
    assert draft["status"] == "PREVIEW", draft.get("reasons")
    assert draft["static_preview"]["omissions"][0]["separated_triangles"] == [1]
    assert {"repeated_triangle_indices", "collection_append", "material_slot_order", "uv_layers"} <= set(draft["qa"])


def test_separation_preserves_skin_shape_and_corner_attributes_without_mutating_cache():
    frame = {"deltas": [[0, [1, 2, 3], [0, 1, 0], [1, 0, 0]]]}
    mesh = {"id": "m", "name": "test", "faces": [[0, 1, 2], [2, 1, 0]], "repeated_triangles": [1],
            "vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0]], "uvs": {"UV2": [[0, 0], [0, 1], [1, 1]]},
            "blend_shapes": [{"frames": [frame]}], "normals": [[0, 0, 1]] * 3, "colors": [[1, 0, 0, 1]] * 3,
            "tangents": [[1, 0, 0, 1]] * 3}
    renderer = {"mesh": "m", "skin": {"weights": [[[i, 1.]] for i in range(3)]}}
    result = StaticDraft("a").separate_faces(mesh, [renderer])
    assert result["source_vertices"] == [0, 1, 2, 2, 1, 0]
    assert renderer["skin"]["weights"][3:] == [[[2, 1.]], [[1, 1.]], [[0, 1.]]]
    assert result["uvs"]["UV2"][3:] == mesh["uvs"]["UV2"][::-1]
    assert result["blend_shapes"][0]["frames"][0]["deltas"][1] == [5, *frame["deltas"][0][1:]]
    assert len(frame["deltas"]) == 1 and mesh["faces"][1] == [2, 1, 0]


def test_scaled_distant_parent_keeps_identity_mesh_and_original_hold(tmp_path, required_blender):
    # Evaluated matrix_local reconstructs the identity as inverse(world) @ world,
    # losing absolute precision on a distant and nonuniformly scaled carrier.
    data = scene()
    data[1] = ("GameObject", f.game_object("Distant panel and lamp", 2, 3, 4, 6))
    data[2][1]["m_LocalPosition"] = f.vec(12345.75, 23456.125, -34678.375)
    data[2][1]["m_LocalRotation"] = f.vec(.2, .3, .4, .8426149773)
    data[2][1]["m_LocalScale"] = f.vec(.125, 2.75, 7.)
    data[6] = ("Light", f.filled(f.version_tree("Light"), {
        "m_GameObject": f.ptr(1), "m_Enabled": 1, "m_Type": 2, "m_Intensity": 2., "m_Range": 3.5,
    }))
    source = tmp_path / "distant.assets"
    source.write_bytes(f.serialize(data))
    _, index = run(source, tmp_path / "out", tmp_path / "db", "synthetic",
                   only="Distant panel and lamp", static_preview=True)
    held, preview = index["entries"]
    assert (held["status"], preview["status"]) == ("HOLD", "PREVIEW"), preview.get("reasons")
    assert preview["static_preview"]["source_id"] == held["id"]
    assert {"unity_transforms", "collection_append"} <= set(preview["qa"])
