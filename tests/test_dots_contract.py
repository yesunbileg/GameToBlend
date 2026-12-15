"""Executable contract examples use no game data or optional dependencies."""
import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_static_proof import key, make_packet, make_emission_packet
from game_direct_api import dots

EXAMPLE = Path(__file__).parents[1] / "docs" / "dots-v1.json"


class Contract(unittest.TestCase):
    def test_examples(self):
        message = dots.loads(EXAMPLE.read_bytes())
        for record in message.values():
            self.assertEqual(dots.validate(record, "b" * 64), record)

    def test_identity(self):
        ref = dict(game_id="wz2", build_id="b"*64, source_sha256="a"*64, member="test")
        for value in [-2**63, -9007199254740993, 2**63 - 1]:
            self.assertEqual(dots.asset_id(dict(ref, path_id=str(value))), key(value))
        for value in (1, 1.0, "-0", "01", "0", str(2**63), str(-2**63-1)):
            with self.assertRaises(ValueError):
                dots.asset_id(dict(ref, path_id=value))

    def test_legacy_static(self):
        for make in (make_packet, make_emission_packet):
            with TemporaryDirectory() as directory:
                manifest, _, _ = make(Path(directory))
                self.assertEqual(dots.read_manifest(directory, "b"*64), manifest)
                with self.assertRaises(ValueError):
                    dots.read_manifest(directory, "c"*64)
                (Path(directory)/"texture.png").write_bytes(b"bad")
                with self.assertRaises(ValueError):
                    dots.read_manifest(directory, "b"*64)

    def test_manifest(self):
        packet = dots.loads(EXAMPLE.read_bytes())["manifest"]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root/"manifest.json").write_text(json.dumps(packet))
            with self.assertRaises(ValueError):
                dots.read_manifest(root, "b"*64)
            (root/"data.json").write_bytes(b"{}")
            self.assertEqual(dots.read_manifest(root, "b"*64), packet)
            (root/"data.json").write_bytes(b"[]")
            with self.assertRaises(ValueError):
                dots.read_manifest(root, "b"*64)
            for name in ("../data.json", "/data.json", "a/b.json", "data.png"):
                broken = deepcopy(packet)
                broken["files"][0]["file"] = name
                with self.assertRaises(ValueError):
                    dots.validate(broken, "b"*64)

    def test_duplicate_and_wrong_scope(self):
        for value in (b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":1e999}'):
            with self.assertRaises(ValueError):
                dots.loads(value)
        for record in dots.loads(EXAMPLE.read_bytes()).values():
            with self.assertRaises(ValueError):
                dots.validate(record, "f"*64)
            with self.assertRaises(ValueError):
                dots.validate(dict(record, schema="gdatb.unknown.v2"), "b"*64)

    def test_no_implicit_promotion(self):
        self.assertEqual(dots.status("ERROR"), "FAILED")
        for intermediate in ("STATIC_INPUT", "PREVIEW_ROUTE_PLAN", "UNKNOWN"):
            with self.assertRaises(ValueError):
                dots.status(intermediate)
        result = dots.loads(EXAMPLE.read_bytes())["result"]
        for patch in (dict(runtime_verified=True), dict(status="READY"), dict(reason="")):
            with self.assertRaises(ValueError):
                dots.validate(dict(result, **patch), "b"*64)
