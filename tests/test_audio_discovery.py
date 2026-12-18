import gzip
import struct
from hashlib import sha256

from gametoblend.audio_discovery import discover, inspect_payload, parse_bank, runtime_paths


def chunk(tag, data):
    return tag + struct.pack("<I", len(data)) + data


def wave():
    fmt = struct.pack("<HHIIHH", 1, 1, 8000, 16000, 2, 16)
    body = b"WAVE" + chunk(b"fmt ", fmt) + chunk(b"data", b"\0\0" * 8)
    return chunk(b"RIFF", body)


def test_initialization_is_not_audio():
    bank = chunk(b"BKHD", b"\0" * 32) + chunk(b"HIRC", b"\0" * 4)
    assert parse_bank(bank)["status"] == "bank_no_embedded_media"


def test_media_bank_and_invalid_ranges():
    audio = wave()
    bank = chunk(b"BKHD", b"\0" * 32) + chunk(b"DIDX", struct.pack("<III", 123, 0, len(audio))) + chunk(b"DATA", audio)
    assert parse_bank(bank)["media"][0]["id"] == 123
    assert parse_bank(bank)["status"] == "bank_embedded_media"
    assert parse_bank(bank[:-1])["status"] == "invalid_bank"
    invalid = chunk(b"BKHD", b"\0" * 32) + chunk(b"DIDX", struct.pack("<III", 123, 1, len(audio))) + chunk(b"DATA", audio)
    assert parse_bank(invalid)["status"] == "invalid_bank"


def test_embedded_wave_and_compressed_payload():
    audio = wave()
    hits = inspect_payload(b"noise" + audio + b"suffix")
    assert [(h["offset"], h["length"], h["status"]) for h in hits] == [(5, len(audio), "wave_container")]
    hits = inspect_payload(gzip.compress(audio))
    assert hits[0]["compression"] == ["gzip"]
    assert not inspect_payload(b"fake RIFF" + b"\0" * 30)


def test_read_only_and_provenance(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    f = source / "unknown"
    f.write_bytes(b"prefix" + wave())
    before = f.stat().st_mtime_ns
    report = discover(source, unity=False)
    hit = report["findings"][0]
    assert hit["source"] == "unknown"
    assert hit["source_sha256"] == sha256(f.read_bytes()).hexdigest()
    assert f.stat().st_mtime_ns == before
    assert report["coverage"]["unity_enabled"] is False


def test_runtime_success_and_failure():
    log = '123 openat(AT_FDCWD, "/game/Media/1.wem", O_RDONLY) = 5\n123 openat(AT_FDCWD, "/game/missing.bnk", O_RDONLY) = -1 ENOENT (No such file or directory)\n'
    rows = runtime_paths(log)
    assert rows[0]["opened"] is True
    assert rows[1]["opened"] is False


def test_cli_exposes_discovery(tmp_path, capsys):
    import json
    from gametoblend.cli import main

    (tmp_path / "audio").write_bytes(wave())
    assert main(["audio-discovery", str(tmp_path), "--no-unity"]) == 0
    assert json.loads(capsys.readouterr().out)["findings"][0]["status"] == "wave_container"


def test_parallel_matches_serial(tmp_path):
    from gametoblend.audio_discovery import discover_parallel

    (tmp_path / "audio").write_bytes(wave())
    (tmp_path / "init").write_bytes(chunk(b"BKHD", b"\0" * 32))
    a, b = discover_parallel(tmp_path, 2), discover(tmp_path)
    assert a["coverage"] == b["coverage"]
    assert sorted(a["findings"], key=lambda x:x["source"]) == sorted(b["findings"], key=lambda x:x["source"])
    assert a["errors"] == b["errors"]
