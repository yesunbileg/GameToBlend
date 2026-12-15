"""Publication contracts, intentionally independent of a private game install."""

import hashlib
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from game_direct_api import cli, library
from game_direct_api import library_gate as gate
from game_direct_api.dots import asset_id


def sha(b):
    return hashlib.sha256(b).hexdigest()


def key(path="1"):
    return dict(
        game_id="wz2", build_id=gate.BUILD, member="fixture", path_id=path, source_sha256="d" * 64
    )


class LibraryGate(unittest.TestCase):
    def test_an_agent_cannot_promote_a_preview(self):
        # Status flags are not a proof. Only recognized complete recipes may publish.
        with self.assertRaisesRegex(ValueError, "upstream"):
            gate.worker_state(dict(status="READY", reason="", runtime_verified=False))
        with self.assertRaises(ValueError):
            gate.worker_state(dict(status="PREVIEW", runtime_verified=True))
        for value in ("PREVIEW", "FAILED", "NOT_RUN_BUDGET", "HOLD", "ERROR"):
            self.assertEqual(
                gate.worker_state(dict(status=value, reason="proof missing", runtime_verified=False)),
                "FAILED" if value == "ERROR" else value,
            )

    def test_gate_demands_all_checks_even_when_approved(self):
        claims = {label: True for label in gate.REQUIRED}
        self.assertEqual(gate.assess("wzdiffuse-v1", claims)[0], "PREVIEW")
        self.assertEqual(gate.assess("unknown", claims)[0], "HOLD")
        for label in claims:
            with self.subTest(label=label):
                broken = dict(claims, **{label: 1})  # Type confusion: not True
                self.assertNotEqual(gate.assess("wzdiffuse-v1", broken)[0], "READY")
                if label in gate.BASIC:
                    self.assertEqual(gate.assess("wzdiffuse-v1", broken)[0], "FAILED")
        self.assertEqual(gate.assess("wzdiffuse-v1", {})[0], "FAILED")

    def test_exact_identity_wrong_build_and_path(self):
        item = key()
        i = asset_id(item)
        gate.check_source(item, i, {item["source_sha256"]})
        for change in (
            dict(member="wrong"),
            dict(path_id="2"),
            dict(path_id=1),
            dict(game_id="wrong"),
            dict(build_id="wrong"),
            dict(source_sha256="e" * 64),
        ):
            with self.assertRaises(ValueError):
                gate.check_source(item | change, i, {item["source_sha256"]})
        with self.assertRaises(ValueError):
            gate.check_source(item, i, {"a" * 64})

    def test_material_diagnostic_is_bounded_but_cpu_witness_is_not(self):
        self.assertEqual(gate.diagnostic_samples(432), 432)
        self.assertEqual(gate.diagnostic_samples(1024), 1024)
        self.assertEqual(gate.diagnostic_samples(1025), 513)
        self.assertEqual(gate.diagnostic_samples(1538), 769)
        self.assertEqual(gate.diagnostic_samples(16384), 1024)
        with self.assertRaises(ValueError):
            gate.diagnostic_samples(0)

    def test_receipt_needs_real_proof_and_build(self):
        with TemporaryDirectory() as t:
            root = Path(t)
            vid = "e" * 64
            folder = root / "batch" / "PREVIEW" / vid
            folder.mkdir(parents=True)
            artifact = folder / "asset.blend"
            artifact.write_bytes(b"fake")
            row = dict(
                asset_path=str(artifact.relative_to(root)),
                variant_id=vid,
                sha256=sha(b"fake"),
                receipt_sha256=sha(b"{}"),
                rgb_sha256=sha(b"{}"),
            )
            for f in ("receipt.json", "rgb.json"):
                (folder / f).write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "receipt"):
                gate.preview(root, row)
            with self.assertRaisesRegex(ValueError, "path"):
                gate.preview(root, dict(row, asset_path="../other.blend"))
            with self.assertRaisesRegex(ValueError, "digest"):
                gate.preview(root, dict(row, sha256="a" * 64))
            artifact.unlink()
            artifact.symlink_to(folder / "receipt.json")
            with self.assertRaises(ValueError):
                gate.preview(root, dict(row, sha256=sha(b"{}")))

    def test_cached_paths_no_symlinks_or_parent_traversal(self):
        with TemporaryDirectory() as t:
            root = Path(t)
            (root / "owned").mkdir()
            (root / "owned" / "data").write_bytes(b"data")
            (root / "ref").symlink_to(root / "owned")
            for name in (
                "../owned/data",
                "ref/data",
                str(root / "owned/data"),
                "owned//data",
                "owned/./data",
                "owned\\data",
                ".",
            ):
                with self.assertRaises(ValueError):
                    gate.confined(root, name)
            self.assertEqual(gate.confined(root, "owned/data"), root / "owned/data")


