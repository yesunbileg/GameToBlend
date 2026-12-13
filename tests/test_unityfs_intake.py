from io import BytesIO
import struct

import pytest
import UnityPy

from gametoblend.common import Hold
from tests.fixture import bundle, make_fixture


def mutate(payload, field, value):
    # Fixture owns this prefix and both version strings.
    header = 12
    header = payload.index(b"\0", header) + 1
    header = payload.index(b"\0", header) + 1
    offsets = {"size": (0, ">q"), "compressed": (8, ">I"), "expanded": (12, ">I"), "flags": (16, ">I")}
    offset, fmt = offsets[field]
    target = bytearray(payload)
    struct.pack_into(fmt, target, header + offset, value)
    return bytes(target)


@pytest.fixture
def beacons(tmp_path):
    return (make_fixture(tmp_path / "fixture") / "beacons.bundle").read_bytes()


@pytest.mark.parametrize("version", [7, 9])
def test_existing_beacon_fixture_admitted(tmp_path, beacons, version):
    from gametoblend.unityfs_intake import probe

    modified = beacons[:8] + struct.pack(">I", version) + beacons[12:]
    path = tmp_path / "beacons.bundle"
    path.write_bytes(modified)
    assert any(obj.type.name == "Mesh" for obj in UnityPy.load(BytesIO(modified)).objects)
    receipt = probe(path)
    assert receipt["format_version"] == version
    assert receipt["file_size"] == len(modified)
    assert receipt["compressed_metadata_bytes"] > 0
    assert receipt["metadata_at_end"] is True
    assert path.read_bytes() == modified


@pytest.mark.parametrize("at_end", [False, True])
def test_metadata_cannot_overlap_header_or_eof(tmp_path, beacons, at_end):
    from gametoblend.unityfs_intake import probe

    path = tmp_path / "bad.bundle"
    bad = mutate(beacons, "compressed", len(beacons) - 8)
    bad = mutate(bad, "flags", 0x80 if at_end else 0)
    path.write_bytes(bad)
    with pytest.raises(Hold, match="metadata.*range"):
        probe(path)


@pytest.mark.parametrize("cutoff", [8, 13, 34])
def test_truncated_header(tmp_path, beacons, cutoff):
    from gametoblend.unityfs_intake import probe

    path = tmp_path / "bad.bundle"
    path.write_bytes(beacons[:cutoff])
    with pytest.raises(Hold, match="truncated.*header"):
        probe(path)


def test_declared_size_exceeds_available_bytes(tmp_path, beacons):
    from gametoblend.unityfs_intake import probe

    path = tmp_path / "truncated.bundle"
    path.write_bytes(beacons[:-1])
    with pytest.raises(Hold, match="declared.*available"):
        probe(path)


def header_fields(path):
    from gametoblend.unityfs_intake import probe

    receipt = probe(path)
    return receipt["compressed_metadata_bytes"], receipt["declared_expanded_metadata_bytes"], receipt["flags"]


@pytest.mark.parametrize("size", [-1, -(2 ** 63), 0, 40])
def test_declared_size_must_hold_header_and_metadata(tmp_path, beacons, size):
    from gametoblend.unityfs_intake import probe

    path = tmp_path / "small.bundle"
    path.write_bytes(mutate(beacons, "size", size))
    with pytest.raises(Hold, match="declared size .* cannot hold"):
        probe(path)


@pytest.mark.parametrize("expanded", [0, 23, 2 ** 32 - 1])
def test_expanded_metadata_size_has_format_floor_and_budget(tmp_path, beacons, expanded):
    from gametoblend.unityfs_intake import probe

    path = tmp_path / "expanded.bundle"
    path.write_bytes(mutate(beacons, "expanded", expanded))
    with pytest.raises(Hold, match="expanded metadata size"):
        probe(path)


@pytest.mark.parametrize("compression", [2, 3])
def test_lz4_metadata_expansion_is_bounded_by_the_block_format(tmp_path, beacons, compression):
    from gametoblend.unityfs_intake import probe

    path = tmp_path / "lz4.bundle"
    path.write_bytes(beacons)
    compressed, _, flags = header_fields(path)
    flags = flags & ~0x3F | compression
    path.write_bytes(mutate(mutate(beacons, "flags", flags), "expanded", 255 * compressed))
    assert probe(path)["declared_expanded_metadata_bytes"] == 255 * compressed
    path.write_bytes(mutate(mutate(beacons, "flags", flags), "expanded", 255 * compressed + 1))
    with pytest.raises(Hold, match="LZ4 UnityFS metadata cannot expand"):
        probe(path)


