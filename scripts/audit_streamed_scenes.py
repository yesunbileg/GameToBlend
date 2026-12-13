"""Audit serialized scene ownership without loading a game or admitting assets.

Run from the repository root: python -m scripts.audit_streamed_scenes SOURCE INDEX.
INDEX is a frozen GameToBlend index containing the mixed-streamed diagnostics.
"""
import argparse
import hashlib
import json
import re
import struct
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

import UnityPy
from UnityPy.files import BundleFile, SerializedFile

from gametoblend.unity import STREAMED_SCENE_CODE, STREAMED_SCENE_MARKER

SCENE_FIELDS = {
    "MeshFilter": {"m_Mesh": "Mesh"},
    "MeshCollider": {"m_Mesh": "Mesh"},
    "SkinnedMeshRenderer": {"m_Mesh": "Mesh", "m_Materials": "Material"},
    "MeshRenderer": {"m_Materials": "Material"},
    "RenderSettings": {
        "m_SkyboxMaterial": "Material",
        "m_CustomReflection": "Cubemap",
        "m_GeneratedSkyboxReflection": "Cubemap",
    },
    "LightmapSettings": {"m_LightingDataAsset": "LightingDataAsset"},
}
# Only the engine-authored script-reference field is used as a fallback.
# Never load or execute the referenced scripts/assembly.
SCRIPT_FIELDS = {"MonoBehaviour": {"m_Script": "MonoScript"}}
UNVERIFIED = "mixed_unverified"


def members_of(bundle):
    pending = [((), bundle)]
    while pending:
        chain, item = pending.pop()
        if isinstance(item, SerializedFile):
            if item.objects or getattr(item, "assetbundle", None) is not None:
                yield chain, item
        elif isinstance(item, BundleFile):
            pending.extend(((*chain, name), child) for name, child in item.files.items())


def pointer_fields(pointer):
    if pointer is None:
        return None
    return [pointer.m_FileID, pointer.m_PathID]


def describe_member(chain, item):
    marker = item.assetbundle
    types = Counter(reader.type.name for reader in item.objects.values())
    preloads = []
    for reader in item.objects.values():
        if reader.type.name != "PreloadData":
            continue
        preload = reader.parse_as_dict()
        preloads.append({
            "path_id": str(reader.path_id),
            "declared_dependencies": preload["m_Dependencies"],
            "pointer_count_by_file_id": dict(Counter(str(p["m_FileID"]) for p in preload["m_Assets"])),
        })
    return {
        "chain": list(chain),
        "marker": getattr(marker, STREAMED_SCENE_MARKER, None),
        "types": dict(sorted(types.items())),
        "externals": [external.path for external in item.externals],
        "main_asset": pointer_fields(marker.m_MainAsset.asset) if marker and marker.m_MainAsset else None,
        "scene_entries": [
            {"asset_path": path, "pointer": pointer_fields(info.asset)}
            for path, info in marker.m_Container
        ] if marker else [],
        "bundle_declared_dependencies": list(marker.m_Dependencies) if marker else [],
        "preload_data": preloads,
    }


def verify_frozen_evidence(members, evidence):
    flags = [
        {"container_chain": m["chain"], "field": STREAMED_SCENE_MARKER, "value": m["marker"]}
        for m in members
    ]
    if sorted(flags, key=lambda v: v["container_chain"]) != sorted(evidence, key=lambda v: v["container_chain"]):
        raise ValueError("Frozen marker evidence does not match the current serialized files")


