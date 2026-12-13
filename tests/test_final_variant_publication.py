from gametoblend.common import file_hash, read
from gametoblend.library import annotate_variants
from gametoblend.pipeline import install_outputs, publish_verified_pair


def test_variant_status_reflects_failed_thumbnail_install(tmp_path, monkeypatch):
    stage = tmp_path / "stage"
    stage.mkdir()
    library = tmp_path / "private-library"
    for folder in ("Objects", "PREVIEW", "HOLD", "previews"):
        (library / folder).mkdir(parents=True)

    def model(uid, name, suffix, status):
        blend = stage / f"{name}.blend"
        preview = stage / f"{name}.png"
        blend.write_bytes(f"verified {name}".encode())
        preview.write_bytes(f"thumbnail {name}".encode())
        return {
            "id": uid, "name": name, "category": "Objects", "status": status,
            "container": [name + suffix], "source": {"class": "GameObject"},
            "dependencies": {"mesh": {"class": "Mesh"}},
            "candidate": blend.name, "candidate_preview": preview.name,
            "candidate_hashes": {"blend": file_hash(blend), "preview": file_hash(preview)},
        }

    fbx = model("a" * 24, "Lamp", ".fbx", "READY")
    prefab = model("b" * 24, "Colored Lamp", ".prefab", "PREVIEW")
    prefab["dependencies"]["image"] = {"class": "Texture2D"}
    prefab["texture_slots"] = [{"result": "mapped", "texture_id": "image"}]
    prefab["edges"] = [{"link": "renderer", "from": prefab["id"], "to": "renderer"}]
    prefab["renderer_slots"] = [{"renderer_id": "renderer", "mesh_id": "mesh"}]
    entries = [fbx, prefab]

    def publish_with_thumbnail_error(products):
        if products[1][0].name == "Colored Lamp.png":
            raise OSError("thumbnail volume unavailable")
        publish_verified_pair(products)

    monkeypatch.setattr("gametoblend.pipeline.publish_verified_pair", publish_with_thumbnail_error)
    annotate_variants(entries)
    assert fbx["related_variants"][0]["status"] == "PREVIEW"
    install_outputs(entries, library, stage)

    assert prefab["status"] == "HOLD"
    assert "thumbnail volume unavailable" in " ".join(prefab["reasons"])
    assert fbx["status"] == "READY"
    assert fbx["related_variants"] == []
    assert [(choice["id"], choice["status"]) for choice in fbx["held_variants"]] == [(prefab["id"], "HOLD")]
    assert read(library / prefab["report"]) == prefab
