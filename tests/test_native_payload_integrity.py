"""Serialized Unity payloads must have a unique identity and a provable layout."""
from hashlib import sha256
from types import SimpleNamespace

import pytest
from PIL import Image
from UnityPy.enums import TextureFormat

from gametoblend.common import Hold
from gametoblend.unity import UnityCache, UnityGraph, extract, property_map
from tests import fixture as f


GREEN = bytes((0, 255, 0, 255)) * 16
RED = bytes((255, 0, 0, 255)) * 16


def scene():
    shader = f.filled(f.version_tree("Shader"))
    shader["m_ParsedForm"]["m_Name"] = "Standard"
    return {
        1: ("GameObject", f.game_object("Painted panel", 2, 3, 4)),
        2: ("Transform", f.transform(1)),
        3: ("MeshFilter", {"m_GameObject": f.ptr(1), "m_Mesh": f.ptr(5)}),
        4: ("MeshRenderer", {"m_GameObject": f.ptr(1), "m_Enabled": True,
                             "m_Materials": [f.ptr(41), f.ptr(41)],
                             "m_LightmapIndex": 65535, "m_LightmapIndexDynamic": 65535}),
        5: ("Mesh", f.model("Panel mesh")),
        40: ("Shader", shader),
        41: ("Material", f.material("Paint", (1, 1, 1, 1), texture=100)),
        100: ("Texture2D", {
            "m_Name": "Paint image", "m_Width": 4, "m_Height": 4,
            "m_ImageCount": 1, "m_TextureDimension": 2, "m_MipCount": 1, "m_ColorSpace": 1,
            "m_TextureFormat": int(TextureFormat.RGBA32), "m_CompleteImageSize": len(GREEN),
            "image data": GREEN,
        }),
    }


def stream_texture(data, path, offset=0, size=len(GREEN)):
    data[100][1].update({"image data": b"", "m_StreamData": {"path": path, "offset": offset, "size": size}})


def write_files(root, files):
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def run_scene(root, data, resources=None, *, index_only=False, preview=False):
    resources = resources or {}
    write_files(root, {"a/paint.assets": f.serialize(data), **resources})
    stage = root / "stage"
    stage.mkdir()
    result = extract(root, stage, {"unity-native": ["a/paint.assets"], "unity-resource": list(resources)},
                     index_only=index_only, material_preview=preview)
    assert not result["errors"]
    return {row["source"]["class"]: row for row in result["entries"]}


@pytest.mark.parametrize(("reference", "target"), [
    ("../b/paint.resS", "b/paint.resS"),
    (r"..\b\paint.resS", "b/paint.resS"),
    ("./nested/paint.resS", "a/nested/paint.resS"),
    ("nested/paint.resS", "a/nested/paint.resS"),
    ("paint.resS", "a/paint.resS"),
])
@pytest.mark.parametrize("index_only", [True, False])
def test_stream_selects_authored_payload_and_reports_source_bytes(tmp_path, reference, target, index_only):
    data = scene()
    stream_texture(data, reference, offset=3)
    resources = {"a/paint.resS": b"123" + RED, "b/paint.resS": b"123" + RED,
                 target: b"123" + GREEN + b"extra"}
    rows = run_scene(tmp_path, data, resources, index_only=index_only)
    owner, image = rows["GameObject"], rows["Texture2D"]
    assert owner["status"] == ("SOURCE_PASS" if index_only else "BUILD"), owner
    ref, = (r for r in owner["dependencies"].values() if r["class"] == "Texture2D")
    assert ref["stream"] == [target]
    expected = {"reference": reference, "offset": 3, "size": len(GREEN)}
    if not index_only:
        expected["sha256"] = sha256(GREEN).hexdigest()
        with Image.open(tmp_path / "stage" / image["staged_file"]) as pixels:
            assert pixels.tobytes() == GREEN
    assert ref["stream_info"] == image["file_meta"]["stream_info"] == expected


