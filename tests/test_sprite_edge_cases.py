"""Original UnityFS sprites with proven integer pixels and a malformed packed edge."""
import pytest
from PIL import Image

from gametoblend.unity import extract
from tests.fixture import CAB, bundle, filled, ptr, serialize, version_tree


COLOR = [(1, 2, 3, 255), (4, 5, 6, 128), (7, 8, 9, 64),
         (10, 11, 12, 32), (13, 14, 15, 16), (17, 18, 19, 8)]


def direct_packed_sprite(root, left):
    tex_bytes = bytes(channel for pixel in COLOR for channel in pixel)
    texture = {
        "m_Name": "Owned UI Pixels", "m_Width": 3, "m_Height": 2,
        "m_CompleteImageSize": len(tex_bytes), "m_TextureFormat": 4, "m_MipCount": 1,
        "m_ImageCount": 1, "m_TextureDimension": 2, "image data": tex_bytes,
    }
    rd_tree = next(node for node in version_tree("Sprite").m_Children if node.m_Name == "m_RD")
    rect = {"x": left, "y": 0, "width": 2, "height": 2}
    sprite = {
        "m_Name": "Owned Packed Button", "m_Rect": rect | {"x": 0},
        "m_RenderDataKey": ({"data[0]": 1, "data[1]": 2, "data[2]": 3, "data[3]": 4}, 5),
        "m_RD": filled(rd_tree, {
            "texture": ptr(1), "textureRect": rect, "settingsRaw": 3, "downscaleMultiplier": 1,
        }),
    }
    path = root / "sprite.bundle"
    path.write_bytes(bundle({CAB: (serialize({1: ("Texture2D", texture), 2: ("Sprite", sprite)}), 4)}))
    return path


@pytest.mark.parametrize("left,status", [(1, "FILE"), (2, "HOLD"), (-1, "HOLD"), (1.25, "HOLD")])
def test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop(tmp_path, left, status):
    source = direct_packed_sprite(tmp_path, left)
    stage = tmp_path / "stage"
    stage.mkdir()
    output = extract(tmp_path, stage, {"unity-native": [source.name]}, only="Owned Packed Button")
    row, = output["entries"]
    assert row["status"] == status, row
    assert row["source"]["path_id"] == "2"
    if status == "HOLD":
        assert "Sprite rectangle" in row["reasons"][0]
        assert not list((stage / "files").iterdir())
    else:
        assert row["file_meta"]["size"] == [2, 2]
        with Image.open(stage / row["staged_file"]) as pixels:
            assert pixels.tobytes() == bytes(c for i in (4, 5, 1, 2) for c in COLOR[i])
