"""Category override options flow through the CLI and decoder boundary."""
import json

import pytest

from gametoblend import cli, extract_worker, indexing, pipeline
from gametoblend.common import dump, read


def cli_input(tmp_path, command):
    source = tmp_path / "input"
    source.mkdir()
    (source / "native.bundle").write_bytes(b"UnityFS\0")
    overrides = tmp_path / "operator-only.json"
    args = [command, str(source), "--category-overrides", str(overrides)]
    if command == "run":
        args += ["--output", str(tmp_path / "out"), "--db", str(tmp_path / "history.db"),
                 "--permission-note", "Synthetic input"]
    return args, overrides


@pytest.mark.parametrize("command", ["run", "index"])
def test_bad_overrides_fail_before_worker_or_output(tmp_path, monkeypatch, capsys, command):
    args, overrides = cli_input(tmp_path, command)
    overrides.write_text("{invalid JSON", encoding="utf-8")

    def unexpected(*args, **kwargs):
        pytest.fail("Invalid category overrides should stop before invoking any worker or probing Blender")

    monkeypatch.setattr(indexing, "check_isolation", unexpected)
    monkeypatch.setattr(pipeline, "check_isolation", unexpected)
    monkeypatch.setattr(pipeline, "toolchain", unexpected)
    assert cli.main(args) == 1
    assert "categor" in capsys.readouterr().err.lower()
    assert not (tmp_path / "out").exists() and not (tmp_path / "history.db").exists()


@pytest.mark.parametrize("command", ["run", "index"])
def test_cli_stages_validated_mapping_not_config_path(tmp_path, monkeypatch, command):
    args, overrides = cli_input(tmp_path, command)
    mapping = {"0123456789abcdef01234567": "Objects"}
    overrides.write_text(json.dumps(mapping), encoding="utf-8")
    requests = []

    def worker(_command, stage, _log, **_options):
        requests.append(read(stage / "input.json"))
        dump(stage / "extraction.json", {
            "entries": [], "inventory": {"GameObject": 1}, "unity_versions": [], "errors": [],
        })
        return 0

    for module in (pipeline, indexing):
        monkeypatch.setattr(module, "check_isolation", lambda *args, **kwargs: None)
        monkeypatch.setattr(module, "worker", worker)
    monkeypatch.setattr(pipeline, "toolchain", lambda: "synthetic")
    assert cli.main(args) == (2 if command == "run" else 0)
    assert len(requests) == 1
    assert requests[0]["category_overrides"] == mapping
    assert overrides.name not in json.dumps(requests[0])


@pytest.mark.parametrize("mapping", [{}, {"0123456789abcdef01234567": "Objects"}])
def test_extract_worker_forwards_map_to_both_adapters_only_if_nonempty(tmp_path, monkeypatch, mapping):
    observed = {}

    def extract(*args, **kwargs):
        observed["native"] = kwargs
        return {"entries": [], "inventory": {}, "unity_versions": [], "errors": []}

    def prepare(*args, **kwargs):
        observed["package"] = kwargs
        return [], {}

    monkeypatch.setattr(extract_worker, "extract", extract)
    monkeypatch.setattr(extract_worker, "prepare", prepare)
    report = extract_worker.extract_inputs(tmp_path, tmp_path, {
        "files": {"unity-native": ["native.bundle"], "unity-package": ["editor.unitypackage"]},
        "category_overrides": mapping,
    })
    assert report["errors"] == []
    assert set(observed) == {"native", "package"}
    for kwargs in observed.values():
        if mapping:
            assert kwargs["category_overrides"] == mapping
        else:
            assert "category_overrides" not in kwargs


def test_run_rejects_experience_db_at_override_file(tmp_path, monkeypatch, capsys):
    args, overrides = cli_input(tmp_path, "run")
    overrides.write_text("{}", encoding="utf-8")
    db = tmp_path / "history.db"
    db.hardlink_to(overrides)

    def unexpected(*args, **kwargs):
        pytest.fail("Should reject a writable database that aliases the override config before probing Blender")

    monkeypatch.setattr(pipeline, "toolchain", unexpected)
    assert cli.main(args) == 1
    assert "database" in capsys.readouterr().err.lower()
    assert overrides.read_text(encoding="utf-8") == "{}"
    assert not (tmp_path / "out").exists()
