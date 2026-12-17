import json
from pathlib import Path
import tempfile
import unittest

from adapters.blender import bulk_static


class BulkStaticTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.jobs = self.root / "jobs.jsonl"
        self.scope = self.root / "review.json"
        self.out = self.root / "output"
        self.build = "a" * 64
        self.rows = [dict(variant_id=f"{i:064x}", owner_id="b"*64, renderer_id="c"*64,
                          mesh_id="d"*64, material_id="e"*64, texture_id="f"*64,
                          source_sha256="1"*64, build_id=self.build)
                     for i in range(1, 37)]
        self.jobs.write_text("".join(json.dumps(r) + "\n" for r in self.rows))
        approved = [{"key": r["variant_id"], **{k: r[k] for k in bulk_static.SCOPE_FIELDS}}
                    for r in self.rows[1:]]
        self.scope.write_text(json.dumps({"rows": approved}))

    def test_full_list_keeps_processing_after_scope_and_native_hold(self):
        seen = []
        def process(row):
            seen.append(row["variant_id"])
            if row["variant_id"] == self.rows[8]["variant_id"]:
                return {"status": "HOLD", "reason": "missing dependency"}
            return {"status": "PREVIEW"}
        rows, approved, _ = bulk_static.inputs(self.jobs, self.scope)
        results = list(bulk_static.dispatch(rows, approved, process, lambda: True))
        self.assertEqual(len(results), 36)
        self.assertEqual(len(seen), 35)
        self.assertEqual(results[0]["status"], "HOLD_SCOPE")
        self.assertEqual(results[8]["status"], "HOLD")
        self.assertEqual(results[-1]["status"], "PREVIEW")

    def test_disk_pressure_defers_without_calling_backend(self):
        rows, approved, _ = bulk_static.inputs(self.jobs, self.scope)
        results = list(bulk_static.dispatch(rows, approved,
                       lambda _: self.fail("no backend call allowed"), lambda: False))
        self.assertEqual(len(results), 36)
        self.assertEqual({r["status"] for r in results}, {"HOLD_SCOPE", "DEFERRED_STORAGE"})

    def test_wrong_review_binding_fails_before_processing(self):
        obj = json.loads(self.scope.read_text())
        obj["rows"][0]["mesh_id"] = "0" * 64
        self.scope.write_text(json.dumps(obj))
        with self.assertRaisesRegex(ValueError, "source binding"):
            bulk_static.inputs(self.jobs, self.scope)

    def test_duplicate_jobs_fails_before_processing(self):
        with self.jobs.open("a") as f:
            f.write(json.dumps(self.rows[0]) + "\n")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            bulk_static.inputs(self.jobs, self.scope)


    def test_typed_single_slot_requires_exact_image_roles(self):
        row = dict(self.rows[0], emission_texture_id="2"*64, ao_texture_id="3"*64)
        slot = {k: row[k] for k in ("texture_id", "emission_texture_id", "ao_texture_id")}
        doc = dict(material_ids=[row["material_id"]], slots=[slot])
        bulk_static.verify_single_slot(doc, row)
        slot["ao_texture_id"] = "0"*64
        with self.assertRaisesRegex(ValueError, "typed single-slot"):
            bulk_static.verify_single_slot(doc, row)
