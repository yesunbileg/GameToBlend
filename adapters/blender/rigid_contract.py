"""Exact source contracts for the reviewed avatarless rigid PREVIEW profiles."""

from dataclasses import dataclass
from pathlib import Path

from adapters.blender.rig_contract import (
    BUILD,
    digest,
    hierarchy,
    tracks,
    validate_motion,
)
from game_direct_api.dots import asset_id, loads, require

PROFILE = "garage-slider-v2"
ROOT = "bb168e17d8badb3b0d4a1f79a98368274f83a363d25ec0a3c40c9b8d20434c34"
TARGET = "2f803faf8077d2387b483586a793cf164a6174246990c84411e575dd238b49c1"
RENDERER = "cffb67fe0d97fdc9f9027e4a5fc9f953cf8b5c036974ebbe7cd1edff13a5e630"
ANIMATOR = "8065f5fae0270f524057db6358da99d0373901d7d3395852009e3e29588f8fba"
CONTROLLER = "493fef4738613f661f66e2b2447093d53fe53fc04d74fc1da6785e8a0403e782"
CLIP = "a0b45c58c097027b6413fe7ef0bb90ca9a28de9408e639df91587d36e65a053d"
MESH = "5827c5ce39016eab460f73ee4b401c47078f82f153ab72da64aaacb2d071c487"
MATERIAL = "21efd445d9c6606db5cb12c33f3141bb3e05a15e26b615bd10d7198338f696c0"
SHADER = "45a7331c4e5fce321e30b9b0b4bfa20a6ddcde1998ef12b5faf71b440af338bb"
TEXTURES = {
    "_MainTex": "8768005333b66c73a654b1e9d02b3dc663c6bf4557e04bb674cb9634ea325830",
    "_EmissivieTexture": "680b67cadb10d7378b680f98a3bf2962536fe1b74e1320e644183bccf28e6bf2",
}


@dataclass(frozen=True)
class PropProfile:
    root: str
    target: str
    renderer: str
    animator: str
    controller: str
    clip: str
    mesh: str
    stop: float
    crc: int
    attrs: tuple[int, ...]
    filename: str
    label: str
    part_label: str


PROFILES = {
    PROFILE: PropProfile(
        ROOT,
        TARGET,
        RENDERER,
        ANIMATOR,
        CONTROLLER,
        CLIP,
        MESH,
        3,
        367113056,
        (1, 3),
        "garage-slider-gate.blend",
        "Garage slider gate | Local Action",
        "shutter",
    ),
    "desert-wagon-door-v2": PropProfile(
        "5e2e74192df6908906c91f67ed5da3f4c24d2f9b31e6e2758236d5896ab96b8c",
        "f8665150f873bf1859c0a3dee9c9422616f8b2b8e5741a33910203a10cf1d9bb",
        "10228820d3731f2aff3fdd1fd97ed6aff354e95c843f7c096bd5112a0eeaad35",
        "f709c30dd0b8200f8fa2dbe8a47e6e871edab30046d06221c31208bca0159322",
        "d6786d83f9aed819f51e1dc44831d3a1d95164cecd8052600808f328b5dd31c6",
        "9a9531cada23fddd0d120e98f5f5b8299d9b5861bf020144388a0bee89413afe",
        "7449676a724843cc767be00f4a1ac9a53521b61d5ac40dcb32ee651bfc11c1a0",
        1.5,
        718797587,
        (1,),
        "desert-wagon-door.blend",
        "Destroyed wagon door | Local Action",
        "door",
    ),
}


