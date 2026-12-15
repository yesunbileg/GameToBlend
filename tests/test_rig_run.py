"""Private export path / receipt policy; no game content or subprocess needed."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.rig_source.run import destination, verify_files


class RigRun(unittest.TestCase):
    def test_refuse_source_or_checkout_or_existing_destination(self):
        with TemporaryDirectory() as t:
            base = Path(t).resolve()
            source = base / "player"
            source.mkdir()
            repo = base / "repo"
            repo.mkdir()
            alias = base / "hidden"
            alias.symlink_to(source)
            self.assertEqual(destination(source, base / "new", repo), base / "new")
            for out in (source / "new", alias / "new", repo / "new", base, alias):
                with self.assertRaises(ValueError):
                    destination(source, out, repo)

    def test_old_or_contradictory_material_receipts_refused(self):
        from examples.rig_source.run import check_material_proof

        proof = [{"renderer_id": "a", "cull": "Back", "cycles_backface_linked": True}]

        def receipt(version, cloned):
            return {
                "recipe_version": version,
                "checks": {
                    "reopen": {"material_proof": proof},
                    "append": {"material_proof": cloned},
                },
            }

        check_material_proof(receipt("rig-local-2", proof))
        for item in [
            receipt("rig-local-1", proof),
            receipt("rig-local-2", []),
            receipt("rig-local-2", [{**proof[0], "renderer_id": "b"}]),
        ]:
            with self.assertRaises(ValueError):
                check_material_proof(item)

    def test_wrong_hash_unexpected_or_missing_blend_is_refused(self):
        with TemporaryDirectory() as t:
            root = Path(t)
            name = "ruby-springfield.blend"
            row = {"file": name, "sha256": "0" * 64}
            for payload in (None, b"wrong"):
                if payload:
                    (root / name).write_bytes(payload)
                with self.assertRaises(ValueError):
                    verify_files(root, [row])
            (root / "extra.blend").write_bytes(b"extra")
            with self.assertRaises(ValueError):
                verify_files(root, [row])
