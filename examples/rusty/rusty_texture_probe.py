"""Independent Pillow BC7/BC1 source sidecar proof for selected Rusty only."""
import argparse
from io import BytesIO
from pathlib import Path
import json
from struct import pack
import hashlib

from PIL import Image, ImageChops
from source_geometry import PinnedSource, BASE
from rusty_material_contract import MATERIALS, require


def sha(x):
    return hashlib.sha256(x).hexdigest()


def check(root, stage):
    source = PinnedSource(root)
    serial = source.files[BASE]
    resource, = [r for name, r in serial.parent.files.items() if name == BASE + ".resS"]
    report = []
    for e in MATERIALS.values():
        reader = source.get(BASE, int(e["tex_pid"]), "Texture2D")
        require(sha(reader.get_raw_data()) == e["texture_raw"], "exact serialized Texture2D")
        item = source.read(reader)
        stream = item.m_StreamData
        settings = item.m_TextureSettings
        w = e["size"]
        require((item.m_TextureFormat, item.m_Width, item.m_Height, item.m_MipCount, item.m_ColorSpace)
                == (e["format"], w, w, 1, 1)
                and settings.m_FilterMode == 1 and settings.m_WrapU == settings.m_WrapV == 0
                and stream.path == f"archive:/{BASE}/{BASE}.resS", "exact source sampler and stream type")
        resource.Position = stream.offset
        data = resource.read_bytes(stream.size)
        require(sha(data) == e["source_payload"], "exact compressed source mip bytes")
        bc7 = e["format"] == 25
        require(len(data) == (w//4)**2*(16 if bc7 else 8), "complete block payload")
        # The DDS wrapper does not encode or transcode any source data.
        # DXGI 98 = BC7_UNORM; legacy DXT1 = BC1.
        dds = pack("<31I", 124, 0x81007, w, w, len(data), 0, 1, *([0]*11), 32, 4,
                   int.from_bytes(b"DX10" if bc7 else b"DXT1","little"),
                   0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0)
        dx10 = pack("<5I", 98, 3, 0, 1, 0) if bc7 else b""
        image = Image.open(BytesIO(b"DDS "+dds+dx10+data)).convert("RGBA")
        image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        path = stage/"images"/(e["tex"]+".png")
        require(not path.parent.is_symlink() and not path.is_symlink()
                and sha(path.read_bytes()) == e["decoded_png"], "exact decoded PNG hash")
        png = Image.open(path).convert("RGBA")
        max_error = tuple(b for _,b in ImageChops.difference(image,png).getextrema())
        require(max_error == (0,0,0,0), "independent DDS versus PNG RGBA bytes")
        report.append(dict(texture=e["tex"],path_id=e["tex_pid"],format=e["format"],
                           size=list(image.size),mip_count=item.m_MipCount,
                           mip_sha256=e["source_payload"], png_sha256=e["decoded_png"],
                           rgba_sha256=sha(image.tobytes()),rgba_texels=w*w,max_error=max_error))
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source_root",type=Path)
    p.add_argument("stage",type=Path)
    args=p.parse_args()
    print(json.dumps(check(args.source_root.resolve(strict=True),args.stage),separators=(",",":")))