def test_uncompressed_metadata_sizes_must_match(tmp_path):
    from gametoblend.unityfs_intake import probe

    path = tmp_path / "front.bundle"
    payload = bundle({"fixture.resS": (b"source bytes", 0)}, packer="none")
    path.write_bytes(payload)
    compressed, expanded, _ = header_fields(path)
    assert compressed == expanded
    path.write_bytes(mutate(payload, "expanded", expanded + 1))
    with pytest.raises(Hold, match="Uncompressed UnityFS metadata"):
        probe(path)


@pytest.mark.parametrize("compression", [4, 5, 0x3F])
def test_unsupported_metadata_compression_rejected(tmp_path, beacons, compression):
    from gametoblend.unityfs_intake import probe

    path = tmp_path / "compression.bundle"
    path.write_bytes(beacons)
    flags = header_fields(path)[2] & ~0x3F | compression
    path.write_bytes(mutate(beacons, "flags", flags))
    with pytest.raises(Hold, match="compression type"):
        probe(path)


@pytest.mark.parametrize("version", [0, 5])
def test_pre_unityfs_format_versions_rejected(tmp_path, beacons, version):
    from gametoblend.unityfs_intake import probe

    path = tmp_path / "old.bundle"
    path.write_bytes(beacons[:8] + struct.pack(">I", version) + beacons[12:])
    with pytest.raises(Hold, match="predates"):
        probe(path)


def test_other_bundle_signatures_delegated(tmp_path):
    from gametoblend.unityfs_intake import probe

    path = tmp_path / "legacy.bundle"
    path.write_bytes(b"UnityWeb\x00\x00")
    assert probe(path) is None


def test_front_metadata_admitted(tmp_path):
    from gametoblend.unityfs_intake import probe

    path = tmp_path / "front.bundle"
    payload = bundle({"fixture.resS": (b"source bytes", 0)}, packer="none")
    path.write_bytes(payload)
    assert probe(path)["metadata_at_end"] is False


def test_worker_preflights_truncated_bundle_without_invoking_unitypy(tmp_path, beacons, monkeypatch):
    from gametoblend.unity import extract

    source = tmp_path / "input"
    source.mkdir()
    stage = tmp_path / "stage"
    stage.mkdir()
    bad = beacons[:-1]
    (source / "bad.bundle").write_bytes(bad)
    (source / "valid.bundle").write_bytes(beacons)
    original = UnityPy.Environment.load_file
    calls = []

    def record(env, path, *args, **kwargs):
        calls.append(path)
        if str(path).endswith("bad.bundle"):
            raise AssertionError("UnityPy received a rejected input")
        return original(env, path, *args, **kwargs)

    monkeypatch.setattr(UnityPy.Environment, "load_file", record)
    found = extract(source, stage, {"unity-native": ["bad.bundle", "valid.bundle"]},
                    selected_file="valid.bundle", index_only=True)
    assert [str(path).rsplit("/", 1)[-1] for path in calls] == ["valid.bundle"]
    assert (source / "bad.bundle").read_bytes() == bad
    assert (source / "valid.bundle").read_bytes() == beacons
    assert any(entry["status"] == "SOURCE_PASS" for entry in found["entries"])
    refused, = found["input_diagnostics"]
    assert refused["source"] == "bad.bundle"
    assert refused["code"] == "unityfs_header_rejected"
    receipt, = found["input_evidence"]
    assert receipt["source"] == "valid.bundle"
    assert receipt["evidence_scope"] == "unityfs_header_only"


