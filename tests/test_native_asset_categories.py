from gametoblend.analyzer import analyze
from gametoblend.common import read
from gametoblend.unity import extract
from tests import fixture
from tests.test_effects import fixture as make_effects


def _extract(source, stage, *, index_only=True, overrides=None, only=None):
    _, root, probe = analyze(source)
    stage.mkdir()
    kwargs = {} if overrides is None else {"category_overrides": overrides}
    rows = extract(root, stage, probe["files"], only=only, selected_file=probe["selected_file"],
                   index_only=index_only, **kwargs)["entries"]
    return {row["name"]: row for row in rows}


def _scope(row):
    return row["category"], row["category_basis"]


def test_native_category_path_name_override_and_spec_agree(tmp_path, monkeypatch):
    serialize = fixture.serialize

    def classify_fixture(objects, externals=()):
        if 200 in objects:
            objects[1][1]["m_Name"] = "ChickenWhite"
            objects[10][1]["m_Name"] = "ChickenBrown"
            objects[22][1]["m_Name"] = "XqzFoobar"
            objects[200][1]["m_Container"] = [
                ("assets/buildings/coops/chicken-brown.prefab", fixture.asset_info(10)),
            ]
        return serialize(objects, externals)

    monkeypatch.setattr(fixture, "serialize", classify_fixture)
    source = fixture.make_fixture(tmp_path / "source")
    indexed = _extract(source, tmp_path / "index")
    assert _scope(indexed["ChickenWhite"]) == ("Animals", "name")
    assert _scope(indexed["ChickenBrown"]) == ("Buildings", "source_path")
    assert _scope(indexed["XqzFoobar"]) == ("Unsorted", "unsorted")
    overrides = {indexed["ChickenBrown"]["id"]: "Animals", indexed["Signal Tone"]["id"]: "Nature"}
    indexed = _extract(source, tmp_path / "index-scoped", overrides=overrides)
    stage = tmp_path / "build"
    built = _extract(source, stage, index_only=False, overrides=overrides)
    for name, category in [("ChickenWhite", ("Animals", "name")), ("ChickenBrown", ("Animals", "override"))]:
        spec = read(stage / built[name]["spec"])
        assert _scope(indexed[name]) == _scope(built[name]) == _scope(spec["asset"]) == category
    for name, category in [("Signal Tone", "Audio"), ("Beacon Panels", "Textures")]:
        assert built[name]["status"] == "FILE"
        assert _scope(indexed[name]) == _scope(built[name]) == (category, "source_type")


def test_native_effect_name_and_manual_override_preserve_metadata(tmp_path):
    source = make_effects(tmp_path)
    name = "Fixture Line Effect"
    row = _extract(source, tmp_path / "index", only=name)[name]
    assert row["effects"]
    assert _scope(row) == ("VFX", "name")
    stage = tmp_path / "overridden"
    result = _extract(source, stage, index_only=False, only=name, overrides={row["id"]: "Objects"})[name]
    assert _scope(result) == _scope(read(stage / result["spec"])["asset"]) == ("Objects", "override")


def test_native_authored_effect_path_wins_over_name(tmp_path, monkeypatch):
    from tests import test_effects

    def with_authored_path(objects, externals=()):
        objects[200] = ("AssetBundle", {
            "m_Container": [("assets/buildings/FixtureLine.prefab", fixture.asset_info(1))],
        })
        return fixture.serialize(objects, externals)

    monkeypatch.setattr(test_effects, "serialize", with_authored_path)
    source = make_effects(tmp_path)
    stage = tmp_path / "build"
    row = _extract(source, stage, index_only=False, only="Fixture Line Effect")["Fixture Line Effect"]
    assert row["effects"]
    assert _scope(row) == _scope(read(stage / row["spec"])["asset"]) == ("Buildings", "source_path")
