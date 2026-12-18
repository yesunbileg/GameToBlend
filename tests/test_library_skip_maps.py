"""Map exclusion does not bypass other admission gates."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from game_direct_api import cli, library, library_catalog, library_complete
from game_direct_api import rig_complete, scene_complete


class SkipMaps(TestCase):
    def test_cli_carries_exclusion(self):
        args = ["library", "--source", "s", "--output", "o", "--complete", "--skip-maps"]
        with patch.object(library, "build", return_value={}) as launch, redirect_stdout(StringIO()):
            self.assertEqual(cli.main(args), 0)
        self.assertIs(launch.call_args.kwargs["skip_maps"], True)

    def test_exclusion_requires_complete(self):
        with self.assertRaisesRegex(ValueError, "skip-maps requires --complete"):
            library.build("missing source", "unused output", skip_maps=True)

    def test_checker_does_not_accept_claimed_maps_or_bad_variants(self):
        result = dict(maps_requested=False, maps={}, collection_previews={}, variants={}, blender_files=1)
        library_complete.check_results(result, bounded=False, skip_maps=True)
        for wrong in (
            dict(maps_requested=True),
            dict(maps={"PREVIEW": 1}),
            dict(collection_previews={"Maps": 1}),
            dict(variants={"FAILED": 1}),
            dict(variants={"NOT_RUN_BUDGET": 1}),
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                library_complete.check_results(dict(result, **wrong), bounded=False, skip_maps=True)

    def test_builder_keeps_static_and_rig_route_without_running_scenes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, output = root / "source", root / "output"
            source.mkdir()
            rig_evidence = [root / "rig-evidence"]

            def assemble(_batch, stage, *_args, plan, scene_reports, rig_reports):
                self.assertEqual(scene_reports, ())
                self.assertEqual(rig_reports, rig_evidence)
                self.assertTrue(plan.skip_maps)
                self.assertFalse(plan.scene.exists())
                (stage / "proof.txt").write_text("owned orchestration fixture")
                return dict(maps_requested=False, maps={}, collection_previews={"Characters": 1},
                            variants={"PREVIEW": 1}, blender_files=1)

            with (
                patch.dict("os.environ", {"GDATB_REVIEW_CACHE": ""}),
                patch.object(library, "verify_source", return_value={"unchanged": True}),
                patch.object(library, "run_batch") as static,
                patch.object(library_complete.CompleteRun, "prepare_textures"),
                patch.object(library_complete.CompleteRun, "final_audit", side_effect=lambda stage, _: stage),
                patch.object(rig_complete, "build_rigs", return_value=rig_evidence) as rigs,
                patch.object(scene_complete, "build_scenes") as maps,
                patch.object(library_catalog, "assemble", side_effect=assemble),
            ):
                result = library.build(source, output, binary="/usr/bin/true", blender="/usr/bin/true",
                                       complete=True, skip_maps=True, resume=True)
            maps.assert_not_called()
            static.assert_called_once()
            rigs.assert_called_once()
            self.assertEqual(library.inspect(output)["run"], result["run"])
            journal = root / ".output.gdatb-cache" / result["run"] / "phases.jsonl"
            phases = map(json.loads, journal.read_bytes().splitlines())
            self.assertEqual([x["status"] for x in phases if x["phase"] == "scenes"], ["skipped"])

    def test_existing_map_library_is_not_overwritten(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, output = root / "source", root / "output"
            source.mkdir()
            artifact = output / "Preview" / "Maps" / "existing.blend"
            artifact.parent.mkdir(parents=True)
            artifact.write_bytes(b"keep this publication")
            run = "1" * 32
            library.seal(output, run)
            cache = root / ".output.gdatb-cache"
            cache.mkdir(mode=0o700)
            old = cache / run
            old.mkdir(mode=0o700)
            (old / "sealed.sha256").write_text(library.file_hash(output / library.INVENTORY))
            (old / "batch").mkdir()
            with (
                patch.object(library, "verify_source") as verify,
                self.assertRaisesRegex(ValueError, "choose a new output"),
            ):
                library.build(source, output, binary="/usr/bin/true", blender="/usr/bin/true",
                              complete=True, skip_maps=True, resume=True)
            verify.assert_not_called()
            self.assertEqual(artifact.read_bytes(), b"keep this publication")
