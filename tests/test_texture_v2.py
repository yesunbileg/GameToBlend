"""Source-bound transport; synthetic input is never Blender or READY evidence."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from adapters.blender import proof_static
from game_direct_api import dots, dots_v2
from test_static_proof import key, make_emission_packet, make_packet


class TestTextureV2(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def fixture(self, emission=False):
        m, _, _ = (make_emission_packet if emission else make_packet)(self.root)
        packet = proof_static.check_packet(self.root)
        rows = {}
        for name, index in [("texture", 7)] + ([("emission", 8)] if emission else []):
            source = dict(game_id=m["game"], build_id=m["build"], path_id=str(index),
                          member="test", source_sha256="a" * 64)
            d = dict(schema="gdatb.texture.v1", game_id=m["game"], build_id=m["build"],
                     source=source, texture_id=key(index), width=2, height=2, mip_count=1,
                     file_mip_count=1, encoding="PNG", alpha="STRAIGHT", orientation="identity",
                     color_space="sRGB", source_format=m[name]["format"], source_channels="RGBA",
                     file=key(index) + ".png", sha256=m["files"][name + ".png"],
                     payload_sha256=m[name]["payload_sha256"])
            rows[key(index)] = dict(texture_id=key(index), source=source, descriptor=d, status="DECODED",
                                    material_links=[{"from": key(5), "to": key(index)}])
        return packet, rows

    def test_public_adapter_available(self):
        from importlib.util import find_spec
        self.assertIsNotNone(find_spec("game_direct_api.texture_v2"))

    def test_different_role_or_space_never_reuses_image(self):
        from game_direct_api import texture_v2 as v2
        _, rows = self.fixture()
        d = rows[key(7)]["descriptor"]
        a = v2.role_descriptor(d, "_MainTex", 0)
        b = v2.role_descriptor(d, "_AO", 0)
        c = v2.role_descriptor(d, "_AO", 0, "Non-Color")
        self.assertEqual((a["color_space"], c["color_space"]), ("sRGB", "Non-Color"))
        self.assertEqual(c["source_color_space"], d["color_space"])
        self.assertEqual(len({r["cache_key"] for r in (a, b, c)}), 3)
        self.assertEqual(a["sha256"], c["sha256"])
        self.assertEqual(a["cache_key"], v2.role_descriptor(d, "_MainTex", 0)["cache_key"])
        for wrong in (dict(orientation="flip_v"), dict(alpha="PREMUL"), dict(source_format=24),
                      dict(texture_id=key(5)), dict(color_space="Display"), dict(file_mip_count=2)):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                v2.role_descriptor(dict(d, **wrong), "_MainTex", 0)

    def test_binds_real_packet_slots_and_rechecks_bytes(self):
        from game_direct_api import texture_v2 as v2
        packet, rows = self.fixture(emission=True)
        a, b = v2.packet_roles(packet, self.root, rows)
        self.assertEqual([a["texture_id"], b["texture_id"]], [key(7), key(8)])
        self.assertEqual([a["role"], b["role"]], ["_MainTex", "_EmissivieTexture"])
        self.assertEqual(b["file"], "emission.png")
        self.assertEqual(dots.validate(a, "b" * 64), a)
        self.assertEqual(dots_v2.source_id(a["source"], "wz2", "b" * 64), key(7))
        (self.root / "emission.png").write_bytes((self.root / "texture.png").read_bytes())
        with self.assertRaises(ValueError):
            v2.packet_roles(packet, self.root, rows)

    def test_rejects_unbound_input_or_stale_descriptor(self):
        from game_direct_api import texture_v2 as v2
        packet, rows = self.fixture()
        for wrong in (dict(payload_sha256="1" * 64), dict(color_space="Non-Color"),
                      dict(sha256="2" * 64), dict(width=5), dict(source_format=10)):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                row = rows[key(7)]
                v2.packet_roles(packet, self.root, {key(7): dict(row, descriptor=dict(row["descriptor"], **wrong))})
        with self.assertRaises(ValueError):
            v2.packet_roles(packet, self.root, {})
        rows[key(7)]["status"] = "HOLD"
        with self.assertRaises(ValueError):
            v2.packet_roles(packet, self.root, rows)

    def test_truncated_block_cache_and_symlinks_never_qualify(self):
        from game_direct_api import texture_v2 as v2
        raw = b"x" * 32
        sha = hashlib.sha256(raw).hexdigest()
        name = "a" * 64
        proof = dict(blocks_sha256=sha, format=29, width=4, height=4, mip_count=2)
        path = self.root / (name + ".blocks")
        with patch.object(v2, "LEDGER", {name: proof}):
            self.assertFalse(v2.valid_blocks(self.root))
            path.write_bytes(raw[:16])
            self.assertFalse(v2.valid_blocks(self.root))
            path.write_bytes(raw)
            self.assertTrue(v2.valid_blocks(self.root))
            proof["mip_count"] = 1
            self.assertFalse(v2.valid_blocks(self.root))
            proof["mip_count"] = 2
            path.rename(self.root / "copy")
            path.symlink_to("copy")
            self.assertFalse(v2.valid_blocks(self.root))

    def test_cached_manifest_and_payload_cannot_authenticate_each_other(self):
        from game_direct_api import texture_v2 as v2
        base = self.root / "textures-v2"
        base.mkdir()
        (base / "png").mkdir()
        image = base / "png" / (key(7) + ".png")
        image.write_bytes(b"original")
        with patch.object(v2, "PNG_INDEX", dots_v2.digest({key(7): ["2"*64, v2.file_hash(image)]})):
            def sign():
                data = {key(7): ["2"*64, v2.file_hash(image)]}
                (base / "png-index.json").write_bytes(v2.encode(data)[:-1])
            sign()
            v2.verify_png_cache(base)
            image.write_bytes(b"forged!!")
            with self.assertRaises(ValueError):
                v2.verify_png_cache(base)
            sign()
            with self.assertRaises(ValueError):
                v2.verify_png_cache(base)

    def test_crunch_mips_use_expanded_blocks_not_compressed_size(self):
        from game_direct_api import texture_v2 as v2
        self.assertEqual(v2._layout(5, 3, 3, 28), [16, 8, 8])
        self.assertEqual(v2._layout(5, 3, 3, 29), [32, 16, 16])
        with self.assertRaises(ValueError):
            v2._layout(5, 3, 4, 29)

    def test_source_overlap_cannot_open_a_writer(self):
        from game_direct_api import texture_v2 as v2
        with self.assertRaises(ValueError):
            v2.prepare(Path("never-run"), self.root, self.root / "cache", self.root / "report.json")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_typed_repeated_texture_remains_bound_per_slot(self):
        from game_direct_api import texture_v2 as v2
        from test_material_rules import make_typed_packet
        _, rows = self.fixture()
        make_typed_packet(self.root)
        packet = proof_static.check_packet(self.root)
        rows[key(7)]["material_links"] = [{"from": key(i), "to": key(7)} for i in (5, 9)]
        a, b = v2.packet_roles(packet, self.root, rows)
        self.assertEqual((a["slot"], b["slot"]), (0, 1))
        self.assertEqual(a["texture_id"], b["texture_id"])
        self.assertNotEqual(a["cache_key"], b["cache_key"])
        rows[key(7)]["material_links"].pop()
        with self.assertRaises(ValueError):
            v2.packet_roles(packet, self.root, rows)

    def test_padded_mask_channels_and_stale_recipe_are_not_base_color(self):
        from game_direct_api import texture_v2 as v2
        _, rows = self.fixture()
        d = rows[key(7)]["descriptor"]
        for bad in [dict(source_format=1, source_channels="A"), dict(source_format=26, source_channels="R"),
                    dict(recipe_version="pre-v2")]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                v2.role_descriptor(dict(d, **bad), "_MainTex", 0)