def classify(members):
    marked = [m for m in members if m["marker"] is True]
    unmarked = [m for m in members if m["marker"] is None]
    if len(members) != 2 or len(marked) != 1 or len(unmarked) != 1:
        return {"classification": UNVERIFIED, "reason": "Not one marked and one unmarked serialized member"}
    scene, companion = unmarked[0], marked[0]
    entries = companion["scene_entries"]
    if (
        companion["types"].get("AssetBundle") != 1
        or scene["types"].get("AssetBundle", 0) != 0
        or len(entries) != 1
        or not entries[0]["asset_path"].casefold().endswith(".unity")
        or entries[0]["pointer"] != [0, 0]
        or companion["main_asset"] != [0, 0]
    ):
        return {"classification": UNVERIFIED, "reason": "Container does not declare a sole null-root scene"}
    if scene["types"].get("RenderSettings") != 1 or not scene["types"].get("GameObject"):
        return {"classification": UNVERIFIED, "reason": "Unmarked member lacks the expected serialized scene records"}
    # Only this two-member, top-level archive layout is modeled. Resolve the
    # complete serialized address, not a name suffix or a matching base name.
    if any(len(chain) != 1 or "/" in chain[0] or "\\" in chain[0]
           for chain in (scene["chain"], companion["chain"])):
        return {"classification": UNVERIFIED, "reason": "Archive layout is not modeled"}
    external = f'archive:/{scene["chain"][0]}/{companion["chain"][0]}'
    links = [i for i, path in enumerate(scene["externals"], 1) if path == external]
    if len(links) != 1:
        return {"classification": UNVERIFIED, "reason": "No unique exact scene-to-companion external address"}
    return {
        "classification": "scene_linked_no_ordinary_root",
        "scene_asset_path": entries[0]["asset_path"],
        "scene_member": scene["chain"],
        "companion_member": companion["chain"],
        "companion_external_file_id": links[0],
        "companion_external_path": external,
    }


def direct_witness(scene, companion, file_id):
    """Prove one concrete used pointer; this does not traverse the graph."""
    return find_witness(scene, companion, file_id, SCENE_FIELDS) or find_witness(
        scene, companion, file_id, SCRIPT_FIELDS,
    )


def find_witness(scene, companion, file_id, class_fields):
    for reader in scene.objects.values():
        fields = class_fields.get(reader.type.name)
        if not fields:
            continue
        value = reader.parse_as_dict()
        for key, expected_type in fields.items():
            pointers = value.get(key)
            pointers = pointers if isinstance(pointers, list) else [pointers]
            for index, pointer in enumerate(pointers):
                if not isinstance(pointer, dict) or pointer.get("m_FileID") != file_id:
                    continue
                path_id = pointer.get("m_PathID")
                if type(path_id) is not int or path_id == 0:
                    continue
                target = companion.objects.get(path_id)
                if target is not None and target.type.name == expected_type:
                    return {
                        "scene_object_class": reader.type.name,
                        "scene_object_path_id": str(reader.path_id),
                        "field": key,
                        "array_index": index if isinstance(value.get(key), list) else None,
                        "file_id": file_id,
                        "companion_object_class": target.type.name,
                        "companion_object_path_id": str(target.path_id),
                    }
    return None


def checked_source(root, source):
    if not isinstance(source, str) or "\\" in source:
        raise ValueError("Frozen source path is not a POSIX relative path")
    path = PurePosixPath(source)
    if path.is_absolute() or ".." in path.parts or len(path.parts) == 0 or path.as_posix() != source:
        raise ValueError("Frozen source path is not a normalized POSIX relative path")
    resolved = (root / path).resolve(strict=True)
    if not resolved.is_relative_to(root) or not resolved.is_file():
        raise ValueError("Frozen source path is not a regular file under the source root")
    return resolved


BUILTIN_RESOURCES = {
    "Library/unity default resources": ("unity default resources", "00000000000000000e00000000000000"),
    "Resources/unity_builtin_extra": ("unity_builtin_extra", "00000000000000000f00000000000000"),
}
CAB_MEMBER = re.compile(r"CAB-[0-9a-fA-F]{32}\Z")
MANIFEST_LEAF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
MAX_MANIFEST_SIZE = 16 * 1024 * 1024


def dependency_sidecar(root, source, hashes):
    """Read the authored leaf names, never the original machine's absolute paths."""
    key = source + ".manifest"
    try:
        path = checked_source(root, key)
        with path.open("rb") as stream:
            raw = stream.read(MAX_MANIFEST_SIZE + 1)
    except (OSError, ValueError):
        return set(), "missing_or_invalid_sidecar"
    if len(raw) > MAX_MANIFEST_SIZE:
        return set(), "oversized_sidecar"
    hashes[key] = hashlib.sha256(raw).hexdigest()
    try:
        lines = raw.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError:
        return set(), "invalid_sidecar_encoding"
    heads = [i for i, line in enumerate(lines) if line.startswith("Dependencies:")]
    if len(heads) != 1 or lines[heads[0]] not in ("Dependencies:", "Dependencies: []"):
        return set(), "invalid_dependencies_section"
    names = set()
    for line in lines[heads[0] + 1:]:
        if not line.strip():
            continue
        if not line.startswith("- "):
            if not line[0].isspace() and not line.startswith("-") and ":" in line:
                break
            return set(), "invalid_dependency_path"
        if lines[heads[0]] != "Dependencies:":
            return set(), "invalid_dependency_path"
        authored = line[2:]
        tokens = authored.split("/")
        if (not authored or "\\" in authored or any(x in ("", ".", "..") for x in tokens)
                or not MANIFEST_LEAF.fullmatch(tokens[-1])):
            return set(), "invalid_dependency_path"
        names.add(PurePosixPath(source).with_name(tokens[-1]).as_posix())
    return names, None


