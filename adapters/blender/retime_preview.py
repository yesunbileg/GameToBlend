"""Copy a reviewed native local-transform PREVIEW to a 24 fps Collection.

Call through Blender 5.3 in background with --factory-startup
--disable-autoexec and --python-exit-code, then:
    --python adapters/blender/retime_preview.py -- --input asset.blend \
    --output asset_24fps_PREVIEW.blend --collection NAME --source-fps 60 \
    --source-sha256 SHA_FROM_REVIEWED_RECEIPT

This does not admit source assets, establish source fidelity or mark READY.
"""

import argparse
import hashlib
import math
import os
from pathlib import Path
import re
import sys
import tempfile

import bpy

FPS = 24
CLOCK_TOLERANCE = 1.0e-5
LOCAL_TRANSFORMS = {"location": 3, "rotation_quaternion": 4, "scale": 3}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def close(a, b):
    return math.isclose(a, b, rel_tol=0, abs_tol=CLOCK_TOLERANCE)


def sha_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sha_value(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)


def io_finished(result):
    require(result == {"FINISHED"}, "Blender could not read or save the file")


def portable():
    require(not bpy.data.texts and not bpy.data.libraries, "scripts or linked libraries")
    require(not bpy.utils.blend_paths(absolute=True, packed=False), "external file paths")
    for data in bpy.data.user_map():
        require(data.is_editable and not data.library, "non-local datablock")
        anim = getattr(data, "animation_data", None)
        if anim is not None:
            require(isinstance(data, bpy.types.Object) and not anim.drivers, "non-object animation or drivers")
    for image in bpy.data.images:
        require(
            image.packed_file and image.pixels and image.has_data,
            "image pixels must be packed",
        )


def collection(name):
    scene = bpy.context.scene
    col = bpy.data.collections.get(name)
    require(
        len(bpy.data.scenes) == 1 and len(bpy.data.collections) == 1
        and tuple(scene.collection.children) == (col,) and not scene.collection.objects
        and col.asset_data and col.get("status") == "PREVIEW"
        and col.get("runtime_verified") is not None and not col["runtime_verified"]
        and set(col.objects) == set(bpy.data.objects)
        and any(obj.type == "MESH" for obj in col.objects)
        and all(obj.type in {"MESH", "EMPTY", "ARMATURE"} for obj in col.objects),
        "expected one standalone source-local PREVIEW asset collection",
    )
    return scene, col


def action_keys(action, native_end):
    require(len(action.layers) == 1 and len(action.layers[0].strips) == 1, "unsupported Action layers")
    layer_strip = action.layers[0].strips[0]
    require(layer_strip.type == "KEYFRAME", "unsupported Action layer strip")
    bags = layer_strip.channelbags
    require(
        {bag.slot_handle for bag in bags} == {slot.handle for slot in action.slots}
        and all(slot.target_id_type == "OBJECT" for slot in action.slots),
        "unbound object Action slots",
    )
    signature = []
    for bag in bags:
        require(bag.fcurves, "empty Action slot")
        for curve in bag.fcurves:
            require(
                not curve.mute and not curve.modifiers and not curve.sampled_points
                and curve.keyframe_points and curve.extrapolation == "CONSTANT"
                and 0 <= curve.array_index < LOCAL_TRANSFORMS.get(curve.data_path, 0),
                "unsupported Action curve",
            )
            points = tuple(
                (tuple(k.co), tuple(k.handle_left), tuple(k.handle_right),
                 k.interpolation, k.handle_left_type, k.handle_right_type)
                for k in curve.keyframe_points
            )
            require(
                all(
                    k[3] in {"LINEAR", "CONSTANT", "BEZIER"}
                    and 1 - CLOCK_TOLERANCE <= k[0][0] <= native_end + CLOCK_TOLERANCE
                    and all(math.isfinite(value) for point in k[:3] for value in point)
                    for k in points
                ),
                "invalid Action keys",
            )
            signature.append((bag.slot_handle, curve.data_path, curve.array_index, points))
    return tuple(signature)


def inspect(scene, col, fps):
    require(
        scene.render.fps == fps and scene.render.fps_base == 1 and scene.frame_start == 1
        and "playback_fps" not in col and not scene.use_preview_range and not scene.timeline_markers,
        "input does not have the declared native clock at frame 1",
    )
    acts = set(bpy.data.actions)
    require(1 <= len(acts) <= (2 if fps == 30 else 1), "expected one or two native takes")
    durations, keys, clips = {}, {}, set()
    for action in acts:
        stop = action.get("stop_seconds")
        clip = action.get("source_clip")
        require(
            sha_value(clip) and clip not in clips and action.get("source_fps") == fps
            and action.get("scope") == "single_pass_local_transform"
            and isinstance(stop, (int, float)) and 0 < stop <= 3,
            "unreviewed Action clock or scope",
        )
        clips.add(clip)
        durations[action.name] = stop
        keys[action.name] = action_keys(action, 1 + stop * fps)

    uses = {action.name: set() for action in acts}
    tracks, order = [], None
    for obj in col.objects:
        anim = obj.animation_data
        if anim is None:
            continue
        require(
            obj.type == "EMPTY" and anim.use_nla and anim.action is None and anim.nla_tracks,
            "expected local transform object NLA",
        )
        names = []
        previous_lanes = None
        for index, track in enumerate(anim.nla_tracks):
            require(len(track.strips) == 1 and not track.is_solo, "unexpected NLA track")
            strip = track.strips[0]
            action = strip.action
            require(action in acts and strip.action_slot, "missing local Action slot")
            name = action.name
            end = 1 + durations[name] * fps
            slot = strip.action_slot.handle
            require(
                slot not in uses[name] and track.mute == (index != 0) and not strip.mute
                and strip.type == "CLIP" and not strip.modifiers
                and not strip.use_animated_time and not strip.use_animated_influence
                and not strip.use_reverse and not strip.use_auto_blend
                and strip.scale == strip.repeat == strip.influence == 1
                and strip.blend_in == strip.blend_out == 0
                and strip.blend_type == "REPLACE" and strip.extrapolation == "NOTHING"
                and strip.frame_start == strip.action_frame_start == 1
                and close(strip.frame_end, end) and close(strip.action_frame_end, end),
                "unsupported NLA timing, blend or slot overlap",
            )
            lanes = {
                (path, axis) for handle, path, axis, _ in keys[name] if handle == slot
            }
            require(previous_lanes is None or lanes == previous_lanes, "sparse take overrides are not supported")
            previous_lanes = lanes
            uses[name].add(slot)
            names.append(name)
            tracks.append((obj.name, track.name, name, slot))
        if order is None:
            order = names
        require(names == order and set(names) == set(durations) and len(names) == len(acts), "inconsistent take order")
    require(order, "no active animation data")
    for action in acts:
        require(uses[action.name] == {s.handle for s in action.slots}, "unmapped Action slot")
    clock = {}
    start = 1
    for name in order:
        end = start + FPS * durations[name]
        clock[name] = (start, end, 1 + fps * durations[name])
        start = math.ceil(end) + 1
    return clock, tracks, keys


