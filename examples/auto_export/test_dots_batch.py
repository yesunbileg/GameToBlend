"""No proprietary media: pin source joins, fallback policy and proof boundaries."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import auto_export as batch
import qa_auto_ledger as qa


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from adapters.blender import batch_census as census
from test_static_proof import make_emission_packet, key
from test_batch_census import new_owner


class DualCensus(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.status, self.selection, _ = make_emission_packet(self.root / "emission")
        self.status.update(verified_sources=1, instances=1, scenes=1, assets=5,
                           counts={"mesh": 1, "material": 1, "shader": 1, "texture": 2})

    def route(self, sel=None, profile="expanded"):
        return census.instance_row(self.status, "test", 0, sel or self.selection, profile=profile)

    def test_two_distinct_maps_and_exact_slot(self):
        row = self.route()
        self.assertEqual(row["status"], "CANDIDATE")
        self.assertEqual(row["texture_id"], key(7))
        self.assertEqual(row["emission_texture_id"], key(8))
        self.assertEqual(row["shader_id"], key(6))
        self.assertEqual(row["slot"], 0)
        self.assertEqual(row["transform"]["position"], [0, 0, 0])
        self.assertEqual(self.route(profile="diffuse")["status"], "HOLD")
        outside = self.route(profile="all")
        self.assertEqual(outside["status"], "HOLD")
        self.assertIn("expanded", outside["reason"])
        self.assertEqual((outside["member"], outside["path_id"], outside["name"]), ("test", "1", "instance"))
        self.assertEqual(self.route(profile="trainstation")["status"], "HOLD")
        self.assertEqual(census.instance_row(self.status, "test", 0, self.selection)["status"], "HOLD")

    def test_placement_preserved_without_rebuilding_identical_geometry(self):
        first = self.route()
        other = new_owner(self.selection, 17)
        other["objects"][1]["metadata"]["position"] = [1., 2., 3.]
        last = self.route(other)
        last["offset"] = 1
        self.assertEqual(first["dependency_sha256"], last["dependency_sha256"])
        self.assertNotEqual(first["transform"], last["transform"])
        self.assertEqual(batch.plan([first, last], 2, self.status["build"])[0]["instances"], 2)

    def test_variants_bind_shader_both_textures_and_dependency_hashes(self):
        row = self.route()
        self.assertEqual(row["status"], "CANDIDATE")
        for k in ("texture_id", "emission_texture_id", "shader_id", "source_sha256",
                  "dependency_sha256", "slot", "shader_sha256"):
            changed = dict(row, **{k: "9" * 64 if k != "slot" else 1})
            with self.subTest(k=k), self.assertRaises(ValueError):
                batch.plan([changed], 1, self.status["build"])

    def fixture(self):
        out = self.root / "census"
        out.mkdir()
        def get(ep, query=""):
            if ep.endswith("status"):
                return self.status
            if ep.endswith("scenes"):
                return [{"name": "test", "instances": 1}]
            if ep.endswith("assets"):
                return dict(total=5, offset=0, items=self.selection["linked"])
            return dict(total=1, offset=0, items=[self.selection], evidence="SERIALIZED_SCENE")
        census.run(get, out, profile="expanded")
        return out

    def test_pinned_but_wrong_catalog_dependency_bytes_rejected(self):
        out = self.fixture()
        assets = list(batch.rows(out/"assets.jsonl"))
        assets[0]["sha256"] = key(9876)
        (out/"assets.jsonl").write_bytes(b"".join(map(batch.encode, assets)))
        summary = qa.doc(out/"summary.json")
        summary["files"]["assets.jsonl"] = qa.fh(out/"assets.jsonl")
        (out/"summary.json").write_bytes(batch.encode(summary))
        with self.assertRaises(ValueError):
            qa.census(out)

    def test_projection_never_promotes_terminal_nonpreviews(self):
        from batch_seal import _exchange
        from game_direct_api import dots
        base, groups, _ = qa.census(self.fixture())
        case, = groups.values()
        recipe = dict(build=base["build"], recipe_version="r1", encoding="PNG", blender_version="Blender 5.3.1")
        for code, state in (("HOLD","HOLD"),("ERROR","FAILED"),("NOT_RUN_BUDGET","NOT_RUN_BUDGET")):
            outcome = dict(ordinal=0, reason="test", status=code)
            job, result, receipt = _exchange(case, outcome, recipe)
            for row in (job, result, receipt):
                dots.validate(row, base["build"])
                self.assertEqual(row["dependency_sha256"],case["dependency_sha256"])
            self.assertIsNone(result["asset_path"])
            self.assertIsNone(receipt["sha256"])
            self.assertEqual(result["status"],state)
            self.assertIs(receipt["runtime_verified"],False)

    def test_both_planners_agree_and_mismatched_alias_fails(self):
        out = self.fixture()
        base, groups, c = qa.census(out)
        planned = batch.plan(batch.rows(out / "instances.jsonl"), 1, base["build"], True)
        self.assertEqual(c["metadata_candidates"], 1)
        self.assertEqual(list(groups.values()), planned)
        self.assertEqual([i["sha256"] for i in batch.rows(out / "assets.jsonl")],
                         [i["sha256"] for i in self.selection["linked"]])
        row, = batch.rows(out / "instances.jsonl")
        row["emission_texture_id"] = row["texture_id"]
        (out / "instances.jsonl").write_bytes(batch.encode(row))
        summary = qa.doc(out / "summary.json")
        summary["files"]["instances.jsonl"] = qa.fh(out / "instances.jsonl")
        (out / "summary.json").write_bytes(batch.encode(summary))
        with self.assertRaises(ValueError):
            qa.census(out)

    def test_bad_transform_holds_without_abort(self):
        self.selection["objects"][1]["metadata"]["rotation"][0] = float("inf")
        self.assertEqual(self.route()["status"], "HOLD")

    def test_wrong_scene_and_texture_pointer_never_selected(self):
        self.selection["objects"][5]["metadata"]["textures"][-1]["texture"]["path_id"] = "7"
        self.assertEqual(self.route()["status"], "HOLD")


class ToolchainCustody(unittest.TestCase):
    def test_nested_recipe_edits_invalidate_only_exact_original_identity(self):
        import export_batch as entry
        import shutil
        names = ("adapters/blender/batch_census.py", "adapters/blender/material_sampling.py",
                 "adapters/blender/slot_packet.py", "adapters/blender/export_static.py",
                 "examples/auto_export/qa_auto_ledger.py", "examples/auto_export/auto_export.py",
                 "examples/auto_export/export_batch.py", "examples/auto_export/resume.py",
                 "examples/worm_pilot/qa_privacy.py", "game_direct_api/dots.py", "docs/dots-v1.json",
                 "game_direct_api/library_gate.py", "game_direct_api/texture_v2.py",
                 "game_direct_api/dots_v2.py", "game_direct_api/static_packets.py",
                 "docs/dots-v2.json", "docs/baseline.json", "docs/texture-crunch-v1.json")
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / "build"
            for folder in ("adapters/blender", "examples/auto_export"):
                (root / folder).mkdir(parents=True)
                for module in (ROOT / folder).glob("*.py"):
                    shutil.copyfile(module, root / folder / module.name)
            for name in (*names, "game_direct_api/__init__.py", "native", "blender"):
                path = root / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(name.encode())

            def digest(base=root):
                with patch.object(batch, "ROOT", base):
                    return entry._toolchain(base / "native", base / "blender")

            original = digest()
            self.assertTrue(qa.h(original))
            relocated = shutil.copytree(root, root.with_name("elsewhere"))
            self.assertEqual(digest(relocated), original)
            for name in (*names, "native", "blender"):
                path = root / name
                initial = path.read_bytes()
                path.write_bytes(initial + b"changed")
                self.assertNotEqual(digest(), original, name)
                path.write_bytes(initial)
            (root / "examples/auto_export/test_sample.py").write_bytes(b"new fixture")
            self.assertEqual(digest(), original)
            new = root / "adapters/blender/new_material_adapter.py"
            new.write_bytes(b"new implementation")
            self.assertNotEqual(digest(), original)
            new.unlink()
            new.symlink_to(root / "native")
            with self.assertRaises(ValueError):
                digest()

    def test_mid_batch_dependency_change_prevents_final_seal(self):
        import batch_seal as seal
        with tempfile.TemporaryDirectory() as scratch, \
                patch.object(seal, "_readback", return_value={}), patch.object(seal, "_pins", return_value={}):
            root = Path(scratch)
            with self.assertRaisesRegex(ValueError, "toolchain"):
                seal.seal(root, {"toolchain_sha256": "a"*64}, "fresh", Mock(), 1,
                          toolchain=lambda: "b"*64)
            self.assertFalse((root / "summary.json").exists())


class CoordinatedExport(unittest.TestCase):
    def test_entrypoint_supports_private_run_resume_and_full_qa(self):
        import export_batch
        args = export_batch.parser().parse_args(
            "--binary native --blender blender --source source --output new --resume old".split())
        self.assertEqual(args.blender_workers, 3)
        self.assertEqual(args.profile, "all")
        self.assertEqual(args.resume, Path("old"))
        self.assertEqual(export_batch.parser().parse_args(["--verify","sealed"]).verify, Path("sealed"))

    def test_overlapping_run_or_edited_destination_preserved(self):
        import export_batch
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            source = root / "source"
            source.mkdir()
            run = root / "run"
            export_batch.new_run(source,run,None)
            old = run / "edit"
            old.write_text("held")
            with self.assertRaises((FileExistsError, ValueError)):
                export_batch.new_run(source,run,None)
            with self.assertRaises(ValueError):
                export_batch.new_run(source,source/"oops",None)
            with self.assertRaises(ValueError):
                export_batch.new_run(source,run/"new",run)
            self.assertEqual(old.read_text(), "held")

    def test_full_disk_defers_jobs_and_keeps_ordinary_results_context(self):
        from test_pool_export import PoolFixture
        with tempfile.TemporaryDirectory() as scratch:
            fixture = PoolFixture(scratch, 3)
            no_space = Mock(free=0)
            with patch("shutil.disk_usage", return_value=no_space):
                report, rows = fixture.schedule(1)
            self.assertEqual(report["statuses"], {"NOT_RUN_BUDGET":3})
            self.assertEqual(fixture.requests, [])
            self.assertTrue(all(r["reason"]=="disk reserve" and not r["attempted"] for r in rows))
            self.assertFalse(any((fixture.output/"PREVIEW").iterdir()))

    def test_exchange_summary_requires_typed_custody_and_honest_telemetry(self):
        from batch_seal import check_summary
        rebuilt = dict(files_verified=3, ready=0, unique_variants=4,
                       cache={"hit":1,"invalid":1,"miss":1}, runtime_verified=False)
        report = dict(rebuilt, elapsed_seconds=10.,assets_per_second=.3, first_verified_seconds=5.,
                      retries=1, census_mode="fresh",files={})
        check_summary(report, rebuilt, 8.)
        for key, value in (("assets_per_second",3.),("first_verified_seconds",11.), ("ready",False),
                           ("retries",0),("census_mode","not-run"),("runtime_verified",0),
                           ("missing_qa",True),("elapsed_seconds", 1.)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_summary(dict(report,**{key:value}),rebuilt,8.)

    def test_no_space_mid_publish_keeps_sibling_results(self):
        import errno
        from test_pool_export import PoolFixture
        sys.path.insert(0,str(batch.ADAPTERS))
        import export_static
        original = export_static.publish
        with tempfile.TemporaryDirectory() as scratch:
            fixture = PoolFixture(scratch,3)
            def fail_one(src,dst):
                if dst.name == fixture.ids[1]:
                    raise OSError(errno.ENOSPC,"simulated storage exhaustion")
                return original(src,dst)
            with patch.object(export_static,"publish",side_effect=fail_one):
                report, rows = fixture.schedule(1)
            fixture.verify_paths(rows)
            self.assertEqual([r["status"] for r in rows],["PREVIEW","ERROR","PREVIEW"])
            self.assertEqual(report["statuses"], {"PREVIEW":2,"ERROR":1})
            self.assertNotIn("artifact_sha256", rows[1])

    def test_retried_failed_rows_are_visible_without_double_counting(self):
        import export_batch
        with tempfile.TemporaryDirectory() as scratch:
            clock = export_batch.Progress(Path(scratch), 0.)
            clock.record({"status":"ERROR"},3,previous_attempt=True)
            clock.record({"status":"PREVIEW","cache":"retry"},3,previous_attempt=True)
            clock.record({"status":"NOT_RUN_BUDGET"},3)
            report = qa.doc(Path(scratch)/"progress.json")
            self.assertEqual(report["statuses"], {"PREVIEW":1,"FAILED":1,"NOT_RUN_BUDGET":1})
            self.assertEqual(report["retries"],2)

    def test_progress_excludes_oneoff_startup_from_remaining_time(self):
        import export_batch
        with tempfile.TemporaryDirectory() as scratch:
            clock = export_batch.Progress(Path(scratch),0.)
            with patch("time.monotonic", return_value=100.):
                clock.write("planning")
            with patch("time.monotonic", return_value=102.):
                clock.record({"status":"PREVIEW","cache":"miss"},4)
                report = qa.doc(Path(scratch)/"progress.json")
                self.assertEqual(report["eta_seconds"],6.)
                self.assertEqual(report["elapsed_seconds"],102.)
                self.assertEqual(report["jobs_per_second"],.5)

    def test_progress_reports_retry_eta_and_hold_vs_budget(self):
        import export_batch
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            clock = export_batch.Progress(root,0.)
            with patch("time.monotonic", return_value=4.):
                clock.record({"status":"PREVIEW","cache":"hit"},4)
                clock.record({"status":"FAILED","cache":"retry"},4)
                clock.record({"status":"HOLD"},4)
                report = qa.doc(root/"progress.json")
                self.assertEqual((report["processed"],report["remaining"],report["retries"]),(3,1,1))
                self.assertEqual(report["first_verified_seconds"], 4.)
                self.assertEqual(report["cache_hits"],1)
                self.assertGreater(report["eta_seconds"],0)
                clock.record({"status":"NOT_RUN_BUDGET"},4)
                report = qa.doc(root/"progress.json")
                self.assertEqual(report["eta_seconds"],0)
                self.assertEqual(report["statuses"], {"PREVIEW":1,"FAILED":1,"HOLD":1,"NOT_RUN_BUDGET":1})


class NativeProtocol(unittest.TestCase):
    def test_census_on_resident_worker_does_not_advance_job_sequence(self):
        w = object.__new__(batch.NativeWorker)
        w.process, w.seq = Mock(), 0
        w.process.stdin.write.side_effect = len
        w.line = Mock(return_value={"code":200,"data":{"verified_sources":77}})
        self.assertEqual(w.page("/v1/status", "", 3), {"verified_sources":77})
        w.finish_census()
        self.assertEqual(w.seq, 0)
        self.assertEqual([json.loads(i.args[0]) for i in w.process.stdin.write.call_args_list],
                         [{"endpoint":"/v1/status", "query":""}, {"finish":True}])

    def test_duplicate_or_nonfinite_json_must_not_be_accepted(self):
        with tempfile.TemporaryDirectory() as temp:
            doc = Path(temp) / "x"
            for text in (b'{"n":2,"n":3}\n', b'{"n":1e500}\n', b'{"n":NaN}\n'):
                doc.write_bytes(text)
                with self.assertRaises(ValueError):
                    qa.js(text)
                with self.assertRaises(ValueError):
                    batch.load(doc)
                with self.assertRaises(ValueError):
                    list(batch.rows(doc))


class DualProof(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.case = dict(owner_id=key(1), renderer_id=key(4), mesh_id=key(43), material_id=key(5),
                         texture_id=key(7), emission_texture_id=key(8), variant_id=key(77),
                         shader_sha256=qa.CORE_SHA, source_sha256=key(98), dependency_sha256=key(99))
        self.leaf = self.root / "PREVIEW" / self.case["variant_id"]
        self.leaf.mkdir(parents=True)
        (self.leaf / "asset.blend").write_bytes(b"owned synthetic fixture")
        self.sha = qa.fh(self.leaf / "asset.blend")
        self.base = dict(game="wz2", build="b"*64)
        self.material = dict(material_id=key(5), texture_id=key(7), shader_sha256=qa.CORE_SHA,
                             tint=[1., 1., 1., 1.], property="_MainTex", mapping="wzcorewar-forward-v1",
                             tint_property="_StandaloneColor", cull="Back", packed_sha256=key(70),
                             color_space="sRGB", width=2, height=2, centroid_samples=1, chromatic_samples=1,
                             emission=dict(texture_id=key(8), packed_sha256=key(80),
                                           property="_EmissivieTexture", color_space="sRGB",
                                           strength=1.7999999523162842))
        self.proof = dict(self.base, **self.case, material=self.material,
                          schema="gdatb.static.receipt.v1", status="STATIC_PREVIEW",
                          ready=False, runtime_verified=False, sha256=self.sha,
                          checks=["scripts_off_reopen", "fresh_object_append"],
                          manifest_sha256=key(90), material_views=1, triangles=1, vertices=3)
        self.rgb = dict(blend_sha256=self.sha, tint=[1., 1., 1.], uv_centroids=1, chromatic=1,
                        sampling="bilinear_repeat_then_srgb_decode",
                        max_linear_rgb_error=0., backface_culled=True,
                        emission=dict(max_linear_rgb_error=1e-7, control_peak=1., nonzero_centroids=0))

    def row(self):
        (self.leaf / "receipt.json").write_bytes(batch.encode(self.proof))
        (self.leaf / "rgb.json").write_bytes(batch.encode(self.rgb))
        return dict(self.case, artifact_sha256=self.sha, receipt_sha256=qa.fh(self.leaf/"receipt.json"),
                    rgb_sha256=qa.fh(self.leaf/"rgb.json"), native_manifest_sha256=key(90),
                    packed_texture_sha256=key(70), packed_emission_sha256=key(80), vertices=3, triangles=1,
                    asset_path="PREVIEW/"+self.case["variant_id"]+"/asset.blend", status="PREVIEW",
                    ready=False, runtime_verified=False, attempted=True, ordinal=0,
                    bytes=sum(p.stat().st_size for p in self.leaf.iterdir()))

    def test_positive_emission_control_and_zero_actual_samples_are_distinct(self):
        self.assertEqual(qa.preview(self.root, self.row(), self.base, False)[1], 1)
        for field, value in (("nonzero_centroids",2), ("control_peak",0.), ("max_linear_rgb_error",.1)):
            with self.subTest(field=field), patch.dict(self.rgb["emission"], {field:value}):
                with self.assertRaises(ValueError):
                    qa.preview(self.root, self.row(), self.base, False)

    def test_even_resigned_receipts_cannot_swap_emission_inputs(self):
        for field, value in (("packed_sha256",key(70)), ("strength",1.), ("texture_id",key(7)),
                             ("property","_EmissionMap"), ("color_space","Linear")):
            with self.subTest(field=field), patch.dict(self.material["emission"], {field:value}):
                with self.assertRaises(ValueError):
                    qa.preview(self.root, self.row(), self.base, False)
        self.rgb.pop("emission")
        with self.assertRaises(ValueError):
            qa.preview(self.root, self.row(), self.base, False)

    def test_resigned_wrong_color_space_sampling_and_tint_are_rejected(self):
        for target, key_name, value in (
                (self.material, "color_space", "Non-Color"), (self.material, "color_space", "bogus"),
                (self.rgb, "sampling", "nearest"), (self.rgb, "sampling", "bilinear_repeat_linear"),
                (self.material, "tint", [True, 1, 1, 1]), (self.rgb, "tint", [1, True, 1]),
                (self.material, "tint", [1, 1, 1, 0])):
            with self.subTest(field=key_name, value=value), patch.dict(target, {key_name:value}):
                with self.assertRaises(ValueError):
                    qa.preview(self.root, self.row(), self.base, False)
        with patch.dict(self.material, {"tint":[1.01,1.,1.,1.]}), patch.dict(self.rgb, {"tint":[1.01,1.,1.]}):
            with self.assertRaises(ValueError):
                qa.preview(self.root, self.row(), self.base, False)
        with patch.dict(self.material, {"color_space":"Non-Color"}), \
                patch.dict(self.rgb, {"sampling":"bilinear_repeat_linear"}):
            self.assertEqual(qa.preview(self.root, self.row(), self.base, False)[1], 1)

    def test_boolean_or_wrong_type_counters_not_coerced_to_one(self):
        for target, field in ((self.rgb,"uv_centroids"), (self.material,"centroid_samples")):
            with self.subTest(k=field),patch.dict(target,{field:True}):
                with self.assertRaises(ValueError):
                    qa.preview(self.root,self.row(),self.base,False)

    def test_cache_bound_to_every_recipe_and_source_input(self):
        from resume import cache_key
        recipe = dict(build=self.base["build"], blender_version="5.3.1", encoding="PNG",
                      recipe_version="r1", toolchain_sha256=key(10))
        expected = cache_key(self.case, key(90), recipe)
        for k in recipe:
            self.assertNotEqual(expected, cache_key(self.case, key(90), dict(recipe, **{k:"other"})))
        for k in ("source_sha256", "owner_id", "renderer_id", "mesh_id", "dependency_sha256"):
            self.assertNotEqual(expected, cache_key(dict(self.case, **{k:key(123)}), key(90), recipe))
        self.assertNotEqual(expected, cache_key(self.case, key(91), recipe))

    def test_deferred_jobs_are_not_retries_until_actually_attempted(self):
        from resume import Resume
        recipe = dict(build=self.base["build"])
        for attempted, expected in ((False,"miss"),(True,"retry")):
            row = dict(self.case, status="NOT_RUN_BUDGET", attempted=attempted)
            (self.root/"outcome.jsonl").write_bytes(batch.encode(row))
            resume = Resume(self.root,recipe)
            self.assertEqual(resume.restore(self.case,key(90),self.root/"new"),expected)
            self.assertEqual(resume.retrying(self.case),attempted)

    def test_malformed_compressed_cache_does_not_misclassify_as_build_error(self):
        from resume import Resume, cache_key
        recipe = dict(build=self.base["build"], blender_version="5.3.1", encoding="PNG",
                      recipe_version="r1", toolchain_sha256=key(10))
        old = self.leaf / "asset.blend"
        old.write_bytes(b"\x1f\x8b\x08")
        self.sha = qa.fh(old)
        self.proof["sha256"] = self.rgb["blend_sha256"] = self.sha
        row = dict(self.row(), cache_key=cache_key(self.case,key(90),recipe))
        (self.root/"outcome.jsonl").write_bytes(batch.encode(row))
        result = Resume(self.root, recipe).restore(self.case,key(90),self.root/"new")
        self.assertEqual(result, "invalid")
        self.assertFalse((self.root/"new").exists())

    def test_torn_ledger_salvages_only_complete_reverified_entries(self):
        from resume import Resume, cache_key
        recipe = dict(build=self.base["build"], blender_version="5.3.1", encoding="PNG",
                      recipe_version="r1", toolchain_sha256=key(10))
        row = dict(self.row(), cache_key=cache_key(self.case, key(90), recipe))
        ledger = self.root/"outcome.jsonl"
        content = batch.encode(row) + b'{"ordinal":1,"incomp'
        ledger.write_bytes(content)
        old = self.leaf / "asset.blend"
        dest = self.root/"new"
        # Fixture only is not a real .blend. Exercise full metadata QA and omit byte scan.
        verifier = qa.preview
        with patch.object(qa, "preview", lambda p,q,b,scan: verifier(p,q,b,False)):
            state = Resume(self.root, recipe)
            self.assertEqual(state.restore(self.case, key(90), dest), "hit")
            self.assertNotEqual(old.stat().st_ino, dest.stat().st_ino)
            self.assertEqual(dest.read_bytes(), old.read_bytes())
            self.assertEqual(ledger.read_bytes(), content)
            old.write_bytes(b"user edits")
            self.assertEqual(state.restore(self.case, key(90), self.root/"another"), "invalid")
            self.assertEqual(old.read_bytes(), b"user edits")
            self.assertFalse((self.root/"another").exists())
            self.assertEqual(state.restore(self.case, key(91), self.root/"other"), "miss")
            ledger.write_bytes(batch.encode(row) * 2)
            self.assertNotEqual(Resume(self.root,recipe).restore(self.case,key(90),self.root/"bad"), "hit")


if __name__ == "__main__":
    unittest.main()