def require_prop_clip(clip, p=PROFILES[PROFILE]):
    lanes = 3 * len(p.attrs)
    require(
        clip["source"]["id"] == p.clip
        and clip["sample_rate"] == 60
        and clip["start"] == 0
        and clip["stop"] == p.stop
        and clip["times"] == [i / 120 for i in range(int(p.stop * 120) + 1)]
        and clip["controller_positions"] == [0]
        and clip["opaque_count"] == 0
        and clip["loop_time"] is False
        and clip["loop_replayed"] is False
        and clip["constants"] == []
        and len(clip["streamed"]) == lanes
        and clip["bindings"]
        == [
            {
                "node": p.target,
                "attribute": a,
                "width": 3,
                "offset": 3 * i,
                "crc32": p.crc,
            }
            for i, a in enumerate(p.attrs)
        ]
        and len(list(tracks(clip))) == lanes,
        "changed rigid prop source clip",
    )
    return clip


def read_prop(path, expected):
    path = Path(path)
    require(
        path.is_file()
        and not path.is_symlink()
        and 0 < path.stat().st_size <= 16 << 20,
        "expected bounded local prop source packet",
    )
    data = path.read_bytes()
    require(digest(data) == expected, "changed prop source packet")
    row = loads(data)
    p = PROFILES.get(row.get("profile"))
    require(
        row["schema"] == "gdatb.rigid-prop-source.v1"
        and p is not None
        and row["game_id"] == "wz2"
        and row["build_id"] == BUILD
        and row["avatar"] is None
        and row["joint_ids"] == []
        and row["scene"] is True
        and row["ready"] is False
        and row["runtime_verified"] is False
        and row["root_motion_replayed"] is False
        and row["apply_root_motion"] is False,
        "not a reviewed local rigid prop",
    )
    nodes = hierarchy(row["nodes"])
    require(
        list(nodes) == [p.root, p.target]
        and nodes[p.target]["parent_id"] == p.root
        and nodes[p.root]["owner_id"] == row["root"]["id"] == row["animator_owner_id"]
        and nodes[p.target]["owner_id"]
        == row["renderer_owner"]["id"]
        == row["owner_id"]
        and all(n["active"] is True for n in nodes.values())
        and row["clip_ids"] == row["controller"]["originals"] == [p.clip]
        and row["controller"]["override"] is None
        and row["animator_transform_id"] == p.root
        and row["transform_id"] == p.target,
        "broken local prop identity or hierarchy",
    )
    require_prop_clip(row["clip"], p)
    validate_motion(row, nodes, row["clip"])
    (surface,) = row["surfaces"]
    require(
        surface["skinned"] is False
        and surface["renderer"] == row["renderer"]
        and row["renderer_id"] == p.renderer
        and row["mesh_id"] == p.mesh
        and surface["mesh"] == row["mesh"]
        and surface["transform_id"] == p.target
        and surface["owner_id"] == row["owner_id"]
        and surface["material_id"] == MATERIAL
        and set(row["materials"]) == {MATERIAL},
        "wrong local prop surface",
    )
    material = row["materials"][MATERIAL]
    require(
        material["kind"] == "core"
        and not material["palette"]
        and {
            k: b["texture_id"]
            for k, b in material["bindings"].items()
            if b["active"] and b["uv"] == 0
        }
        == TEXTURES
        and set(row["images"]) == set(TEXTURES.values()),
        "changed prop material scope",
    )
    for ref, key, cls in (
        (row["placement_root"], p.root, 4),
        (row["root"], nodes[p.root]["owner_id"], 1),
        (row["animator"], p.animator, 95),
        (row["controller"]["source"], p.controller, 91),
        (row["clip"]["source"], p.clip, 74),
        (row["renderer"], p.renderer, 23),
        (row["renderer_owner"], nodes[p.target]["owner_id"], 1),
        (row["mesh"], p.mesh, 43),
        (material["source"], MATERIAL, 21),
        (material["shader"], SHADER, 48),
        *((x["source"], k, 28) for k, x in row["images"].items()),
    ):
        require(
            ref["class_id"] == cls
            and ref["id"] == key == asset_id(dict(ref, game_id="wz2", build_id=BUILD)),
            "wrong prop dependency ID",
        )
    return row
