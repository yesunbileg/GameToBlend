"""No proof by flags. Keep v1 behavior while binding v2 to source and relocation."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from game_direct_api import cli, library, library_blender as lb, library_gate as gate


class CompleteMode(unittest.TestCase):
    def test_restore_only_this_window_before_mark_and_release_on_exception(self):
        from game_direct_api import library_catalog as catalog, static_archive
        from contextlib import contextmanager
        from types import SimpleNamespace

        active = set()

        @contextmanager
        def restore(*, batch, row):
            vid = row["variant_id"]
            self.assertNotIn(vid, active)
            active.add(vid)
            try:
                yield batch / row["asset_path"]
            finally:
                active.remove(vid)

        def verify(_db, batch, stage, blender, rows, receipts, started, *, plan):
            self.assertLessEqual(len(rows), 8)
            self.assertEqual(active, {vid for vid, row in rows.items() if row["status"] == "PREVIEW"})
            self.assertEqual(set(rows), set(receipts))
            return len(rows)

        cases = {
            str(i): dict(variant_id=str(i), status="HOLD" if i == 8 else "PREVIEW", asset_path=str(i))
            for i in range(17)
        }
        plan = SimpleNamespace(compact=True)
        args = (None, Path("private"), None, None, cases, cases, 0)
        with (
            patch.object(static_archive, "present", side_effect=restore),
            patch.object(catalog, "_window", side_effect=verify) as window,
        ):
            self.assertEqual(catalog.finalize(*args, plan=plan), 8)
            self.assertEqual(window.call_count, 3)
            self.assertFalse(active)
            window.side_effect = ValueError("interrupted")
            with self.assertRaisesRegex(ValueError, "interrupted"):
                catalog.finalize(*args, plan=plan)
            self.assertFalse(active)

    def test_compression_is_opt_in_and_storage_only(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("subprocess.run") as run,
            patch.dict(os.environ, GDATB_COMPACT_PRIVATE="1"),
        ):
            run.return_value.returncode = 0
            root = Path(tmp)
            args = (root, root / "batch", Path("binary"), Path("blender"), 1, "expanded", 1, None)
            library.run_batch(*args, complete=True, textures=root / "cache")
            self.assertIn("--compact-workers", run.call_args_list[0].args[0])
            self.assertNotIn("--compact-workers", run.call_args_list[1].args[0])
            self.assertNotIn("--resume", run.call_args_list[0].args[0])
            (root / "worker.log").unlink()
            library.run_batch(*args, complete=False)
            self.assertNotIn("--compact-workers", run.call_args_list[2].args[0])

    def test_user_command(self):
        with patch.object(library, "build", return_value={}) as launch:
            self.assertEqual(
                0,
                cli.main(
                    ["library", "--source", "s", "--output", "out", "--profile", "expanded", "--complete"]
                ),
            )
        self.assertTrue(launch.call_args.kwargs["complete"])
        self.assertEqual("expanded", launch.call_args.kwargs["profile"])

    def test_refuse_untrusted_reports(self):
        with self.assertRaisesRegex(ValueError, "reports"):
            library.build(Path("s"), Path("out"), complete=True, scene_reports=["foreign"])

    def test_worker_command(self):
        with tempfile.TemporaryDirectory() as tmp, patch("subprocess.run") as run:
            run.return_value.returncode = 0
            root = Path(tmp)
            library.run_batch(
                root,
                root / "batch",
                Path("cli"),
                Path("bl"),
                2,
                "expanded",
                None,
                None,
                complete=True,
                textures=root / "textures",
                partial=root / "prior",
            )
            self.assertEqual(2, run.call_count)
            first, verify = run.call_args_list
            for flag in (
                "--compact-census",
                "--retain-packets",
                "--texture-report",
                "--partial",
                "--supplemental",
            ):
                self.assertIn(flag, first.args[0])
            self.assertNotIn("--max-jobs", first.args[0])
            self.assertEqual(str(root / "textures"), first.kwargs["env"]["GDATB_TEXTURE_CACHE"])
            self.assertIn("--verify", verify.args[0])


class Isolation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.files = {key: self.root / key for key in ("source", "cache", "stage", "review")}
        for name, file in self.files.items():
            file.write_text(name)

    def test_no_dummy_denials(self):
        from game_direct_api.library_isolation import verification_context, isolated

        with verification_context(self.files):
            self.assertTrue(isolated())
        self.assertFalse(isolated())
        for fake in (self.root / "absent", self.files["cache"], Path("/usr/bin/bash")):
            with self.assertRaises(ValueError), verification_context(dict(self.files, source=fake)):
                self.fail("unacceptable probe")
        self.files["source"].unlink()
        self.files["source"].symlink_to(self.files["stage"])
        with self.assertRaises(ValueError), verification_context(self.files):
            self.fail("symlink probe")

    def test_unshare_and_strip_host_paths(self):
        from game_direct_api.library_isolation import verification_context, command

        copy = self.root / "staged"
        copy.mkdir()
        file = copy / "sample.blend"
        file.write_bytes(b"example")
        with verification_context(self.files):
            cmd, reqs = command(Path("/usr/bin/true"), lb.DRIVER, "verify", [{"file": str(file)}], copy)
        self.assertIn("--unshare-user", cmd)
        self.assertIn("--clearenv", cmd)
        self.assertNotIn(str(self.files["source"]), " ".join(map(str, cmd)))
        self.assertEqual("/work/sample.blend", reqs[0]["file"])
        self.assertIn("/trusted/adapters/blender/library_asset.py", cmd)
        # The standalone verifier calls v2 source_id; mounting the project
        # root would accidentally re-expose unrelated files.
        package = gate.ROOT / "game_direct_api"
        self.assertNotIn(str(gate.ROOT), cmd)
        self.assertNotIn(str(package), cmd)
        for name in ("__init__.py", "dots.py", "dots_v2.py"):
            dest = "/trusted/game_direct_api/" + name
            self.assertIn(dest, cmd)
            self.assertEqual(
                cmd[cmd.index(dest) - 2 : cmd.index(dest)], ["--ro-bind", str(package / name)]
            )
        self.assertNotIn(str(package / "cli.py"), cmd)

        # Detached typed and scoped material readback imports the precision
        # witness. Mount only this audited dependency, never the whole tree.
        witness = gate.ROOT / "adapters" / "blender" / "swatch_precision.py"
        dest = "/trusted/adapters/blender/swatch_precision.py"
        self.assertIn(dest, cmd)
        self.assertEqual(cmd[cmd.index(dest) - 2 : cmd.index(dest)], ["--ro-bind", str(witness)])
        self.assertNotIn(str(witness.parent), cmd)

    def test_trusted_digest_excludes_unmounted_code_but_binds_every_adapter(self):
        from game_direct_api.library_isolation import trusted_digest, trusted_files

        copy = self.root / "trusted"
        for script in trusted_files(lb.DRIVER):
            dest = copy / script.relative_to(gate.ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(script.read_bytes())
        clone = copy / lb.DRIVER.relative_to(gate.ROOT)
        expected = trusted_digest(lb.DRIVER)
        self.assertEqual(trusted_digest(clone), expected)
        (copy / "unmounted.py").write_bytes(b"other")
        self.assertEqual(trusted_digest(clone), expected)
        for script in trusted_files(clone):
            original = script.read_bytes()
            script.write_bytes(original + b"\n")
            self.assertNotEqual(trusted_digest(clone), expected)
            script.write_bytes(original)

    def test_receipt_binds_challenge(self):
        from game_direct_api.library_isolation import check_receipt, trusted_digest

        valid = dict(
            driver_sha256=gate.file_hash(lb.DRIVER),
            trusted_sha256=trusted_digest(lb.DRIVER),
            mount_namespace_changed=True,
            denied=sorted(self.files),
            edit_saved_reopened=True,
        )
        self.assertIsNone(check_receipt(valid, lb.DRIVER))
        for fake in (
            dict(valid, denied=["source"]),
            dict(valid, edit_saved_reopened=1),
            dict(valid, driver_sha256="a" * 64),
            dict(valid, trusted_sha256="b" * 64),
            {k: v for k, v in valid.items() if k != "trusted_sha256"},
            dict(valid, mount_namespace_changed=False),
        ):
            with self.assertRaises(ValueError):
                check_receipt(fake, lb.DRIVER)


class Staging(unittest.TestCase):
    def test_copy_and_verify_before_retiring_private_files(self):
        from game_direct_api.library_complete import relocate

        with tempfile.TemporaryDirectory() as tmp:
            private = Path(tmp)
            stage = private / "unpublished"
            stage.mkdir()
            (stage / "blender_assets.cats.txt").write_text("VERSION 1")
            (stage / "Props").mkdir()
            (stage / "Props/a.blend").write_bytes(b"exact")
            library.seal(stage, "a" * 32)
            prior = library.inspect(stage)
            target = relocate(stage, compact=True)
            self.assertEqual(library.inspect(target), prior)
            self.assertEqual((target / "Props/a.blend").read_bytes(), b"exact")
            self.assertFalse((stage / "Props/a.blend").exists())
            self.assertTrue((stage / "blender_assets.cats.txt").is_file())

    def test_symlink_and_wrong_build(self):
        from game_direct_api.library_complete import relocate

        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "unpublished"
            stage.mkdir()
            (stage / "x").write_text("data")
            library.seal(stage, "b" * 32)
            path = stage / library.INVENTORY
            original = path.read_text()
            path.write_text(original.replace(gate.BUILD, "c" * 64))
            with self.assertRaises(ValueError):
                relocate(stage)
            path.write_text(original)
            (stage / "y").symlink_to(stage / "x")
            with self.assertRaises(ValueError):
                relocate(stage)

    def test_never_publish_a_failed_or_skipped_unbounded_run(self):
        from game_direct_api.library_complete import check_results

        for kind in ("variants", "maps"):
            for status in ("FAILED", "NOT_RUN_BUDGET"):
                report = dict(variants={}, maps={}, blender_files=1)
                report[kind][status] = 1
                with self.assertRaises(ValueError):
                    check_results(report, bounded=False)
                if status == "FAILED":
                    with self.assertRaises(ValueError):
                        check_results(report, bounded=True)
                else:
                    check_results(report, bounded=True)

    def test_review_volume_private_and_disjoint(self):
        from game_direct_api.library_complete import review_location

        with tempfile.TemporaryDirectory() as tmp:
            s = Path(tmp) / "source"
            s.mkdir()
            cache = Path(tmp) / ".out.gdatb-cache"
            private = cache / ("a" * 32)
            private.mkdir(parents=True)
            for unsafe in (s, s / "sub", cache, private, Path(tmp), Path(tmp) / "bad"):
                with patch.dict(os.environ, GDATB_REVIEW_CACHE=str(unsafe)):
                    with self.assertRaises((ValueError, OSError)):
                        review_location(s, private)
            ok = Path(tmp) / "review"
            ok.mkdir(mode=0o700)
            with patch.dict(os.environ, GDATB_REVIEW_CACHE=str(ok)):
                self.assertEqual(review_location(s, private), ok / private.name)


if __name__ == "__main__":
    unittest.main()
