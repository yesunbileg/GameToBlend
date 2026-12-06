"""Source-only LOD preview eligibility on original serialized Unity fixtures."""

import json

import pytest

from gametoblend.unity import extract
from tests.fixture import (CAB, asset_info, bundle, filled, game_object, material,
                           model, ptr, serialize, transform, vec, version_tree)


def lod_visibility_fixture(tmp_path):
    shader = filled(version_tree("Shader"))
    shader["m_ParsedForm"]["m_Name"] = "Standard"
    objects = {30: ("Mesh", model("LOD mesh")), 40: ("Shader", shader),
               41: ("Material", material("LOD green", (.2, .8, .3, 1)))}
    cases = {100: "Disabled high", 200: "High under inactive parent",
             300: "Hidden independent with empty high", 400: "Visible independent"}
    for base, name in cases.items():
        objects[base] = ("GameObject", game_object(name, base + 1, base + 2))
        objects[base + 1] = ("Transform", transform(
            base, (0, 0, 0), children=[base + 6, base + 21, base + 31]))
        objects[base + 5] = ("GameObject", game_object("High branch", base + 6)
                             | {"m_IsActive": base != 200})
        objects[base + 6] = ("Transform", transform(
            base + 5, (0, 0, 0), parent=base + 1, children=[base + 11]))
        for offset, label, parent, active, enabled in (
            (10, "High", base + 6, True, base != 100),
            (20, "Low", base + 1, True, True),
            (30, "Independent", base + 1, base == 400, True),
        ):
            owner, node, mesh, renderer = range(base + offset, base + offset + 4)
            objects[owner] = ("GameObject", game_object(label, node, mesh, renderer) | {"m_IsActive": active})
            objects[node] = ("Transform", transform(owner, (offset, 0, 0), parent=parent))
            objects[mesh] = ("MeshFilter", {"m_GameObject": ptr(owner), "m_Mesh": ptr(30)})
            objects[renderer] = ("MeshRenderer", {
                "m_GameObject": ptr(owner), "m_Enabled": enabled,
                "m_Materials": [ptr(41), ptr(41)], "m_LightmapIndex": 65535,
                "m_LightmapIndexDynamic": 65535,
            })
        first = [] if base >= 300 else [{"renderer": ptr(base + 13)}]
        # Also assign the high renderer to level 1 when level 0 is empty;
        # otherwise it would legitimately remain an independent visible mesh.
        second = [{"renderer": ptr(base + 23)}]
        if base >= 300:
            second.append({"renderer": ptr(base + 13)})
        objects[base + 2] = ("LODGroup", {
            "m_GameObject": ptr(base), "m_Enabled": True, "m_Size": 2.,
            "m_LocalReferencePoint": vec(0, 0, 0),
            "m_LODs": [{"screenRelativeHeight": .6, "fadeTransitionWidth": 0., "renderers": first},
                       {"screenRelativeHeight": .2, "fadeTransitionWidth": 0., "renderers": second}],
        })
    objects[1000] = ("AssetBundle", {
        "m_Container": [(f"assets/{name}.prefab", asset_info(base)) for base, name in cases.items()],
    })
    source = tmp_path / "lod-visibility.bundle"
    source.write_bytes(bundle({CAB: (serialize(objects), 4)}))
    return source, cases


@pytest.mark.parametrize("base", [100, 200, 300, 400])
@pytest.mark.parametrize("index_only", [True, False], ids=["index", "export"])
def test_lod_preview_requires_an_actually_visible_source_mesh(tmp_path, index_only, base):
    source, cases = lod_visibility_fixture(tmp_path)
    stage = tmp_path / "stage"
    stage.mkdir()
    rows = {row["name"]: row for row in extract(
        tmp_path, stage, {"unity-native": [source.name]}, selected_file=source.name,
        index_only=index_only)["entries"]}
    name = cases[base]
    row = rows[name]
    group, = row["lod_groups"]
    assert group["source"]["path_id"] == str(base + 2)
    assert group["owner"]["path_id"] == str(base)
    deps = row["dependencies"]
    assert deps[group["transform"]]["path_id"] == str(base + 1)
    assert any(deps[edge["from"]]["path_id"] == str(base + 2)
               and edge["link"] == "lod[1].renderer[0]"
               and deps[edge["to"]]["path_id"] == str(base + 23) for edge in row["edges"])
    if base != 400:
        assert row["status"] == "HOLD", (name, row["status"], row.get("reasons"))
        assert "spec" not in row
        assert any("No initially visible LOD level 0 or independent source renderer" in reason
                   for reason in row["reasons"])
    else:
        assert row["status"] == ("SOURCE_PASS" if index_only else "BUILD")
        if not index_only:
            spec = json.loads((stage / row["spec"]).read_text())
            enabled = {spec["dependencies"][renderer["id"]]["path_id"]
                       for node in spec["nodes"] for renderer in node["renderers"] if renderer["enabled"]}
            assert enabled == {"433"}
