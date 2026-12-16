"""Source and coverage contract for one reviewed, avatarless garage shutter."""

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


def require_prop_clip(clip):
    require(
        clip["source"]["id"] == CLIP
        and clip["sample_rate"] == 60
        and clip["start"] == 0
        and clip["stop"] == 3
        and clip["times"] == [i / 120 for i in range(361)]
        and clip["controller_positions"] == [0]
        and clip["opaque_count"] == 0
        and clip["loop_time"] is False
        and clip["loop_replayed"] is False
        and clip["constants"] == []
        and len(clip["streamed"]) == 6
        and clip["bindings"]
        == [
            {"node": TARGET, "attribute": a, "width": 3, "offset": offset, "crc32": 367113056}
            for a, offset in ((1, 0), (3, 3))
        ]
        and len(list(tracks(clip))) == 6,
        "changed garage shutter source clip",
    )
    return clip


def read_prop(path, expected):
    path = Path(path)
    require(
        path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= 16 << 20,
        "expected bounded local prop source packet",
    )
    data = path.read_bytes()
    require(digest(data) == expected, "changed prop source packet")
    row = loads(data)
    require(
        row["schema"] == "gdatb.rigid-prop-source.v1"
        and row["profile"] == PROFILE
        and row["game_id"] == "wz2"
        and row["build_id"] == BUILD
        and row["avatar"] is None
        and row["joint_ids"] == []
        and row["scene"] is True
        and row["ready"] is False
        and row["runtime_verified"] is False
        and row["root_motion_replayed"] is False
        and row["apply_root_motion"] is False,
        "not the reviewed local rigid prop",
    )
    nodes = hierarchy(row["nodes"])
    require(
        list(nodes) == [ROOT, TARGET]
        and nodes[TARGET]["parent_id"] == ROOT
        and nodes[ROOT]["owner_id"] == row["root"]["id"] == row["animator_owner_id"]
        and nodes[TARGET]["owner_id"] == row["renderer_owner"]["id"] == row["owner_id"]
        and all(n["active"] is True for n in nodes.values())
        and row["clip_ids"] == row["controller"]["originals"] == [CLIP]
        and row["controller"]["override"] is None
        and row["animator_transform_id"] == ROOT
        and row["transform_id"] == TARGET,
        "broken local prop identity or hierarchy",
    )
    require_prop_clip(row["clip"])
    validate_motion(row, nodes, row["clip"])
    (surface,) = row["surfaces"]
    require(
        surface["skinned"] is False
        and surface["renderer"] == row["renderer"]
        and row["renderer_id"] == RENDERER
        and row["mesh_id"] == MESH
        and surface["mesh"] == row["mesh"]
        and surface["transform_id"] == TARGET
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
            k: b["texture_id"] for k, b in material["bindings"].items() if b["active"] and b["uv"] == 0
        }
        == TEXTURES
        and set(row["images"]) == set(TEXTURES.values()),
        "changed prop material scope",
    )
    for ref, key, cls in (
        (row["placement_root"], ROOT, 4),
        (row["root"], nodes[ROOT]["owner_id"], 1),
        (row["animator"], ANIMATOR, 95),
        (row["controller"]["source"], CONTROLLER, 91),
        (row["clip"]["source"], CLIP, 74),
        (row["renderer"], RENDERER, 23),
        (row["renderer_owner"], nodes[TARGET]["owner_id"], 1),
        (row["mesh"], MESH, 43),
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
