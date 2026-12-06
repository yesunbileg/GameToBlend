from io import BytesIO
import tarfile

import pytest

from gametoblend.unitypackage import prepare
from tests.test_unitypackage import BASE, PANEL, SHADER, material, png


@pytest.mark.parametrize("index_only", [True, False])
@pytest.mark.parametrize(
    ("file_id", "shader_guid", "meta_guid", "expected"),
    [
        (4800000, SHADER, SHADER.upper(), "Universal Render Pipeline/Lit"),
        (2100000, SHADER, SHADER, "FileID 2100000"),
        (4800000, SHADER, "3" * 32, "Shader metadata GUID disagrees"),
        (4800000, SHADER, None, "has no readable asset.meta payload"),
        (46, "0000000000000000f000000000000000", None, "Standard"),
    ],
)
def test_editor_shader_mapping_requires_exact_source_identity(tmp_path, index_only, file_id, shader_guid,
                                                             meta_guid, expected):
    source = tmp_path / "authored.unitypackage"
    panel = material("Panel", {"_MainTex" if file_id == 46 else "_BaseMap": BASE}, {}, {}).replace(
        b"fileID: 4800000", f"fileID: {file_id}".encode()
    ).replace(SHADER.encode(), shader_guid.encode())
    members = {
        f"{PANEL}/pathname": b"Assets/Authored/Surface.mat",
        f"{PANEL}/asset": panel,
        f"{BASE}/pathname": b"Assets/Authored/Tint.png",
        f"{BASE}/asset": png((10, 82, 144, 255)),
        f"{BASE}/asset.meta": f"fileFormatVersion: 2\nguid: {BASE}\nTextureImporter: {{}}\n".encode(),
    }
    if shader_guid == SHADER:
        members[f"{SHADER}/pathname"] = b"Assets/Authored/Surface.shader"
        members[f"{SHADER}/asset"] = b'Shader "Universal Render Pipeline/Lit" { }\n'
    if meta_guid is not None:
        members[f"{SHADER}/asset.meta"] = f"fileFormatVersion: 2\nguid: {meta_guid}\nShaderImporter: {{}}\n".encode()
    with tarfile.open(source, "w:gz") as archive:
        for member, payload in members.items():
            info = tarfile.TarInfo(member)
            info.size = len(payload)
            archive.addfile(info, BytesIO(payload))
    staging = tmp_path / "stage"
    staging.mkdir()
    entries, _ = prepare(tmp_path, staging, source.name, index_only=index_only)
    row = next(entry for entry in entries if entry["source"].get("guid") == PANEL)
    if expected in {"Universal Render Pipeline/Lit", "Standard"}:
        assert row["status"] == "INDEXED", row
        shader = next(ref for ref in row["dependencies"].values() if ref["class"] == "Shader")
        assert (shader["name"], shader["guid"], shader["file_id"]) == (expected, shader_guid, str(file_id))
    else:
        assert row["status"] == "HOLD", row
        assert expected in row["reasons"][0]
        assert "dependencies" not in row
