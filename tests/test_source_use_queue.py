import csv
import hashlib
import io
import json
import unittest
import zipfile

from gametoblend.source_use_queue import build_queue, COLLISION_ONLY, REVIEW

AUDIT_FIELDS = [
    "original_id",
    "asset",
    "category",
    "reason",
    "attempted",
    "audit_result",
    "collider_mesh_ids",
    "mesh_count",
    "collider_mesh_count",
    "scene_renderer_ref_count",
    "ordinary_prefab_renderer_mesh_count",
    "authored_material_mesh_count",
    "collider_ref_count",
]


def csv_bytes(rows, fields):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


class SourceUseQueueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        mesh = "1" * 24
        collision = dict(
            zip(
                AUDIT_FIELDS,
                [
                    "a" * 24,
                    "Rock",
                    "Nature",
                    "No complete textured prefab",
                    "1",
                    "COLLIDER_LINK_NO_AUTHORED_VISUAL_FOUND",
                    mesh,
                    "1",
                    "1",
                    "0",
                    "0",
                    "0",
                    "1",
                ],
            )
        )
        review = dict(
            collision,
            original_id="b" * 24,
            asset="Tree",
            audit_result="NOT_RECHECKED_EXISTING_HOLD",
        )
        cls.hold = csv_bytes([collision, review], AUDIT_FIELDS[:5])
        roles = {
            **{f"base_{i}": "ordinary" for i in range(16)},
            **{f"scene_{i}": "scene" for i in range(48)},
        }
        canon = {name: hashlib.sha256(name.encode()).hexdigest() for name in roles}
        scan = {
            "coverage": {k: {"role": v, "sha256": canon[k]} for k, v in roles.items()},
            "graph_errors": [],
            "matches": {mesh: {"MeshCollider": [["scene_0", "123", []]]}},
        }
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr(
                "HOLD-SOURCE-USE-AUDIT.csv",
                csv_bytes([collision, review], AUDIT_FIELDS),
            )
            z.writestr("canonical-sha256.json", json.dumps(canon))
            z.writestr("source-use.json", json.dumps(scan))
        cls.audit = out.getvalue()
        cls.audit_sha = hashlib.sha256(cls.audit).hexdigest()

    def test_pinned_fixture_and_exact_queue(self):
        result = build_queue(
            self.hold, self.audit, expected_audit_sha256=self.audit_sha
        )
        self.assertEqual(result["counts"], {"hold": 2, COLLISION_ONLY: 1, REVIEW: 1})
        self.assertEqual(len({r["original_id"] for r in result["rows"]}), 2)
        self.assertTrue(all(r["status"] == "HOLD" for r in result["rows"]))
        self.assertEqual(
            result["current_hold_sha256"], hashlib.sha256(self.hold).hexdigest()
        )
        self.assertEqual(result["rows"][0]["asset"], "Rock")

    def test_explicit_coverage_accepts_a_different_source_scope(self):
        new = io.BytesIO()
        with (
            zipfile.ZipFile(io.BytesIO(self.audit)) as old,
            zipfile.ZipFile(new, "w") as out,
        ):
            scan = json.loads(old.read("source-use.json"))
            keys = {
                "scene_0",
                next(k for k, v in scan["coverage"].items() if v["role"] == "ordinary"),
            }
            scan["coverage"] = {k: v for k, v in scan["coverage"].items() if k in keys}
            out.writestr("source-use.json", json.dumps(scan))
            out.writestr(
                "canonical-sha256.json",
                json.dumps({k: v["sha256"] for k, v in scan["coverage"].items()}),
            )
            out.writestr(
                "HOLD-SOURCE-USE-AUDIT.csv", old.read("HOLD-SOURCE-USE-AUDIT.csv")
            )
        data = new.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        with self.assertRaisesRegex(ValueError, "provenance"):
            build_queue(self.hold, data, expected_audit_sha256=digest)
        result = build_queue(
            self.hold,
            data,
            expected_audit_sha256=digest,
            ordinary_bundles=1,
            streamed_scenes=1,
        )
        self.assertEqual(result["scope"]["ordinary_bundles"], 1)
        self.assertEqual(result["scope"]["streamed_scenes"], 1)
        self.assertTrue(all(r["status"] == "HOLD" for r in result["rows"]))

    def test_reject_wrong_digest(self):
        with self.assertRaisesRegex(ValueError, "digest"):
            build_queue(self.hold, self.audit, expected_audit_sha256="0" * 64)

    def test_duplicate_current_identity_rejected(self):
        hold = self.hold + self.hold.splitlines(keepends=True)[1]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            build_queue(hold, self.audit, expected_audit_sha256=self.audit_sha)

    def test_stale_reason_rejected(self):
        hold = self.hold.replace(
            b"No complete textured prefab", b"Updated complete textured prefab", 1
        )
        with self.assertRaisesRegex(ValueError, "stale"):
            build_queue(hold, self.audit, expected_audit_sha256=self.audit_sha)

    def mutated_audit(self, mutate):
        out = io.BytesIO()
        with (
            zipfile.ZipFile(io.BytesIO(self.audit)) as source,
            zipfile.ZipFile(out, "w") as dest,
        ):
            for name in source.namelist():
                data = source.read(name)
                if name == "HOLD-SOURCE-USE-AUDIT.csv":
                    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
                    rows = list(reader)
                    row = next(
                        r
                        for r in rows
                        if r["audit_result"] == "COLLIDER_LINK_NO_AUTHORED_VISUAL_FOUND"
                    )
                    mutate(row)
                    stream = io.StringIO(newline="")
                    writer = csv.DictWriter(stream, fieldnames=reader.fieldnames)
                    writer.writeheader()
                    writer.writerows(rows)
                    data = stream.getvalue().encode("utf-8-sig")
                elif name == "source-use.json" and hasattr(mutate, "mutate_raw"):
                    raw = json.loads(data)
                    mutate.mutate_raw(raw)
                    data = json.dumps(raw).encode()
                dest.writestr(name, data)
        val = out.getvalue()
        return val, hashlib.sha256(val).hexdigest()

    def test_contradictory_renderer_rejected_even_with_valid_digest(self):
        audit, sha = self.mutated_audit(
            lambda row: row.update(scene_renderer_ref_count="1")
        )
        with self.assertRaisesRegex(ValueError, "contradictory"):
            build_queue(self.hold, audit, expected_audit_sha256=sha)

    def test_partial_mesh_coverage_rejected_even_with_valid_digest(self):
        audit, sha = self.mutated_audit(
            lambda row: row.update(mesh_count=str(int(row["mesh_count"]) + 1))
        )
        with self.assertRaisesRegex(ValueError, "incomplete"):
            build_queue(self.hold, audit, expected_audit_sha256=sha)

    def test_raw_scene_filter_conflicts_even_with_valid_digest(self):
        def select(row):
            select.mesh = row["collider_mesh_ids"].split(";")[0]

        def change(raw):
            coll = next(
                r
                for r in raw["matches"][select.mesh]["MeshCollider"]
                if raw["coverage"][r[0]]["role"] == "scene"
            )
            assert raw["coverage"][coll[0]]["role"] == "scene"
            raw["matches"][select.mesh].setdefault("MeshFilter", []).append(coll)

        select.mutate_raw = change
        audit, sha = self.mutated_audit(select)
        with self.assertRaisesRegex(ValueError, "contradictory"):
            build_queue(self.hold, audit, expected_audit_sha256=sha)
