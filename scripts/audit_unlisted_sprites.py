"""Audit unlisted Sprite references in an existing --dependency-owners report.

Run: python -m scripts.audit_unlisted_sprites SOURCE OWNERSHIP_JSON
Only the paired PreloadData + single-page SpriteAtlas layout is modeled. The
census supplies the unlisted classification. Recheck the selected scene and
owner bytes and actual pointers; never load scripts, resolve by name, or export.
PreloadData.m_Dependencies must name that owner once. This is separate from
manifest reachability and is never used to choose the owner or Sprite.
Exit 0 only for a nonempty, fully matched selection. Inconsistent census,
no_targets and incomplete matches exit 2. This does not refresh the manifests.
"""

import argparse
import hashlib
import json
import struct
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

import UnityPy
from UnityPy.files import BundleFile

from scripts.audit_streamed_scenes import CAB_MEMBER, checked_source

UNLISTED = "physically_present_not_manifest_reachable"
INVALID = (OSError, EOFError, ValueError, TypeError, KeyError, IndexError, AttributeError, struct.error)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def fingerprint(data):
    return digest(json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode())


def decode_bundle(data):
    bundle = UnityPy.Environment().load_file(data)
    require(isinstance(bundle, BundleFile), "not a Unity bundle")
    return bundle.files


def snapshot(root, source, expected):
    data = checked_source(root, source).read_bytes()
    require(digest(data) == expected, "source differs from census")
    return decode_bundle(data)


def pointer(p):
    require(set(p) == {"m_FileID", "m_PathID"} and all(type(v) is int for v in p.values()), "invalid PPtr")
    return p["m_FileID"], p["m_PathID"]


def local(p):
    fid, pid = pointer(p)
    require(fid == 0 and pid != 0, "expected non-null local PPtr")
    return pid


def typed(member, pid, kind):
    obj = member.objects[pid]
    require(obj.type.name == kind and obj.path_id == pid, f"not the exact {kind} target")
    return obj.parse_as_dict()


