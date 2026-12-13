"""The native inventory distinguishes recorded source sampling from preview sampling."""
import pytest

from tests.test_native_payload_integrity import scene, run_scene


@pytest.mark.parametrize("index_only", [True, False])
@pytest.mark.parametrize("filter_mode", [2, 17])
def test_native_material_audit_preserves_authored_sampler_even_when_held(
    tmp_path, index_only, filter_mode,
):
    data = scene()
    texture = data[100][1]
    texture["m_TextureSettings"] = {
        "m_FilterMode": filter_mode, "m_Aniso": 2, "m_MipBias": .25,
        "m_WrapU": 1, "m_WrapV": 1, "m_WrapW": 0,
    }
    texture["m_MipCount"] = 2
    texture["image data"] += bytes(16)
    texture["m_CompleteImageSize"] += 16
    row = run_scene(tmp_path, data, index_only=index_only, preview=True)["GameObject"]
    slot, = row["texture_slots"]
    assert slot["source_sampler"] == {
        "filter_mode": filter_mode, "aniso": 2, "mip_bias": .25,
        "wrap_u": 1, "wrap_v": 1, "wrap_w": 0, "mip_count": 2, "mips_stripped": 0,
    }
    if filter_mode == 2:
        assert slot["result"] == "mapped"
        assert slot["planned_sampler"] == {"filter_mode": 1, "wrap_mode": 1, "base_mip_only": True}
    else:
        assert row["status"] == "HOLD"
        assert "planned_sampler" not in slot
    slots = row["renderer_slots"]
    assert [slot["submesh_index"] for slot in slots] == [0, 1]
    assert [slot["triangle_count"] for slot in slots] == [24, 36]
    assert [slot["source_uv_layers"] for slot in slots] == [["UV0", "UV1"], ["UV0", "UV1"]]
    assert all(slot["source_vertex_colors"] is False for slot in slots)
