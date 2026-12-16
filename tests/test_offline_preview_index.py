import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from game_direct_api import offline_preview_index as index


def h(n):
    return f"{n:064x}"


IMAGE = {h(10): h(11)}


def row(kind, n, *, packed=None, **kwargs):
    return dict(kind=kind, key=h(n), sha256=h(n + 100), size_bytes=50,
                status="PREVIEW", packed=IMAGE if packed is None else packed, **kwargs)


def placements(*nums):
    return [dict(renderer_id=h(n), owner_id=h(n+1), mesh_id=h(n+2),
                 material_ids=[h(n+3)]) for n in nums]


def check(artifact):
    return dict(schema="gdatb.preview-readback.v1", status="PASS",
                kind=artifact["kind"], key=artifact["key"], sha256=artifact["sha256"],
                packed=artifact["packed"], reopen=True, append=True,
                geometry_sha256=h(80), source_receipt_sha256=h(81),
                blender="5.3.1",build="6dba84d904e6")


class TestOfflinePreviewIndex(unittest.TestCase):
    def input(self, source, artifact, previous=None):
        return dict(**artifact, observed=check(artifact), source_receipt_sha256=h(81),
                    lane=source, **({"previous_sha256":previous} if previous else {}))

    def test_additive_counts_and_immutable_input(self):
        base = [row("object", 1), row("actor", 2)]
        extra = self.input("static", row("object", 3))
        before = json.dumps((base, extra))
        result = index.combine(base, [extra], IMAGE)
        self.assertEqual(result["totals"]["current_files"], 3)
        self.assertEqual(result["totals"]["verified_artifact_versions"], 3)
        self.assertEqual(result["totals"]["new_distinct_assets"], 1)
        self.assertEqual(result["totals"]["represented_texture_ids"], 1)
        self.assertEqual(result["status"], "PREVIEW")
        self.assertEqual(result["ready"], 0)
        self.assertFalse(result["complete"])
        self.assertEqual(json.dumps((base, extra)), before)

    def test_animated_object_is_not_counted_as_an_actor_or_static_object(self):
        moving = self.input("motion", row("animated_prop",3,clip_id=h(30),renderer_id=h(3)))
        result = index.combine([row("object",1),row("actor",2)], [moving], IMAGE)
        self.assertEqual(result["totals"]["kinds"], {"actor":1,"animated_prop":1,"object":1})
        self.assertEqual([r["clip_id"] for r in result["rows"] if r["kind"]=="animated_prop"],[h(30)])
        with self.assertRaises(ValueError):
            index.combine([row("actor",2)], [moving | {"lane":"rig"}], IMAGE)

    def test_excludes_replays_cross_kind_duplicate_hash_and_wrong_lane(self):
        base = [row("object", 1)]
        cases = [
            self.input("static", row("object", 1)),
            self.input("static", row("object", 3) | {"sha256":h(101)}),
            self.input("rig", row("object", 3)),
        ]
        for item in cases:
            with self.subTest(item=item):
                with self.assertRaises(ValueError):
                    index.combine(base, [item], IMAGE)

    def test_requires_all_attached_blender_checks_and_canonical_bytes(self):
        base = [row("object", 1)]
        extra = self.input("static", row("object", 3))
        for patch in ({"append":False}, {"reopen":False}, {"sha256":h(9)}, {"build":"unknown"},
                      {"source_receipt_sha256":h(82)}, {"packed":{h(10):h(82)}}):
            with self.subTest(patch=patch):
                with self.assertRaises(ValueError):
                    index.combine(base, [extra | {"observed":extra["observed"] | patch}], IMAGE)
        bad = self.input("static", row("object", 3, packed={h(10):h(82)}))
        with self.assertRaises(ValueError):
            index.combine(base, [bad], IMAGE)

    def test_map_requires_same_denominator_prior_sha_and_exact_placement_superset(self):
        old = row("map", 1, placements=placements(20), placed=1, scene_total=5)
        new = row("map", 1, placements=placements(20, 30), placed=2, scene_total=5) | {"sha256":h(201)}
        result = index.combine([old], [self.input("scene", new, old["sha256"])], IMAGE)
        self.assertEqual(result["totals"]["current_files"], 1)
        self.assertEqual(result["totals"]["verified_artifact_versions"], 2)
        self.assertEqual(result["totals"]["new_distinct_assets"], 0)
        self.assertEqual(result["map_history"][0]["previous_sha256"], old["sha256"])
        self.assertEqual(result["rows"][0]["placed"], 2)
        for broken in (new | {"scene_total":6}, new | {"placements":placements(40, 30)},
                       new | {"placements":placements(20, 20)}, new | {"status":"READY"}):
            with self.subTest(broken=broken):
                with self.assertRaises(ValueError):
                    index.combine([old], [self.input("scene", broken, old["sha256"])], IMAGE)
        with self.assertRaises(ValueError):
            index.combine([old], [self.input("scene", new,h(9))], IMAGE)

    def test_checkpoint_preserves_history_and_rejects_disappearing_or_replayed_version(self):
        old = row("map", 1, placements=placements(20), placed=1, scene_total=5)
        new = row("map", 1, placements=placements(20, 30), placed=2, scene_total=5) | {"sha256":h(201)}
        later = row("map", 1, placements=placements(20, 30, 40), placed=3, scene_total=5) | {"sha256":h(202)}
        checkpoint = index.combine([old], [self.input("scene",new,old["sha256"])], IMAGE)
        result = index.combine(checkpoint["rows"], [self.input("scene",later,new["sha256"])], IMAGE,
                               history=checkpoint["map_history"], baseline_count=1)
        self.assertEqual(result["totals"]["verified_artifact_versions"], 3)
        self.assertEqual(len(result["map_history"]), 2)
        self.assertEqual(result["map_history"][0]["successor_sha256"], new["sha256"])
        with self.assertRaises(ValueError):
            index.combine(checkpoint["rows"], [self.input("static",row("object", 1))], IMAGE,
                          history=checkpoint["map_history"], baseline_count=1)
        with self.assertRaises(ValueError):
            index.combine(checkpoint["rows"], [], IMAGE, baseline_count=1,
                          history=[checkpoint["map_history"][0] | {"successor_sha256":h(999)}])

    def test_normalizes_rig_packed_output_and_requires_both_exact_witnesses(self):
        descriptor = {"output_sha256":h(11),"source_rgba_sha256":h(12),"color_space":"sRGB"}
        images = {h(10):descriptor}
        binding = {"main_texture_id":h(10),"main_png_sha256":h(11),"main_pixel_sha256":h(12)}
        check = {"packed":1,"material_proof":[binding]}
        doc = {"exchange":{"job":{"images":images}}, "checks":{"reopen":check,"append":check}}
        self.assertEqual(index.actor_packed(doc),IMAGE)
        doc["checks"]["append"] = check | {"material_proof":[binding | {"main_png_sha256":h(99)}]}
        with self.assertRaises(ValueError):
            index.actor_packed(doc)

    def test_checkpoint_is_exclusive_and_does_not_cross_persistent_reserve(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "index.json"
            with patch.object(index.shutil,"disk_usage",return_value=SimpleNamespace(free=420 << 20)):
                with self.assertRaises(ValueError):index.write_index(path,{"ready":0})
                self.assertFalse(path.exists())
            with patch.object(index.shutil,"disk_usage",return_value=SimpleNamespace(free=450 << 20)):
                index.write_index(path,{"ready":0})
                with self.assertRaises(FileExistsError):index.write_index(path,{"ready":1})
                self.assertEqual(json.loads(path.read_bytes()),{"ready":0})
                self.assertEqual(list(path.parent.iterdir()),[path])

    def test_file_hash_is_recomputed_and_path_stays_out_of_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = root / "test.blend"
            b = b"plain fixture bytes"
            f.write_bytes(b)
            sha = hashlib.sha256(b).hexdigest()
            self.assertEqual(index.file_record(root, f.name, sha, len(b)), f)
            with self.assertRaises(ValueError):
                index.file_record(root, f.name, sha, len(b)+1)
            with self.assertRaises(ValueError):
                index.file_record(root, f.name, h(9), len(b))
        item = self.input("static", row("object", 3)) | {"asset":"/private/do/not/echo"}
        result = index.combine([row("object", 1)], [item], IMAGE)
        self.assertNotIn("/private/",json.dumps(result))


if __name__ == "__main__":
    unittest.main()