def owner_members(stream, name):
    # No external resolution or script parsing: inspect only serialized member names.
    bundle = UnityPy.Environment().load_file(stream, name=name)
    return [chain for chain, _ in members_of(bundle)]


def checked_owner_snapshot(root, source, read_members):
    try:
        path = checked_source(root, source)
        with path.open("rb") as stream:
            before = hashlib.file_digest(stream, "sha256").hexdigest()
            stream.seek(0)
            members = read_members(stream, path.name)
            stream.seek(0)
            after = hashlib.file_digest(stream, "sha256").hexdigest()
    except (OSError, ValueError, TypeError, EOFError, struct.error) as exc:
        return (), None, type(exc).__name__
    if before != after:
        return (), None, "unstable_snapshot"
    if not members:
        return (), None, "no_serialized_members"
    return members, before, None


def transitive_members(links, source):
    pending, resolved = list(links[source]), set()
    while pending:
        key = pending.pop()
        if key not in resolved and key != source:
            resolved.add(key)
            pending.extend(links.get(key, ()))
    return resolved


def builtin_owner(source, filename):
    path = PurePosixPath(source)
    if path.parent.parts[-3:] == ("StreamingAssets", "Standalone", "Bundles"):
        return (path.parents[3] / "Resources" / filename).as_posix()
    return None


def audit_dependency_owners(root, scenes, *, read_members=owner_members):
    """Classify declared serialized file addresses; never admit or traverse assets."""
    hashes, manifest_issues, owner_issues = {}, {}, {}
    links = {}
    pending = sorted(scenes)
    while pending:
        source = pending.pop()
        if source in links:
            continue
        dependencies, issue = dependency_sidecar(root, source, hashes)
        links[source] = dependencies
        if issue:
            manifest_issues[source] = issue
        pending.extend(sorted(dependencies - links.keys()))
    candidates = defaultdict(set)
    for source in sorted(links.keys() - scenes.keys()):
        members, digest, issue = checked_owner_snapshot(root, source, read_members)
        if issue:
            owner_issues[source] = issue
            continue
        hashes[source] = digest
        for chain in members:
            if len(chain) == 1 and CAB_MEMBER.fullmatch(chain[0]):
                member, = chain
                candidates[f"archive:/{member}/{member}"].add(source)

    builtins = {}
    for source, scene_members in scenes.items():
        addresses = {d["path"] for m in scene_members for d in m["declarations"]}
        for address in sorted(addresses & BUILTIN_RESOURCES.keys()):
            filename, _ = BUILTIN_RESOURCES[address]
            key = builtin_owner(source, filename)
            if key is not None and key not in builtins:
                members, digest, issue = checked_owner_snapshot(root, key, read_members)
                builtins[key] = members == [()]
                if builtins[key]:
                    hashes[key] = digest
                else:
                    owner_issues[key] = issue or "unexpected_builtin_layout"

    rows, counts = {}, Counter()
    for source, members in sorted(scenes.items()):
        direct, reachable = links[source], transitive_members(links, source)
        entries = rows[source] = []
        for member in members:
            chain = member["chain"]
            for file_id, declaration in enumerate(member["declarations"], 1):
                address, guid = declaration["path"], declaration["guid"]
                row = {"member": chain, "file_id": file_id, "address": address, "guid": guid}
                local = [m["chain"] for m in members
                         if len(chain) == len(m["chain"]) == 1
                         and all(token not in name for token in ("/", "\\") for name in (chain[0], m["chain"][0]))
                         and address == f"archive:/{chain[0]}/{m['chain'][0]}"]
                owners = sorted(candidates.get(address, ()))
                if address.startswith("archive:/") and guid != "0" * 32:
                    status = "archive_guid_unverified"
                elif len(local) == 1:
                    status = "same_bundle_exact"
                    row.update(owner=source, owner_member=local[0])
                elif address in BUILTIN_RESOURCES:
                    name, exact_guid = BUILTIN_RESOURCES[address]
                    key = builtin_owner(source, name)
                    if guid == exact_guid and builtins.get(key):
                        status = "builtin_exact_guid"
                        row.update(owner=key)
                    else:
                        status = "builtin_unverified"
                elif len(owners) > 1:
                    status = "ambiguous_exact_owner"
                    row.update(candidates=owners)
                elif owners:
                    owner, = owners
                    status = ("direct_manifest" if owner in direct else "transitive_manifest" if owner in reachable
                              else "physically_present_not_manifest_reachable")
                    row.update(owner=owner)
                else:
                    status = "no_exact_owner"
                entries.append(row | {"classification": status})
                counts[status] += 1
    return {
        "scope": "declared serialized file addresses in the audited manifest inventory only; not typed PPtr or runtime closure",
        "counts": dict(sorted(counts.items())),
        "manifest_issues": manifest_issues,
        "owner_issues": owner_issues,
        "input_sha256": hashes,
        "external_dependency_closure": "not_verified",
        "ordinary_export_admission": "blocked",
        "bundles": rows,
    }


