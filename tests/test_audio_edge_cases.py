import base64
import hashlib

import pytest

from tests.test_audio_integrity import read_audio


# 20 ms of generated mono silence, encoded by FFmpeg/libopus. No test-time codec dependency.
OGG_OPUS = base64.b64decode(
    "T2dnUwACAAAAAAAAAAB7syXrAAAAABvO1xcBE09wdXNIZWFkAQE4AYC7AAAAAABPZ2dTAAAAAAAA"
    "AAAAAHuzJesBAAAAYic7YgE9T3B1c1RhZ3MMAAAATGF2ZjYxLjcuMTAzAQAAAB0AAABlbmNvZGVy"
    "PUxhdmM2MS4xOS4xMDEgbGlib3B1c09nZ1MABPgEAAAAAAAAe7Ml6wIAAAB355eUAgMD+P/++P/+"
)


def test_ogg_exports_original_bytes(tmp_path):
    entry, stage = read_audio(tmp_path, OGG_OPUS)
    assert entry["status"] == "FILE"
    assert entry["staged_file"].endswith(".ogg")
    assert (stage / entry["staged_file"]).read_bytes() == OGG_OPUS
    assert entry["file_meta"]["sha256"] == hashlib.sha256(OGG_OPUS).hexdigest()


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(b"OggS", id="magic-only"),
        pytest.param(OGG_OPUS[:-7], id="truncated-segment-table"),
        pytest.param(OGG_OPUS[:-1], id="truncated-final-packet"),
        pytest.param(OGG_OPUS[:-35], id="complete-pages-without-eos"),
    ],
)
def test_incomplete_ogg_does_not_get_published(tmp_path, payload):
    entry, stage = read_audio(tmp_path, payload)
    assert entry["status"] == "HOLD", entry
    assert "Ogg" in entry["reasons"][0]
    assert not list((stage / "files").iterdir())
