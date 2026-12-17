import hashlib
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from game_direct_api import scene_lightmap


class LightmapContract(unittest.TestCase):
    def test_only_positive_finite_native_scale_in_atlas(self):
        self.assertEqual(scene_lightmap.checked_st([.25, .5, .5, .02]), (.25, .5, .5, .02))
        for bad in ([0, .5, .5, 0], [.5, .5, .6, 0], [.5, .5, -.25, 0],
                    [.5, math.inf, 0, 0], [.5, .5, False, 0]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                scene_lightmap.checked_st(bad)

    def test_preview_privacy_detects_a_path_across_stream_chunks(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "preview.blend"
            lead = b"BLENDER" + b"\x00" * ((1 << 20) - len(b"BLENDER") - 3)
            path.write_bytes(lead + b"//textures/atlas.exr\x00")
            self.assertEqual(scene_lightmap.bounded_privacy(path)["linux"], 0)
            path.write_bytes(lead + b"/workspace/private/atlas.exr\x00")
            with self.assertRaisesRegex(ValueError, "private Blender metadata"):
                scene_lightmap.bounded_privacy(path)

    def test_privacy_excludes_only_byte_identical_verified_native_atlas(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            atlas, blend = root / "atlas.exr", root / "preview.blend"
            content = b"\x76\x2f\x31\x01" + b"X" * 509 + b"\x00F:/655/6l<l<" + b"M" * (1 << 20)
            atlas.write_bytes(content)
            digest = hashlib.sha256(content).hexdigest()
            # Exact source magic starts across a stream chunk boundary.
            lead = b"BLENDER" + b"\x00" * ((1 << 20) - 9)
            blend.write_bytes(lead + content + b"\x00//object.blend")
            self.assertEqual(scene_lightmap.bounded_privacy(blend, atlas, digest)[
                "verified_native_exr_opaque_bytes"], len(content))
            blend.write_bytes(lead + content + b"\x00/workspace/private/asset.exr")
            with self.assertRaisesRegex(ValueError, "private Blender metadata"):
                scene_lightmap.bounded_privacy(blend, atlas, digest)
            blend.write_bytes(lead + content[:-1] + b"J")
            with self.assertRaisesRegex(ValueError, "packed atlas bytes differ"):
                scene_lightmap.bounded_privacy(blend, atlas, digest)
            for invalid, error in (
                (lead + b"\x00unrelated bytes", "missing or incomplete"),
                (lead + content[:-8], "missing or incomplete"),
                (lead + content + content, "multiple atlas ranges"),
            ):
                with self.subTest(error=error):
                    blend.write_bytes(invalid)
                    with self.assertRaisesRegex(ValueError, error):
                        scene_lightmap.bounded_privacy(blend, atlas, digest)
