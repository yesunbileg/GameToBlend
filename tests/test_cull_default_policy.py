"""Planner preserves the difference between authored and inherited URP culling."""

import pytest

from gametoblend.common import Hold
from gametoblend.materials import URP_LIT, plan_material


def make_plan(shader_cull_default, *, floats=None, ints=None, preview=False, shader=URP_LIT):
    def no_texture(*_):
        pytest.fail("the synthetic material has no source texture")

    return plan_material(
        "id", "Inherited Cull", shader, "shader", textures={},
        floats=floats or {}, ints=ints or {}, colors={"_BaseColor": (1, 1, 1, 1)},
        keywords=[], render_queue=-1, preview=preview, resolve_texture=no_texture,
        shader_cull_default=shader_cull_default,
    )


def test_inherited_back_and_authored_back_share_the_rendered_visibility():
    with pytest.raises(Hold, match=r"_Cull Back.*requires review"):
        make_plan(2)
    with pytest.raises(Hold, match=r"_Cull Back.*requires review"):
        make_plan(0, ints={"_Cull": 2})
    inherited = make_plan(2, preview=True)
    explicit = make_plan(0, ints={"_Cull": 2}, preview=True)
    assert inherited["cull"] == explicit["cull"] == "Back"
    assert inherited["approximation"]["cull"] == explicit["approximation"]["cull"]
    assert "_Cull" not in inherited["original"]["ints"]
    assert "_Cull" not in inherited["original"]["floats"]
    assert explicit["original"]["ints"]["_Cull"] == 2


def test_valid_override_wins_without_shader_default():
    assert make_plan(None, ints={"_Cull": 0})["cull"] == "Off"
    assert make_plan(2, floats={"_Cull": 0.0})["approximation"] is None


def test_invalid_override_does_not_fall_back_to_supported_shader_default():
    with pytest.raises(Hold, match=r"Unsupported _Cull material value"):
        make_plan(0, floats={"_Cull": 2.5})
    with pytest.raises(Hold, match=r"Conflicting _Cull material values"):
        make_plan(0, floats={"_Cull": 2}, ints={"_Cull": 1})


def test_non_urp_material_ignores_urp_shader_evidence():
    assert make_plan(2, shader="Standard")["cull"] is None


@pytest.mark.parametrize("default", [None, 3, float("nan"), True, "2"])
@pytest.mark.parametrize("preview", [False, True])
def test_inconclusive_culling_evidence_is_held(default, preview):
    with pytest.raises(Hold, match=r"_Cull.*shader"):
        make_plan(default, preview=preview)
