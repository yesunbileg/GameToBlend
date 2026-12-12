from gametoblend.library import annotate_variants, find_models, find_owners
from gametoblend.indexing import source_index
from tests.fixture import make_fixture


def test_fbxs_and_prefabs_use_exact_mesh_set_and_keep_distinct_slots():
    def model(uid, name, suffix, meshes, image=False):
        deps = {key: {"class": "Mesh"} for key in meshes}
        deps.update({"material": {"class": "Material", "name": "Surface"}})
        if image:
            deps["base"] = {"class": "Texture2D", "name": "Albedo"}
        return {"id": uid, "name": name, "container": [name + suffix],
                "source": {"class": "GameObject"}, "dependencies": deps, "status": "SOURCE_PASS",
                "renderer_slots": [], "features": {"images": image}}

    fbx = model("a1", "Plant", ".fbx", ["body", "leaf"])
    prefab = model("b2", "Textured", ".prefab", ["leaf", "body"], True)
    prefab["preview_reasons"] = ["Unsupported shader"]
    wrong = model("c3", "Plant", ".prefab", ["leaf"], True)
    annotate_variants([fbx, prefab, wrong])
    assert [choice["id"] for choice in fbx["related_variants"]] == ["b2"]
    assert not wrong["related_variants"]
    assert [item["id"] for item in find_models([fbx, prefab, wrong], "Plant.fbx")] == ["b2", "a1"]


def test_owner_lookup_passes_public_index_and_retains_renderer_slots(tmp_path):
    source = make_fixture(tmp_path / "input")
    index = source_index(source, owners="Panel Finish")
    rows = find_owners(index["entries"], "Beacon Panels")
    row, = [entry for entry in rows if entry["name"] == "Survey Beacon"]
    assert row["name"] == "Survey Beacon"
    for match in row["owner_matches"]:
        assert match["renderer_id"] and match["renderer_path"]
        assert match["texture_slot"] == "_MainTex"
