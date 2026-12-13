"""Synthetic, tiny single-page DXT5 atlas. No player data or engine runtime."""

import hashlib
import json
from types import SimpleNamespace as NS

import pytest
from UnityPy.streams import EndianBinaryReader

from scripts import audit_unlisted_sprites as audit

CAB = "CAB-" + "c" * 32
ARCHIVE = f"archive:/{CAB}/{CAB}"
SPRITE = -9007199254740993
KEY = ({f"data[{i}]": i for i in range(4)}, 42)
PAYLOAD = b"0123456789abcdef"


def ptr(pid, fid=0):
    return {"m_FileID": fid, "m_PathID": pid}


def obj(kind, pid, **fields):
    return NS(path_id=pid, type=NS(name=kind), parse_as_dict=lambda: fields)


def atlas(pid, packed, texture):
    render = {"texture": ptr(texture), "alphaTexture": ptr(0), "textureRect": {"x": 7}}
    return obj("SpriteAtlas", pid, m_PackedSprites=[packed], m_RenderDataMap=[(KEY, render)])


def texture(pid, streamed):
    data = {"offset": 0, "size": 0, "path": ""}
    if streamed:
        data = {"offset": 2, "size": 16, "path": ARCHIVE + ".resS"}
    return obj("Texture2D", pid, m_Width=4, m_Height=4, m_TextureFormat=12, m_MipCount=1,
               m_ImageCount=1, m_CompleteImageSize=16, m_StreamData=data,
               **{"image data": b"" if streamed else PAYLOAD})


@pytest.fixture
def sample(tmp_path, monkeypatch):
    scene = NS(externals=[NS(path=ARCHIVE, guid=bytes(16))], objects={
        1: obj("PreloadData", 1, m_Assets=[ptr(SPRITE, 1)], m_Dependencies=["other", "owner"]),
        2: atlas(2, ptr(SPRITE, 1), 3), 3: texture(3, False),
    })
    owner = NS(objects={
        SPRITE: obj("Sprite", SPRITE, m_SpriteAtlas=ptr(-5), m_RenderDataKey=KEY,
                    m_RD={"texture": ptr(0), "alphaTexture": ptr(0), "secondaryTextures": []}),
        -5: atlas(-5, ptr(SPRITE), 6), 6: texture(6, True),
    })
    files = {b"scene": {"shared": scene},
             b"owner": {CAB: owner, CAB + ".resS": EndianBinaryReader(b"xx" + PAYLOAD + b"tail")}}
    for raw in files:
        (tmp_path / raw.decode()).write_bytes(raw)
    monkeypatch.setattr(audit, "decode_bundle", files.__getitem__)
    declaration = {"member": ["shared"], "file_id": 1, "address": ARCHIVE, "guid": "0"*32,
                   "classification": "physically_present_not_manifest_reachable", "owner": "owner"}
    report = {
        "schema": "gametoblend.streamed_scene_ownership_audit.v1",
        "counts": {"scene_linked_no_ordinary_root": 1},
        "bundles": [{"source": "scene", "source_sha256": hashlib.sha256(b"scene").hexdigest(),
                     "members": [{"chain": ["shared"], "externals": [ARCHIVE]}],
                     "classification": "scene_linked_no_ordinary_root", "companion_member": ["shared"]}],
        "dependency_owner_census": {
            "counts": {audit.UNLISTED: 1},
            "manifest_issues": {}, "owner_issues": {}, "bundles": {"scene": [declaration]},
            "input_sha256": {"owner": hashlib.sha256(b"owner").hexdigest()},
        },
    }
    return NS(root=tmp_path, scene=scene, owner=owner, files=files, report=report,
              declaration=declaration, run=lambda: audit.trace(tmp_path, report))


