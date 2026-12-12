import hashlib
import json
from pathlib import Path

import pytest

from gametoblend import pipeline
from gametoblend.common import dump, file_hash, read
from gametoblend.learning import Experience


RECIPES = ("pack-images-v1", "pack-all-v1")


class QualifiedHistory:
    def compatible(self, *_args):
        return RECIPES


@pytest.mark.parametrize("missing", ["hashes", "file", "preview"])
def test_incomplete_success_record_retries_next_recipe(tmp_path, monkeypatch, missing):
    stage = tmp_path / "stage"
    stage.mkdir()
    library = tmp_path / "library"
    (library / "logs").mkdir(parents=True)
    (library / "previews").mkdir()
    (library / "HOLD").mkdir()
    uid = "123456789abc"
    entry = {"status": "BUILD", "id": uid, "name": "Lamp", "category": "Objects",
             "spec": "asset.json", "features": {}}
    blend, thumbnail = stage / "lamp.blend", stage / "lamp.png"
    blend.write_bytes(b"synthetic verified Blender candidate")
    thumbnail.write_bytes(b"synthetic verified thumbnail candidate")
    calls = []

    def fake_worker(command, *_args, **_kwargs):
        _, request, outcome = command[-3:]
        [job] = read(stage / request)
        calls.append(job["recipe"])
        record = {"id": uid, "checks": sorted(pipeline.required_checks({}, {})), "catalog": job["catalog"], "file": blend.name, "preview": thumbnail.name,
                  "hashes": {"blend": file_hash(blend), "preview": file_hash(thumbnail)}}
        if len(calls) == 1:
            record.pop(missing)
        dump(stage / outcome, [record])
        return 0

    monkeypatch.setattr(pipeline, "blender_executable", lambda: Path("/synthetic/blender"))
    monkeypatch.setattr(pipeline, "worker", fake_worker)
    attempts = pipeline.compile_assets([entry], stage, library, {"Objects": "catalog"},
                                       QualifiedHistory(), "run", "tools", "revision", None, 30,
                                       lambda _msg: None, pytest.fail)
    pipeline.install_outputs([entry], library, stage)

    assert calls == list(RECIPES)
    assert [row[4] for row in attempts] == ["FAIL", "PASS"]
    assert missing in entry["attempts"][0]["error"]
    assert entry["status"] == "READY"
    assert entry["recipe"] == RECIPES[1]
    assert (library / entry["file"]).read_bytes() == blend.read_bytes()
    assert (library / entry["preview"]).read_bytes() == thumbnail.read_bytes()


@pytest.mark.parametrize(("product", "defect"), [
    ("blend", "missing"), ("blend", "hash"),
    ("preview", "missing"), ("preview", "hash"),
])
def test_invalid_candidate_pair_retries_qualified_recipe(tmp_path, monkeypatch, product, defect):
    stage, library = tmp_path / "staging", tmp_path / "library"
    stage.mkdir()
    library.mkdir()
    for folder in ("Objects", "previews", "HOLD"):
        (library / folder).mkdir()
    tools, revision = "synthetic-toolchain", "synthetic-revision"
    history = Experience(tmp_path / "experience.sqlite")
    history.qualify(tools, revision, {"pack-all-v1": {"synthetic": True}})
    monkeypatch.setattr(pipeline, "blender_executable", lambda: tmp_path / "blender")

    def synthetic_worker(argv, cwd, log, **kwargs):
        _, request, result = argv[-3:]
        (job,) = json.loads((cwd / request).read_text())
        first = job["recipe"] == "pack-images-v1"
        record = {"id": job["id"], "checks": sorted(pipeline.required_checks({}, {})), "catalog": job["catalog"], "provenance": {}, "hashes": {}}
        for kind, field, extension in (("blend", "file", ".blend"), ("preview", "preview", ".png")):
            name = job["recipe"] + extension
            payload = name.encode()
            record[field] = name
            record["hashes"][kind] = hashlib.sha256(payload).hexdigest()
            if not (first and product == kind and defect == "missing"):
                (cwd / name).write_bytes(payload)
            if first and product == kind and defect == "hash":
                record["hashes"][kind] = "0" * 64
        (cwd / result).write_text(json.dumps([record]))
        return 0

    monkeypatch.setattr(pipeline, "worker", synthetic_worker)
    entry = {"id": "owned-synthetic", "name": "Synthetic", "status": "BUILD", "category": "Objects",
             "spec": "synthetic.json", "features": {}}
    attempts = pipeline.compile_assets(
        [entry], stage, library, {"Objects": "synthetic-catalog"}, history, "synthetic-run",
        tools, revision, None, 10, lambda _: None, pytest.fail,
    )

    assert [(attempt[3], attempt[4]) for attempt in attempts] == [
        ("pack-images-v1", "FAIL"), ("pack-all-v1", "PASS"),
    ]
    pipeline.install_outputs([entry], library, stage)
    assert entry["status"] == "READY"
    assert entry["recipe"] == "pack-all-v1"
    assert (library / entry["file"]).read_bytes() == b"pack-all-v1.blend"
    assert (library / entry["preview"]).read_bytes() == b"pack-all-v1.png"
