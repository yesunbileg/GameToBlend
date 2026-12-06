"""The serialized gates of a source Light are evidence, not playback."""
import pytest

from gametoblend.analyzer import analyze
from gametoblend.unity import extract
from tests.fixture import CAB, bundle, filled, game_object, ptr, serialize, transform, version_tree


@pytest.mark.parametrize("index_only", [True, False])
@pytest.mark.parametrize(
    "parent_active,self_active,enabled_raw,enabled,active,initial_gate",
    [
        (True, True, 1, True, True, True),
        (True, True, 0, False, True, False),
        (False, True, 1, True, False, False),
        (True, False, 1, True, False, False),
        (True, True, 2, None, True, None),
    ],
)
def test_serialized_light_gates_remain_distinct(
    tmp_path, index_only, parent_active, self_active, enabled_raw, enabled, active, initial_gate,
):
    source = tmp_path / "light.bundle"
    source.write_bytes(bundle({CAB: (serialize({
        1: ("GameObject", game_object("Fixture Lamps", 2) | {"m_IsActive": parent_active}),
        2: ("Transform", transform(1, children=[4])),
        3: ("GameObject", game_object("Fixture Lamp", 4, 5) | {"m_IsActive": self_active}),
        4: ("Transform", transform(3, parent=2)),
        5: ("Light", filled(version_tree("Light"), {
            "m_GameObject": ptr(3), "m_Enabled": enabled_raw, "m_Type": 2,
            "m_Intensity": 2.0, "m_Range": 3.5,
        })),
    }), 0)}))
    stage = tmp_path / "stage"
    stage.mkdir()
    entry, = extract(tmp_path, stage, analyze(source)[2]["files"], "Fixture Lamp",
                     index_only=index_only)["entries"]
    light, = entry["source_lights"]
    assert light["source"]["path_id"] == "5"
    assert light["owner"]["path_id"] == "3"
    assert light["enabled_component"] is enabled
    assert light["enabled_component_raw"] == enabled_raw
    assert light["active_self"] is self_active
    assert light["active_in_hierarchy"] is active
    assert light["initial_serialized_gate"] is initial_gate
    assert any("non-binary m_Enabled=2" in reason for reason in entry["reasons"]) == (enabled is None)
    assert entry["status"] == "HOLD"
    assert "spec" not in entry