@pytest.mark.parametrize(("reference", "offset", "size"), [
    ("../missing/paint.resS", 0, 64), ("../../paint.resS", 0, 64),
    (r"..\missing\paint.resS", 0, 64), ("/a/paint.resS", 0, 64),
    ("C:/a/paint.resS", 0, 64), ("archive:/unknown/paint.resS", 0, 64),
    ("./paint.resS", 1, 64), ("./paint.resS", 0, 0),
])
@pytest.mark.parametrize("index_only", [True, False])
def test_explicit_stream_never_falls_back_or_reads_past_end(tmp_path, reference, offset, size, index_only):
    data = scene()
    stream_texture(data, reference, offset=offset, size=size)
    rows = run_scene(tmp_path, data, {"a/paint.resS": RED}, index_only=index_only, preview=True)
    for row in (rows["GameObject"], rows["Texture2D"]):
        assert row["status"] == "HOLD", row
        assert reference in str(row["reasons"][0])
    assert not list((tmp_path / "stage" / "images").iterdir())


@pytest.mark.parametrize("resources", [{"b/paint.resS": RED}, {"b/paint.resS": RED, "c/paint.resS": GREEN}])
def test_nonlocal_bare_stream_is_rejected(tmp_path, resources):
    # A bare loose stream path names a sibling of its serialized file, even with one namesake elsewhere.
    data = scene()
    stream_texture(data, "paint.resS")
    rows = run_scene(tmp_path, data, resources)
    assert rows["GameObject"]["status"] == "HOLD"
    assert "Missing or ambiguous streamed payload paint.resS" in rows["GameObject"]["reasons"][0]


@pytest.mark.parametrize(("alias", "sibling"), [(f.CAB, True), (f.CAB, False), ("wrong-CAB", True)])
def test_archive_alias_only_resolves_inside_owning_chain(tmp_path, alias, sibling):
    data = scene()
    path = f"archive:/{alias}/{f.RES}"
    stream_texture(data, path)
    members = {f.CAB: (f.serialize({100: data[100]}), 4)}
    if sibling:
        members[f.RES] = (GREEN, 0)
    outer = f.bundle({"inner.bundle": (f.bundle(members), 0), f.RES: (RED, 0)})
    write_files(tmp_path, {"nested.bundle": outer, f.RES: RED})
    graph = UnityGraph(tmp_path, ["nested.bundle", f.RES])
    assert not graph.errors
    reader, = graph.readers
    cache = UnityCache(graph, tmp_path)
    if not sibling or alias != f.CAB:
        with pytest.raises(Hold, match=alias):
            cache.texture(reader)
        return
    image = cache.texture(reader)
    assert image["stream"] == ["nested.bundle", "inner.bundle", f.RES]
    assert image["stream_info"]["sha256"] == sha256(GREEN).hexdigest()


def test_texture_index_checks_bounds_without_reading_the_range(tmp_path):
    data = scene()
    stream_texture(data, "paint.resS", offset=5)
    write_files(tmp_path, {"paint.assets": f.serialize({100: data[100]})})
    graph = UnityGraph(tmp_path, ["paint.assets"])
    reader, = graph.readers
    # The indexed resource intentionally has no read_bytes method.
    graph.resources["paint.ress"].append(("paint.resS", (), SimpleNamespace(Length=5 + len(GREEN))))
    cache = UnityCache(graph, tmp_path, index_only=True)
    assert cache.texture(reader)["stream"] == ["paint.resS"]


def test_mesh_and_audio_use_exact_relative_payloads(tmp_path):
    data = scene()
    mesh = data[5][1]
    vertices = mesh["m_VertexData"]["m_DataSize"]
    mesh["m_VertexData"]["m_DataSize"] = b""
    mesh["m_StreamData"] = {"path": "../b/data.resS", "offset": 0, "size": len(vertices)}
    tone = f.tone()
    data[50] = ("AudioClip", {
        "m_Name": "Tone", "m_Channels": 1, "m_Frequency": 8000, "m_Length": .2,
        "m_Resource": {"m_Source": r"..\b\data.resS", "m_Offset": len(vertices), "m_Size": len(tone)},
    })
    payload = vertices + tone
    rows = run_scene(tmp_path, data, {"a/data.resS": bytes(len(payload)), "b/data.resS": payload})
    assert rows["GameObject"]["status"] == "BUILD", rows["GameObject"]
    ref, = (r for r in rows["GameObject"]["dependencies"].values() if r["class"] == "Mesh")
    assert ref["stream"] == ["b/data.resS"]
    assert ref["stream_info"]["sha256"] == sha256(vertices).hexdigest()
    audio = rows["AudioClip"]
    assert audio["status"] == "FILE", audio
    assert audio["file_meta"]["stream"] == ["b/data.resS"]
    assert audio["file_meta"]["stream_info"]["sha256"] == sha256(tone).hexdigest()
    assert (tmp_path / "stage" / audio["staged_file"]).read_bytes() == tone


