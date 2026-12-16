"""Cross-evidence for the V2 PREVIEW bridge; synthetic fixtures contain no game payload."""

import copy
import hashlib
import json
import os
import unittest
from pathlib import Path

from game_direct_api import rig_complete as rc
from game_direct_api.library_blender import catalog
from tests.test_rig_complete import ref


def sample():
    """One surface, one local action, repeated PPtr and a held controller entry."""
    owner = ref(1, 1)
    root = ref(2, 4)
    renderer = ref(3, 137)
    mesh = ref(4, 43)
    material = ref(5, 21)
    image = ref(6, 28)
    clip = ref(7, 74)
    held = ref(8, 74)
    rid, cid, tid, mid = renderer["id"], clip["id"], image["id"], material["id"]
    table = [cid, held["id"], cid]
    take = {
        "source": clip,
        "name": "Test",
        "times": [0, 1 / 60, 1 / 30],
        "stop": 1 / 30,
        "sample_rate": 30,
        "controller_positions": [0, 2],
        "loop_time": False,
        "opaque_count": 0,
        "streamed": [],
        "dense": {"curves": 0},
        "bindings": [{"width": 3, "attribute": 1, "offset": 0, "node": root["id"]}],
        "constants": [0.0, 1.0, 2.0],
    }
    profile = "actor-" + rid[:24]
    row = {
        "profile": profile,
        "scene": False,
        "root": owner,
        "placement_root": root,
        "renderer_owner": owner,
        "renderer": renderer,
        "animator": ref(9, 95),
        "avatar": ref(10, 90),
        "controller": {"source": ref(11, 91), "override": None, "originals": table},
        "clip": take,
        "additional_clips": [],
        "clip_ids": table,
        "held_clips": [{"clip_id": held["id"], "positions": [1], "reason": "unsupported"}],
        "joint_ids": [root["id"]],
        "nodes": [{"id": root["id"], "owner_id": owner["id"], "parent_id": None, "name": "Test"}],
        "ancestors": {"parents": []},
        "animator_transform_id": root["id"],
        "apply_root_motion": False,
        "skin": {
            "vertex_records": [0, 1, 2],
            "inverse_binds_sha256": "b" * 64,
            "vertex_records_sha256": "c" * 64,
        },
        "morphs": {"channels": []},
        "surfaces": [
            {
                "renderer": renderer,
                "mesh": mesh,
                "material_id": mid,
                "transform_id": root["id"],
                "owner_id": owner["id"],
                "positions": [0, 1, 2],
            }
        ],
        "materials": {
            mid: {
                "source": material,
                "shader": ref(12, 48),
                "palette": None,
                "bindings": {"_MainTex": {"active": True, "uv": 0, "texture_id": tid}},
            }
        },
        "images": {
            tid: {
                "source": image,
                "payload_sha256": "d" * 64,
                "output_sha256": "e" * 64,
                "source_rgba_sha256": "f" * 64,
                "format": 10,
                "color_space": "sRGB",
                "orientation": "identity",
            }
        },
    }
    player = {
        "renderer_id": rid,
        "clip_id": cid,
        "joints": 1,
        "records": 3,
        "vertices": 3,
        "scalars": 9,
        "source_apply_root_motion": False,
        "takes": [
            {
                "clip_id": cid,
                "points": 3,
                "scalars": 9,
                "binding_sha256": rc.v2.digest(take["bindings"]),
            }
        ],
        "hierarchy_sha256": rc.v2.digest(row["nodes"]),
        "joint_order_sha256": rc.v2.digest(row["joint_ids"]),
        "morph_sha256": rc.v2.digest(row["morphs"]),
        "inverse_binds_sha256": "b" * 64,
        "vertex_records_sha256": "c" * 64,
    }
    assets = [
        {
            "source_clip": cid,
            "name": "Test",
            "tags": ["Animations", "PREVIEW"],
            "catalog_id": catalog("Animations"),
            "fps": 30,
            "start_frame": 1,
            "end_frame": 2,
            "stop": 1 / 30,
        }
    ]
    graph = {
        "renderer_id": rid,
        "material_id": mid,
        "mesh_id": mesh["id"],
        "triangles": 1,
        "cull": "Back",
        "kind": "wrapped",
        "main_texture_id": tid,
        "main_png_sha256": "e" * 64,
        "main_pixel_sha256": "f" * 64,
        "cycles_backface_linked": True,
        "tint_property": "_TintColorHack",
        "tint_rgb": [1, 1, 1],
    }
    subject = {
        "source_take": cid,
        "authored_keys": 3,
        "scalar_checks": 9,
        "source_points": 3,
        "root_samples": 3,
        "checked_vertices": 9,
        "morph_samples": 0,
        "root_motion_replayed": False,
        "max_root": 0.0,
        "max_world": 0.0,
        "max_channel": 0.0,
        "max_pose": 0.0,
        "max_local": 0.0,
    }
    proof = {
        **subject,
        "takes": [subject],
        "action_assets": assets,
        "joints": 1,
        "morphs": 0,
        "packed": 1,
        "rest_error": 0.0,
        "edit_errors": [0.0, 0.0],
        "center_offset": [0.0, 0.0, 0.0],
        "material_proof": [graph],
        "normal_proof": [{"renderer_id": rid, "max_error": 0.0, "corners": 3}],
    }
    raw = hashlib.sha256(json.dumps(row, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    doc = {
        "schema": "gdatb.receipt.v1",
        "status": "PREVIEW",
        "runtime_verified": False,
        "reason": "synthetic",
        "game_id": rc.GAME,
        "build_id": rc.BUILD,
        "blender": "5.3.1",
        "owner_id": owner["id"],
        "renderer_id": rid,
        "file": profile + ".blend",
        "collection": "Test | " + rid[:12],
        "asset_tags": ["Characters", "PREVIEW"],
        "asset_browser_discovered": True,
        "path_evidence": {"linux": 0, "desktop": 0, "file_uri": 0},
        "catalog_id": catalog("Characters"),
        "recipe_version": "rig-local-2",
        "profile": profile,
        "sha256": "1" * 64,
        "dependency_sha256": raw,
        "source_take": cid,
        "action_assets": assets,
        "dependencies": {"material": [mid], "mesh": [mesh["id"]], "texture": [tid]},
        "source_max_rgba_delta": {tid: [0, 0, 0, 0]},
        "checks": {"reopen": proof, "append": dict(proof, removed_source_before_playback=True)},
    }
    swatches = {
        "profile": profile,
        "sha256": doc["sha256"],
        "surfaces": [
            {
                "renderer": rid,
                "material": mid,
                "base": 1,
                "base_error": 0.0,
                "chromatic": 0,
                "backface_culled": True,
            }
        ],
    }
    result = rc._enrich(doc, row, player, swatches)
    # Roundtrip to avoid Python aliasing between proofs.
    return rc.loads(json.dumps(result))


def changed(doc, path, value):
    result = copy.deepcopy(doc)
    node = result
    for key in path[:-1]:
        node = node[key]
    if node[path[-1]] == value:
        raise AssertionError("mutation had no effect")
    node[path[-1]] = value
    exchange = result["exchange"]
    exchange["receipt"]["job_sha256"] = rc.v2.digest(exchange["job"])
    exchange["receipt"]["evidence"] = rc._evidence(result)
    return result


class ReceiptTests(unittest.TestCase):
    def assert_mutations_rejected(self, doc):
        j = ("exchange", "job")
        variants = [
            (("file",), "wrong.blend"),
            (("asset_browser_discovered",), False),
            (("collection",), "Wrong collection"),
            (("asset_tags",), ["READY"]),
            (("path_evidence",), {"linux": 1, "desktop": 0, "file_uri": 0}),
            (("source_max_rgba_delta", doc["direct_ids"]["texture"][0], 0), -1),
            (("checks", "append", "takes", 0, "checked_vertices"), 1),
            (("checks", "append", "takes", 0, "max_local"), 0.01),
            (("checks", "append", "takes", 0, "morph_samples"), -1),
            (("checks", "append", "takes", 0, "max_world"), 0.000021),
            (("checks", "reopen", "takes", 0, "authored_keys"), 0),
            (("checks", "append", "normal_proof", 0, "max_error"), 0.00021),
            (("checks", "reopen", "normal_proof", 0, "corners"), 2),
            (("checks", "append", "removed_source_before_playback"), False),
            (("swatches", "surfaces", 0, "backface_culled"), False),
            (("player", "takes", 0, "points"), 0),
            (("direct_ids", "clip", 0), "1" * 64),
            (("placement", "root", "id"), "f" * 64),
            (("placement", "center_offset", 1), -10101.0),
            (("action_assets", 0, "name"), "other"),
            (j + ("joints",), 0),
            (j + ("records",), 0),
            (j + ("takes", 0, "times", 1), 0.031),
            (j + ("takes", 0, "positions"), [654321]),
            (j + ("takes", 0, "binding_sha256"), "4" * 64),
            (j + ("profile",), "other"),
            (j + ("portable_actions",), {}),
            (j + ("portable_actions", "schema"), "unversioned"),
            (j + ("portable_actions", "takes", 0, "source_clip"), "4" * 64),
            (j + ("portable_actions", "takes", 0, "slots"), 0),
            (j + ("portable_actions", "takes", 0, "channels"), 1),
            (j + ("portable_actions", "takes", 0, "sparse_sha256"), "4" * 64),
            (j + ("portable_actions", "takes", 0, "layout_sha256"), "4" * 64),
            (j + ("portable_actions", "takes", 0, "controls_sha256"), "4" * 64),
            (j + ("source_apply_root_motion",), not doc["exchange"]["job"]["source_apply_root_motion"]),
            (j + ("root_motion_replayed",), True),
        ]
        variants.extend(
            (j + (field + "_sha256",), "4" * 64)
            for field in ("hierarchy", "joint_order", "inverse_binds", "vertex_records", "morph")
        )
        for index, sample in enumerate(doc["swatches"]["surfaces"]):
            color = ("swatches", "surfaces", index)
            variants.append((color + ("chromatic",), sample["base"] + 1))
            if "emission" in sample:
                variants.append((color + ("nonzero_emission",), -1))
                variants.append((color + ("emission_control",), 0.0))
            if "raster_error" in sample:
                variants.append((color + ("raster_error",), 1.1e-5))
                variants.append((color + ("raster_uv_absolute_error",), -1))
                variants.append((color + ("fixed_coordinate_controls",), [0, 0]))
                if sample["fixed_coordinate_controls"]:
                    variants.append((color + ("fixed_coordinate_controls",), []))
        for path, value in variants:
            with self.subTest(path=path), self.assertRaises(ValueError):
                rc.validate_report(changed(doc, path, value))

    def test_versioned_action_proof_is_mandatory(self):
        doc = sample()
        job = doc["exchange"]["job"]
        self.assertEqual(job.get("portable_actions", {}).get("schema"), "gdatb.rig-action-layout.v1")
        proof = job.pop("portable_actions")
        self.assertEqual(proof["takes"][0]["slots"], 1)
        self.assertEqual(proof["takes"][0]["channels"], 3)
        self.assertEqual(proof["takes"][0]["sparse_sha256"], rc.v2.digest({}))
        doc["exchange"]["receipt"]["job_sha256"] = rc.v2.digest(job)
        with self.assertRaises(ValueError):
            rc.validate_report(doc)

    def test_rehashed_failures_rejected(self):
        doc = sample()
        self.assertIs(rc.validate_report(doc), doc)
        self.assert_mutations_rejected(doc)
        with self.assertRaises(ValueError):
            rc.validate_report(changed(doc, ("exchange", "job", "original_table", 0), "f" * 64))
        with self.assertRaises(ValueError):
            rc.validate_report(changed(doc, ("exchange", "job", "held_clips"), []))

    @unittest.skipUnless(
        os.environ.get("GDATB_TEST_RIG_V2"), "set GDATB_TEST_RIG_V2 to the private fresh V2 report"
    )
    def test_real_receipts_and_rehashed_failures(self):
        docs = rc.loads(Path(os.environ["GDATB_TEST_RIG_V2"]).read_bytes())
        self.assertGreaterEqual(len(docs), 4)
        for doc in docs:
            with self.subTest(profile=doc["profile"]):
                self.assertIs(rc.validate_report(doc), doc)
                self.assert_mutations_rejected(doc)
