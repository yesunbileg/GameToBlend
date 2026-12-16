"""Independent, optional cross-check of the material census on pinned WZ2.

Never used by the engine, the export path or a readiness gate. The independent
reader receives only bytes whose file, object, PathID, member and digest match
the native census. It never resolves other files for the caller.
"""
from collections import defaultdict
import argparse
import gc
import hashlib
from pathlib import Path

from adapters.blender.material_census import encode
from game_direct_api import dots


def join_passes(rows, table):
    """Keep all original decisions, including shader variants not reviewed."""
    for row in rows:
        if row["shader_kind"] == "builtin_shader":
            yield dict(row, passes=None, shader_name=None)
            continue
        item = table.get(row["shader_id"])
        dots.require(item and item["sha256"] == row["shader_sha256"], "unverified shader source")
        yield dict(row, passes=item["passes"], shader_name=item.get("name"))


def inspect(shader):
    passes = []
    for sub_index, sub in enumerate(shader.m_SubShaders):
        for index, item in enumerate(sub.m_Passes):
            s = item.m_State
            blend = s.rtBlend0
            passes.append(dict(sub=sub_index, index=index, name=s.m_Name, tags=dict(s.m_Tags.tags),
                               zwrite=s.zWrite.val, cull=s.culling.val, alpha_to_mask=s.alphaToMask.val,
                               src=blend.srcBlend.val, dst=blend.destBlend.val,
                               srcAlpha=blend.srcBlendAlpha.val, dstAlpha=blend.destBlendAlpha.val))
    return dict(name=shader.m_Name, passes=passes)


def census(source, shaders, *, inspector=inspect):
    # Deliberately isolated. The normal producer requires neither this package
    # nor a copy of the game on the machine that verifies Blender packets.
    import UnityPy
    files = defaultdict(dict)
    for shader in shaders:
        group = files[shader["source_sha256"]]
        k = (shader["member"], shader["path_id"])
        dots.require(k not in group, "duplicate shader reference")
        group[k] = shader
    member = source / "mognol"
    bundles = member / "StreamingAssets/Standalone/Bundles"
    dots.require(member.resolve() == member and bundles.resolve() == bundles, "source path changed")
    paths = list(member.glob("*.assets")) + [f for f in bundles.iterdir() if f.suffix != ".manifest"]
    found = {}
    for path in sorted(paths):
        if not path.is_file() or path.is_symlink():
            continue
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest not in files:
                continue
            stream.seek(0)
            data = stream.read()
        dots.require(hashlib.sha256(data).hexdigest() == digest, "source changed during census")
        env = UnityPy.load(data)
        for obj in env.objects:
            if obj.class_id != 48:
                continue
            key = (path.name if path.suffix == ".assets" else str(obj.assets_file.name), str(obj.path_id))
            item = files[digest].get(key)
            if item is None:
                continue
            dots.require(hashlib.sha256(obj.get_raw_data()).hexdigest() == item["sha256"]
                         and item["id"] not in found, "ambiguous or changed shader")
            found[item["id"]] = dict(sha256=item["sha256"], **inspector(obj.read().m_ParsedForm))
        del env, data
        gc.collect()
    dots.require(len(found) == len(shaders), "incomplete shader census")
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("census", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    output = args.output.parent.resolve(strict=True) / args.output.name
    dots.require(output.name not in ("", ".", "..") and not output.is_relative_to(source),
                 "output must be outside the source")
    summary = dots.loads((args.census / "summary.json").read_bytes())
    dots.require(summary["game_id"] == "wz2", "WZ2 evidence only")

    def rows(name, digest, total):
        raw = (args.census / name).read_bytes()
        dots.require(hashlib.sha256(raw).hexdigest() == summary[digest], "census hash mismatch")
        rows = list(map(dots.loads, raw.splitlines()))
        dots.require(len(rows) == summary[total], "census count mismatch")
        return rows

    table = census(source, rows("shaders.jsonl", "shader_sha256", "shader_assets"))
    joined = join_passes(rows("materials.jsonl", "materials_sha256", "materials"), table)
    data = b"".join(encode(r) + b"\n" for r in joined)
    with output.open("xb") as stream:
        stream.write(data)
    print(encode(dict(build_id=summary["build_id"], shader_objects=len(table),
                      passes=sum(len(v["passes"]) for v in table.values()),
                      sha256=hashlib.sha256(data).hexdigest())).decode())


if __name__ == "__main__":
    main()
