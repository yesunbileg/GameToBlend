"""Use authored UnityFS input to qualify AnimatorOverrideController ownership."""

from gametoblend.unity import extract
from tests import test_packed_animation
from tests.fixture import ptr


def _fixture(tmp_path, monkeypatch, replacements):
    serialize = test_packed_animation.serialize

    def write_controller(objects, *args, **kwargs):
        objects[13][1]["m_Controller"] = ptr(23)
        objects[23] = ("AnimatorOverrideController", {
            "m_Name": "Fixture Override Controller",
            "m_Controller": ptr(21),
            "m_Clips": [{"m_OriginalClip": ptr(original), "m_OverrideClip": ptr(replacement)}
                        for original, replacement in replacements],
        })
        return serialize(objects, *args, **kwargs)

    monkeypatch.setattr(test_packed_animation, "serialize", write_controller)
    source = test_packed_animation.packed_fixture(tmp_path / "source")
    stage = tmp_path / "stage"
    stage.mkdir()
    result = extract(source, stage, {"unity-native": ["packed-animations.bundle"]}, index_only=True)
    return next(row for row in result["entries"] if row["name"] == "Animated Calibration")


def test_conflicting_replacements_for_same_original_are_held(tmp_path, monkeypatch):
    asset = _fixture(tmp_path, monkeypatch, [(19, 20), (19, 22)])
    assert asset["status"] == "HOLD"
    assert any("duplicate override for original AnimationClip PathID 19" in item for item in asset["reasons"])


def test_distinct_originals_can_share_the_same_replacement(tmp_path, monkeypatch):
    asset = _fixture(tmp_path, monkeypatch, [(19, 22), (20, 22)])
    assert asset["status"] == "SOURCE_PASS"
    clips = {ref["path_id"] for ref in asset["dependencies"].values() if ref["class"] == "AnimationClip"}
    assert clips == {"19", "20", "22"}