def check_timing(scene, col, fps, clock, tracks, keys):
    require(
        scene.render.fps == col.get("playback_fps") == FPS and scene.render.fps_base == 1
        and scene.frame_end == math.ceil(max(end for _, end, _ in clock.values())),
        "24 fps scene clock changed",
    )
    for obj, track, name, slot in tracks:
        t = bpy.data.objects[obj].animation_data.nla_tracks[track]
        strip, = t.strips
        start, end, native_end = clock[name]
        require(
            not t.mute and not strip.mute and strip.action.name == name and strip.action_slot.handle == slot
            and strip.action_frame_start == 1 and close(strip.action_frame_end, native_end)
            and close(strip.frame_start, start) and close(strip.frame_end, end)
            and close(strip.scale, FPS / fps) and strip.repeat == 1 and strip.extrapolation == "HOLD_FORWARD",
            "Blender changed the requested NLA time map",
        )
    for name, (_, _, native_end) in clock.items():
        require(action_keys(bpy.data.actions[name], native_end) == keys[name], "native Action keys changed")


def retime(source, dest, name, fps, reviewed_sha):
    require(
        source.suffix == dest.suffix == ".blend" and source.is_file()
        and not dest.exists() and not dest.is_symlink(),
        "expected an existing .blend input and a new .blend destination",
    )
    require(sha_value(reviewed_sha) and sha_file(source) == reviewed_sha, "reviewed input hash mismatch")
    io_finished(bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=True, use_scripts=False))
    portable()
    scene, col = collection(name)
    clock, tracks, keys = inspect(scene, col, fps)
    for obj, track, action, _ in tracks:
        t = bpy.data.objects[obj].animation_data.nla_tracks[track]
        t.mute = False
        strip = t.strips[0]
        strip.scale = FPS / fps
        strip.frame_start_ui = clock[action][0]
        strip.extrapolation = "HOLD_FORWARD"
    col["playback_fps"] = FPS
    scene.render.fps, scene.render.fps_base = FPS, 1
    scene.frame_end = math.ceil(max(end for _, end, _ in clock.values()))
    scene.frame_set(1)
    check_timing(scene, col, fps, clock, tracks, keys)
    bpy.context.preferences.filepaths.save_version = 0

    # Scrub fixed-size path buffers used by the render and file-browser UI.
    scene.render.filepath = "x" * 1023
    scene.render.filepath = "//"
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "FILE_BROWSER" and space.params:
                    space.params.directory = b"x" * 2048
                    space.params.directory = b"//"

    # Stage in the same directory so the final hard-link create cannot replace
    # an existing destination, including one created while Blender was saving.
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".preview24-") as stage:
        tmp = Path(stage) / "checked.blend"
        io_finished(bpy.ops.wm.save_as_mainfile(filepath=str(tmp), compress=True, relative_remap=False))
        io_finished(bpy.ops.wm.open_mainfile(filepath=str(tmp), load_ui=True, use_scripts=False))
        portable()
        scene, col = collection(name)
        check_timing(scene, col, fps, clock, tracks, keys)
        require(sha_file(source) == reviewed_sha, "input changed while converting")
        os.link(tmp, dest)


def main():
    split = sys.argv.index("--")
    blender_args = sys.argv[:sys.argv.index("--python", 0, split)]
    require(
        bpy.app.background and bpy.app.version[:2] == (5, 3)
        and not bpy.context.preferences.filepaths.use_scripts_auto_execute
        and "--disable-autoexec" in blender_args and "--enable-autoexec" not in blender_args
        and "--factory-startup" in blender_args
        and "--python-exit-code" in blender_args
        and 0 < int(blender_args[blender_args.index("--python-exit-code") + 1]) <= 255,
        "use Blender 5.3 in scripts-off background mode with a Python exit code",
    )
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--collection", required=True)
    parser.add_argument("--source-fps", type=int, choices=(30, 60), required=True)
    parser.add_argument("--source-sha256", required=True)
    args = parser.parse_args(sys.argv[split + 1:])
    out = args.output.parent.resolve(strict=True) / args.output.name
    retime(args.input.resolve(strict=True), out, args.collection, args.source_fps, args.source_sha256)
    print("24 fps PREVIEW saved; keep original Actions on the NLA tracks.")


if __name__ == "__main__":
    main()
