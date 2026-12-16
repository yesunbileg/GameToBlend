"""Opt-in real Blender readback. Every mutation is in memory; no save is performed."""

import hashlib
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path


class PortableActorTests(unittest.TestCase):
    @unittest.skipUnless(
        os.environ.get("GDATB_TEST_RIG_V2") and os.environ.get("BLENDER"),
        "requires fresh actor delivery and Blender",
    )
    def test_open_append_and_live_object_mutations(self):
        report = Path(os.environ["GDATB_TEST_RIG_V2"]).resolve(strict=True)
        job = subprocess.run(
            [
                os.environ["BLENDER"],
                "-b",
                "--factory-startup",
                "--disable-autoexec",
                "--threads",
                "1",
                "--python-exit-code",
                "91",
                "--python",
                str(Path(__file__).resolve()),
                "--",
                report,
                report.parent,
            ],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=180,
            check=False,
        )
        self.assertEqual(job.returncode, 0, job.stdout[-2400:])
        self.assertIn("PORTABLE_ACTORS_PASS", job.stdout)


def blender_check(report, folder):
    import bpy

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "adapters" / "blender"))
    from rig_portable import verify_actor

    if bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise ValueError("requires scripts off")
    rejected = []

    def reject(label):
        try:
            verify_actor(col, proof, True)
        except ValueError:
            rejected.append(label)
        else:
            raise AssertionError("accepted " + label)

    count = 0
    actor_docs = json.loads(report.read_bytes())
    for proof in actor_docs:
        file = folder / proof["file"]
        name = proof["collection"]

        def unchanged(path, digest):
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise AssertionError("artifact changed")

        unchanged(file, proof["sha256"])
        with bpy.data.libraries.load(str(file), link=False, assets_only=True) as (visible, _):
            if sorted(visible.actions) != sorted(d["name"] for d in proof["action_assets"]):
                raise AssertionError("missing discoverable Actions")
        bpy.ops.wm.open_mainfile(filepath=str(file), load_ui=False, use_scripts=False)
        col = bpy.data.collections[name]
        verify_actor(col, proof, False)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.wm.append(
            directory=str(file / "Collection") + os.sep,
            filename=name,
            link=False,
            do_reuse_local_id=False,
            use_recursive=True,
            clear_asset_data=False,
        )
        col = bpy.data.collections[name]
        verify_actor(col, proof, True)
        count += len(proof["action_assets"])
        print("PORTABLE_ACTOR", proof["profile"], len(proof["action_assets"]), flush=True)
        actions = list(bpy.data.actions)
        sparse = next((a for a in actions if json.loads(a["source_unkeyed_trs"])), None)
        if sparse and "missing rest metadata" not in rejected:
            saved = sparse["source_unkeyed_trs"]
            sparse["source_unkeyed_trs"] = "{}"
            reject("missing rest metadata")
            sparse["source_unkeyed_trs"] = saved
        if len(actions) == 1 and len(bpy.data.images) > 1 and "reassigned slot" not in rejected:
            action = actions[0]
            obj = next(o for o in col.objects if o.type == "EMPTY" and o.animation_data)
            track = obj.animation_data.nla_tracks[0]
            track.mute = True
            reject("lost live NLA")
            track.mute = False
            strip = track.strips[0]
            original = strip.action_slot
            strip.action_slot = next(slot for slot in action.slots if slot != original)
            reject("reassigned slot")
            strip.action_slot = original
            original_id = col["controller_id"]
            col["controller_id"] = "0" * 64
            reject("wrong controller")
            col["controller_id"] = original_id
            body = next(
                o
                for o in col.objects
                if o.type == "MESH" and o.get("source_renderer") == proof["renderer_id"]
            )
            modifier = body.modifiers[0]
            modifier.show_viewport = False
            reject("disabled armature")
            modifier.show_viewport = True
            job = proof["exchange"]["job"]
            nonbase = next(
                k
                for k in job["images"]
                if k != proof["checks"]["append"]["material_proof"][0]["main_texture_id"]
            )
            image = job["images"][nonbase]
            previous = image["output_sha256"]
            image["output_sha256"] = "0" * 64
            reject("changed non-base packed digest")
            image["output_sha256"] = previous
            signal = body.active_material.node_tree.nodes["_BloodTexture"]
            previous = signal.image
            signal.image = body.active_material.node_tree.nodes["_MainTex"].image
            reject("changed non-base texture binding")
            signal.image = previous
            verify_actor(col, proof, True)
            point = action.layers[0].strips[0].channelbags[0].fcurves[0].keyframe_points[0]
            point.co.y += 0.125
            reject("changed source key")
        unchanged(file, proof["sha256"])
    if count < 64 or len(actor_docs) < 8 or len(rejected) != 8:
        raise AssertionError((count, rejected))
    print("PORTABLE_ACTORS_PASS", len(actor_docs), count, rejected, flush=True)


if __name__ == "__main__" and "--" in sys.argv:
    blender_check(*(Path(s) for s in sys.argv[sys.argv.index("--") + 1 :]))
