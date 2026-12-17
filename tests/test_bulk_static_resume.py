import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from adapters.blender import bulk_static as bulk


class BulkResumeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.out = self.root / "out"
        self.jobs, self.review = self.root / "jobs", self.root / "review"
        self.rows = [dict(variant_id=f"{i:064x}", owner_id="b"*64, renderer_id="c"*64,
                          mesh_id="d"*64, material_id="e"*64, texture_id="f"*64,
                          source_sha256="1"*64, build_id="a"*64)
                     for i in range(1, 3)]
        self.jobs.write_text("".join(json.dumps(row) + "\n" for row in self.rows))
        self.review.write_text(json.dumps({"rows": [
            {"key": row["variant_id"], **{k: row[k] for k in bulk.SCOPE_FIELDS}} for row in self.rows
        ]}))
        self.calls = []
        self.abandon_second = False
        self.seq = 0

        class Worker:
            def select(worker, row):
                self.seq += 1
                stage = worker.packets / f"{self.seq:06d}"
                stage.mkdir()
                return self.seq, {"status": "STATIC_INPUT"}, False

        def worker_factory(binary, source, packets, log, build):
            from contextlib import nullcontext
            worker = Worker()
            worker.packets = packets
            return nullcontext(worker)

        def checked(packet):
            row = self.rows[0]
            return {"manifest": {}, "authored": {"slots": [{"material_id": row["material_id"]}]},
                    "selection": {"root": {"source_sha256": row["source_sha256"]}}}

        def export(blender, packet, reply, owner, renderer, output, final, **opts):
            self.calls.append(packet.name)
            if self.abandon_second and len(self.calls) == 2:
                raise KeyboardInterrupt()
            output.mkdir()
            file = output / "asset.blend"
            file.write_bytes(b"verified fixture blend")
            sha = bulk.digest(file)
            (output / "receipt.json").write_text(json.dumps({
                "schema": "gdatb.static.receipt.v1", "status": "STATIC_PREVIEW",
                "ready": False, "runtime_verified": False, "build": self.rows[0]["build_id"],
                "owner_id": owner, "renderer_id": renderer, "mesh_id": self.rows[0]["mesh_id"],
                "sha256": sha, "manifest_sha256": "2" * 64,
                "checks": ["scripts_off_reopen", "fresh_object_append"],
                "swatch": {"blend_sha256": sha},
            }))
            return {"sha256": sha}

        for name, replacement in (("native_worker", worker_factory), ("check_packet", checked), ("export_packet", export)):
            p = patch.object(bulk, name, replacement)
            p.start()
            self.addCleanup(p.stop)

    def execute(self, *, resume=False):
        return bulk.run("native", "blender", self.source, self.jobs, self.review, self.out,
                        workers=1, min_free_mib=64, resume=resume)

    def test_interrupted_run_keeps_first_exact_output_and_processes_second(self):
        self.abandon_second = True
        with self.assertRaises(KeyboardInterrupt):
            self.execute()
        path = self.out / self.rows[0]["variant_id"] / "asset.blend"
        before = (path.read_bytes(), path.stat().st_mtime_ns)
        self.assertFalse((self.out / "results.jsonl").exists())
        self.abandon_second = False
        answer = self.execute(resume=True)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), before)
        self.assertEqual(answer["counts"], {"PREVIEW": 2})
        rows = [json.loads(line) for line in (self.out / "results.jsonl").read_text().splitlines()]
        self.assertEqual([r["variant_id"] for r in rows], [r["variant_id"] for r in self.rows])
        self.assertTrue(rows[0]["reused"])
        self.assertFalse(rows[1].get("reused", False))

    def test_completed_resume_does_not_invoke_worker(self):
        self.execute()
        with patch.object(bulk, "native_worker", side_effect=AssertionError("unnecessary native startup")):
            self.assertEqual(self.execute(resume=True)["counts"], {"PREVIEW": 2})
        self.assertEqual(len(self.calls), 2)

    def test_resume_rejects_changed_review(self):
        self.execute()
        self.review.write_text(self.review.read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "resume plan"):
            self.execute(resume=True)
        self.assertEqual(len(self.calls), 2)

    def test_resume_rejects_changed_published_blend(self):
        self.execute()
        path = self.out / self.rows[0]["variant_id"] / "asset.blend"
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "published artifact"):
            self.execute(resume=True)
        self.assertEqual(len(self.calls), 2)

    def test_resume_rejects_unrelated_directory_entries(self):
        self.execute()
        (self.out / "unrelated").mkdir()
        with self.assertRaisesRegex(ValueError, "unexpected resume output"):
            self.execute(resume=True)
        self.assertEqual(len(self.calls), 2)


    def test_resume_rejects_legacy_orphan_without_atomic_seal(self):
        self.execute()
        (self.out / self.rows[0]["variant_id"] / "checkpoint.json").unlink()
        with self.assertRaisesRegex(ValueError, "unsealed published artifact"):
            self.execute(resume=True)
        self.assertEqual(len(self.calls), 2)

    def test_resume_plan_pins_exact_whole_ledger(self):
        self.execute()
        original = self.jobs.read_text()
        self.jobs.write_text(original + "\n")
        with self.assertRaisesRegex(ValueError, "resume plan"):
            self.execute(resume=True)
        self.assertEqual(len(self.calls), 2)

    def test_freespace_deferral_can_complete_same_run(self):
        with patch.object(bulk.shutil, "disk_usage", return_value=SimpleNamespace(free=0)):
            self.assertEqual(self.execute()["counts"], {"DEFERRED_STORAGE": 2})
        self.assertEqual(self.calls, [])
        self.assertEqual(self.execute(resume=True)["counts"], {"PREVIEW": 2})
        self.assertEqual(len(self.calls), 2)
