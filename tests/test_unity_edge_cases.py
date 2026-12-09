"""Native Unity material bindings must not silently substitute texture sampling."""
import json

import pytest
from PIL import Image

from gametoblend.unity import extract
from tests.fixture import CAB, asset_info, bundle, filled, game_object, material, model, ptr, serialize, transform, version_tree


@pytest.mark.parametrize("index_only", [False, True])
@pytest.mark.parametrize("material_preview", [False, True])
@pytest.mark.parametrize(
    ("filter_mode", "mip_count"),
    [(0, 1), (0, 2), (1, 1), (1, 2), (2, 1), (2, 2), (7, 2)],
    ids=["point-single", "point-two", "bilinear-single", "bilinear-two",
         "trilinear-single-mip", "trilinear-two-mips", "unknown"],
)
def test_native_material_texture_filter(tmp_path, filter_mode, mip_count, index_only, material_preview):
    shader = filled(version_tree("Shader"))
    shader["m_ParsedForm"]["m_Name"] = "Standard"
    # Distinct authored mip: 2x2 solid red followed by a 1x1 blue mip; PNG
    # publication should still preserve the base even if material sampling is held.
    pixels = bytes([255, 0, 0, 255] * 4 + [0, 0, 255, 255])
    pixels = pixels[:16] if mip_count == 1 else pixels
    objects = {
        1: ("GameObject", game_object("Sampler fixture", 2, 3, 4)),
        2: ("Transform", transform(1)),
        3: ("MeshFilter", {"m_GameObject": ptr(1), "m_Mesh": ptr(5)}),
        4: ("MeshRenderer", {
            "m_GameObject": ptr(1), "m_Enabled": True, "m_Materials": [ptr(7), ptr(7)],
            "m_LightmapIndex": 65535, "m_LightmapIndexDynamic": 65535,
        }),
        5: ("Mesh", model("Sampler mesh")),
        7: ("Material", material("Sampler material", (1, 1, 1, 1), texture=100)),
        40: ("Shader", shader),
        100: ("Texture2D", {
            "m_Name": "Two authored mips", "m_Width": 2, "m_Height": 2,
            "m_TextureFormat": 4, "m_MipCount": mip_count, "m_ImageCount": 1,
            "m_TextureDimension": 2, "m_CompleteImageSize": len(pixels), "m_ColorSpace": 1,
            "m_TextureSettings": {"m_FilterMode": filter_mode, "m_Aniso": 1, "m_MipBias": 0,
                                  "m_WrapU": 0, "m_WrapV": 0, "m_WrapW": 0},
            "image data": pixels,
        }),
        200: ("AssetBundle", {"m_Container": [("assets/sampler.prefab", asset_info(1))]}),
    }
    source = tmp_path / "sampler.bundle"
    source.write_bytes(bundle({CAB: (serialize(objects), 4)}))
    stage = tmp_path / "stage"
    stage.mkdir()
    entries = extract(tmp_path, stage, {"unity-native": [source.name]}, index_only=index_only,
                      material_preview=material_preview)["entries"]
    row = next(entry for entry in entries if entry["name"] == "Sampler fixture")
    texture = next(entry for entry in entries if entry["name"] == "Two authored mips")
    if index_only:
        assert texture["status"] == "INDEXED"
    else:
        assert texture["status"] == "FILE"
        images = list((stage / "images").glob("*.png"))
        assert len(images) == 1
        with Image.open(images[0]) as image:
            assert image.size == (2, 2) and image.getpixel((0, 0)) == (255, 0, 0, 255)
    if filter_mode == 7 or (mip_count == 2 and not material_preview):
        assert row["status"] == "HOLD" and "spec" not in row, row
        assert any("Texture2D PathID 100" in reason and f"m_FilterMode={filter_mode}" in reason
                   and "_MainTex" in reason for reason in row["reasons"]), row["reasons"]
    elif mip_count == 2 and material_preview:
        assert row["status"] == ("SOURCE_PASS" if index_only else "BUILD"), row.get("reasons")
        [approx] = row["material_approximations"]
        expected_filter = "Closest" if filter_mode == 0 else "Linear"
        assert any("base mip only" in reason and expected_filter in reason for reason in approx["reasons"])
        if not index_only:
            spec = json.loads((stage / row["spec"]).read_text())
            image, = spec["images"].values()
            assert image["filter"] == (0 if filter_mode == 0 else 1)
            assert image["source_filter"] == filter_mode
    elif index_only:
        assert row["status"] == "SOURCE_PASS", row.get("reasons")
    else:
        assert row["status"] == "BUILD", row.get("reasons")
        spec = json.loads((stage / row["spec"]).read_text())
        image, = spec["images"].values()
        assert image["filter"] == filter_mode
