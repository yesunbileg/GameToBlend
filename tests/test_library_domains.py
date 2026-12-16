"""V2 validates both the original bytes and the portable catalog independently."""

from pathlib import Path
from tempfile import TemporaryDirectory
import gzip
import unittest

from game_direct_api import library_gate as gate
from game_direct_api.dots import asset_id


class CompleteEvidence(unittest.TestCase):
    def test_replay_actor_summary_and_reject_even_resealed_counter_or_binding_edits(self):
        from game_direct_api.library_domains import recompose_rigs
        from unittest.mock import patch

        target = dict(preview_controller_positions=86, preview_avatars=6)
        data = dict(summary=dict(target), clips=[dict(preview_assignments=64)])

        def derive(rows, docs):
            rows["clips"][0]["preview_assignments"] = 64
            return target

        with patch("game_direct_api.rig_complete._summary", side_effect=derive):
            recompose_rigs(data, [])
            data["summary"]["preview_controller_positions"] = 85
            with self.assertRaises(ValueError):
                recompose_rigs(data, [])
            data["summary"].update(target)
            data["clips"][0]["preview_assignments"] = 65
            with self.assertRaises(ValueError):
                recompose_rigs(data, [])

    def test_audit_collection_exact_packed_files_and_all_local_action_counts(self):
        from game_direct_api.library_collections import verify_browser
        from copy import deepcopy

        vid, sha, tid, img = ("a" * 64, "b" * 64, "c" * 64, "d" * 64)
        doc = {
            "sha256": sha,
            "action_assets": [{}, {}],
            "exchange": {"job": {"images": {tid: {"output_sha256": img}}, "surfaces": [{}]}},
        }
        browser = dict(
            variant_id=vid,
            sha256=sha,
            packed={tid: img},
            actions=2,
            meshes=1,
            fingerprints=["e" * 64],
            editable=True,
            scripts_off_reopen=True,
            fresh_append=True,
            runtime_verified=False,
            relocated=True,
            source_and_staging_hidden=True,
            blender="5.3.1",
            blender_build="6dba84d904e6",
        )
        verify_browser(vid, "Characters", doc, browser)
        for key, value in (
            ("variant_id", sha),
            ("sha256", vid),
            ("packed", {tid: vid}),
            ("actions", 1),
            ("actions", True),
            ("meshes", 0),
            ("fingerprints", []),
            ("editable", 1),
            ("runtime_verified", True),
            ("scripts_off_reopen", False),
            ("fresh_append", False),
            ("source_and_staging_hidden", False),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_browser(vid, "Characters", doc, dict(browser, **{key: value}))
        scene = deepcopy(doc)
        scene.update(
            placed=1, checks={"reopen": {"packed_sha256": {tid: img}}}, rigs=[{"clip_ids": [tid, vid]}]
        )
        verify_browser(vid, "Maps", scene, browser)
        with self.assertRaises(ValueError):
            verify_browser(vid, "Maps", scene, dict(browser, actions=1))

    def test_coverage_makes_a_bound_and_any_deferral_visible(self):
        from game_direct_api.library_domains import run_scope

        stats = dict(
            static_job_limit=None, profile="expanded", variants={"PREVIEW": 2}, maps={"PREVIEW": 5}
        )
        self.assertTrue(run_scope(stats)["all_supported_attempted"])
        for key in ("variants", "maps"):
            for status in ("FAILED", "NOT_RUN_BUDGET"):
                restricted = dict(stats, **{key: {status: 1}})
                self.assertFalse(run_scope(restricted)["all_supported_attempted"])
        for cap in (1, 20):
            limits = run_scope(dict(stats, static_job_limit=cap))
            self.assertTrue(limits["bounded"])
            self.assertFalse(limits["all_supported_attempted"])
        self.assertFalse(run_scope(dict(stats, profile="diffuse"))["all_supported_attempted"])
        for cap in (-1, 0, True, "1"):
            with self.assertRaises(ValueError):
                run_scope(dict(stats, static_job_limit=cap))

    def test_isolated_failure_log_is_only_written_inside_private_run(self):
        from game_direct_api.library_isolation import capture_failure, verification_context

        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            probes = {k: folder / k for k in ("source", "cache", "stage", "review")}
            for p in probes.values():
                p.write_bytes(b"probe")
            src = folder / "detached.log"
            src.write_text("trace")
            private = folder / "private"
            private.mkdir(mode=0o700)
            log = private / "isolation.log"
            capture_failure(src)
            self.assertFalse(log.exists())
            with verification_context(probes, log_dir=private):
                capture_failure(src)
                self.assertIn("trace", log.read_text())
                log.unlink()
                log.symlink_to(probes["source"])
                with self.assertRaises((OSError, ValueError)):
                    capture_failure(src)
                self.assertEqual(probes["source"].read_bytes(), b"probe")

    def test_private_scene_report_must_match_every_projected_ledger_row(self):
        from game_direct_api.library_domains import verify_private_maps
        from game_direct_api.scene_complete import _emit_ledger

        member = "s"
        scene = "1" * 64
        row = dict(
            owner_id="2" * 64,
            renderer_id="3" * 64,
            owner_path_id="4",
            renderer_path_id="5",
            transform_path_id="6",
            active=True,
            enabled=True,
            lod=[],
            variant_id="7" * 64,
        )
        report = dict(
            scene_id=scene,
            member=member,
            game_id="wz2",
            build_id=gate.BUILD,
            source_sha256="8" * 64,
            placements=[row],
            omitted=[],
        )
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / scene).mkdir()
            (base / scene / "report.json").write_bytes(gate.encode(report))
            sha = gate.file_hash(base / scene / "report.json")
            info = dict(scene_id=scene, member=member, renderer_count=1, report_sha256=sha)
            data = dict(scenes=[info], placements=1)
            path = base / "placements.jsonl.gz"
            with gzip.open(path, "wb") as h:
                _emit_ledger(h, report, set())
            verify_private_maps(base, data)
            # Retaining the old signed report but changing a ledger flag must fail,
            # even if the caller can recompute every enclosing digest.
            row["active"] = False
            with gzip.open(path, "wb") as h:
                _emit_ledger(h, report, set())
            with self.assertRaisesRegex(ValueError, "scene ledger"):
                verify_private_maps(base, data)
            (base / scene / "report.json").write_bytes(gate.encode(report))
            with self.assertRaisesRegex(ValueError, "scene report"):
                verify_private_maps(base, data)

    def test_typed_reread_uses_a_fresh_mode_0700_directory(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from game_direct_api import library_admission as admission
        from game_direct_api import scene_hierarchy

        row = dict(
            owner_id="a" * 64,
            renderer_id="b" * 64,
            mesh_id="c" * 64,
            material_id="d" * 64,
            texture_id="e" * 64,
            variant_id="f" * 64,
            shader_sha256=gate.RECIPES["wzdiffuse-v1"],
            status="PREVIEW",
        )

        def run(command, *, input, **kwargs):
            self.assertEqual(command[1], "static-worker")
            self.assertEqual(
                input,
                gate.encode(dict(owner_id=row["owner_id"], renderer_id=row["renderer_id"], slots=True)),
            )
            dest = command[-1]
            self.assertTrue(dest.is_dir())
            self.assertEqual(dest.stat().st_mode & 0o7777, 0o700)
            self.assertEqual(list(dest.iterdir()), [])
            pkt = dest / "000000"
            pkt.mkdir()
            (pkt / "manifest.json").write_bytes(b"{}")
            header = dict(status="INDEX_READY", build=gate.BUILD, verified_sources=77)
            reply = dict(
                status="STATIC_INPUT",
                seq=0,
                runtime_verified=False,
                owner_id=row["owner_id"],
                renderer_id=row["renderer_id"],
                mesh_id=row["mesh_id"],
                material_ids=[row["material_id"]],
                texture_ids=[row["texture_id"]],
                manifest_sha256=gate.file_hash(pkt / "manifest.json"),
            )
            return SimpleNamespace(stdout=gate.encode(header) + gate.encode(reply))

        with (
            TemporaryDirectory() as temp,
            patch.object(scene_hierarchy, "static_hierarchy", return_value={row["owner_id"]: {}}),
            patch.object(admission.subprocess, "run", side_effect=run),
        ):
            plan = SimpleNamespace(review=Path(temp), source=Path("source"), binary=Path("cli"))
            _, typed = admission.read_scopes(plan, {row["variant_id"]: row})
            self.assertEqual(typed[row["variant_id"]], Path(temp) / "verified-surfaces" / "000000")
            with self.assertRaises(FileExistsError):
                admission.read_scopes(plan, {row["variant_id"]: row})

    def test_alternate_collection_encoding_is_disclosed_even_with_canonical_static_use(self):
        from game_direct_api.library_domains import coverage
        from unittest.mock import Mock, patch

        key = "1" * 64
        native, alternate = "2" * 64, "3" * 64
        db = Mock()
        db.execute.side_effect = [[("static",)], [("scene",)], [(key,)]]
        receipts = [
            {"inputs": {"exchange": {"job": {"texture_roles": [dict(texture_id=key, sha256=native)]}}}},
            {"browser": {"packed": {key: alternate}}},
        ]
        with patch.object(gate, "document", side_effect=receipts):
            totals = coverage(
                db, Path("library"), {key: {"status": "DECODED", "descriptor": {"sha256": native}}}
            )
        self.assertEqual(totals["alternate_encoding_ids"], [key])
        self.assertEqual(totals["distinct_exact_encoded_images"], 1)
        self.assertEqual(totals["distinct_bound_textures"], 1)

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