def texture(member, pid, files, cab):
    """Hash inline scene DXT5 or the exact owner CAB .resS range, never a disk fallback."""
    data = typed(member, pid, "Texture2D")
    w, h = data["m_Width"], data["m_Height"]
    size = data["m_CompleteImageSize"]
    require(all(type(v) is int and v > 0 for v in (w, h, size))
            and (data["m_TextureFormat"], data["m_MipCount"], data["m_ImageCount"]) == (12, 1, 1)
            and size == ((w+3)//4) * ((h+3)//4) * 16, "unsupported DXT5 layout")
    stream = data["m_StreamData"]
    offset, length, address = stream["offset"], stream["size"], stream["path"]
    payload = data["image data"]
    require(type(offset) is int and type(length) is int and isinstance(payload, bytes), "invalid texture fields")
    if cab is None:
        require((offset, length, address) == (0, 0, ""), "expected inline scene texture")
    else:
        require(not payload and address == f"archive:/{cab}/{cab}.resS", "expected exact owner stream")
        resource = files[cab + ".resS"]
        require(length == size and 0 <= offset <= resource.Length - length, "invalid resource range")
        resource.Position = offset
        payload = resource.read_bytes(length)
    require(len(payload) == size, "incorrect texture payload size")
    metadata = {k: v for k, v in data.items() if k not in ("image data", "m_StreamData")}
    return {"path_id": str(pid), "storage": "stream" if cab else "inline", "offset": offset,
            "path": address, "size": size, "width": w, "height": h, "format": "DXT5",
            "sha256": digest(payload), "metadata_sha256": fingerprint(metadata)}


def key(value):
    guid, local_id = value
    fields = tuple(guid[f"data[{n}]"] for n in range(4))
    require(len(guid) == 4 and type(local_id) is int
            and all(type(n) is int and 0 <= n < 2**32 for n in fields), "bad render key")
    return (*fields, local_id)


def single_page(atlas, member, files, cab=None):
    entries, pids = {}, set()
    for render_key, value in atlas["m_RenderDataMap"]:
        token = key(render_key)
        require(token not in entries, "duplicate render key")
        require(pointer(value["alphaTexture"]) == (0, 0) and not value.get("secondaryTextures"),
                "additional atlas textures not modeled")
        entries[token] = fingerprint({k: v for k, v in value.items() if k != "texture"})
        pids.add(local(value["texture"]))
    require(len(pids) == 1, "expected exactly one texture page")
    return entries, texture(member, pids.pop(), files, cab)


def preload_dependency(preload, owner):
    names = preload["m_Dependencies"]
    leaf = PurePosixPath(owner).name
    require(isinstance(names, list) and all(isinstance(n, str) for n in names)
            and names.count(leaf) == 1, "expected one exact PreloadData owner dependency")
    return {"name": leaf, "index": names.index(leaf)}


def scene_pairs(files, decl, cache):
    name, = decl["member"]
    member = files[name]
    fid = decl["file_id"]
    require(type(fid) is int and 1 <= fid <= len(member.externals), "bad external ID")
    ext = member.externals[fid - 1]
    require(ext.path == decl["address"] and ext.guid.hex() == decl["guid"] == "0"*32,
            "external path or GUID differs")
    packed, preload = {}, {}
    for pid, reader in member.objects.items():
        kind = reader.type.name
        if kind not in ("PreloadData", "SpriteAtlas"):
            continue
        obj = typed(member, pid, kind)
        table, field = (packed, "m_PackedSprites") if kind == "SpriteAtlas" else (preload, "m_Assets")
        for index, p in enumerate(obj[field]):
            file_id, sid = pointer(p)
            if file_id != fid:
                continue
            require(sid and sid not in table, "null or duplicate sprite")
            if table is preload:
                preload[sid] = (pid, index, preload_dependency(obj, decl["owner"]))
            else:
                packed[sid] = (pid, index)
                if pid not in cache:
                    cache[pid] = single_page(obj, member, files)
    require(packed and packed.keys() == preload.keys(), "unpaired sprite pointers")
    return [(sid, packed[sid], preload[sid], cache[packed[sid][0]]) for sid in sorted(packed)]


def compare(row, sid, page, files, cab, cache):
    member = files[cab]
    sprite = typed(member, sid, "Sprite")
    rd = sprite["m_RD"]
    require(pointer(rd["texture"]) == pointer(rd["alphaTexture"]) == (0, 0) and rd["secondaryTextures"] == [],
            "extra Sprite texture not modeled")
    aid = local(sprite["m_SpriteAtlas"])
    if aid not in cache:
        atlas = typed(member, aid, "SpriteAtlas")
        cache[aid] = ([pointer(p) for p in atlas["m_PackedSprites"]], *single_page(atlas, member, files, cab))
    packed, entries, owner_tex = cache[aid]
    require(packed.count((0, sid)) == 1, "missing or ambiguous atlas backlink")
    token = key(sprite["m_RenderDataKey"])
    scene_entries, scene_tex = page
    row.update(owner_atlas_path_id=str(aid), owner_packed_index=packed.index((0, sid)),
               render_key=[*token[:4], str(token[4])], owner_texture=owner_tex)
    require(token in entries and token in scene_entries, "render key missing")
    row.update(owner_render_sha256=entries[token], scene_render_sha256=scene_entries[token])
    same = entries[token] == scene_entries[token] and all(
        scene_tex[k] == owner_tex[k] for k in ("sha256", "metadata_sha256")
    )
    row["status"] = "matched" if same else "different"


def unverified(row, exc):
    row.update(status="unverified", reason=f"{type(exc).__name__}: {exc}")


def unique_census_object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate census key")
    return obj


def check_totals(report, observed):
    totals = report.get("counts")
    require(isinstance(totals, dict) and all(type(v) is int for v in totals.values())
            and totals == dict(observed), "inconsistent census totals")


def census_scenes(ownership, census):
    """Reconcile all rows, including listed externals, before selecting unlisted ones."""
    scenes = {s["source"]: s for s in ownership["bundles"]}
    require(scenes and len(scenes) == len(ownership["bundles"])
            and scenes.keys() == census["bundles"].keys(), "inconsistent census scenes")
    check_totals(ownership, Counter(s["classification"] for s in scenes.values()))
    classes = Counter()
    for source, scene in scenes.items():
        members = {tuple(m["chain"]): m["externals"] for m in scene["members"]}
        require(len(members) == len(scene["members"]), "duplicate census member")
        expected = {(chain, fid): address for chain, paths in members.items()
                    for fid, address in enumerate(paths, 1)}
        for row in census["bundles"][source]:
            key = (tuple(row["member"]), row["file_id"])
            require(type(key[1]) is int and key in expected and expected.pop(key) == row["address"],
                    "invalid or duplicate census declaration")
            classes[row["classification"]] += 1
        require(not expected, "missing census declaration")
    check_totals(census, classes)
    return scenes


def trace(root, ownership):
    require(ownership["schema"] == "gametoblend.streamed_scene_ownership_audit.v1", "unsupported census")
    census = ownership["dependency_owner_census"]
    require(not census["owner_issues"] and not census["manifest_issues"], "incomplete census")
    scenes = census_scenes(ownership, census)
    records, jobs, declarations = [], defaultdict(list), set()
    for source, rows in sorted(census["bundles"].items()):
        files, cache = None, {}
        for decl in rows:
            if decl["classification"] != UNLISTED:
                continue
            scene = scenes[source]
            owner = decl["owner"]
            identity = (source, tuple(decl["member"]), decl["file_id"])
            declarations.add(identity)
            base = {"scene": source, "member": decl["member"], "file_id": decl["file_id"],
                    "scene_sha256": scene["source_sha256"], "address": decl["address"],
                    "owner": owner, "owner_sha256": census["input_sha256"][owner]}
            try:
                require(scene["classification"] == "scene_linked_no_ordinary_root"
                        and scene["companion_member"] == decl["member"], "not the verified companion")
                cab = decl["address"].split("/")[-1]
                require(CAB_MEMBER.fullmatch(cab) and decl["address"] == f"archive:/{cab}/{cab}", "bad CAB address")
                if files is None:
                    files = snapshot(root, source, base["scene_sha256"])
                pairs = scene_pairs(files, decl, cache)
            except INVALID as exc:
                unverified(base, exc)
                records.append(base)
                continue
            for sid, (aid, index), (preload, slot, dependency), page in pairs:
                row = dict(base, sprite_path_id=str(sid), scene_atlas_path_id=str(aid), packed_index=index,
                           preload_path_id=str(preload), preload_index=slot, preload_dependency=dependency,
                           scene_texture=page[1])
                records.append(row)
                jobs[owner, cab].append((row, sid, page))

    for (owner, cab), pairs in sorted(jobs.items()):
        files, cache = None, {}
        try:
            files = snapshot(root, owner, census["input_sha256"][owner])
        except INVALID as exc:
            for row, _, _ in pairs:
                unverified(row, exc)
            continue
        for row, sid, page in pairs:
            try:
                compare(row, sid, page, files, cab, cache)
            except INVALID as exc:
                unverified(row, exc)

    matched = [r for r in records if r["status"] == "matched"]
    failed = {(r["scene"], tuple(r["member"]), r["file_id"]) for r in records if r["status"] != "matched"}
    return {
        "schema": "gametoblend.unlisted_sprite_audit.v1",
        "status": "no_targets" if not declarations else "incomplete" if failed else "matched",
        "scope": "Unlisted per supplied census. Selected serialized pointers and payloads only; no runtime proof.",
        "external_dependency_closure": "not_verified", "ordinary_export_admission": "blocked",
        "counts": {"declarations": len(declarations), "matched_declarations": len(declarations - failed),
                   "matched_pairs": len(matched),
                   "matched_sprites": len({(r["owner"], r["address"], r["sprite_path_id"]) for r in matched})},
        "records": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("ownership_json", type=Path)
    args = parser.parse_args()
    try:
        raw = args.ownership_json.read_bytes()
        ownership = json.loads(raw, object_pairs_hook=unique_census_object)
        result = trace(args.source.resolve(strict=True), ownership)
    except INVALID as exc:
        parser.error(str(exc))
    result["census_sha256"] = digest(raw)
    print(json.dumps(result, indent=2, sort_keys=True))
    if result["status"] != "matched":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