def test_recovery_does_not_retry_rejected_bundle_with_another_parser(tmp_path, beacons, monkeypatch):
    from gametoblend import pipeline
    from gametoblend.common import dump, read
    from gametoblend.unity import extract

    source = tmp_path / "rejected.bundle"
    source.write_bytes(beacons[:-1])
    monkeypatch.setattr(pipeline, "check_isolation", lambda *args, **kwargs: None)
    monkeypatch.setattr(pipeline, "toolchain", lambda: {})
    monkeypatch.setattr(pipeline, "recover_fbx", lambda *args: pytest.fail("unsafe fallback parser"))

    def extract_fixture(command, stage, log, *, source, extras, timeout):
        assert command[-2].name == "extract_worker.py" and not extras
        request = read(stage / "input.json")
        result = extract(source, stage, request["files"], selected_file=request["selected_file"])
        dump(stage / "extraction.json", result)
        return 0

    monkeypatch.setattr(pipeline, "worker", extract_fixture)
    final, index = pipeline.run(source, tmp_path / "out", tmp_path / "history.db",
                                "Synthetic fixture", recovery=True)
    assert index["summary"]["READY"] == 0 and index["summary"]["HOLD"] == 1
    assert index["recovery"]["status"] == "HOLD"
    assert index["recovery"]["code"] == "unityfs_header_rejected"
    assert read(final / "HOLD" / "assetstudio-recovery.json") == index["recovery"]
    assert source.read_bytes() == beacons[:-1]


def test_recovery_waits_when_worker_produced_no_intake_verdict(tmp_path, beacons, monkeypatch):
    from gametoblend import pipeline

    source = tmp_path / "unverified.bundle"
    source.write_bytes(beacons[:-1])
    monkeypatch.setattr(pipeline, "check_isolation", lambda *args, **kwargs: None)
    monkeypatch.setattr(pipeline, "toolchain", lambda: {})
    monkeypatch.setattr(pipeline, "worker", lambda *args, **kwargs: 1)
    monkeypatch.setattr(pipeline, "recover_fbx", lambda *args: pytest.fail("unverified fallback input"))

    _, index = pipeline.run(source, tmp_path / "out", tmp_path / "history.db",
                            "Synthetic fixture", recovery=True)
    assert index["recovery"]["status"] == "HOLD"
    assert index["recovery"]["code"] == "unityfs_intake_unverified"
    assert index["summary"]["READY"] == 0


def test_mixed_worker_preserves_good_inputs_and_rejection_evidence(tmp_path, beacons):
    from gametoblend.extract_worker import extract_inputs

    from .test_unitypackage import pack

    source = tmp_path / "input"
    source.mkdir()
    (source / "valid.bundle").write_bytes(beacons)
    (source / "bad.bundle").write_bytes(beacons[:-1])
    pack(source / "assets.unitypackage", include_list=False)
    stage = tmp_path / "stage"
    stage.mkdir()
    result = extract_inputs(source, stage, {
        "files": {"unity-native": ["valid.bundle", "bad.bundle"], "unity-package": ["assets.unitypackage"]},
        "index_only": True,
    })
    sources = {entry["source"]["file"] for entry in result["entries"]}
    assert sources == {"valid.bundle", "assets.unitypackage"}
    assert [item["source"] for item in result["input_evidence"]] == ["valid.bundle"]
    rejected, = result["input_diagnostics"]
    assert rejected["source"] == "bad.bundle" and rejected["code"] == "unityfs_header_rejected"
    assert result["errors"][0]["source"] == "bad.bundle"


def test_admitted_bundle_keeps_normal_recovery_route(tmp_path, beacons, monkeypatch):
    from gametoblend import pipeline
    from gametoblend.common import dump, read
    from gametoblend.extract_worker import extract_inputs

    source = tmp_path / "admitted.bundle"
    source.write_bytes(beacons)
    monkeypatch.setattr(pipeline, "check_isolation", lambda *args, **kwargs: None)
    monkeypatch.setattr(pipeline, "toolchain", lambda: {})

    def worker(command, stage, log, *, source, extras, timeout):
        assert command[-2].name == "extract_worker.py" and not extras
        dump(stage / "extraction.json", extract_inputs(source, stage, read(stage / "input.json")))
        return 0

    monkeypatch.setattr(pipeline, "worker", worker)
    called = []
    monkeypatch.setattr(pipeline, "recover_fbx", lambda *args: called.append(args) or {"status": "HOLD"})
    _, index = pipeline.run(source, tmp_path / "out", tmp_path / "db.sqlite",
                            "Synthetic fixture", only="No matching asset", recovery=True)
    assert len(called) == 1 and called[0][3] == source.name
    receipt, = index["input_evidence"]
    assert receipt["source"] == source.name