def test_cli_reports_both_paths_signed_ids_and_exact_slice_without_admitting_export(sample, monkeypatch, capsys):
    path = sample.root / "census.json"
    path.write_text(json.dumps(sample.report))
    monkeypatch.setattr("sys.argv", ["audit", str(sample.root), str(path)])
    audit.main()
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "matched"
    assert result["ordinary_export_admission"] == "blocked"
    assert result["external_dependency_closure"] == "not_verified"
    assert result["counts"] == {"declarations": 1, "matched_declarations": 1, "matched_pairs": 1,
                                 "matched_sprites": 1}
    row, = result["records"]
    assert row["sprite_path_id"] == "-9007199254740993"
    assert row["status"] == "matched"
    assert row["preload_dependency"] == {"name": "owner", "index": 1}
    assert row["owner_texture"]["offset"] == 2
    assert row["scene_texture"]["storage"] == "inline"
    assert row["owner_texture"]["sha256"] == row["scene_texture"]["sha256"] == hashlib.sha256(PAYLOAD).hexdigest()


@pytest.mark.parametrize("failure", [
    "guid", "address", "path_id", "type", "preload", "duplicate", "backlink", "missing_key",
    "duplicate_key", "alpha", "stream_path", "negative_offset", "truncated", "mixed_storage",
    "wrong_format", "wrong_size", "extra_texture", "changed_owner", "changed_scene",
])
def test_never_counts_incomplete_or_ambiguous_evidence(sample, failure):
    scene, owner = sample.scene.objects, sample.owner.objects
    atlas_data = owner[-5].parse_as_dict()
    tex = owner[6].parse_as_dict()
    match failure:
        case "guid":
            sample.scene.externals[0].guid = b"x"*16
        case "address":
            sample.scene.externals[0].path = "archive:/other/" + CAB
        case "path_id":
            owner[SPRITE].path_id += 1
        case "type":
            owner[SPRITE].type.name = "Material"
        case "preload":
            scene[1].parse_as_dict()["m_Assets"] = []
        case "duplicate":
            scene[2].parse_as_dict()["m_PackedSprites"] *= 2
        case "backlink":
            atlas_data["m_PackedSprites"] = [ptr(SPRITE, 1)]
        case "missing_key":
            owner[SPRITE].parse_as_dict()["m_RenderDataKey"] = (KEY[0], 43)
        case "duplicate_key":
            atlas_data["m_RenderDataMap"] *= 2
        case "alpha":
            atlas_data["m_RenderDataMap"][0][1]["alphaTexture"] = ptr(6)
        case "stream_path":
            tex["m_StreamData"]["path"] = "other/" + CAB + ".resS"
        case "negative_offset":
            tex["m_StreamData"]["offset"] = -1
        case "truncated":
            sample.files[b"owner"][CAB+".resS"] = EndianBinaryReader(b"xx"+PAYLOAD[:-1])
        case "mixed_storage":
            tex["image data"] = PAYLOAD
        case "wrong_format":
            tex["m_TextureFormat"] = 10
        case "wrong_size":
            tex["m_Width"] = 8
        case "extra_texture":
            owner[SPRITE].parse_as_dict()["m_RD"]["secondaryTextures"] = [ptr(6)]
        case "changed_owner":
            (sample.root / "owner").write_bytes(b"owner2")
        case "changed_scene":
            (sample.root / "scene").write_bytes(b"scene2")
    result = sample.run()
    assert result["counts"]["matched_declarations"] == result["counts"]["matched_pairs"] == 0
    row, = result["records"]
    assert row["status"] == "unverified" and row["reason"]


@pytest.mark.parametrize("change", ["texture", "render_data"])
def test_different_source_evidence_is_retained_and_not_counted(sample, change):
    if change == "texture":
        sample.scene.objects[3].parse_as_dict()["image data"] = PAYLOAD[::-1]
    else:
        sample.scene.objects[2].parse_as_dict()["m_RenderDataMap"][0][1]["textureRect"]["x"] += 1
    result = sample.run()
    row, = result["records"]
    assert row["status"] == "different"
    assert row["scene_texture"]["sha256"] == hashlib.sha256(PAYLOAD[::-1] if change == "texture" else PAYLOAD).hexdigest()
    assert row["owner_texture"]["sha256"] == hashlib.sha256(PAYLOAD).hexdigest()
    assert result["counts"]["matched_declarations"] == 0


