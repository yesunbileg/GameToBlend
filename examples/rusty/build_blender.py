"""Script-disabled Blender writer for the producer's fresh, private Rusty stage."""
from hashlib import file_digest, sha256
import json
import math
from pathlib import Path
import sys

import bpy

CATALOG = "c77271e7-50bb-4c26-8ce1-5e89120392a8"
NAME = "Rusty-Source-Walk.blend"
SOURCE_ID = "d08f3d31d1c9c0c7612bfcee"


def ensure(value, label):
    if not value:
        raise ValueError(label)


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def activate_source(clip, collection):
    ensure(bpy.data.actions, "no saved Action")
    matching = [a for a in bpy.data.actions if a.get("unity_id") == clip["id"]]
    ensure(len(matching) == 1, "authored take must be one shared Action")
    ensure(len(bpy.data.actions) == 2
           and all(a == matching[0] or a.get("unity_role") == "rest_action" for a in bpy.data.actions),
           "unexpected extra Action")
    action = matching[0]
    seen = set()
    for obj in collection.all_objects:
        animation = obj.animation_data
        if not animation:
            continue
        ensure(animation.action is None, "unexpected active action")
        for track in animation.nla_tracks:
            for strip in track.strips:
                if strip.action == action:
                    ensure(strip.mute and not track.mute and strip.repeat == 1. and not strip.use_animated_time
                           and abs(strip.scale - 1.) < 1e-6, "unexpected source time mapping")
                    strip.mute = False
                    seen.add(obj.get("unity_id"))
    owners = {curve["node"] for curve in clip["curves"]}
    ensure(seen == owners, "source Action is not assigned to every exact target Transform")
    scene = bpy.context.scene
    ensure(scene.render.fps == 30 and scene.render.fps_base == 1., "incorrect time base")
    scene.frame_start = 1
    # The exact source endpoint is verified at its original floating time.
    # The UI range spans the 42 frames on the original 30 Hz grid.
    end = clip["duration"] * 30 + 1
    ensure(math.isclose(end, 42., abs_tol=1e-5), "incorrect clip duration")
    scene.frame_end = round(end)
    scene.timeline_markers.new("Source start", frame=1)
    scene.timeline_markers.new("Source end (single pass)", frame=scene.frame_end)
    scene.frame_set(1)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active
                view.shading.type = "MATERIAL"
                view.shading.use_scene_lights = False
                view.shading.use_scene_world = False
                view.overlay.show_overlays = False
    return len(seen)



def portable_packs(spec):
    """Repack identical bytes under relative labels; never consult external files."""
    expected = {row["sha256"] for row in spec["images"].values()}
    seen = set()
    for image in bpy.data.images:
        if not image.packed_files:
            continue
        ensure(len(image.packed_files) == 1 and image.source == "FILE", "unexpected image packing")
        raw = bytes(image.packed_files[0].packed_file.data)
        check = sha256(raw).hexdigest()
        ensure(check in expected and check not in seen, "unexpected packed image bytes")
        seen.add(check)
        relative = "//" + check + ".png"
        image.filepath_raw = relative
        image.pack(data=raw, data_len=len(raw))
        ensure(image.filepath == relative and len(image.packed_files) == 1
               and image.packed_files[0].filepath == relative
               and sha256(bytes(image.packed_files[0].packed_file.data)).hexdigest() == check,
               "packed path or bytes changed")
    ensure(seen == expected and len(seen) == 2, "missing source images")

def build(stage, legacy):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from stage_manifest import verify_stage
    checked = verify_stage(stage, legacy)
    ensure(checked["legacy_package_sha256"] == "50e40ab6e0b8cf0bb51d51d0e35ce9f9f9a106775703b5d58e9041f0ff13b1af",
           "trusted legacy package differed")
    sys.path.insert(0, str(legacy))
    from gametoblend import blender_worker as worker

    bpy.context.preferences.filepaths.use_scripts_auto_execute = False
    spec, source = checked["spec"], checked["source"]
    ensure(spec["asset"]["id"] == SOURCE_ID and len(spec["actions"]) == 1 and source["status"] == "SOURCE_STAGE",
           "not the freshly checked Rusty stage")
    clip = spec["actions"][0]
    final, parked = stage / NAME, stage / "unpublished-rest.blend"
    ensure(not final.exists() and not final.is_symlink() and not parked.exists() and not parked.is_symlink(),
           "refusing to overwrite an existing file")
    worker.build(spec, stage, parked, CATALOG, "pack-images-v1")
    reopen = worker.validate(spec, parked, CATALOG)
    appended = worker.validate_append(spec, parked, CATALOG)
    ensure(set(reopen) == set(appended), "legacy rest validation changed on Append")

    bpy.ops.wm.open_mainfile(filepath=str(parked), use_scripts=False, load_ui=True)
    library, = [item for item in bpy.data.collections if item.get("unity_id") == SOURCE_ID]
    targets = activate_source(clip, library)
    portable_packs(spec)
    # Blender's fixed-size render output field may retain trailing bytes from
    # the temporary thumbnail path. Overwrite the full field before resetting.
    bpy.context.scene.render.filepath = "x" * 1023
    bpy.context.scene.render.filepath = "//"
    library["gdatb_pilot"] = "LEGACY_CHARACTER_PREVIEW"
    library["gdatb_ready"] = False
    library["gdatb_runtime_verified"] = False
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(final), compress=True)
    print("RUSTY_BUILT " + json.dumps({
        "sha256": sha(final), "status": "CANDIDATE_AWAITING_INDEPENDENT_QA",
        "manifest_sha256": checked["manifest_sha256"],
        "legacy_package_sha256": checked["legacy_package_sha256"],
        "targets": targets, "authored_actions": 1, "generated_rest_helpers": 1,
        "frame_begin": 1, "frame_end": 42, "fps": 30,
        "legacy_rest_checks": reopen, "legacy_rest_append": True,
    }, allow_nan=False), flush=True)


if __name__ == "__main__":
    try:
        stage, legacy = (Path(v).resolve(strict=True) for v in sys.argv[sys.argv.index("--") + 1:])
        build(stage, legacy)
    except Exception as error:
        print("HOLD: " + str(error), file=sys.stderr, flush=True)
        raise
