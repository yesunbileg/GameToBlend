"""Private native-loop Blender producer and observed replay witness.

Original file and Action curves stay untouched. The candidate is staged only
inside a private temporary directory and checked again after source removal.
"""
from hashlib import sha256
import json
from math import floor
from pathlib import Path
import shutil
import sys
import tempfile

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "adapters/blender"), str(ROOT)]
from rig_contract import digest, read_packet, scalar_samples, take_set
from rig_loop_clock import build_clock, sample_frames
from rig_oracle import Vertices, error, verify_pose, verify_vertices, world_pose
from verify_rig import by_id, check_action, check_maps, check_skin
from game_direct_api.dots import require


def _load(path, label):
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False,
                                                   use_scripts=False), label)


def _objects(row, name):
    library = bpy.data.collections[name]
    objects = by_id(library.objects, "source_id")
    rig = objects.pop(row["avatar"]["id"])
    meshes = by_id(library.objects, "source_renderer")
    require(set(objects) == {n["id"] for n in row["nodes"]}
            and set(meshes) == {p["renderer"]["id"] for p in row["surfaces"]}
            and rig.type == "ARMATURE", "local actor scope")
    return objects, rig, meshes


def _strips(nodes, source):
    clips = []
    for obj in nodes.values():
        if obj.animation_data is None:
            continue
        track, = obj.animation_data.nla_tracks
        strip, = track.strips
        require(not track.mute and not track.is_solo and not strip.mute
                and strip.action["source_clip"] == source and not strip.modifiers
                and strip.action_frame_start == 1 and strip.blend_type == "REPLACE"
                and strip.influence == 1.0, "unexpected local Action strip")
        clips.append(strip)
    require(clips, "empty local Action")
    return clips


