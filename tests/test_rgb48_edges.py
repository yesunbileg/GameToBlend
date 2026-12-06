"""Exercise unsigned RGB48 through an actual synthetic Unity serialized file."""
import json
import struct

import pytest
from UnityPy.enums import TextureFormat

from gametoblend.common import Hold
from gametoblend.isolation import worker
from gametoblend.unity import UnityCache, UnityGraph
from tests.fixture import serialize


# Nonuniform 2x2 base mip followed by a 1x1 mip. Adjacent codes 32768
# and 32769 must remain distinct after packaging, not just look correct.
BOTTOM = ((65535, 32768, 0), (1, 32769, 1000))
TOP = ((100, 65000, 20), (60000, 500, 30000))
MIP = (3000, 2000, 1000)
PAYLOAD = b"".join(struct.pack("<3H", *pixel) for pixel in (*BOTTOM, *TOP, MIP))


def staged_texture(tmp_path, payload=PAYLOAD, *, color_space=0):
    name = "rgb48.assets"
    (tmp_path / name).write_bytes(serialize({100: ("Texture2D", {
        "m_Name": "RGB48 Probe", "m_Width": 2, "m_Height": 2,
        "m_TextureFormat": int(TextureFormat.RGB48), "m_ColorSpace": color_space,
        "m_TextureDimension": 2, "m_ImageCount": 1, "m_MipCount": 2,
        "m_CompleteImageSize": len(payload), "image data": payload,
    })}))
    graph = UnityGraph(tmp_path, [name])
    assert not graph.errors
    reader, = graph.readers
    assert graph.get(reader).get_image_data() == payload
    return UnityCache(graph, tmp_path), reader


def test_rgb48_texture_preserves_distinct_channels_and_lsb_in_exr(tmp_path):
    cache, reader = staged_texture(tmp_path)
    image = cache.texture(reader)
    path = tmp_path / image["path"]
    assert path.suffix == ".exr", "RGB48 must not pass through the lossy PNG fallback"
    assert image["alpha_mode"] == "CHANNEL_PACKED"
    data = path.read_bytes()
    assert struct.unpack_from("<II", data) == (20000630, 2)
    # EXR stores rows top-down, with channels planar in A/B/G/R order.
    row_format = "<ii8f"
    row_size = struct.calcsize(row_format)
    for y, pixels in enumerate((TOP, BOTTOM)):
        number, length, *channels = struct.unpack_from(row_format, data, len(data) - (2 - y) * row_size)
        expected = [1, 1] + [rgb[c] / 65535 for c in (2, 1, 0) for rgb in pixels]
        assert (number, length) == (y, 32)
        assert channels == pytest.approx(expected, abs=1e-8, rel=1e-7)
        if y == 1:
            assert channels[4] < channels[5]


@pytest.mark.parametrize(("payload", "color_space", "reason"), [
    (PAYLOAD[:-2], 0, "needs 30 bytes"),
    (PAYLOAD, 1, "requires a linear"),
])
def test_rgb48_texture_rejects_unverified_payload(tmp_path, payload, color_space, reason):
    cache, reader = staged_texture(tmp_path, payload, color_space=color_space)
    with pytest.raises(Hold, match=f"RGB48 Texture2D PathID 100.*{reason}"):
        cache.texture(reader)
    assert not list((tmp_path / "images").iterdir())


def test_rgb48_packed_image_pixels_survive_blender_reopen(tmp_path, required_blender):
    cache, reader = staged_texture(tmp_path)
    record = cache.texture(reader)
    image = tmp_path / record["path"]
    blend = tmp_path / "rgb48.blend"
    script = tmp_path / "pack.py"
    script.write_text(f"""
import bpy
image = bpy.data.images.load({str(image)!r})
image.name = "RGB48 Probe"
image.colorspace_settings.name = "Non-Color"
image.alpha_mode = {record['alpha_mode']!r}
image.use_fake_user = True
image.pack()
bpy.ops.wm.save_as_mainfile(filepath={str(blend)!r})
""")
    log = tmp_path / "blender.log"
    command = [required_blender, "--background", "--threads", "2", "--disable-autoexec"]
    assert worker(command + ["--factory-startup", "--python-exit-code", "90", "--python", script],
                  tmp_path, log, extras=(required_blender.parent,)) == 0, log.read_text()
    image.unlink()
    script.write_text("""
import bpy, json
from pathlib import Path
image = bpy.data.images["RGB48 Probe"]
assert image.packed_file
assert image.is_float
assert tuple(image.size) == (2, 2)
Path("pixels.json").write_text(json.dumps(list(image.pixels)))
""")
    assert worker(command + [blend, "--python-exit-code", "90", "--python", script],
                  tmp_path, log, extras=(required_blender.parent,)) == 0, log.read_text()
    actual = json.loads((tmp_path / "pixels.json").read_text())
    expected = [value for r, g, b in (*BOTTOM, *TOP) for value in (r / 65535, g / 65535, b / 65535, 1)]
    assert actual == pytest.approx(expected, abs=1e-8, rel=1e-7)
