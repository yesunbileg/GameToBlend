from copy import deepcopy

import pytest

from gametoblend.analyzer import analyze
from gametoblend.common import read
from gametoblend.unity import extract
from tests import fixture


def convert(tmp_path, monkeypatch, *, preview=True, control="standalone"):
    serialize = fixture.serialize

    def add_shadow(objects, *args, **kwargs):
        objects = deepcopy(objects)
        if 4 in objects and 40 in objects:
            parent = 11 if control == "animated" else 2
            components = [61, 62, 63]
            objects[parent][1]["m_Children"].append(fixture.ptr(61))
            renderer = deepcopy(objects[4][1])
            renderer.update(m_GameObject=fixture.ptr(60), m_Materials=[fixture.ptr(65)] * 2)
            if control.startswith("scripted"):
                for uid in (70, 71):
                    objects[uid] = ("MonoBehaviour", {"m_GameObject": fixture.ptr(60), "m_Enabled": True})
                    components.append(uid)
            shader = deepcopy(objects[40][1])
            shader["m_Name"] = shader["m_ParsedForm"]["m_Name"] = "Custom/AO shadow"
            mat = fixture.material("Procedural shadow", (1, 1, 1, 1))
            mat["m_Shader"] = fixture.ptr(64)
            if control == "different-name":
                name = "Actual surface"
            else:
                name = "ShadowPlane"
            if control == "scripted-clone":
                name = "ShadowPlane (1)"
            if control == "scripted-other":
                name = "Actual surface"
            if control in {"mixed-materials", "scripted-mixed"}:
                renderer["m_Materials"][0] = fixture.ptr(41)
            if control == "shadow-only":
                objects[1] = ("GameObject", fixture.game_object("Survey Beacon", 2))
            if control == "lod":
                objects[1] = ("GameObject", fixture.game_object("Survey Beacon", 2, 3, 4, 68))
                objects[68] = ("LODGroup", {
                    "m_GameObject": fixture.ptr(1), "m_Enabled": True, "m_Size": 1.,
                    "m_LocalReferencePoint": fixture.vec(0, 0, 0),
                    "m_LODs": [{"screenRelativeHeight": .5, "fadeTransitionWidth": 0.,
                                "renderers": [{"renderer": fixture.ptr(4)}, {"renderer": fixture.ptr(63)}]}],
                })
            if control == "has-child":
                objects[66] = ("GameObject", fixture.game_object("Attached control", 67))
                objects[67] = ("Transform", fixture.transform(66, parent=61))
            objects.update({
                60: ("GameObject", fixture.game_object(name, *components)),
                61: ("Transform", fixture.transform(60, parent=parent, children=[67] if control == "has-child" else [])),
                62: ("MeshFilter", {"m_GameObject": fixture.ptr(60), "m_Mesh": fixture.ptr(5)}),
                63: ("MeshRenderer", renderer),
                64: ("Shader", shader),
                65: ("Material", mat),
            })
        return serialize(objects, *args, **kwargs)

    monkeypatch.setattr(fixture, "serialize", add_shadow)
    source = fixture.make_fixture(tmp_path / "source")
    stage = tmp_path / "stage"
    stage.mkdir()
    query = "Calibration Beacon" if control == "animated" else "Survey Beacon"
    asset, = extract(source, stage, analyze(source)[2]["files"], only=query, material_preview=preview)["entries"]
    return stage, asset


@pytest.mark.parametrize("control", ["scripted", "scripted-clone", "scripted-mixed", "scripted-other"])
def test_scripted_ao_leaf_only_omitted_in_explicit_static_draft(tmp_path, monkeypatch, control):
    _, original = convert(tmp_path, monkeypatch, control=control)
    assert original["status"] == "HOLD"
    source, stage = tmp_path / "source", tmp_path / "retry"
    stage.mkdir()
    rows = extract(source, stage, analyze(source)[2]["files"], only="Survey Beacon", static_preview=True)["entries"]
    assert rows[0]["status"] == "HOLD" and rows[0]["reasons"] == original["reasons"]
    if control in {"scripted-other", "scripted-mixed"}:
        assert len(rows) == 1 and "Custom/AO shadow" in rows[0]["static_preview_error"]
        return
    held, draft = rows
    assert draft["status"] == "BUILD" and draft["static_preview"]["source_id"] == held["id"]
    spec = read(stage / draft["spec"])
    assert not spec["nodes"][1]["renderers"] and len(spec["nodes"][0]["renderers"]) == 1
    assert {str(draft["dependencies"][item["component"]]["path_id"]) for item in
            draft["static_preview"]["omissions"]} == {"63", "70", "71"}


def test_isolated_decorative_ao_leaf_becomes_explicit_partial_preview(tmp_path, monkeypatch):
    stage, asset = convert(tmp_path, monkeypatch)
    assert asset["status"] == "BUILD", asset
    assert any("ShadowPlane" in reason and "PathID 60" in reason and "PathID 63" in reason
               and "Custom/AO shadow" in reason for reason in asset["preview_reasons"])
    spec = read(stage / asset["spec"])
    assert [(node["name"], len(node["renderers"])) for node in spec["nodes"]] == [
        ("Survey Beacon", 1), ("ShadowPlane", 0),
    ]
    assert spec["preview_reasons"] == asset["preview_reasons"]


@pytest.mark.parametrize(("preview", "control"), [
    (False, "standalone"),
    (True, "animated"),
    (True, "different-name"),
    (True, "mixed-materials"),
    (True, "shadow-only"),
    (True, "lod"),
    (True, "has-child"),
])
def test_uncertain_or_incomplete_shadow_stays_held(tmp_path, monkeypatch, preview, control):
    _, asset = convert(tmp_path, monkeypatch, preview=preview, control=control)
    assert asset["status"] == "HOLD", asset
    assert any("Custom/AO shadow" in reason for reason in asset["reasons"])


def test_omission_is_published_as_preview_not_ready(tmp_path, monkeypatch):
    from gametoblend.pipeline import run

    convert(tmp_path, monkeypatch)
    library, index = run(
        tmp_path / "source", tmp_path / "library", tmp_path / "history.sqlite",
        "Authored non-game decorative shadow fixture", only="Survey Beacon", material_preview=True,
    )
    asset, = index["entries"]
    assert asset["status"] == "PREVIEW", asset
    assert asset["file"].startswith("PREVIEW/") and (library / asset["file"]).is_file()
    assert index["summary"]["READY"] == 0
    assert any("omitted the isolated decorative renderer" in reason for reason in asset["preview_reasons"])