def test_skips_listed_and_refuses_incomplete_owner_census(sample):
    sample.declaration["classification"] = "direct_manifest"
    sample.report["dependency_owner_census"]["counts"] = {"direct_manifest": 1}
    assert not sample.run()["records"]
    sample.report["dependency_owner_census"]["owner_issues"] = {"bad": "EOFError"}
    with pytest.raises(ValueError):
        sample.run()


@pytest.mark.parametrize("problem", [
    "missing_targets", "missing_scene", "duplicate_scene", "stale_scene_total", "stale_external_total",
    "missing_external", "duplicate_external", "changed_address", "wrong_id", "non_integer_total",
])
def test_reconciles_census_scope_before_tracing(sample, problem):
    report = sample.report
    census = report["dependency_owner_census"]
    scene = report["bundles"][0]
    rows = census["bundles"]["scene"]
    match problem:
        case "missing_targets":
            # Filtered out a scene; both tables agree, but the original totals do not.
            scene["members"][0]["externals"] = []
            rows.clear()
        case "missing_scene":
            census["bundles"]["other"] = []
        case "duplicate_scene":
            report["bundles"].append(dict(scene))
            report["counts"][scene["classification"]] = 2
        case "stale_scene_total":
            report["counts"][scene["classification"]] = 2
        case "stale_external_total":
            census["counts"] = {"direct_manifest": 1}
        case "missing_external":
            scene["members"][0]["externals"].append("another")
        case "duplicate_external":
            rows.append(dict(sample.declaration, classification="direct_manifest"))
            census["counts"]["direct_manifest"] = 1
        case "changed_address":
            scene["members"][0]["externals"][0] = "another"
        case "wrong_id":
            sample.declaration["file_id"] = True
        case "non_integer_total":
            census["counts"][audit.UNLISTED] = True
    with pytest.raises(ValueError, match="census"):
        sample.run()


def test_cli_no_targets_is_not_a_matched_audit(sample, monkeypatch, capsys):
    sample.declaration["classification"] = "direct_manifest"
    sample.report["dependency_owner_census"]["counts"] = {"direct_manifest": 1}
    path = sample.root / "listed.json"
    path.write_text(json.dumps(sample.report))
    monkeypatch.setattr("sys.argv", ["audit", str(sample.root), str(path)])
    with pytest.raises(SystemExit) as err:
        audit.main()
    assert err.value.code == 2
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "no_targets" and result["records"] == []
    assert result["ordinary_export_admission"] == "blocked"
    assert result["external_dependency_closure"] == "not_verified"


def test_cli_rejects_duplicate_census_keys(sample, monkeypatch, capsys):
    path = sample.root / "ambiguous.json"
    path.write_text('{"counts": {}, ' + json.dumps(sample.report)[1:])
    monkeypatch.setattr("sys.argv", ["audit", str(sample.root), str(path)])
    with pytest.raises(SystemExit) as err:
        audit.main()
    assert err.value.code == 2 and "duplicate census key" in capsys.readouterr().err


@pytest.mark.parametrize("dependencies", [
    None, "owner", [1], [], ["OTHER-OWNER"], ["other/owner"], ["owner", "owner"],
])
def test_owner_leaf_must_have_one_exact_preload_witness(sample, dependencies):
    preload = sample.scene.objects[1].parse_as_dict()
    if dependencies is None:
        del preload["m_Dependencies"]
    else:
        preload["m_Dependencies"] = dependencies
    result = sample.run()
    assert result["status"] == "incomplete"
    assert result["counts"]["matched_declarations"] == 0
    assert result["records"][0]["status"] == "unverified"
    assert result["ordinary_export_admission"] == "blocked"
