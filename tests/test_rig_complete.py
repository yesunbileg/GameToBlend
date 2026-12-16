"""Synthetic regressions for V2 source-only clip routing; never counted as exports."""

import copy
import json
import struct
import unittest
import zlib
from types import SimpleNamespace as Box

from adapters.blender import rig_contract as contract
from game_direct_api import rig_complete as complete
from game_direct_api.dots import asset_id


def ref(pid, cls, **values):
    item = dict(
        member="CAB-synthetic",
        path_id=str(pid),
        class_id=cls,
        source_sha256="a" * 64,
        sha256="b" * 64,
        ready=False,
        reason="synthetic",
        **values,
    )
    item["id"] = asset_id(dict(item, game_id=complete.GAME, build_id=complete.BUILD))
    return item


def discovery():
    clips = [
        ref(
            i,
            74,
            name="same name",
            local_layout="local_layout",
            typed_clip_occurrences=count,
            typed_clip_occurrences_via_avatar=count,
            matching_animators=int(count > 0),
        )
        for i, count in ((-32, 0), (21, 2))
    ]
    a, b = [x["id"] for x in clips]
    base = ref(1, 91, clip_ids=[a, a])
    base["base_id"] = base["id"]
    override = ref(2, 221, base_id=base["id"], original_ids=[a, a], clip_ids=[b, b])
    avatar = ref(3, 90)
    animator = ref(4, 95, avatar_id=avatar["id"], controller_id=override["id"], matched_local_clips=1)
    avatar["animator_ids"] = [animator["id"]]
    candidate = {
        "avatar_id": avatar["id"],
        "controller_id": override["id"],
        "animator_id": animator["id"],
        "clip_id": b,
        "root_id": "c" * 64,
        "target_count": 1,
        "positions": [0, 1],
        "reason": "synthetic",
    }
    return {
        "schema": "gdatb.rig-census.v2",
        "game_id": complete.GAME,
        "build_id": complete.BUILD,
        "runtime_verified": False,
        "animators": [animator],
        "controllers": [base, override],
        "avatars": [avatar],
        "clips": clips,
        "candidates": [candidate],
    }


class DiscoveryTests(unittest.TestCase):
    def test_count_repeated_controller_occurrences_separately(self):
        d = discovery()
        counts = complete.validate_discovery(d)
        self.assertEqual(counts["effective_clip_occurrences"], 2)
        self.assertEqual(counts["effective_unique_clips"], 1)
        self.assertEqual(counts["bound_local_assignments"], 1)
        self.assertNotEqual(d["clips"][0]["id"], d["clips"][1]["id"])

    def test_reject_changed_binding_override_or_back_reference(self):
        bad = discovery()
        original = bad["clips"][0]["id"]
        for k, v in (
            (("candidates", 0, "clip_id"), original),
            (("candidates", 0, "positions"), [1]),
            (("controllers", 1, "clip_ids", 0), original),
            (("controllers", 1, "base_id"), bad["controllers"][1]["id"]),
            (("avatars", 0, "animator_ids"), []),
            (("clips", 1, "typed_clip_occurrences"), 1),
            (("clips", 1, "path_id"), "-32"),
            (("animators", 0, "matched_local_clips"), 2),
            (("candidates",), []),
            (("candidates",), bad["candidates"] * 2),
        ):
            with self.subTest(key=k):
                d = copy.deepcopy(bad)
                node = d
                for x in k[:-1]:
                    node = node[x]
                node[k[-1]] = v
                with self.assertRaises(ValueError):
                    complete.validate_discovery(d)

    def test_expand_only_uniquely_linked_visible_skin(self):
        d = discovery()
        c = d["candidates"][0]
        rid = "1" * 64
        c.update(reason="surface_and_blender_proof_required", skins=[{"renderer_id": rid, "joints": 2}])
        with self.assertRaises(ValueError):
            complete.planned_profiles(d)
        d["animators"][0]["visual_scope"] = {
            "reason": "direct_visible_surface_match",
            "renderer_id": rid,
        }
        self.assertEqual(complete.planned_profiles(d)["actor-" + rid[:24]], rid)
        c["skins"] *= 2
        with self.assertRaises(ValueError):
            complete.planned_profiles(d)

    def test_all_held_and_selected_table_occurrences(self):
        row = {
            "clip_ids": ["b", "a", "a", "c", "b"],
            "clip": {"source": {"id": "a"}, "controller_positions": [1, 2]},
            "additional_clips": [{"source": {"id": "b"}, "controller_positions": [0, 4]}],
            "held_clips": [{"clip_id": "c", "positions": [3], "reason": "unsupported"}],
        }
        contract.validate_take_set(row)
        for changed in (
            {"held_clips": []},
            {"additional_clips": [row["clip"]]},
            {"clip_ids": ["a", "a", "b", "c", "b"]},
            {"clip_ids": ["b", "a", "a", "c", "a"]},
        ):
            with self.assertRaises(ValueError):
                contract.validate_take_set(dict(row, **changed))


