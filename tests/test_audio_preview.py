import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class AudioPreviewTest(unittest.TestCase):
    def test_bad_decoder_pin_fails_closed_through_cli(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source = root / "Source"
            source.mkdir()
            output = root / "new"
            decoder = root / "decoder"
            decoder.write_text("not executable")
            decoder.chmod(0o700)
            cmd = [
                sys.executable, "-m", "game_direct_api", "audio-preview",
                "--source", str(source), "--output", str(output), "--decoder", str(decoder),
                "--binary", sys.executable, "--blender", sys.executable,
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 2)
            self.assertIn("decoder SHA-256 mismatch", result.stderr)
            self.assertEqual(sorted(p.name for p in root.iterdir()), ["Source", "decoder"])

    def test_source_symlink_is_rejected_through_cli(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "source").mkdir()
            alias = root / "alias"
            alias.symlink_to(root / "source", target_is_directory=True)
            output = root / "new"
            result = subprocess.run(
                [sys.executable, "-m", "game_direct_api", "audio-preview", "--source", str(alias),
                 "--output", str(output), "--decoder", sys.executable],
                capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("invalid input directory", result.stderr)
            self.assertFalse(output.exists())

    def test_prior_audio_clip_cannot_masquerade_as_pinned_bundle(self):
        from game_direct_api.audio_preview import EVENTS, select_wem
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            event = EVENTS[0]
            bundle = root / "mognol/StreamingAssets/Standalone/Bundles" / event["member"]
            bundle.parent.mkdir(parents=True)
            bundle.write_bytes(b"RIFFold-export-will-not-be-reused")
            with self.assertRaisesRegex(ValueError, "source SHA-256 mismatch"):
                select_wem(root, event, Path(sys.executable), root)
            self.assertFalse((root / "selected.wem").exists())

    def test_privacy_gate_rejects_known_and_generic_paths(self):
        from game_direct_api.audio_preview import require_portable_blend
        with tempfile.TemporaryDirectory() as d:
            blend = Path(d) / "audio.blend"
            own = Path("/srv/authorized-personal-work-area")
            blend.write_bytes(b"BLENDER\x00//clip.wav\x00")
            self.assertEqual(require_portable_blend(blend, [own]),
                             {"linux": 0, "desktop": 0, "file_uri": 0})
            for private in (b"/workspace/private", str(own).encode()):
                blend.write_bytes(b"BLENDER\x00" + private + b"\x00")
                with self.subTest(private=private), self.assertRaisesRegex(ValueError, "private path"):
                    require_portable_blend(blend, [own])

    def test_wav_identity_and_no_duplicate_data(self):
        from game_direct_api.audio_preview import pcm
        sample = struct.pack("<f", 1.125)
        fmt = struct.pack("<HHIIHH", 3, 1, 24000, 96000, 4, 32)
        body = b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt + b"data\x04\x00\x00\x00" + sample
        riff = lambda b: b"RIFF" + struct.pack("<I", len(b)) + b
        self.assertEqual(pcm(riff(body)), ((3, 24000, 32), sample))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            pcm(riff(body + b"data\x04\x00\x00\x00" + sample))