def make_report(root, frozen_index, *, dependency_owners=False):
    root = Path(root).resolve(strict=True)
    frozen_bytes = Path(frozen_index).read_bytes()
    frozen = json.loads(frozen_bytes)
    diagnostics = [
        d for d in frozen["input_diagnostics"]
        if d["code"] == STREAMED_SCENE_CODE and d["scene_scope"] == UNVERIFIED
    ]
    if not diagnostics or len({d["source"] for d in diagnostics}) != len(diagnostics):
        raise ValueError("Frozen index has no mixed streamed scene diagnostics or has duplicate inputs")
    rows, owner_scenes = [], {}
    for diagnostic in sorted(diagnostics, key=lambda d: d["source"]):
        path = checked_source(root, diagnostic["source"])
        with path.open("rb") as bundle_stream:
            sha256 = hashlib.file_digest(bundle_stream, "sha256").hexdigest()
            bundle_stream.seek(0)
            env = UnityPy.Environment()
            bundle = env.load_file(bundle_stream, name=path.name)
            if not isinstance(bundle, BundleFile):
                raise ValueError(f"Expected a Unity bundle: {diagnostic['source']}")
            files = dict(members_of(bundle))
            members = [describe_member(chain, item) for chain, item in sorted(files.items())]
            if dependency_owners:
                owner_scenes[diagnostic["source"]] = [
                    {"chain": list(chain), "declarations": [
                        {"path": external.path, "guid": external.guid.hex()}
                        for external in item.externals
                    ]} for chain, item in sorted(files.items())
                ]
            verify_frozen_evidence(members, diagnostic["evidence"])
            result = classify(members)
            if result["classification"] != UNVERIFIED:
                result["direct_pptr_witness"] = direct_witness(
                    files[tuple(result["scene_member"])],
                    files[tuple(result["companion_member"])],
                    result["companion_external_file_id"],
                )
                if result["direct_pptr_witness"] is None:
                    result["classification"] = UNVERIFIED
                    result["reason"] = "Exact external declaration has no concrete supported PPtr witness"
            rows.append({
                "source": diagnostic["source"],
                "source_sha256": sha256,
                **result,
                "members": members,
                "external_dependency_closure": "not_verified",
                "ordinary_export_admission": "blocked",
            })
    report = {
        "schema": "gametoblend.streamed_scene_ownership_audit.v1",
        "frozen_index_sha256": hashlib.sha256(frozen_bytes).hexdigest(),
        "scope": "serialized evidence only; no runtime, export admission, or cross-bundle closure",
        "counts": dict(sorted(Counter(row["classification"] for row in rows).items())),
        "bundles": rows,
    }
    if dependency_owners:
        report["dependency_owner_census"] = audit_dependency_owners(root, owner_scenes)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("frozen_index", type=Path)
    parser.add_argument("--dependency-owners", action="store_true",
                        help="Also trace exact declared CAB addresses and authored manifest dependencies; never admits export.")
    args = parser.parse_args()
    print(json.dumps(make_report(args.source, args.frozen_index, dependency_owners=args.dependency_owners), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
