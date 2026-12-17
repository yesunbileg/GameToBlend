"""Check the real Blender CLI with source-free, editable animation fixtures."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "adapters/blender/retime_preview.py"
BLENDER = os.environ.get("BLENDER") or shutil.which("blender")


def fixture(mode, root):
    import bpy

    if mode == "verify":
        host = bpy.context.scene
        for label, first, last in (("Thirty", 13, 27), ("Sixty", 25, None)):
            path = root / f"{label}-24.blend"
            assert bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False) == {"FINISHED"}
            scene = bpy.context.scene
            assert (scene.render.fps, scene.render.fps_base, scene.frame_end) == (
                24, 1, last or first
            )
            assert bpy.data.collections[label]["status"] == "PREVIEW"
            image, = bpy.data.images
            assert image.packed_file and image.size[:] == (2, 2)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        host = bpy.context.scene
        assert host.render.fps == 24
        for label in ("Thirty", "Sixty"):
            path = root / f"{label}-24.blend"
            directory = str(path / "Collection") + os.sep
            assert bpy.ops.wm.append(directory=directory, filename=label, link=False) == {"FINISHED"}
        assert not any(obj.library for obj in bpy.data.objects)
        assert (host.render.fps, host.frame_start, host.frame_end) == (24, 1, 250)
        motion = {n: bpy.data.objects[n] for n in ("Thirty-Root", "Sixty-Root")}
        for take, native_end, scene_start, scene_end, value in (
            ("Walk", 16, 1, 13, 2), ("Idle", 17, 14, 26.8, 4), ("Slide", 61, 1, 25, 6)
        ):
            obj = motion["Sixty-Root" if take == "Slide" else "Thirty-Root"]
            strip, = [s for t in obj.animation_data.nla_tracks for s in t.strips if s.action.name == take]
            action = strip.action
            bag, = action.layers[0].strips[0].channelbags
            curve, = bag.fcurves
            assert action.is_editable and obj.is_editable
            assert [tuple(k.co) for k in curve.keyframe_points] == [(1.0, 0.0), (native_end, value)]
            assert [k.interpolation for k in curve.keyframe_points] == ["LINEAR", "LINEAR"]
            assert abs(strip.frame_start - scene_start) < 1e-6 and abs(strip.frame_end - scene_end) < 1e-5
            for frame, expected in ((scene_start, 0), ((scene_start + scene_end) / 2, value / 2), (scene_end, value)):
                host.frame_set(int(frame), subframe=frame % 1)
                dep = bpy.context.evaluated_depsgraph_get()
                assert abs(obj.evaluated_get(dep).location.x - expected) < 1e-5
        return

    for label, fps in (("Thirty", 30), ("Sixty", 60), ("Loop", 60), ("External", 60), ("Text", 60), ("Driver", 60), ("Sparse", 30)):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.fps = fps
        scene.render.fps_base = 1
        scene.frame_end = 16 if fps == 30 else 61
        c = bpy.data.collections.new(label)
        scene.collection.children.link(c)
        c.asset_mark()
        c["status"], c["runtime_verified"] = "PREVIEW", False
        obj = bpy.data.objects.new(f"{label}-Root", None)
        c.objects.link(obj)
        mesh = bpy.data.meshes.new("Surface")
        mesh.from_pydata([(0, 0, 0), (0, 1, 0), (0, 0, 1)], [], [(0, 1, 2)])
        body = bpy.data.objects.new("Body", mesh)
        c.objects.link(body)
        body.parent = obj
        image = bpy.data.images.new("Packed Swatch", 2, 2)
        image.pixels[:] = [1.0, 0.2, 0.1, 1.0] * 4
        image.pack()
        if label == "External":
            image.unpack(method="REMOVE")
            image.source, image.filepath = "FILE", "//missing.png"
        if label == "Text":
            bpy.data.texts.new("Refused").write("validation fixture, not executable code")
        material = bpy.data.materials.new("Surface")
        material.node_tree.nodes.new("ShaderNodeTexImage").image = image
        mesh.materials.append(material)
        if label == "Driver":
            obj.driver_add("location", 2).driver.expression = "1"
        anim = obj.animation_data_create()
        takes = (("Walk", 2), ("Idle", 4)) if fps == 30 else (("Slide", 6),)
        for i, (name, value) in enumerate(takes):
            a = bpy.data.actions.new(name)
            a["source_clip"] = f"{i + 1:064x}"
            a["source_fps"] = fps
            a["scope"] = "single_pass_local_transform"
            a["stop_seconds"] = (scene.frame_end + i - 1) / fps
            native_end = scene.frame_end + i
            a.use_frame_range, a.frame_start, a.frame_end = True, 1, native_end
            track = anim.nla_tracks.new(prev=anim.nla_tracks[-1] if i else None)
            slot = a.slots.new("OBJECT", obj.name)
            bag = a.layers.new("Source").strips.new(type="KEYFRAME").channelbag(slot, ensure=True)
            curve = bag.fcurves.new(data_path="location", index=i if label == "Sparse" else 0)
            for frame, y in ((1, 0), (native_end, value)):
                curve.keyframe_points.insert(frame, y).interpolation = "LINEAR"
            strip = track.strips.new(name, 1, a)
            strip.action_slot = slot
            strip.extrapolation, strip.influence = "NOTHING", 1
            track.mute = bool(i)
            if label == "Loop":
                strip.repeat = 2
        assert bpy.ops.wm.save_as_mainfile(filepath=str(root / f"{label}.blend"), compress=True) == {"FINISHED"}
    print("PLAYBACK24_FIXTURES_OK", flush=True)


@unittest.skipUnless(BLENDER, "set BLENDER to a Blender 5.3 executable")
class BlenderPlayback24(unittest.TestCase):
    def blender(self, script, *args):
        return subprocess.run(
            [BLENDER, "--background", "--factory-startup", "--disable-autoexec",
             "--threads", "1", "--python-exit-code", "2", "--python", str(script),
             "--", *map(str, args)],
            capture_output=True, text=True, timeout=45,
        )

    def digest(self, path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def convert(self, folder, label, fps, output, digest=None):
        src = folder / f"{label}.blend"
        return self.blender(
            SCRIPT, "--input", src, "--output", output, "--collection", label,
            "--source-fps", fps, "--source-sha256", digest or self.digest(src)
        )

    def test_native_cli_preserves_keys_seconds_and_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            result = self.blender(__file__, "build", folder)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("PLAYBACK24_FIXTURES_OK", result.stdout)
            for label, fps in (("Thirty", 30), ("Sixty", 60)):
                src = folder / f"{label}.blend"
                original = self.digest(src)
                out = folder / f"{label}-24.blend"
                result = self.convert(folder, label, fps, out)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertTrue(out.is_file(), result.stdout + result.stderr)
                self.assertEqual(self.digest(src), original)
                converted = self.digest(out)
                self.assertNotEqual(self.convert(folder, label, fps, out).returncode, 0)
                self.assertEqual(self.digest(out), converted)

            result = self.blender(__file__, "verify", folder)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            out = folder / "refuse.blend"
            for label, fps, digest, reason in (
                ("Thirty", 60, None, "declared native clock"),
                ("Thirty", 30, "f" * 64, "hash mismatch"),
                ("Loop", 60, None, "unsupported NLA timing"),
                ("External", 60, None, "external file paths"),
                ("Text", 60, None, "scripts or linked libraries"),
                ("Driver", 60, None, "non-object animation or drivers"),
                ("Sparse", 30, None, "sparse take overrides"),
            ):
                with self.subTest(label=label, fps=fps, digest=digest):
                    result = self.convert(folder, label, fps, out, digest)
                    self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertIn(reason, result.stdout + result.stderr)
                    self.assertFalse(out.exists())
            already = folder / "Thirty-24.blend"
            result = self.blender(
                SCRIPT, "--input", already, "--output", out, "--collection", "Thirty",
                "--source-fps", 30, "--source-sha256", self.digest(already),
            )
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("declared native clock", result.stdout + result.stderr)
            self.assertFalse(out.exists())
            target = folder / "absent.blend"
            out.symlink_to(target)
            result = self.convert(folder, "Sixty", 60, out)
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(out.is_symlink())
            self.assertFalse(target.exists())


if __name__ == "__main__":
    if "--" in sys.argv:
        mode, root = sys.argv[sys.argv.index("--") + 1:]
        fixture(mode, Path(root))
    else:
        unittest.main()
