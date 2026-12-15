import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs

from test_static_proof import key, make_packet

from adapters.blender import batch_census as census


def new_owner(selection, path):
    """A second source owner, not a label-based duplicate."""
    other = copy.deepcopy(selection)
    prev = other["root"]["path_id"]
    old_id, new_id = other["root"]["id"], key(path)
    other["root"].update(id=new_id, path_id=str(path))
    for node in other["objects"]:
        if node["id"] == old_id:
            node.update(id=new_id, path_id=str(path))
        m = node.get("metadata", {})
        if "game_object" in m:
            m["game_object"]["path_id"] = str(path)
        for ptr in m.get("refs", []):
            if ptr.get("relation") == "m_GameObject" and ptr["path_id"] == prev:
                ptr["path_id"] = str(path)
    for edge in other["links"]:
        for side in ("from", "to"):
            if edge[side] == old_id:
                edge[side] = new_id
    return other


def different_material(selection, path):
    """Identical geometry/texture, different exact source material."""
    row = copy.deepcopy(selection)
    shader = next(a for a in row["linked"] if a["type"] == "material")
    old_id, new_id = shader["id"], key(path)
    shader.update(id=new_id, path_id=str(path))
    for node in row["objects"]:
        if node["id"] == old_id:
            node.update(id=new_id, path_id=str(path))
        if node["class_id"] == 23:
            node["metadata"]["materials"][0]["path_id"] = str(path)
    for edge in row["links"]:
        for side in ("from", "to"):
            if edge[side] == old_id:
                edge[side] = new_id
    return row


class BatchCensus(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        _, self.s, _ = make_packet(self.root / "fixture")
        self.status = dict(game="wz2", build="b"*64, verified_sources=1, scenes=1,
                           instances=1, assets=1, counts={"mesh": 1})
        self.asset = next(a for a in self.s["linked"] if a["type"] == "mesh")

    def test_unsupported_shader_retains_real_owner_identity(self):
        rejected = copy.deepcopy(self.s)
        next(a for a in rejected["linked"] if a["type"] == "shader")["sha256"] = "f"*64
        row = census.instance_row(self.status, "test", 0, rejected)
        self.assertEqual(row.get("owner_id"), key(1))
        self.assertIn("shader", row["reason"])

    def test_same_name_keeps_owners_and_a_material_change_splits_object_local_variant(self):
        rows = [self.s, new_owner(self.s, 8), different_material(new_owner(self.s, 9), 10)]
        report, output, _ = self.run_census(rows)
        self.assertEqual(report["instances"]["expected"], 3)
        self.assertEqual(report["instances"]["candidates"], 3)
        self.assertEqual(report["instances"]["unique_object_local_variants"], 2)
        self.assertEqual(report["instances"]["variant_aliases"], 1)
        self.assertEqual([r["owner_id"] for r in output], [key(1), key(8), key(9)])
        self.assertEqual([r["material_id"] for r in output], [key(5), key(5), key(10)])
        self.assertEqual([r["representative_owner_id"] for r in output], [key(1), key(1), key(9)])
        self.assertEqual(report["blender_outputs_verified"], 0)
        self.assertTrue(report["coverage_complete"])
        self.assertFalse(report["ready"])

    def test_page_error_isolates_one_row_and_keeps_other_identities(self):
        report, output, calls = self.run_census([self.s, None, new_owner(self.s, 8)],
                                                failed_offset=1)
        self.assertEqual(calls, [(0, 3), (0, 1), (1, 1), (2, 1)])
        self.assertEqual(report["instances"]["expected"], 3)
        self.assertEqual(report["instances"]["mapped"], 2)
        self.assertEqual(report["instances"]["missing_identity"], 1)
        self.assertEqual([r["owner_id"] for r in output], [key(1), None, key(8)])
        self.assertEqual(output[1]["status"], "HOLD")
        self.assertEqual(output[1]["reason"], "instance page unavailable")
        self.assertFalse(report["coverage_complete"])

    def test_repeated_identical_owner_id_fails_coverage_and_is_not_a_variant_alias(self):
        report, output, _ = self.run_census([self.s, self.s])
        self.assertEqual(report["instances"]["duplicates"], 1)
        self.assertEqual(report["instances"]["variant_aliases"], 0)
        self.assertEqual(output[1]["reason"], "duplicate owner identity")
        self.assertFalse(report["coverage_complete"])

    def test_asset_identity_checks_unsigned_media_id_and_signed_pointer(self):
        row = copy.deepcopy(self.asset)
        row.update(type="audio", media_id=4294967295)
        identity = dict(game_id="wz2", build_id="b"*64, source_sha256="a"*64,
                        serialized_file="test", path_id=-9007199254740993)
        row["id"] = hashlib.sha256(json.dumps([identity, 4294967295],
                                                  separators=(",", ":")).encode()).hexdigest()
        self.assertEqual(census.asset_row(self.status, 0, row)["id"], row["id"])
        row["path_id"] = "-9007199254740992"
        with self.assertRaisesRegex(ValueError, "stable asset identity"):
            census.asset_row(self.status, 0, row)

    def test_routed_metadata_reproducible_byte_for_byte(self):
        rows = [self.s, new_owner(self.s, 8)]
        result1, records1, _ = self.run_census(rows)
        result2, records2, _ = self.run_census(rows)
        self.assertEqual(result1, result2)
        self.assertEqual(records1, records2)

    def run_census(self, rows, failed_offset=None):
        status = dict(self.status, instances=len(rows))
        calls = []

        def get(endpoint, query=""):
            params = parse_qs(query)
            a = int(params.get("offset", ["0"])[0])
            n = int(params.get("limit", ["1"])[0])
            if endpoint == "/v1/status":
                return status
            if endpoint == "/v1/scenes":
                return [dict(name="test", instances=len(rows))]
            if endpoint == "/v1/assets":
                return dict(offset=a, total=1, items=[self.asset])
            self.assertEqual(endpoint, "/v1/instances")
            self.assertEqual(params["scene"], ["test"])
            calls.append((a, n))
            if failed_offset is not None and a <= failed_offset < a+n:
                raise census.PageUnavailable()
            return dict(offset=a, total=len(rows), evidence="SERIALIZED_SCENE", items=rows[a:a+n])

        with tempfile.TemporaryDirectory(dir=self.root) as work:
            out = Path(work)
            report = census.run(get, out)
            records = [json.loads(r) for r in (out/"instances.jsonl").read_text().splitlines()]
            self.assertEqual(json.loads((out/"summary.json").read_text()), report)
        return report, records, calls


if __name__ == "__main__":
    unittest.main()