def _action_hash(source):
    action, = [a for a in bpy.data.actions if a.get("source_clip") == source]
    layer, = action.layers
    strip, = layer.strips
    rows = []
    for bag in strip.channelbags:
        for curve in bag.fcurves:
            require(not curve.modifiers and not curve.sampled_points, "non-native Action key data")
            rows.append((bag.slot_handle, curve.data_path, curve.array_index, curve.extrapolation,
                         [(tuple(k.co), tuple(k.handle_left), tuple(k.handle_right), k.interpolation)
                          for k in curve.keyframe_points]))
    return sha256(json.dumps(sorted(rows), separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _apply_clock(strips, clock):
    horizon = clock.keys[-1][0]
    for strip in strips:
        original = strip.action_frame_end
        strip.use_animated_time = True
        strip.use_animated_time_cyclic = False
        strip.frame_end = horizon + 1
        strip.strip_time = 1.0
        require(strip.keyframe_insert(data_path="strip_time", frame=1), "create loop clock")
        curve, = strip.fcurves
        require(curve.data_path == "strip_time" and not curve.modifiers
                and strip.action_frame_end == original, "changed Action bounds")
        # Conventional insertion can merge neighbors closer than its edit
        # tolerance. These are distinct binary32 seam-side coordinates.
        curve.keyframe_points.clear()
        curve.keyframe_points.add(len(clock.keys))
        for keyframe, coordinates in zip(curve.keyframe_points, clock.keys, strict=True):
            keyframe.co = coordinates
            keyframe.interpolation = "LINEAR"
        # The keys were set in sorted order; curve.update() coalesces
        # adjacent seam frames at its edit threshold, even with bulk add.
        expected = clock.keys
        actual = tuple(tuple(k.co) for k in curve.keyframe_points)
        require(actual == expected, f"Blender edited adjacent loop clock keys: {actual!r} vs {expected!r}")


def _observe(row, clip, name, clock, action_hash, append_source=None):
    nodes, rig, meshes = _objects(row, name)
    require(_action_hash(clip["source"]["id"]) == action_hash, "changed original Action keys")
    for strip in _strips(nodes, clip["source"]["id"]):
        curve, = strip.fcurves
        require(strip.use_animated_time and not strip.use_animated_time_cyclic and not curve.modifiers
                and tuple(tuple(k.co) for k in curve.keyframe_points) == clock.keys
                and all(k.interpolation == "LINEAR" for k in curve.keyframe_points),
                "wrong persisted loop clock")
    check_maps(row, meshes, append_source)
    body = meshes[row["renderer_id"]]
    check_skin(row, body, rig)
    sources = {p["renderer"]["id"]: Vertices(row, p) for p in row["surfaces"]}
    scene = bpy.context.scene
    require(scene.render.fps == clock.fps and scene.render.fps_base == 1.0,
            "changed authored FPS")
    swaps = np.eye(4)[[0, 2, 1, 3]]
    maxima = np.zeros(5)
    dg = bpy.context.evaluated_depsgraph_get()
    count = 0
    first = None
    motion = 0.0
    frames = sample_frames(clock)
    for frame in frames:
        scene.frame_set(floor(frame), subframe=frame-floor(frame))
        require(scene.frame_current_final == frame, "unrepresentable Blender probe frame")
        time = float(clock.phase(frame))
        sample, = scalar_samples(dict(clip, times=[time]))
        if first is None:
            first = sample
        motion = max(motion, max(abs(a-b) for a, b in zip(sample, first, strict=True)))
        values, world = world_pose(row, sample)
        maxima[:2] = np.maximum(maxima[:2], verify_pose(values, world, nodes, rig, dg,
                                                         origin=(0.0, 0.0, 0.0)))
        for key in (row["nodes"][0]["id"], row["animator_transform_id"]):
            actual = np.array(nodes[key].evaluated_get(dg).matrix_world, dtype=float)
            maxima[4] = max(maxima[4], error(actual, swaps @ world[key] @ swaps,
                                             "unexpected loop root transform", 2e-5))
        for key, part in sources.items():
            maxima[2:4] = np.maximum(maxima[2:4], verify_vertices(meshes[key], part, world, dg,
                                                                 origin=(0.0, 0.0, 0.0)))
            count += len(part.base)
    require(motion > 1e-5 and count > 0, "loop has no measurable source motion")
    return {"frames": len(frames), "vertex_frame_checks": count, "motion": motion,
            **dict(zip(("max_channel", "max_pose", "max_local", "max_world", "max_root"),
                        map(float, maxima), strict=True))}


def main():
    pos = sys.argv.index("--")
    flags = set(sys.argv[:pos])
    require(bpy.app.background and {"--factory-startup", "--disable-autoexec"} <= flags
            and not ({"--enable-autoexec", "-y"} & flags)
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute, "scripts off")
    packet, packet_sha, blend, sha, profile, name, scratch = sys.argv[pos + 1:]
    input_path = Path(blend).resolve(strict=True)
    scratch = Path(scratch).resolve(strict=True)
    require(input_path.is_file() and digest(input_path.read_bytes()) == sha, "changed original .blend")
    row, = [r for r in read_packet(packet, packet_sha) if r["profile"] == profile]
    clip, = take_set(row)
    require(clip["loop_time"] is True and not row["scene"] and not row["ancestors"]["parents"]
            and not row["morphs"]["channels"] and not row["held_clips"], "unsupported loop witness scope")
    clock = build_clock(clip["stop"], clip["sample_rate"], 4)
    with tempfile.TemporaryDirectory(prefix="rig-loop-", dir=scratch) as tmp:
        staged = Path(tmp) / "source.blend"
        candidate = Path(tmp) / "candidate.blend"
        shutil.copyfile(input_path, staged)
        require(digest(staged.read_bytes()) == sha, "changed private input copy")
        _load(staged, "private original reopen")
        nodes, _, _ = _objects(row, name)
        check_action(row, nodes)
        source = clip["source"]["id"]
        original_action_hash = _action_hash(source)
        _apply_clock(_strips(nodes, source), clock)
        require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(candidate), relative_remap=False),
                "save private loop")
        staged.unlink()  # only the disposable, verified byte copy created above
        alternate_sha = digest(candidate.read_bytes())
        require(alternate_sha != sha, "missing persisted loop clock")
        _load(candidate, "loop candidate reopen")
        opened = _observe(row, clip, name, clock, original_action_hash)
        require(digest(candidate.read_bytes()) == alternate_sha, "reopen changed candidate")
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.scene.render.fps = clock.fps
        bpy.context.scene.render.fps_base = 1.0
        require("FINISHED" in bpy.ops.wm.append(directory=str(candidate / "Collection") + "/",
                                               filename=name, link=False, do_reuse_local_id=False,
                                               use_recursive=True), "loop candidate Append")
        candidate.unlink()
        require(not candidate.exists() and not staged.exists(), "loop input copies retained")
        appended = _observe(row, clip, name, clock, original_action_hash, candidate)
    require(digest(input_path.read_bytes()) == sha, "changed original .blend")
    print("RIG_LOOP_PASS", json.dumps({"profile": profile, "source_clip": source, "source_fps": clock.fps,
                                     "source_sha256": sha, "candidate_sha256": alternate_sha,
                                     "action_key_sha256": original_action_hash, "seams": clock.seams,
                                     "source_period_frames": [clock.period.numerator, clock.period.denominator],
                                     "cycle_witness_scope": "bounded extended NLA strip",
                                     "reopen": opened, "append_without_source": appended,
                                     "root_motion_replayed": False, "runtime_verified": False}))


if __name__ == "__main__":
    main()
