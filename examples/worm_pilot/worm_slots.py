"""Reject missing/surplus Action curves and inactive/substituted playback slots."""
import bpy
from worm_source import require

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
