from pathlib import Path

import pytest

from gametoblend import pipeline
from gametoblend.common import dump, read
from gametoblend.extract_worker import extract_inputs
from gametoblend.gui import result_rows
from tests.fixture import make_fixture
from tests.test_streamed_scene_diagnostics import write_scene


def install_source_worker(monkeypatch, source, recovery_worker=None):
    def worker(command, stage, log, **kwargs):
        if command[1] == pipeline.PROJECT / "gametoblend" / "extract_worker.py":
            request = read(stage / "input.json")
            dump(stage / "extraction.json", extract_inputs(source, stage, request))
            return 0
        if recovery_worker is not None and command[0] == pipeline.RECOVERY_MODEL:
            return recovery_worker(command, log)
        pytest.fail("Unexpected build or recovery worker")

    monkeypatch.setattr(pipeline, "check_isolation", lambda *args, **kwargs: None)
    monkeypatch.setattr(pipeline, "worker", worker)


@pytest.mark.parametrize("failure", ["launch", "copy"])
def test_optional_recovery_failure_does_not_discard_media_or_completed_recovery_logs(tmp_path, monkeypatch, failure):
    source = make_fixture(tmp_path / "source")
    cli = tmp_path / "fake-recovery"
    cli.touch(mode=0o700)
    monkeypatch.setattr(pipeline, "RECOVERY_MODEL", cli)
    monkeypatch.setattr(pipeline, "toolchain", lambda: "synthetic tools")

    def recover(command, log):
        mode = command[command.index("--mode") + 1]
        log.write_text(mode)
        if mode == "animator" and failure == "launch":
            raise OSError("synthetic worker launch failed")
        target = Path(command[command.index("--output") + 1])
        (target / "candidate.fbx").write_bytes(b"synthetic candidate")
        return 0

    if failure == "copy":
        copyfile = pipeline.shutil.copyfile

        def copy(src, dst):
            if src.suffix == ".fbx" and src.parent.name == "recovery-animators":
                dst.write_bytes(b"partial")
                raise OSError("synthetic recovery copy failed")
            return copyfile(src, dst)

        monkeypatch.setattr(pipeline.shutil, "copyfile", copy)
    install_source_worker(monkeypatch, source, recover)
    library, index = pipeline.run(source, tmp_path / "output", tmp_path / "history.db",
                                  "Synthetic", only="Signal Tone", recovery=True)
    assert index["summary"]["FILE"] > 0
    assert all((library / row["file"]).is_file() for row in index["entries"] if row["status"] == "FILE")
    recovery = index["recovery"]
    assert recovery["status"] == "HOLD" and recovery["code"] == "worker_failed"
    assert read(library / "HOLD" / "assetstudio-recovery.json") == recovery
    first, failed = recovery["exports"]
    assert (library / first["log"]).read_text() == "splitObjects"
    assert (library / first["files"][0]).read_bytes() == b"synthetic candidate"
    assert (library / failed["log"]).read_text().startswith("animator")
    assert failure in failed["error"] and failed["files"] == []
    assert not (library / "HOLD" / "AssetStudio" / "animators").exists()


@pytest.mark.parametrize("asset,status", [("Signal Tone", "FILE"), ("Survey Beacon", "HOLD")])
@pytest.mark.parametrize("version_output", ["exit 7", "exit 0", r"printf '\377'", r"printf '\377' >&2"])
def test_broken_blender_probe_blocks_builds_but_keeps_core_index(tmp_path, monkeypatch, asset, status, version_output):
    source = make_fixture(tmp_path / "source")
    blender = tmp_path / "blender"
    blender.write_text(f"#!/bin/sh\n{version_output}\n")
    blender.chmod(0o700)
    monkeypatch.setenv("GAMETOBLEND_BLENDER", str(blender))
    install_source_worker(monkeypatch, source)

    library, index = pipeline.run(source, tmp_path / "output", tmp_path / "history.db",
                                  "Synthetic", only=asset)

    entry = next(row for row in index["entries"] if row["name"] == asset)
    assert entry["status"] == status
    if status == "FILE":
        assert (library / entry["file"]).is_file()
    else:
        assert not list(library.rglob("*.blend"))
        assert "Blender" in " ".join(entry["reasons"])
        assert read(library / entry["report"]) == entry
    assert read(library / "asset_index.json") == index


def test_recovery_reports_streamed_scene_exclusion_without_touching_ordinary_outputs(tmp_path, monkeypatch):
    source = make_fixture(tmp_path / "source")
    write_scene(source / "unsupported.bundle")
    monkeypatch.setattr(pipeline, "toolchain", lambda: "synthetic tools")
    cli = tmp_path / "fake-recovery"
    cli.touch(mode=0o700)
    monkeypatch.setattr(pipeline, "RECOVERY_MODEL", cli)
    install_source_worker(monkeypatch, source)

    library, index = pipeline.run(source, tmp_path / "output", tmp_path / "history.db",
                                  "Synthetic", only="Signal Tone", recovery=True)

    assert index["summary"]["FILE"] > 0
    assert index["recovery"]["status"] == "HOLD"
    assert "unsupported.bundle" in index["recovery"]["reason"]
    assert "file" in index["recovery"]["reason"]
    assert read(library / "HOLD" / "assetstudio-recovery.json") == index["recovery"]


def test_gui_shows_recovery_as_a_separate_clickable_diagnostic():
    index = {"entries": [], "summary": {"HOLD": 0}, "recovery": {
        "status": "HOLD", "code": "worker_failed", "reason": "Synthetic failure", "exports": [],
    }}
    [(values, entry)] = result_rows(index)
    assert values[1] == "RECOVERY" and "Synthetic failure" in values[2]
    assert entry["report"] == "HOLD/assetstudio-recovery.json"
    assert index["summary"]["HOLD"] == 0


def test_recovery_sidecar_failure_keeps_core_output_and_links_to_index(tmp_path, monkeypatch):
    source = make_fixture(tmp_path / "source")
    monkeypatch.setattr(pipeline, "toolchain", lambda: "synthetic tools")
    monkeypatch.setattr(pipeline, "RECOVERY_MODEL", tmp_path / "missing-recovery-tool")
    install_source_worker(monkeypatch, source)
    dump_json = pipeline.dump

    def dump_with_failed_recovery_sidecar(path, value):
        if "assetstudio-recovery" in path.name:
            path.write_text("partial")
            raise OSError("synthetic sidecar failure")
        return dump_json(path, value)

    monkeypatch.setattr(pipeline, "dump", dump_with_failed_recovery_sidecar)
    library, index = pipeline.run(source, tmp_path / "output", tmp_path / "history.db",
                                  "Synthetic", only="Signal Tone", recovery=True)

    assert index["summary"]["FILE"] > 0
    assert all((library / row["file"]).is_file() for row in index["entries"] if row["status"] == "FILE")
    assert not (library / "HOLD" / "assetstudio-recovery.json").exists()
    assert not list((library / "HOLD").glob("*recovery*"))
    assert read(library / "asset_index.json") == index
    assert index["recovery"]["status"] == "HOLD"
    assert "sidecar failure" in index["recovery"]["report_error"]
    [(values, entry)] = [row for row in result_rows(index) if row[0][1] == "RECOVERY"]
    assert "sidecar failure" in values[2]
    assert entry["report"] == "asset_index.json"
