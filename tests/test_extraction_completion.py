import pytest

from gametoblend import pipeline
from gametoblend.common import dump, file_hash


@pytest.mark.parametrize("exit_status", [0, 124, -9])
def test_only_completed_extraction_can_publish_file(tmp_path, monkeypatch, exit_status):
    source = tmp_path / "synthetic.bundle"
    source.write_bytes(b"UnityFS\0 synthetic ownership fixture")

    def simulated_worker(command, stage, log, **kwargs):
        assert command[1].name == "extract_worker.py"
        log.write_text(f"Simulated worker exit {exit_status}.")
        product = stage / "test.wav"
        product.write_bytes(b"test product bytes")
        dump(stage / "extraction.json", {
            "entries": [{"id": "dev-synthetic-id", "name": "Synthetic clip", "category": "Audio",
                         "status": "FILE", "file_meta": {"sha256": file_hash(product)},
                         "staged_file": product.name}],
            "inventory": {"AudioClip": 1}, "unity_versions": [], "errors": [],
        })
        return exit_status

    monkeypatch.setattr(pipeline, "worker", simulated_worker)
    monkeypatch.setattr(pipeline, "check_isolation", lambda *args, **kwargs: None)
    monkeypatch.setattr(pipeline, "toolchain", lambda: "fixture")
    library, index = pipeline.run(source, tmp_path / "out", tmp_path / "history.db", "Synthetic test")
    [entry] = index["entries"]
    if exit_status:
        assert entry["status"] == "HOLD"
        assert f"exit {exit_status}" in " ".join(entry["reasons"])
        assert index["inventory"] == {}
        assert list((library / "Audio").iterdir()) == []
    else:
        assert entry["status"] == "FILE"
        assert (library / entry["file"]).read_bytes() == b"test product bytes"
