"""Driver contracts with mock processes; no real game or Blender required."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from adapters.blender import export_static as driver
if __package__:
    from .test_static_proof import key, make_packet
else:
    from test_static_proof import key, make_packet

OWNER, RENDERER = key(1), key(4)
DATA = b"mock Blender bytes"


def sha(data):
    return hashlib.sha256(data).hexdigest()


class ExportStatic(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "source folder"
        self.source.mkdir()
        self.dest = self.root / "asset folder"
        self.steps = []
        self.fault = None

    def mock_run(self, argv, **options):
        argv = list(map(str, argv))
        self.assertTrue(options["check"])
        self.assertFalse(options.get("shell", False))
        if argv[0] == "native":
            self.assertEqual(argv[1:-1], ["static-packet", str(self.source), OWNER, RENDERER])
            self.steps.append("packet")
            packet = Path(argv[-1])
            packet.mkdir()
            self.manifest, self.selection, self.authored = make_packet(packet)
            self.digest = sha((packet / "manifest.json").read_bytes())
            out = dict(status="STATIC_INPUT", manifest_sha256=self.digest, runtime_verified=False,
                       owner_id=OWNER, renderer_id=RENDERER,
                       mesh_id=self.manifest["mesh_id"], texture_id=self.manifest["texture_id"])
            if self.fault == "packet":
                out["manifest_sha256"] = "0" * 64
            return subprocess.CompletedProcess(argv, 0, json.dumps(out).encode())
        self.assertEqual(argv[0], "blender")
        for required in ("--factory-startup", "--disable-autoexec", "--background"):
            self.assertIn(required, argv)
        self.assertEqual(argv[argv.index("--python-exit-code") + 1], "91")
        self.assertEqual(Path(argv[argv.index("--python") + 1]).name, "preview_static.py")
        mode, packet, asset, *rest = argv[argv.index("--") + 1:]
        self.steps.append(mode)
        if mode == "export":
            Path(asset).write_bytes(DATA)
            if self.fault == "export":
                raise subprocess.CalledProcessError(91, argv)
        else:
            self.assertEqual(mode, "verify")
            self.assertEqual(Path(asset).read_bytes(), DATA)
            slot = self.authored["slots"][0]
            shader = next(a for a in self.selection["linked"] if a["id"] == slot["shader_id"])
            tint = next(c["rgba"] for c in slot["colors"] if c["property"] == "_StandaloneColor")
            texture = self.manifest["texture"]
            material = dict(width=texture["width"], height=texture["height"],
                            color_space="sRGB" if texture["color_space"] else "Non-Color",
                            material_id=slot["material_id"], texture_id=self.manifest["texture_id"],
                            packed_sha256=self.manifest["files"]["texture.png"], property="_MainTex",
                            shader_sha256=shader["sha256"], tint_property="_StandaloneColor",
                            tint=tint, cull="Back", mapping="wzdiffuse-v1")
            report = dict(self.manifest, schema="gdatb.static.receipt.v1", status="STATIC_PREVIEW",
                          sha256=sha(DATA), manifest_sha256=self.digest, ready=False,
                          runtime_verified=False, checks=["scripts_off_reopen", "fresh_object_append"],
                          material_views=1, material=material)
            if self.fault == "wrong-size":
                material["width"] += 1
            if self.fault == "missing-size":
                del material["height"]
            if self.fault == "color-space":
                material["color_space"] = "incorrect"
            if self.fault == "packed-bytes":
                material["packed_sha256"] = "0" * 64
            if self.fault == "shader":
                material["shader_sha256"] = "0" * 64
            if self.fault == "tint":
                material["tint"] = [1.0] * 4
            if self.fault == "texture":
                material["texture_id"] = "0" * 64
            if self.fault == "mapping":
                material["mapping"] = "generic"
            if self.fault == "variant":
                material["tint_property"] = "_Color"
            if self.fault == "cull":
                material["cull"] = "Off"
            if self.fault == "identity":
                report["owner_id"] = "0" * 64
            if self.fault == "digest":
                Path(asset).write_bytes(b"changed")
            if self.fault == "ready":
                report["ready"] = True
            if self.fault == "collision":
                self.dest.mkdir()
            if self.fault == "receipt":
                return subprocess.CompletedProcess(argv, 0)
            Path(rest[0]).write_text(json.dumps(report))
        return subprocess.CompletedProcess(argv, 0)

    def export(self):
        with patch.object(driver.subprocess, "run", side_effect=self.mock_run):
            return driver.export_static("native", "blender", self.source, OWNER, RENDERER, self.dest)

    def test_publishes_verified_pair_only(self):
        result = self.export()
        self.assertEqual(self.steps, ["packet", "export", "verify"])
        self.assertEqual({p.name for p in self.dest.iterdir()}, {"asset.blend", "receipt.json"})
        self.assertEqual((self.dest / "asset.blend").read_bytes(), DATA)
        self.assertEqual(result["sha256"], sha(DATA))
        self.assertFalse(result["ready"])
        self.assertEqual(list(self.source.iterdir()), [])

    def test_failed_stage_never_publishes(self):
        for self.fault in ("packet", "export", "identity", "digest", "ready", "receipt"):
            self.dest = self.root / self.fault
            with self.subTest(fault=self.fault):
                with self.assertRaises((OSError, ValueError, subprocess.CalledProcessError)):
                    self.export()
                self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_mismatched_shader_proof_never_publishes(self):
        for self.fault in ("shader", "tint", "texture", "mapping", "variant", "cull",
                           "wrong-size", "missing-size", "color-space", "packed-bytes"):
            self.dest = self.root / self.fault
            with self.subTest(fault=self.fault):
                with self.assertRaisesRegex(ValueError, "shader proof"):
                    self.export()
                self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_existing_or_in_source_output_rejected_before_work(self):
        self.dest.mkdir()
        for self.dest in (self.dest, self.source / "export", self.source / ".."):
            with self.assertRaises((OSError, ValueError)):
                self.export()
        self.assertFalse(self.steps)

    def test_empty_directory_racing_publication_is_preserved(self):
        self.fault = "collision"
        with self.assertRaises(FileExistsError):
            self.export()
        self.assertEqual(list(self.dest.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
