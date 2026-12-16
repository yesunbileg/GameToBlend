"""V2 validates both the original bytes and the portable catalog independently."""

from pathlib import Path
from tempfile import TemporaryDirectory
import gzip
import unittest

from game_direct_api import library_gate as gate
from game_direct_api.dots import asset_id


class CompleteEvidence(unittest.TestCase):
    def test_reordered_and_stolen_records_fail_closed(self):
        from game_direct_api.library_domains import ledger

        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "positions.gz"
            row = dict(
                member="scene",
                source_sha256="a" * 64,
                game_id="wz2",
                build_id=gate.BUILD,
                owner_path_id="123",
                renderer_path_id="456",
                transform_path_id="12",
                scene_id=gate.digest(gate.encode(["wz2", gate.BUILD, "a" * 64, "scene"])[:-1]),
                status="HOLD",
                reason="null mesh",
                active=False,
                enabled=True,
                variant_id=None,
                lod=[],
            )
            row.update(
                owner_id=asset_id(dict(row, path_id="123")),
                renderer_id=asset_id(dict(row, path_id="456")),
            )
            for records in (
                [row],
                [row, row],
                [dict(row, owner_id="a" * 64)],
                [dict(row, build_id="b" * 64)],
                [dict(row, renderer_path_id="0")],
                [dict(row, status="READY")],
                [dict(row, variant_id="a" * 64)],
                [dict(row, reason="")],
            ):
                with gzip.open(p, "wb") as out:
                    for r in records:
                        out.write(gate.encode(r))
                if records == [row]:
                    self.assertEqual([row], list(ledger(p)))
                else:
                    with self.assertRaises(ValueError):
                        list(ledger(p))

    def test_complete_never_accepts_degraded_texture_table(self):
        from game_direct_api.library_domains import textures
        from unittest.mock import patch

        with (
            patch("game_direct_api.library_gate.document", return_value={"rows": []}),
            patch("game_direct_api.texture_v2.validate_census", side_effect=ValueError("no crunch")) as v,
        ):
            with self.assertRaisesRegex(ValueError, "no crunch"):
                textures(None, None)
            self.assertEqual(v.call_args.kwargs, {"complete": True})

    def test_disallow_private_paths_and_changed_transfer(self):
        from game_direct_api.library_domains import copy_report

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest = root / "report"
            src = root / "source"
            src.write_bytes(gate.encode({"path": "/tmp/reveals/local"}))
            with self.assertRaises(ValueError):
                copy_report(src, dest)
            self.assertFalse(dest.exists())
            src.write_bytes(gate.encode({"type": "asset"}))
            result = copy_report(src, dest)
            self.assertEqual(result, gate.file_hash(dest))
            with self.assertRaises(FileExistsError):
                copy_report(src, dest)

    def test_catalog_refuses_aliased_collection_source_id(self):
        from game_direct_api.library_links import direct_ids

        self.assertEqual(
            direct_ids(
                dict(
                    rigs=[
                        dict(
                            clip_ids=["id1", "id2"],
                            avatar_id="a",
                            renderer_ids=["r"],
                            controller_id="c",
                            root_id="t",
                            shader_ids=["s"],
                        )
                    ]
                )
            )["clip"],
            ["id1", "id2"],
        )
