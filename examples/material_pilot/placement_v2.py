"""Exact hash, pass/property and real renderer join. Metadata only; never READY.

python -m examples.material_pilot.placement_v2 SOURCE CENSUS PLACEMENTS.jsonl.gz NEW_DIR
"""
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
from pathlib import Path
import sys

from adapters.blender.material_census import encode
from adapters.blender.proof_static import PREFAB_BUILD as BUILD
from examples.material_pilot import pass_oracle as oracle
from game_direct_api import dots, scenes


def describe(shader):
    return dict(**oracle.inspect(shader), properties=[
        dict(name=p.m_Name, kind=p.m_Type, flags=p.m_Flags) for p in shader.m_PropInfo.m_Props])


def _key(value):
    return sha256(encode(value)).hexdigest()


def placements(rows, materials):
    """Consume full native scene-census, with or without --uv1, preserving slot multiplicity."""
    counts, by_scene = defaultdict(Counter), defaultdict(Counter)
    transforms, renderers, closed = set(), set(), set()
    unbound, multiple = [], []
    refs = 0
    secondary, ao = {}, Counter()
    require = dots.require
    for row in rows:
        require(row["game_id"] == "wz2" and row["build_id"] == BUILD, "placement scope")
        member, digest = row["member"], row["source_sha256"]
        key = member, digest
        require(key not in closed, "placement after scene closure")

        def asset(field):
            return dots.asset_id(dict(game_id="wz2", build_id=BUILD, source_sha256=digest,
                                      member=member, path_id=row[field]))

        if row["schema"] == "gdatb.transform.v1":
            ident = row["instance_id"]
            require(ident == asset("path_id") and ident not in transforms, "transform identity")
            transforms.add(ident)
            by_scene[key]["transforms"] += 1
            continue
        if row["schema"] == "gdatb.uv.v1":
            scenes.check_uv(row)
            pair = (member, digest, row["mesh_id"])
            require(pair not in secondary, "duplicate secondary UV")
            secondary[pair] = row["uv"] is not None
            by_scene[key]["uv1_meshes"] += 1
            continue
        require(row["runtime_verified"] is False, "offline evidence only")
        if row["schema"] == "gdatb.scene_summary.v1":
            require(row["verified_sources"] == 77 and row["duplicates"] == 0
                    and row["unowned_renderers"] == 0 and row["owners"] == row["renderer_count"]
                    and row["missing"] == by_scene[key]["missing"]
                    and row["resolved"] == row["renderer_count"] - row["missing"]
                    and all(row[k] == by_scene[key][k] for k in ("renderer_count", "transforms")),
                    "wrong scene summary")
            require(row.get("uv1_meshes", 0) == by_scene[key]["uv1_meshes"]
                    and (row.get("uv1_requested") is True or not by_scene[key]["uv1_meshes"]),
                    "wrong secondary UV count")
            closed.add(key)
            continue
        require(row["schema"] == "gdatb.scene.v1" and row["renderer_id"] == asset("renderer_path_id")
                and row["owner_id"] == asset("path_id") and row["instance_id"] == asset("transform_path_id")
                and row["instance_id"] in transforms and row["renderer_id"] not in renderers, "renderer binding")
        renderers.add(row["renderer_id"])
        # "missing" counts renderer dependencies, not absent census rows.
        # It includes the two real zero-slot renderers, which must remain HOLD.
        if any(flag.startswith("missing_") for flag in row["flags"]):
            by_scene[key]["missing"] += 1
        by_scene[key]["renderer_count"] += 1
        ids, shaders = row["material_ids"], row["shader_sha256"]
        require(len(ids) == len(shaders) and (ids or "missing_material" in row["flags"]),
                "shader order or missing-material evidence")
        slots = []
        for index, (ident, shader) in enumerate(zip(ids, shaders, strict=True)):
            require(ident in materials, "missing material")
            source = materials[ident]
            require(shader == source["shader_sha256"]
                    or shader is None and source["shader_kind"] == "builtin_shader" and not source["recipe"],
                    "wrong shader digest")
            refs += 1
            counts[ident][index] += 1
            if source["recipe"] == "wzcorewar-ao-v1":
                state = secondary.get((member, digest, row["mesh_id"]))
                ao["unknown" if state is None else "present" if state else "absent"] += 1
            if len(ids) > 1:
                slots.append(dict(index=index, material_id=ident, shader_sha256=shader,
                                  recipe=source["recipe"], reason=source["reason"]))
        if len(ids) != 1:
            entry = {k: row[k] for k in ("member", "owner_id", "renderer_id", "mesh_id", "submeshes")}
            blocked = [s["index"] for s in slots if not s["recipe"]]
            # A positive metadata result is still NOT a verified renderer.
            supported = bool(slots) and not blocked and len(slots) == row["submeshes"]
            entry.update(slots=slots, blocked_slots=blocked, status="CANDIDATE" if supported else "HOLD")
            (multiple if ids else unbound).append(entry)
    require(closed and set(by_scene) == closed, "unclosed scene stream")
    return dict(scenes=len(closed), transforms=len(transforms), renderers=len(renderers),
                missing_dependencies=sum(c["missing"] for c in by_scene.values()),
                uv1_sidecars=len(secondary), ao_uv1=ao, references=refs, placed_materials=len(counts), counts=counts, unbound=unbound, multiple=multiple)


