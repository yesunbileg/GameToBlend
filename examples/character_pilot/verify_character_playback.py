"""Independent raw-source Action playback comparisons in Blender.

Run with -b --factory-startup --disable-autoexec --python-exit-code 1
 --python verify_character_playback.py -- ACTION_ORACLE PRODUCTION.blend NEW_RECEIPT
"""
from collections import defaultdict
from hashlib import file_digest
import json
import math
import os
from pathlib import Path
import re
import sys

import bpy

CLIP_SHA = "2aeaa81d337c0b3d9d28d7c7990558a4bdccd8ad5e295e7142912026c5a39899"
TOLERANCE = 2e-5
FIELDS = {"rotation_quaternion": ((3, 0, 2, 1), (1, -1, -1, -1)),
          "location": ((0, 2, 1), (1, 1, 1)), "scale": ((0, 2, 1), (1, 1, 1))}


def require(value, message):
    if not value:
        raise ValueError("Scoped character Action proof: " + message)


def digest(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def check_oracle(oracle):
    require(oracle["source_target"] in ("GenericMan_A_RIG", "GenericMan_B_RIG", "Ruby Springfield"), "wrong asset scope")
    require(oracle["clip_sha256"] == CLIP_SHA and oracle["clip_name"] == "Male_walkWithGun"
            and oracle["sample_rate"] == 30 and oracle["duration"] == 1.3666667938232422
            and oracle["runtime_verified"] is False, "wrong raw clip receipt")
    require(all(isinstance(oracle[k], str) and re.fullmatch(r"[a-f0-9]{24}", oracle[k])
                for k in ("clip_id", "asset_id", "root_id")), "wrong source identity")
    require(oracle["times"] == [i / 60 for i in range(83)] + [oracle["duration"]]
            and len(oracle["rows"]) == 84 and len(oracle["bindings"]) == 88
            and all(len(row) == 294 and all(map(math.isfinite, row)) for row in oracle["rows"]),
            "wrong raw sample or channel count")
    out = defaultdict(dict)
    offset = 0
    for binding in oracle["bindings"]:
        prop, node = binding["path"], binding["node"]
        indices, signs = FIELDS[prop]
        require(len(indices) == binding["width"] and binding["offset"] == offset, "wrong binding width")
        for axis, (index, sign) in enumerate(zip(indices, signs, strict=True)):
            key = (prop, axis)
            require(key not in out[node], "duplicate endpoint binding")
            out[node][key] = (offset + index, sign)
        offset += len(indices)
    require(len(out) == 30 and offset == 294, "wrong bound transforms")
    return out


def verify_slots(lib, oracle, expected):
    authored, helper = [], []
    for act in bpy.data.actions:
        if act.get("unity_role") == "rest_action":
            helper.append(act)
        else:
            authored.append(act)
    require(len(authored) == 1 and len(helper) == 1, "not one authored Action plus rest helper")
    action = authored[0]
    require(action.get("unity_id") == oracle["clip_id"] and action.get("unity_name") == oracle["clip_name"]
            and action.get("unity_animation_owner") == oracle["root_id"]
            and action.get("unity_wrap_mode") == 1 and action.get("unity_duration_seconds") == oracle["duration"],
            "lost clip identity or range")
    require(not action.library and len(action.layers) == 1 and len(action.layers[0].strips) == 1,
            "unexpected Action layers")
    strp = action.layers[0].strips[0]
    require(strp.type == "KEYFRAME", "wrong Action layer")
    handles = {bag.slot_handle: bag for bag in strp.channelbags}
    require(len(handles) == len(strp.channelbags) == len(action.slots) == len(expected),
            "wrong Action slot count")
    objects = [o for o in lib.all_objects if o.get("unity_game_object") and o.get("unity_id") in expected]
    nodes = {o["unity_id"]: o for o in objects}
    require(len(nodes) == len(objects) == len(expected), "missing or duplicate Transform target")
    require(all(o in objects or not o.animation_data for o in lib.all_objects),
            "animation on unbound object")
    strips, curves = {}, {}
    end = 1 + 30 * oracle["duration"]
    for uid, o in nodes.items():
        anim = o.animation_data
        require(anim and anim.action is None and anim.use_nla and not anim.drivers
                and len(anim.nla_tracks) == 2 and not o.constraints, "unproven NLA stack")
        require(all(not t.mute and not t.is_solo and len(t.strips) == 1 for t in anim.nla_tracks),
                "muted or unexpected tracks")
        rest, strip = [t.strips[0] for t in anim.nla_tracks]
        require(not rest.mute and rest.action == helper[0], "wrong rest control")
        require(not strip.mute and strip.action == action and strip.action_slot is not None
                and strip.type == "CLIP" and not strip.use_animated_time
                and not strip.use_animated_influence and not strip.use_reverse
                and not strip.use_auto_blend and not strip.fcurves and not strip.modifiers
                and strip.scale == strip.repeat == 1.
                # The stored influence is unused unless animated. Blender's
                # default is zero even while full-strength playback is active.
                and strip.influence in (0., 1.)
                and not strip.blend_in and not strip.blend_out and strip.blend_type == "REPLACE"
                and strip.extrapolation == "NOTHING" and strip.frame_start == strip.action_frame_start == 1.
                and max(abs(strip.frame_end - end), abs(strip.action_frame_end - end)) < 1e-5,
                "source NLA strip not active at original timing")
        bag = handles.pop(strip.action_slot.handle, None)
        require(bag is not None, "missing or reused Action slot")
        owned = {(c.data_path, c.array_index): c for c in bag.fcurves}
        require(len(owned) == len(bag.fcurves), "duplicate Action curves")
        selector = owned.pop(("rotation_mode", 0), None)
        require(selector and len(selector.keyframe_points) == 1 and not selector.modifiers
                and selector.keyframe_points[0].interpolation == "CONSTANT"
                and tuple(selector.keyframe_points[0].co) == (1.0, 0.0),
                "unexpected quaternion selector")
        require(owned.keys() == expected[uid].keys()
                and all(not c.mute and all(m.type == "GENERATOR" and m.use_additive
                                          and m.use_restricted_range for m in c.modifiers)
                        for c in owned.values()), "missing, muted or surplus authored scalar")
        strips[uid], curves[uid] = strip, owned
    require(not handles, "detached Action slot")
    return nodes, curves


def verify_stage(lib, oracle, expected):
    require(lib.get("unity_id") == oracle["asset_id"] and lib.asset_data and lib.library is None,
            "selected asset Collection")
    rate = lib.get("gametoblend_native_timebase", {})
    require(rate.get("source_fps") == rate.get("current_effective_fps") == 30
            and rate.get("source_fps_base") == rate.get("zero_seconds_frame") == 1.,
            "missing source timebase")
    require(not bpy.data.texts and all(d.library is None for d in bpy.data.user_map()),
            "unexpected external datablock or embedded code")
    nodes, curves = verify_slots(lib, oracle, expected)
    scene = bpy.context.scene
    require(scene.render.fps == 30 and scene.render.fps_base == 1., "changed playback rate")
    worst_curve = worst_playback = 0.
    for time, native in zip(oracle["times"], oracle["rows"], strict=True):
        frame = time * 30 + 1
        scene.frame_set(int(frame), subframe=frame - int(frame))
        dg = bpy.context.evaluated_depsgraph_get()
        for uid, binds in expected.items():
            obj = nodes[uid].evaluated_get(dg)
            require(obj.rotation_mode == "QUATERNION", "quaternion mode")
            for (prop, axis), (offset, sign) in binds.items():
                want = sign * native[offset]
                fc = curves[uid][prop, axis].evaluate(frame)
                actual = getattr(obj, prop)[axis]
                require(math.isfinite(actual) and math.isfinite(fc), "nonfinite Action value")
                d1, d2 = abs(fc - want), abs(actual - want)
                worst_curve, worst_playback = max(d1, worst_curve), max(d2, worst_playback)
                require(max(d1, d2) <= TOLERANCE,
                        f"{uid} {prop}[{axis}] frame {frame:.9f} curve/eval errors {d1:.9g}/{d2:.9g}")
    scene.frame_set(1)
    return dict(native_times=len(oracle["times"]), channels=294, scalar_comparisons_per_path=84 * 294,
                max_direct_curve_error=worst_curve, max_scene_playback_error=worst_playback)


def main():
    sep = sys.argv.index("--")
    flags = set(sys.argv[:sep])
    require(bpy.app.background and {"--factory-startup", "--disable-autoexec"} <= flags
            and not ({"--enable-autoexec", "-y"} & flags) and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "scripts must be disabled")
    raw, source, destination = map(Path, sys.argv[sep+1:])
    require(raw.is_file() and not raw.is_symlink() and raw.stat().st_size < 2**20
            and source.is_file() and not source.is_symlink() and destination.suffix == ".json"
            and not destination.exists() and not destination.is_symlink(), "bounded inputs and new receipt")
    source = source.resolve()
    raw_sha, before = digest(raw), digest(source)
    oracle = json.loads(raw.read_bytes())
    expected = check_oracle(oracle)
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False, use_scripts=False),
            "cannot reopen asset")
    saved = [c for c in bpy.data.collections if c.get("unity_id") == oracle["asset_id"]]
    require(len(saved) == 1 and 42 <= bpy.context.scene.frame_end <= 43 and bpy.context.scene.frame_start == 1,
            "expected one Collection and exact playback range")
    lib = saved[0]
    name = lib.name
    reopen = verify_stage(lib, oracle, expected)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = oracle["sample_rate"]
    bpy.context.scene.render.fps_base = 1.
    require(not bpy.data.objects and not bpy.data.actions, "nonempty Append target")
    require("FINISHED" in bpy.ops.wm.append(directory=str(source / "Collection") + os.sep,
                                             filename=name, link=False,
                                             do_reuse_local_id=False, use_recursive=True),
            "fresh Collection Append failed")
    appended = [c for c in bpy.data.collections if c.get("unity_id") == oracle["asset_id"]]
    require(len(appended) == 1, "wrong appended Collection")
    append = verify_stage(appended[0], oracle, expected)
    require(digest(raw) == raw_sha and digest(source) == before, "input changed during proof")
    result = dict(status="SOURCE_ACTION_PLAYBACK_VERIFIED", blend_sha256=before, oracle_sha256=raw_sha,
                  source_clip_sha256=CLIP_SHA, source_clip_name=oracle["clip_name"],
                  source_target=oracle["source_target"],
                  reopen=reopen, fresh_append_30fps=append, runtime_verified=False)
    with destination.open("x", encoding="utf-8") as f:
        f.write(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print("SOURCE_ACTION_PLAYBACK_VERIFIED", before)


if __name__ == "__main__":
    main()