@pytest.mark.parametrize("first", [False, True])
@pytest.mark.parametrize("preview", [False, True])
def test_duplicate_texture_slot_preserves_both_pointer_identities(tmp_path, first, preview):
    data = scene()
    slots = data[41][1]["m_SavedProperties"]["m_TexEnvs"]
    slots.insert(0 if first else 1, ("_MainTex", slots[0][1] | {"m_Texture": f.ptr(0)}))
    row = run_scene(tmp_path, data, preview=preview)["GameObject"]
    assert row["status"] == "HOLD", row
    reason = row["reasons"][0]
    assert all(value in reason for value in ("Paint", "PathID 41", "_MainTex", "PathID 0", "PathID 100"))


@pytest.mark.parametrize(("table", "key", "value"), [
    ("m_Floats", "_Glossiness", .5),
    ("m_Colors", "_Color", {"r": 1, "g": 0, "b": 0, "a": 1}),
    ("m_Ints", "_Mode", 1),
    ("m_Ints", "_Metallic", 1),
])
def test_repeated_or_conflicting_typed_keys_hold_before_shader_planning(tmp_path, table, key, value):
    data = scene()
    props = data[41][1]["m_SavedProperties"]
    if key == "_Mode":
        props[table].append((key, 0))
    props[table].append((key, value))
    row = run_scene(tmp_path, data, index_only=True, preview=True)["GameObject"]
    assert row["status"] == "HOLD", row
    assert all(value in row["reasons"][0] for value in ("Paint", "PathID 41", key, table))


def test_normalized_property_names_cannot_silently_repeat():
    with pytest.raises(Hold, match="_Glossiness"):
        property_map([(SimpleNamespace(name="_Glossiness"), 1), ("_Glossiness", 1)])


def test_single_null_texture_and_consistent_mixed_scalar_are_valid(tmp_path):
    data = scene()
    props = data[41][1]["m_SavedProperties"]
    props["m_TexEnvs"][0][1]["m_Texture"] = f.ptr(0)
    props["m_Floats"].append(("_Mode", 0.))
    props["m_Ints"].append(("_Mode", 0))
    row = run_scene(tmp_path, data)["GameObject"]
    assert row["status"] == "BUILD", row
    assert row["features"]["images"] == 0


@pytest.mark.parametrize("index_only", [False, True])
@pytest.mark.parametrize(("overrides", "reason"), [
    ({"m_CompleteImageSize": 63}, "63"),
    ({"m_MipCount": 2, "image data": GREEN + bytes(15), "m_CompleteImageSize": 79}, "80"),
    ({"m_MipCount": 4}, "mip count"),
    ({"m_ImageCount": 2}, "2D"),
    ({"m_TextureDimension": 3}, "2D"),
    ({"m_MipsStripped": 1}, "stripped"),
    ({"m_PlatformBlob": [1]}, "unswizzled"),
])
def test_unverified_rgba32_layout_is_never_silently_decoded(tmp_path, overrides, reason, index_only):
    data = scene()
    data[100][1].update(overrides)
    rows = run_scene(tmp_path, data, index_only=index_only, preview=True)
    for row in (rows["Texture2D"], rows["GameObject"]):
        assert row["status"] == "HOLD", row
        assert reason in row["reasons"][0]
        assert "RGBA32 Texture2D PathID 100" in row["reasons"][0]
    assert not list((tmp_path / "stage" / "images").iterdir())


