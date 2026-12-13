from pathlib import Path

from gametoblend import pipeline
from gametoblend.indexing import source_index
from tests.fixture import make_fixture


def test_index_cache_is_invalidated_by_source_changes(tmp_path):
    source = make_fixture(tmp_path / "input")
    options = {"only": "Survey Beacon", "cache_db": tmp_path / "index.sqlite"}
    cold = source_index(source, **options)
    warm = source_index(source, **options)
    assert not cold["cache_hit"] and warm["cache_hit"]
    assert cold["entries"] == warm["entries"]
    with (source / "beacons.bundle").open("ab") as file:
        file.write(b"x")
    assert not source_index(source, **options)["cache_hit"]


def test_verified_reuse_checks_pair_hashes_and_source(tmp_path, monkeypatch):
    source = make_fixture(tmp_path / "input")
    args = source, tmp_path / "out", tmp_path / "history.sqlite", "test inputs"
    path, report = pipeline.run(*args, only="Survey Beacon")
    assert report["summary"]["READY"] == 1
    original = pipeline.compile_assets
    calls = []

    def observe(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(pipeline, "compile_assets", observe)
    same, same_report = pipeline.run(*args, only="Survey Beacon")
    assert path == same and same_report == report and not calls
    artifact = path / report["entries"][0]["file"]
    artifact.write_bytes(b"creator's changed bytes")
    rebuilt, _ = pipeline.run(*args, only="Survey Beacon")
    assert path != rebuilt and calls == [1] and artifact.read_bytes() == b"creator's changed bytes"
    forced, _ = pipeline.run(*args, only="Survey Beacon", rebuild=True)
    assert forced != rebuilt and calls == [1, 1]
    assert Path(forced).is_dir()


def test_new_search_reuses_only_verified_scene_exclusions_and_rechecks_changes(tmp_path, monkeypatch):
    from gametoblend import indexing
    from gametoblend.common import read
    from tests.test_streamed_scene_diagnostics import write_scene

    source = make_fixture(tmp_path / "input")
    scene = source / "unrelated.bundle"
    write_scene(scene)
    db = tmp_path / "history.sqlite"
    first = source_index(source, only="Survey Beacon", cache_db=db)
    initial, = first["input_diagnostics"]
    original = indexing.worker
    exclusions = []

    def capture(command, stage, log, **options):
        exclusions.append(read(stage / "input.json").get("scene_exclusions", {}))
        return original(command, stage, log, **options)

    monkeypatch.setattr(indexing, "worker", capture)
    second = source_index(source, only="Calibration Beacon", cache_db=db)
    assert exclusions == [{scene.name: initial["evidence"]}]
    assert not second["cache_hit"] and second["input_diagnostics"] == [initial]
    write_scene(scene, marked=False)
    third = source_index(source, only="Survey Beacon", cache_db=db)
    assert not third["cache_hit"] and not exclusions[-1]
    assert not third.get("input_diagnostics") and "999" in third["errors"][0]["reason"]


def test_changed_file_inventory_during_index_never_becomes_a_cache_hit(tmp_path, monkeypatch):
    from gametoblend import indexing

    source = make_fixture(tmp_path / "input")
    extra = source / "new.resS"
    db = tmp_path / "reuse.sqlite"
    original = indexing.worker

    def add_dependency(*args, **kwargs):
        code = original(*args, **kwargs)
        extra.write_bytes(b"new input")
        return code

    monkeypatch.setattr(indexing, "worker", add_dependency)
    assert not source_index(source, only="Survey Beacon", cache_db=db)["cache_hit"]
    extra.unlink()
    monkeypatch.setattr(indexing, "worker", original)
    assert not source_index(source, only="Survey Beacon", cache_db=db)["cache_hit"]


def test_corrupt_cache_exclusions_are_not_used(tmp_path):
    from gametoblend.cache import remember_scenes, scene_options, SCENE_CODE
    from gametoblend.learning import Experience

    store = Experience(tmp_path / "reuse.sqlite")
    record = {"source": "scene", "code": SCENE_CODE, "evidence": [
        {"container_chain": ["part"], "field": "m_IsStreamedSceneAssetBundle", "value": True},
    ]}
    remember_scenes(store, "source", {"input_diagnostics": [record]})
    assert scene_options(store, "source")["scene_exclusions"]["scene"] == record["evidence"]
    receipt = store.cached("scene-exclusions", "source")
    receipt["flags"]["other.bundle"] = record["evidence"]
    store.remember("scene-exclusions", "source", receipt)
    assert not scene_options(store, "source")


def test_shared_stream_byte_change_and_new_namesake_invalidate_publication(tmp_path):
    from hashlib import sha256
    from os import utime

    from tests import fixture
    from tests.test_native_payload_integrity import GREEN, RED, scene, stream_texture, write_files

    src = tmp_path / "source"
    data = scene()
    stream_texture(data, "paint.resS")
    # Two GameObjects share one material and its non-local streamed texture.
    data.update({
        201: ("GameObject", fixture.game_object("Painted panel sibling", 202, 203, 204)),
        202: ("Transform", fixture.transform(201)),
        203: ("MeshFilter", {"m_GameObject": fixture.ptr(201), "m_Mesh": fixture.ptr(5)}),
        204: ("MeshRenderer", {**data[4][1], "m_GameObject": fixture.ptr(201)}),
    })
    stream = src / "a/paint.resS"
    write_files(src, {"a/paint.assets": fixture.serialize(data), "a/paint.resS": GREEN})
    args = src, tmp_path / "out", tmp_path / "history.sqlite", "synthetic test inputs"

    def owners(report):
        return [row for row in report["entries"] if row["source"]["class"] == "GameObject"]

    def assert_owners(report, pixels):
        rows = owners(report)
        assert len(rows) == 2
        for row in rows:
            assert row["status"] == "READY", row
            ref, = (dep for dep in row["dependencies"].values() if dep["class"] == "Texture2D")
            assert ref["stream_info"]["sha256"] == sha256(pixels).hexdigest()

    cold, report = pipeline.run(*args, only="Painted panel")
    assert_owners(report, GREEN)
    assert pipeline.run(*args, only="Painted panel") == (cold, report)

    before = stream.stat()
    stream.write_bytes(RED)
    utime(stream, ns=(before.st_atime_ns, before.st_mtime_ns))
    after = stream.stat()
    assert (after.st_size, after.st_mtime_ns) == (before.st_size, before.st_mtime_ns)
    changed, report = pipeline.run(*args, only="Painted panel")
    assert changed != cold
    assert_owners(report, RED)

    # A namesake elsewhere changes the source snapshot, not the authored sibling payload.
    write_files(src, {"c/paint.resS": GREEN})
    namesake, report = pipeline.run(*args, only="Painted panel")
    assert namesake not in (cold, changed)
    assert_owners(report, RED)

    stream.unlink()
    rejected, report = pipeline.run(*args, only="Painted panel")
    assert rejected not in (cold, changed, namesake)
    rows = owners(report)
    assert len(rows) == 2
    assert all(row["status"] == "HOLD" and "Missing or ambiguous streamed payload" in str(row["reasons"])
               for row in rows)
