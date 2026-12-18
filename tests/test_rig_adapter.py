"""Pure tests: no player data, bpy or optional third-party dependencies."""

import unittest

from adapters.blender.rig_contract import (
    curve_points,
    hierarchy,
    palette_bins,
    tracks,
    validate_skin,
)


class RigAdapter(unittest.TestCase):
    def test_editable_scene_range_includes_all_takes_at_native_fps(self):
        from adapters.blender.rig_contract import playback_end_frame

        # A real 30 Hz actor: the initial take ends near frame 42, while a
        # nondefault take extends past frame 101 by a serialized subframe.
        row = {
            "clip": {"stop": 1.3666667938232422, "sample_rate": 30},
            "additional_clips": [
                {"stop": 3.3333334922790527, "sample_rate": 30},
                {"stop": 0.5, "sample_rate": 30},
            ],
        }
        self.assertEqual(playback_end_frame(row), 102)
        self.assertEqual(playback_end_frame({"clip": {"stop": 0.5, "sample_rate": 60}}), 31)
        self.assertEqual(playback_end_frame({"clip": {"stop": 0.125, "sample_rate": 60}}), 9)
        self.assertEqual(playback_end_frame({"clip": {"stop": 0.9999999403953552, "sample_rate": 30}}), 31)

    def test_exact_source_morph_defaults(self):
        from adapters.blender.rig_contract import morph_defaults

        mesh = {
            "channels": [{"name": "A", "frame": 0}, {"name": "B", "frame": 1}],
            "frames": [{"weight": 100.0}, {"weight": 50.0}],
        }
        self.assertEqual(morph_defaults({"morphs": mesh, "shape_weights": []}), (0.0, 0.0))
        self.assertEqual(
            morph_defaults({"morphs": mesh, "shape_weights": [45.79999923706055, 12.5]}),
            (0.45799999237060546, 0.25),
        )
        for bad in ([-1.0, 0.0], [101.0, 0.0], [0.0, 51.0], [0.0], [True, 0.0], [0.0, float("nan")]):
            with self.subTest(weights=bad), self.assertRaises(ValueError):
                morph_defaults({"morphs": mesh, "shape_weights": bad})
        empty = {"channels": [], "frames": []}
        self.assertEqual(morph_defaults({"morphs": empty, "shape_weights": [0.0] * 7}), ())
        with self.assertRaises(ValueError):
            morph_defaults({"morphs": empty, "shape_weights": [1.0]})

    def test_default_morph_corner_normals_follow_source_deltas(self):
        from adapters.blender.rig_contract import source_default_normals

        part = {"normals": [[0.0, 0.0, 1.0], [0.0, 1.0, 0.0]], "skinned": True}
        row = {
            "morphs": {
                "channels": [{"name": "shape", "frame": 0}],
                "frames": [{"weight": 100.0, "first": 0, "count": 1}],
                "deltas": [[0, [0.0, 0.0, 1.0], [1.0, 1.0, -2.0], [0.0, 0.0, 0.0]]],
            },
            "shape_weights": [50.0],
        }
        measured = source_default_normals(row, part)
        self.assertAlmostEqual(measured[0][0], 2**-0.5)
        self.assertAlmostEqual(measured[0][1], 2**-0.5)
        self.assertEqual(measured[0][2], 0.0)
        self.assertEqual(list(measured[1]), part["normals"][1])
        self.assertEqual(source_default_normals(dict(row, shape_weights=[]), part), part["normals"])
        self.assertEqual(source_default_normals(row, dict(part, skinned=False)), part["normals"])

    def test_bezier_handles_from_local_cubic_not_frame_bake(self):
        rows = list(curve_points([[0, 4, -2, 1, 2], [0.5, 0, 0, 0, 2.5]], 30, -1))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][0], (1, -2))
        self.assertEqual(rows[1][0], (16, -2.5))
        self.assertEqual(rows[0][2][0], 6)
        self.assertAlmostEqual(rows[0][2][1], -2 - 1 / 6)
        self.assertAlmostEqual(rows[1][1][1], -2.5 + 2 / 6)

    def test_reject_gap_or_discontinuity(self):
        for times in ([], [[0.1, 0, 0, 0, 2]], [[0, 4, -2, 1, 2], [0.5, 0, 0, 0, 0]]):
            with self.assertRaises(ValueError):
                list(curve_points(times, 30, 1))

    def test_own_uv2_palette_only(self):
        self.assertEqual(palette_bins([[0.6, 0.9], [0.51, 0.95], [0.61, 0.88]], [[0, 1, 2]]), [11] * 3)
        for damaged in ([0.49, 0.91], [1.0, 0.91], [-0.1, 0.91]):
            with self.assertRaises(ValueError):
                palette_bins([[0.6, 0.9], [0.51, 0.95], damaged], [[0, 1, 2]])

    def test_missing_or_cyclic_transform_is_not_repaired(self):
        a = {"id": "A", "parent_id": None}
        b = {"id": "B", "parent_id": "A"}
        self.assertEqual(hierarchy([a, b]), {"A": a, "B": b})
        for rows in (
            [b],
            [b, a],
            [a, b, a],
            [a, dict(b, parent_id="B")],
            [a, dict(b, parent_id=None)],
        ):
            with self.assertRaises(ValueError):
                hierarchy(rows)

    def test_missing_or_extra_action_channel_is_not_silently_ignored(self):
        c = {
            "streamed": [],
            "dense": {"curves": 0},
            "constants": [1, 2, 3],
            "opaque_count": 0,
            "bindings": [{"attribute": 1, "node": "A", "width": 3, "offset": 0}],
        }
        self.assertEqual(len(list(tracks(c))), 3)
        for value in ([1, 2], [1, 2, 3, 4]):
            with self.assertRaises(ValueError):
                list(tracks(dict(c, constants=value)))
        with self.assertRaises(ValueError):
            list(tracks(dict(c, dense={"curves": 1})))

    def test_zero_weight_slot_order_is_still_hash_bound(self):
        import hashlib
        import struct

        rec = [[[1.0, 0.0, 0.0, 0.0], [0, 1, 0, 0]]]
        inv = [
            [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
        ] * 2
        sig = lambda b: hashlib.sha256(b).hexdigest()
        data = {
            "vertex_records": rec,
            "inverse_binds": inv,
            "vertex_records_sha256": sig(struct.pack("<4f4I", *rec[0][0], *rec[0][1])),
            "inverse_binds_sha256": sig(
                struct.pack("<32f", *(v for m in inv for row in m for v in row))
            ),
        }
        validate_skin(data, 2, 1)
        rec[0][1][1] = 0
        with self.assertRaises(ValueError):
            validate_skin(data, 2, 1)

    def test_decoded_rgba_rejects_one_missing_alpha_and_out_of_band_rgb(self):
        from adapters.blender.rig_contract import check_delta

        check_delta(25, (0, 0, 0, 0))
        check_delta(10, (1, 1, 1, 0))
        for fmt, peak in [
            (25, (1, 0, 0, 0)),
            (10, (0, 2, 0, 0)),
            (10, (0, 1, 1, 1)),
            (1, (0, 0, 0, 0)),
            (25, (0, 0, 0)),
        ]:
            with self.assertRaises(ValueError):
                check_delta(fmt, peak)

    def test_append_allows_only_exact_packed_remap_not_a_sidecar(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from adapters.blender.rig_contract import check_packed_path

        key = "b" * 64
        rel = "//" + key + ".png"
        with TemporaryDirectory() as d:
            parent = Path(d)
            child = parent / "probe.blend"
            absolute = str(parent / (key + ".png"))
            check_packed_path(key, rel, rel, None)
            check_packed_path(key, rel, rel, child)
            check_packed_path(key, absolute, rel, child)
            for image, packed, source in [
                (absolute, rel, None),
                (absolute, absolute, child),
                (absolute + ".bak", rel, child),
                (rel, "//../" + key + ".png", child),
            ]:
                with self.assertRaises(ValueError):
                    check_packed_path(key, image, packed, source)
            Path(absolute).write_bytes(b"not a packed file")
            with self.assertRaises(ValueError):
                check_packed_path(key, absolute, rel, child)

    def test_palette_and_alpha_are_not_interchangeable_with_light_or_opacity(self):
        from adapters.blender.rig_contract import shader_edges

        core = shader_edges("core")
        self.assertEqual(core["Prepared inputs", "Base Color"], ("Tint", 0))
        self.assertEqual(core["Tint", 0], ("_MainTex", 0))
        for kind in ("wrapped", "awake", "worm", "core"):
            graph = shader_edges(kind)
            self.assertEqual(graph["Material", "Surface"], ("Face culling", 0))
            self.assertEqual(graph["Face culling", 0], ("Geometry", "Backfacing"))
            self.assertEqual(graph["Face culling", 1], ("Prepared inputs", 0))
            self.assertEqual(graph["Face culling", 2], ("Back faces", 0))
        self.assertEqual(core["Emission", 0], ("_EmissivieTexture", 0))
        self.assertNotIn(("Prepared inputs", "Alpha"), core)
        awake = shader_edges("awake")
        self.assertEqual(awake["Local palette", 1], ("Palette (source UV2)", 0))
        self.assertNotIn(("Prepared inputs", "Emission Color"), awake)
        worm = shader_edges("worm")
        self.assertEqual(worm["Mask alpha", 0], ("_BloodTexture", 1))
        self.assertEqual(worm["RGB coverage only", 0], ("Mask alpha", 0))
        self.assertEqual(worm["Wrap", 0], ("Deferred source term", 0))
        self.assertNotIn(("Prepared inputs", "Alpha"), worm)
        with self.assertRaises(ValueError):
            shader_edges("unknown")