@pytest.mark.parametrize("texture_format", [TextureFormat.RGBA32, TextureFormat.Alpha8])
@pytest.mark.parametrize("index_only", [False, True])
def test_empty_records_have_actionable_holds_before_unitypy_lookup(tmp_path, texture_format, index_only):
    data = scene()
    data[100][1].update({"m_TextureFormat": int(texture_format), "m_Width": 0, "m_Height": 0,
                         "m_CompleteImageSize": 0, "image data": b""})
    rows = run_scene(tmp_path, data, index_only=index_only)
    for row in (rows["Texture2D"], rows["GameObject"]):
        assert row["status"] == "HOLD", row
        reason = row["reasons"][0]
        assert all(part in reason for part in ("Texture2D", "PathID 100", "0x0", "0 bytes", "stream",
                                                rows["Texture2D"]["id"]))
        assert "IsADirectoryError" not in reason
    assert not list((tmp_path / "stage" / "images").iterdir())


def test_valid_block_compressed_texture_uses_its_own_decoder(tmp_path):
    data = scene()
    # One 4x4 DXT1 block with green as the first endpoint and all indices zero.
    data[100][1].update({"m_TextureFormat": int(TextureFormat.DXT1),
                         "m_CompleteImageSize": 8, "image data": bytes.fromhex("e007000000000000")})
    rows = run_scene(tmp_path, data)
    assert rows["GameObject"]["status"] == "BUILD", rows["GameObject"]
    with Image.open(tmp_path / "stage" / rows["Texture2D"]["staged_file"]) as image:
        assert image.convert("RGBA").tobytes() == GREEN


def test_r16_roundtrip_payload_keeps_adjacent_unorm_values(tmp_path):
    import struct

    data = scene()
    values = struct.pack("<16H", *([32768, 32769] * 8))
    data[100][1].update(m_TextureFormat=int(TextureFormat.R16), m_ColorSpace=0,
                        m_CompleteImageSize=len(values))
    data[100][1]["image data"] = values
    rows = run_scene(tmp_path, data)
    image = rows["Texture2D"]
    assert image["status"] == "FILE" and image["staged_file"].endswith(".exr")
    encoded = (tmp_path / "stage" / image["staged_file"]).read_bytes()
    assert struct.pack("<ff", 32768 / 65535, 32769 / 65535) in encoded
    assert rows["GameObject"]["status"] == "BUILD"


@pytest.mark.parametrize("fmt,expected", [
    (TextureFormat.BC4, 32), (TextureFormat.DXT1, 32), (TextureFormat.DXT5, 64),
    (TextureFormat.BC7, 64), (TextureFormat.BC5, 64), (TextureFormat.RGB24, 75),
    (TextureFormat.Alpha8, 25), (TextureFormat.ARGB4444, 50),
])
@pytest.mark.parametrize("index_only", [True, False])
def test_truncated_last_mip_never_reaches_a_pixel_decoder(tmp_path, fmt, expected, index_only):
    # A 7x3 texture with its 3x1 and 1x1 mips occupies 2 + 1 + 1 blocks.
    data = scene()
    data[100][1].update({"m_TextureFormat": int(fmt), "m_Width": 7, "m_Height": 3, "m_MipCount": 3,
                         "m_CompleteImageSize": expected - 1, "image data": bytes(expected - 1)})
    rows = run_scene(tmp_path, data, index_only=index_only, preview=True)
    for kind in ("GameObject", "Texture2D"):
        assert rows[kind]["status"] == "HOLD"
        assert f"needs {expected} bytes" in str(rows[kind]["reasons"])
    assert not list((tmp_path / "stage" / "images").iterdir())


def test_bc4_partial_blocks_can_keep_a_complete_mip_chain(tmp_path):
    data = scene()
    data[100][1].update({"m_TextureFormat": int(TextureFormat.BC4), "m_Width": 7, "m_Height": 3, "m_MipCount": 3,
                         "m_CompleteImageSize": 32, "image data": bytes(32)})
    rows = run_scene(tmp_path, data, index_only=True, preview=True)
    assert rows["GameObject"]["status"] == "SOURCE_PASS"
    assert rows["Texture2D"]["status"] == "INDEXED"
