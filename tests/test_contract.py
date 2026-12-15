import hashlib
import struct
import tempfile
import unittest
from pathlib import Path

from game_direct_api.runtime.observer import parse_trace
from game_direct_api.cdn.client import validate_url
from game_direct_api.extraction.banks import inspect_bank
from game_direct_api.verification.manifest import verify_files

def chunk(tag, data):
    return tag + struct.pack("<I", len(data)) + data

class Contracts(unittest.TestCase):
    def test_trace(self):
        rows = parse_trace('openat(AT_FDCWD, "/game/a.wem", O_RDONLY) = 3\nopenat(AT_FDCWD, "/game/b.bnk", O_RDONLY) = -1 ENOENT')
        self.assertEqual([r["opened"] for r in rows], [True, False])
        self.assertEqual(rows[0]["path"], "/game/a.wem")
    def test_url(self):
        self.assertEqual(validate_url("https://assets.example.org/a", {"assets.example.org"}), "https://assets.example.org/a")
        for url in ("http://assets.example.org/a", "https://assets.example.org.evil/a", "https://x@assets.example.org/a"):
            with self.assertRaises(ValueError): validate_url(url, {"assets.example.org"})
    def test_bank(self):
        wav = b"RIFF" + struct.pack("<I", 4) + b"WAVE"
        bank = chunk(b"BKHD", b"\x87\0\0\0") + chunk(b"DIDX", struct.pack("<III", 25, 0, len(wav))) + chunk(b"DATA", wav)
        self.assertEqual(inspect_bank(bank)["media"][0]["id"],25)
        self.assertEqual(inspect_bank(bank[:-1])["status"], "invalid")
    def test_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); (p/"a").write_bytes(b"abc")
            rows=verify_files(p,[{"file":"a","sha256":hashlib.sha256(b"abc").hexdigest()},{"file":"../outside","sha256":"0"*64}])
            self.assertTrue(rows[0]["ok"]); self.assertFalse(rows[1]["ok"])

if __name__ == "__main__": unittest.main()

class EdgeContracts(unittest.TestCase):
    def test_custom_bank_layout(self):
        from game_direct_api.extraction.unity import custom_bank
        name=b"WwiseMain"
        bank=chunk(b"BKHD",b"\x87\0\0\0")
        raw=b"\0"*28+struct.pack("<I",len(name))+name+b"\0"*3+struct.pack("<I",len(bank))+bank
        self.assertEqual(custom_bank(raw),("WwiseMain",48,bank))
        self.assertIsNone(custom_bank(raw[:-1]))
    def test_extensionless_bundle(self):
        rows=parse_trace('openat(AT_FDCWD, "/game/StreamingAssets/Standalone/Bundles/base", O_RDONLY) = 5')
        self.assertEqual(len(rows),1)
    def test_symlink_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); (p/"a").write_bytes(b"abc"); (p/"link").symlink_to(p/"a")
            row={"file":"link","sha256":hashlib.sha256(b"abc").hexdigest()}
            self.assertFalse(verify_files(p,[row])[0]["ok"])
