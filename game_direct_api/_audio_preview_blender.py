"""Trusted Blender driver for exact, packed local audio; never executes blend scripts."""
import hashlib
import json
from pathlib import Path
import sys

import bpy

mode, spec, input_file, output = sys.argv[sys.argv.index("--")+1:]
e = json.loads(Path(spec).read_text())
source, target = Path(input_file), Path(output)
label = e["event"]


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def verify(sc):
    check(not bpy.context.preferences.filepaths.use_scripts_auto_execute, "scripts enabled")
    check(not bpy.data.texts and not any(d.library for d in bpy.data.sounds), "linked content")
    check(sc.name == label and sc.render.fps == e["fps"] and sc.render.fps_base == 1
          and sc.frame_start == 1 and sc.frame_end == e["frames"], "wrong audio timeline")
    strip, = sc.sequence_editor.strips
    check(strip.type == "SOUND" and strip.name == label and not strip.mute and strip.volume == 1
          and strip.channel == 1 and strip.show_waveform and strip.frame_final_start == 1
          and strip.frame_duration == e["frames"], "wrong audio strip")
    check(strip.sound.samplerate == e["rate"] and strip.sound.packed_file is not None
          and sha(strip.sound.packed_file.data) == e["wav_sha256"], "changed packed audio")
    relative = "//" + label + ".wav"
    # Append can expand an original relative display path. It must resolve only
    # to the absent sibling of the relocated blend, never to its source WAV.
    allowed = {relative}
    if mode == "append":
        allowed.add(str(source.with_name(label + ".wav")))
    check(strip.sound.filepath in allowed and not Path(bpy.path.abspath(strip.sound.filepath)).exists(),
          "unexpected or linked sound file")
    # Playback verified from a relocated copy with no WAV at the transient original path.
    return strip


if mode == "make":
    check(sha(source.read_bytes()) == e["wav_sha256"], "changed source WAV")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.name = label
    sc.render.fps, sc.render.fps_base = e["fps"], 1.0
    sc.frame_start, sc.frame_end = 1, e["frames"]
    sc["scope"] = "PREVIEW: pinned source media, no game runtime or Wwise bus/mix verification"
    sc["source_event_id"], sc["source_media_id"] = str(e["event_id"]), str(e["media_id"])
    ed = sc.sequence_editor_create()
    strip = ed.strips.new_sound(label, str(source), 1, 1)
    strip.show_waveform = strip.select = True
    ed.active_strip = strip
    check(bpy.ops.file.pack_all() == {"FINISHED"}, "pack failed")
    # Blender saves fixed-length path fields; a plain shorter assignment
    # can leave their old private-directory suffix in the serialized bytes.
    strip.sound.filepath = "x" * 1023
    strip.sound.filepath = "//" + label + ".wav"
    sc.render.filepath = "x" * 1023
    sc.render.filepath = "//"
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "FILE_BROWSER" and space.params:
                    space.params.directory = b"x" * 2048
                    space.params.directory = b"//"
    strip.sound.name = label
    verify(sc)
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            area.type = "SEQUENCE_EDITOR"
            area.spaces.active.view_type = "SEQUENCER"
    check(not target.exists(), "output exists")
    check(bpy.ops.wm.save_as_mainfile(filepath=str(target), compress=False, relative_remap=True) == {"FINISHED"}, "save failed")
else:
    if mode == "reopen":
        check(bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False, use_scripts=False)
              == {"FINISHED"}, "reopen failed")
    elif mode == "append":
        bpy.ops.wm.read_factory_settings(use_empty=True)
        with bpy.data.libraries.load(str(source), link=False) as (found, dest):
            check(found.scenes == [label], "missing or extra scene")
            dest.scenes = [label]
        bpy.context.window.scene = dest.scenes[0]
    else:
        raise ValueError("unsupported audio verification mode")
    verify(bpy.context.scene)
    check(bpy.ops.sound.mixdown(filepath=str(target), check_existing=False, container="WAV",
                               codec="PCM", format="F32" if e["format"] == 3 else "S16",
                               channels="MONO", mixrate=e["rate"]) == {"FINISHED"}, "mixdown failed")