class LibraryPublishing(unittest.TestCase):
    def test_unsafe_output_rejected_before_execution(self):
        with TemporaryDirectory() as t:
            root = Path(t)
            src = root / "source"
            src.mkdir()
            alias = root / "alias"
            alias.symlink_to(src)
            for dest in (root, src, src / "library", alias / "subdir", alias):
                with self.assertRaises(ValueError):
                    library.locations(src, dest)
            self.assertEqual(list(src.iterdir()), [])

    def test_edited_library_never_overwritten(self):
        with TemporaryDirectory() as t:
            root = Path(t)
            dst = root / "library"
            stage = root / "stage"
            stage.mkdir()
            (stage / "asset.blend").write_bytes(b"first")
            library.seal(stage, "a" * 32)
            library.publish(stage, dst, None)
            old = library.inspect(dst)
            self.assertEqual(old["run"], "a" * 32)
            stage.mkdir()
            (stage / "asset.blend").write_bytes(b"second")
            library.seal(stage, "b" * 32)
            (dst / "asset.blend").write_bytes(b"my edit")
            with self.assertRaises(ValueError):
                library.publish(stage, dst, old)
            self.assertEqual((dst / "asset.blend").read_bytes(), b"my edit")
            (dst / "asset.blend").write_bytes(b"first")
            (dst / "note").write_text("extra")
            with self.assertRaises(ValueError):
                library.inspect(dst)
            (dst / "note").unlink()
            library.publish(stage, dst, old)
            self.assertEqual((dst / "asset.blend").read_bytes(), b"second")
            self.assertEqual((stage / "asset.blend").read_bytes(), b"first")

    def test_existing_unmanaged_output_rejected(self):
        with TemporaryDirectory() as t:
            root = Path(t)
            src = root / "source"
            src.mkdir()
            dst = root / "library"
            dst.mkdir()
            target = dst / "untracked"
            target.write_text("original")
            for resume in (False, True):
                with self.assertRaises(ValueError):
                    library.build(src, dst, resume=resume)
            self.assertEqual(target.read_text(), "original")

    def test_check_cli(self):
        with patch.object(library, "audit", return_value={"status": "valid"}) as func:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["library-check", "folder", "--blender", "B"]), 0)
            self.assertEqual(func.call_args.kwargs["blender"], Path("B"))

    def test_cli_routes_optional_controls(self):
        with patch.object(library, "build", return_value={"status": "PREVIEW"}) as function:
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(
                    cli.main(
                        [
                            "library",
                            "--source",
                            "S",
                            "--output",
                            "L",
                            "--binary",
                            "R",
                            "--blender",
                            "B",
                            "--workers",
                            "3",
                            "--resume",
                            "--max-jobs",
                            "8",
                            "--profile",
                            "trainstation",
                        ]
                    ),
                    0,
                )
            self.assertEqual(json.loads(out.getvalue()), {"status": "PREVIEW"})
            self.assertEqual(function.call_args.kwargs["workers"], 3)
            self.assertTrue(function.call_args.kwargs["resume"])
            self.assertEqual(function.call_args.kwargs["profile"], "trainstation")


if __name__ == "__main__":
    unittest.main()
