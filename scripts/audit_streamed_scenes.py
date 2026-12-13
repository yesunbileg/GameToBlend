"""Audit serialized scene ownership without loading a game or admitting assets.

Run from the repository root: python -m scripts.audit_streamed_scenes SOURCE INDEX.
INDEX is a frozen GameToBlend index containing the mixed-streamed diagnostics.
"""
import argparse
import hashlib
import json
from collections import Counter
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


def make_report(root, frozen_index):
    root = Path(root).resolve(strict=True)
    frozen_bytes = Path(frozen_index).read_bytes()
    frozen = json.loads(frozen_bytes)
    diagnostics = [
        d for d in frozen["input_diagnostics"]
        if d["code"] == STREAMED_SCENE_CODE and d["scene_scope"] == UNVERIFIED
    ]
    if not diagnostics or len({d["source"] for d in diagnostics}) != len(diagnostics):
        raise ValueError("Frozen index has no mixed streamed scene diagnostics or has duplicate inputs")
    rows = []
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
    return {
        "schema": "gametoblend.streamed_scene_ownership_audit.v1",
        "frozen_index_sha256": hashlib.sha256(frozen_bytes).hexdigest(),
        "scope": "serialized evidence only; no runtime, export admission, or cross-bundle closure",
        "counts": dict(sorted(Counter(row["classification"] for row in rows).items())),
        "bundles": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("frozen_index", type=Path)
    args = parser.parse_args()
    print(json.dumps(make_report(args.source, args.frozen_index), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
