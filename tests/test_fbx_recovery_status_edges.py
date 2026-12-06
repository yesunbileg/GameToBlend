from pathlib import Path

import pytest

from gametoblend import pipeline
from gametoblend.common import read


@pytest.mark.parametrize(
    ("animator_payload", "animator_exit", "expected_code"),
    [
        (None, 0, "empty_fbx"),
        (b"synthetic unvalidated candidate", 0, "validation_required"),
        (b"synthetic partial candidate", 124, "worker_failed"),
    ],
)
def test_recovery_does_not_count_empty_output_as_fbx(
    tmp_path, monkeypatch, animator_payload, animator_exit, expected_code
):
    source = tmp_path / "source"
    stage = tmp_path / "stage"
    library = tmp_path / "library"
    for folder in (source, stage, library / "logs", library / "HOLD"):
        folder.mkdir(parents=True)
    available = tmp_path / "fake-cli"
    available.touch(mode=0o700)
    monkeypatch.setattr(pipeline, "RECOVERY_MODEL", available)

    def worker(command, stage_dir, log, **kwargs):
        assert stage_dir == stage
        destination = Path(command[command.index("--output") + 1])
        mode = command[command.index("--mode") + 1]
        log.write_text(mode)
        if mode == "splitObjects":
            (destination / "aborted.FBX").touch()
            (destination / "texture.png").write_bytes(b"synthetic texture")
            return 0
        if animator_payload is not None:
            (destination / "candidate.fbx").write_bytes(animator_payload)
        return animator_exit

    monkeypatch.setattr(pipeline, "worker", worker)
    messages = []
    result = pipeline.recover_fbx(stage, library, source, "fixture.bundle", None, 30, messages.append)

    assert result["status"] == "HOLD"
    assert result["code"] == expected_code
    assert result == read(library / "HOLD" / "assetstudio-recovery.json")
    objects, animators = result["exports"]
    assert objects["files"] == ["HOLD/AssetStudio/objects/texture.png"]
    assert objects["discarded_empty_files"] == ["aborted.FBX"]
    assert not list(library.rglob("aborted.FBX"))
    assert animators["exit"] == animator_exit
    if animator_payload is None:
        assert animators["files"] == []
        assert any("empty FBX" in message for message in messages)
    else:
        [candidate] = animators["files"]
        assert candidate.startswith("HOLD/AssetStudio/")
        assert (library / candidate).read_bytes() == animator_payload
