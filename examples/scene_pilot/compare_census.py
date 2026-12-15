"""Independent, opt-in UnityPy cross-check of the native TrainStation --uv1 ledger.

No change to the production offline loader; this QA-only command requires UnityPy 1.25.4.
Run in an isolated environment: python3 -m examples.scene_pilot.compare_census SOURCE_ROOT TRAIN_JSONL
"""
from __future__ import annotations
from collections import defaultdict
from pathlib import Path
import argparse
import json
import struct

from game_direct_api import dots, scenes
from game_direct_api.dots import require


def ptr(p):
    return p.m_FileID, str(p.m_PathID)


def field(p):
    return p["file_id"], p["path_id"]


def floats(pairs):
    return b"".join(struct.pack("<ff", *p) for p in pairs)


def verify(source, ledger):
    import UnityPy
    from UnityPy.helpers.MeshHelper import MeshHandler
    require(UnityPy.__version__ == "1.25.4", "expected pinned independent decoder")
    folder = source / "mognol/StreamingAssets/Standalone/Bundles"
    with ledger.open("rb") as f:
        build = dots.loads(f.readline())["build_id"]
        f.seek(0)
        scene, = scenes.read_scenes(f, build)
    meta = scene.summary
    require(meta["member"] == "BuildPlayer-TrainStation" and meta["renderer_count"] == 1762
            and meta["uv1_requested"] and len(scene.nodes) == 2309, "wrong scene scope")
    unity = UnityPy.Environment()
    train = unity.load_file(str(folder / "cityofsuntrainstation"))
    member = train.files[meta["member"]]
    refs = defaultdict(list)
    levels = lights = 0
    for obj in member.objects.values():
        if obj.class_id == 205:
            group = obj.parse_as_object()
            for pos, lod in enumerate(group.m_LODs):
                levels += 1
                for r in lod.renderers:
                    if r.renderer.m_PathID:
                        refs[r.renderer.m_PathID].append(dict(
                            enabled=bool(group.m_Enabled), group_path_id=str(obj.path_id), level=pos))
        elif obj.class_id == 104:
            env = obj.parse_as_object()
            require([ptr(env.m_SkyboxMaterial)] == list(map(field, meta["environment"]["skyboxes"])),
                    "skybox")
        elif obj.class_id == 157:
            lighting = obj.parse_as_object()
            maps = [[ptr(x.m_Lightmap), ptr(x.m_DirLightmap), ptr(x.m_ShadowMask)]
                    for x in lighting.m_Lightmaps]
            require(maps == [list(map(field, p)) for p in meta["environment"]["lightmaps"]], "lightmap")
        elif obj.class_id == 108:
            lights += int(obj.parse_as_object().m_Enabled)
    require(lights == meta["environment"]["enabled_lights"], "enabled light count")
    require([e.path for e in member.externals] == [p["path"] for p in meta["externals"]], "external table")
    for item in scene.nodes.values():
        tr = member.objects[int(item["path_id"])].parse_as_object()
        go = member.objects[int(item["owner_path_id"])].parse_as_object()
        require(ptr(tr.m_GameObject) == (0, item["owner_path_id"])
                and ptr(tr.m_Father) == (0, item["parent_path_id"])
                and bool(go.m_IsActive) == item["active_self"], "source hierarchy")
        for attr, value, fields in (("position", tr.m_LocalPosition, "xyz"),
                                    ("scale", tr.m_LocalScale, "xyz"),
                                    ("rotation", tr.m_LocalRotation, "xyzw")):
            require([getattr(value, c) for c in fields] == item[attr], "local " + attr)
    meshes = {}
    for row in scene.placements:
        rid = int(row["renderer_path_id"])
        renderer = member.objects[rid].parse_as_object()
        go = member.objects[int(row["path_id"])].parse_as_object()
        components = [member.objects[c.component.m_PathID] for c in go.m_Component]
        require(ptr(renderer.m_GameObject) == (0, row["path_id"])
                and rid in {o.path_id for o in components}
                and [renderer.m_LightmapIndex, renderer.m_LightmapIndexDynamic] == row["lightmap_indexes"]
                and bool(renderer.m_Enabled) == row["enabled"] and refs[rid] == row["lod"], "renderer placement")
        if row["class_id"] == 23:
            mf, = [o.parse_as_object() for o in components if o.class_id == 33]
            require(ptr(mf.m_GameObject) == (0, row["path_id"]), "MeshFilter owner")
            mesh = mf.m_Mesh
        else:
            mesh = renderer.m_Mesh
        require(ptr(mesh) == (row["mesh_file_id"], row["mesh_path_id"])
                and list(map(ptr, renderer.m_Materials)) ==
                list(zip(row["material_file_ids"], row["material_path_ids"], strict=True)), "mesh or slots")
        if row["mesh_id"] in scene.secondary:
            meshes[row["mesh_id"]] = (row["mesh_file_id"], int(row["mesh_path_id"]))
    bundles = dict(train.files)
    for name in ("base", "basecityofsun", "basespringfield", "basegrindcity", "basenorthtown"):
        bundles.update(unity.load_file(str(folder / name)).files)
    checked = values = 0
    for key, (file_id, path_id) in meshes.items():
        file = member if not file_id else bundles[meta["externals"][file_id-1]["member"]]
        record = scene.secondary[key]
        raw = file.objects[path_id]
        require(raw.class_id == 43, "typed mesh")
        reader = MeshHandler(raw.parse_as_object(), endianess=file.header.endian)
        reader.process()
        require(len(reader.m_Vertices) == record["vertices"] and
                floats(reader.m_UV1 or []) == floats(record["uv"] or []), "UV1 differs")
        if record["uv"] is not None:
            checked += 1
            values += len(record["uv"])
    return dict(renderer_links=len(scene.placements), transforms=len(scene.nodes), lod_levels=levels,
                external_refs=len(meta["externals"]), lights=lights, mesh_channels=len(meshes),
                meshes_with_uv1=checked, uv1_pairs=values, uv1_unsupported=len(meta["uv1_unsupported"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("ledger", type=Path)
    a = p.parse_args()
    print(json.dumps(verify(a.source, a.ledger)))