class PlaybackTests(unittest.TestCase):
    def test_binding_requires_unique_path_crc_and_exact_target(self):
        nodes = {"a": {"id": "a", "path": "actor"}, "j": {"id": "j", "path": "actor/leg"}}
        clip = {
            "sample_rate": 30,
            "loop_replayed": False,
            "opaque_count": 0,
            "source": {"class_id": 74},
            "start": 0,
            "stop": 1 / 30,
            "times": [0, 1 / 60, 1 / 30],
            "dense": {"curves": 0},
            "constants": [1, 2, 3],
            "streamed": [],
            "samples": [],
            "bindings": [
                {"crc32": zlib.crc32(b"leg"), "node": "j", "width": 3, "offset": 0, "attribute": 1}
            ],
        }
        row = {"clip": clip, "animator_transform_id": "a", "joint_ids": ["j"]}
        contract.validate_motion(row, nodes, clip)
        for fault in ["duplicate", "wrong target", "missing joint", "wrong hash"]:
            with self.subTest(fault=fault):
                bad = copy.deepcopy(clip)
                branch = nodes
                if fault == "duplicate":
                    branch = dict(nodes, j2={"id": "j2", "path": "actor/leg"})
                if fault == "wrong target":
                    bad["bindings"][0]["node"] = "a"
                if fault == "missing joint":
                    branch = {"a": nodes["a"]}
                if fault == "wrong hash":
                    bad["bindings"][0]["crc32"] ^= 1
                with self.assertRaises(ValueError):
                    contract.validate_motion(row, branch, bad)

    def test_skin_bind_order_and_nonzero_weight_corruption(self):
        binds = [
            [[float(i == j) + (k if (i, j) == (0, 3) else 0) for j in range(4)] for i in range(4)]
            for k in range(2)
        ]
        record = [[0.75, 0.25, 0.0, 0.0], [1, 0, 0, 0]]
        skin = {
            "inverse_binds": binds,
            "vertex_records": [record],
            "inverse_binds_sha256": contract.digest(
                b"".join(struct.pack("<4f", *r) for b in binds for r in b)
            ),
            "vertex_records_sha256": contract.digest(struct.pack("<4f4I", *record[0], *record[1])),
        }
        contract.validate_skin(skin, 2, 1)
        for bad in (
            {"inverse_binds": binds[::-1]},
            {"vertex_records": [[[0.7, 0.3, 0, 0], record[1]]]},
            {"vertex_records": [[record[0], [0, 1, 0, 0]]]},
        ):
            with self.assertRaises(ValueError):
                contract.validate_skin(dict(skin, **bad), 2, 1)

    def test_clock_checks_half_frames_and_exact_final_fraction(self):
        start = {"start": 0, "sample_rate": 30, "stop": 0.039}
        times = [0, 1 / 60, 1 / 30, 0.039]
        contract.validate_clock(dict(start, times=times))
        for bad in (times[:-1], [0, 1 / 30, 0.039], times + [0.039], [0, 1 / 60, 1 / 30, 0.04]):
            with self.assertRaises(ValueError):
                contract.validate_clock(dict(start, times=bad))

    def test_cubic_stream_terminal_hold_and_identity_tail(self):
        clip = {
            "constants": [4, 5] + [0] * 6 + [1],
            "opaque_count": 7,
            "streamed": [{"keys": [[0, 4, -2, 1, 2], [0.5, 1, 0, 1, 2.5]]}],
            "times": [0, 0.25, 0.5, 0.7],
        }
        self.assertEqual(
            list(contract.scalar_samples(clip)), [[2, 4, 5], [2.1875, 4, 5], [2.5, 4, 5], [2.5, 4, 5]]
        )
        clip["constants"][-1] = 0
        with self.assertRaises(ValueError):
            list(contract.scalar_samples(clip))

    def test_outward_handle_time_only_does_not_affect_segment(self):
        control = ((1, 2), (1, 2), (3, 4))
        key = contract.active_controls(control, 0, 2)
        self.assertEqual(key, contract.active_controls(((1, 2), (0.99, 2), (3, 4)), 0, 2))
        for changed in (((1, 2), (1, 2), (3.1, 4)), ((1, 2), (1, 2), (3, 5)), ((1, 2), (1, 4), (3, 4))):
            self.assertNotEqual(key, contract.active_controls(changed, 0, 2))

    def test_nla_select_rejects_partial_slots_before_mutation(self):
        class Action(dict):
            pass

        x = Action(source_clip="x")
        y = Action(source_clip="y")
        x.slots = y.slots = [Box(handle=1), Box(handle=2)]
        tracks = [
            [Box(strips=[Box(action=a, action_slot=slot)], mute=(a is y)) for a in [x, y]]
            for slot in x.slots
        ]
        nodes = [Box(animation_data=Box(nla_tracks=t)) for t in tracks]
        for partial, key in ((nodes[:1], "y"), (nodes, "not-there")):
            with self.assertRaises(ValueError):
                contract.select_take(partial, key)
            self.assertEqual([t.mute for group in tracks for t in group], [False, True] * 2)
        self.assertIs(contract.select_take(nodes, "y"), y)
        self.assertEqual([t.mute for group in tracks for t in group], [True, False] * 2)

    def test_standalone_offset_is_separate_from_source_authored_location(self):
        root = {"position": [118.0, 2.0, -76.0]}
        self.assertEqual(contract.standalone_origin("actor-1", True, root), [118.0, -76.0, 2.0])
        self.assertEqual(contract.standalone_origin("actor-1", False, root), [0.0, 0.0, 0.0])
        self.assertEqual(contract.standalone_origin("ruby-springfield", True, root), [0.0, 0.0, 0.0])
        self.assertEqual(root["position"], [118.0, 2.0, -76.0])

    def test_browser_collection_label_respects_unicode_byte_bound(self):
        data = {"nodes": [{"name": "А" * 53}], "profile": "actor-new", "renderer_id": "8" * 64}
        label = contract.collection_label(data)
        self.assertLessEqual(len(label.encode()), 63)
        self.assertTrue(label.endswith("8" * 12))

    def test_sparse_switch_restores_only_source_properties_absent_from_target(self):
        class Bag(dict):
            pass

        key = "a" * 64
        sparse = {"bindings": [{"node": key, "attribute": 2}]}
        full = {"bindings": [{"node": key, "attribute": k} for k in (1, 2, 3)]}
        row = {
            "nodes": [
                {"id": key, "position": [1, 2, -0.025], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]}
            ],
            "clip": full,
            "additional_clips": [sparse],
        }
        self.assertEqual(contract.sparse_defaults(row, full), {})
        missing = contract.sparse_defaults(row, sparse)
        self.assertEqual(missing, {key: {"location": [1, -0.025, 2], "scale": [1, 1, 1]}})
        slot = Box(handle=1)
        action = Bag(source_clip="x", source_unkeyed_trs=json.dumps(missing))
        action.slots = [slot]
        track = Box(strips=[Box(action=action, action_slot=slot)], mute=True)
        obj = Bag(source_id=key)
        obj.animation_data = Box(nla_tracks=[track])
        obj.location = [0, 0, 0]
        obj.rotation_quaternion = [1, 2, 3, 4]
        obj.scale = [2, 3, 4]
        contract.select_take(iter([obj]), "x")
        self.assertFalse(track.mute)
        self.assertEqual(obj.location, [1, -0.025, 2])
        self.assertEqual(obj.rotation_quaternion, [1, 2, 3, 4])
        self.assertEqual(obj.scale, [1, 1, 1])
        for bad in ({key: {"name": "wrong"}}, {"d" * 64: missing[key]}, {key: {"scale": [0, 0]}}):
            track.mute = True
            action["source_unkeyed_trs"] = json.dumps(bad)
            with self.assertRaises(ValueError):
                contract.select_take([obj], "x")
            self.assertTrue(track.mute)