def load_census(path):
    summary = dots.loads((path / "summary.json").read_bytes())
    dots.require(summary["build_id"] == BUILD and summary["game_id"] == "wz2", "pinned build")
    values = []
    for name, field, count in (("materials", "materials_sha256", 953), ("shaders", "shader_sha256", 383)):
        data = (path / (name + ".jsonl")).read_bytes()
        dots.require(summary[field] == sha256(data).hexdigest(), "catalog changed")
        rows = list(map(dots.loads, data.splitlines()))
        dots.require(len(rows) == count, "catalog population")
        values.append(rows)
    return values


def group(rows, table, stream):
    by_id = {r["material_id"]: r for r in rows}
    dots.require(len(by_id) == len(rows) == 953 and len(table) == 383, "source indexes")
    meta = placements(stream, by_id)
    dots.require([meta[k] for k in ("scenes", "transforms", "renderers", "references", "placed_materials")]
                 == [50, 141080, 117268, 117296, 414]
                 and len(meta["multiple"]) == 16 and len(meta["unbound"]) == 2, "incomplete placement proof")
    counts = meta.pop("counts")
    groups, uses = Counter(), Counter()
    joined = []
    for row in oracle.join_passes(rows, table):
        slots = counts.get(row["material_id"], {})
        uses_by_slot = {str(k): v for k, v in sorted(slots.items())}
        kind = row["recipe"] or "HOLD/" + row["reason"]
        groups[kind] += 1
        uses[kind] += sum(slots.values())
        declarations = table[row["shader_id"]]["properties"] if row["passes"] is not None else None
        props = {k: row[k] for k in ("floats", "colors", "textures")}
        joined.append(dict(row, slot_counts=uses_by_slot, properties_sha256=_key(props),
                           shader_properties_sha256=None if declarations is None else _key(declarations),
                           pass_sha256=None if row["passes"] is None else _key(row["passes"])))
    shaders = list(table.values())
    meta.update(build_id=BUILD, materials=len(joined), shader_count=len(shaders),
                material_hashes=len({r["material_sha256"] for r in joined}),
                saved_properties=len({r["properties_sha256"] for r in joined}),
                variants=len({r["variant_sha256"] for r in joined}),
                shader_hashes=len({r["sha256"] for r in shaders}),
                builtin_materials=sum(r["passes"] is None for r in joined),
                passes=sum(len(r["passes"]) for r in shaders),
                pass_tables=len({_key(r["passes"]) for r in shaders}),
                shader_property_tables=len({_key(r["properties"]) for r in shaders}),
                recipes=groups, usage=uses, runtime_verified=False, ready=0)
    dots.require(sum(uses.values()) == meta["references"], "lost slot")
    return meta, joined


def write(folder, summary, joined, table):
    folder.mkdir(exist_ok=False)
    payloads = {"shader-table.json": encode(table), "joined.jsonl": b"".join(encode(r)+b"\n" for r in joined)}
    for filename, raw in payloads.items():
        with (folder / filename).open("xb") as stream:
            stream.write(raw)
    summary["files"] = {name: sha256(raw).hexdigest() for name, raw in payloads.items()}
    with (folder / "summary.json").open("xb") as stream:
        stream.write(encode(summary) + b"\n")
    print(encode({k: v for k, v in summary.items() if k not in ("multiple", "unbound")}).decode())


def main(source, census, placements_file, out):
    source = source.resolve(strict=True)
    dots.require(not out.resolve().is_relative_to(source) and not out.exists(), "separate new folder")
    rows, shaders = load_census(census)
    table = oracle.census(source, shaders, inspector=describe)
    with gzip.open(placements_file, "rb") as stream:
        summary, joined = group(rows, table, map(dots.loads, stream))
    write(out, summary, joined, table)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
