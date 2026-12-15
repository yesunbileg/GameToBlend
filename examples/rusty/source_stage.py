"""One exact signed PathID→source-bound Blender spec pilot, using legacy GameToBlend.

Offline, read-only inputs. Do not load bundles or worker code from untrusted sources.
This is not the GDATB native rig implementation and does not run the Unity player.
"""
import argparse
from copy import copy
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sys

BUNDLES = "mognol/StreamingAssets/Standalone/Bundles/"
PINNED = {
    "base": "77a9289c3490000ae01ba021c74b5794588313956ece3207c8357bba4287dbbb",
    "basecityofsun": "d9a34e9faf13cd0437a2cc15ed2059811471d776758268144c3163413ce554cf",
    "aldaengine": "d5e0fe2374d0a1f0af018e82d8129021488df7b31419cccdd5086f3d6938a9d2",
}
MEMBER = "CAB-6c8ca290717211f4e29460929bba8cb9"
ROOT_PID = 1947668777166322497
ROOT_SHA = "d7a7506399ce9eae4d2e334239f338b804b7d9dc7726abcf1303a048522c3982"
ROOT_TRANSFORM = 3942642451820247161
ROOT_ID = "d08f3d31d1c9c0c7612bfcee"
ANIMATOR = 198550115063189095
OTHER_ANIMATORS = {
    -7697510298933973826: "12c782abf4058b3b5cb1c91c0afd629ba40e2346ab547a1c6f944d900c418576",
    -4093271591217682119: "1b507ab5b324df40c2312c9a746095c3ccd7ba602fb9733d8df75b38cf0eed3e",
}
LOD0 = 4288727846603495043
LOD1 = 2444247883335449041
MASK = 8052934426957541951
LOD0_SHA = "66c409d3052a69b663fe737436c49e104564385878817a85c251f686f91ad016"
LOD0_MESH = -2162981036631115842
LOD0_MESH_SHA = "9f486fb520018d641917619731ef1fd21d36a40053031281aa33d89c537622b3"
SHADOW = -2553319947927617744
SHADOW_SHA = "74130927e5bc6110b254af0fc18e7e78a54d685a2bd0865294e3b5e7b69cde53"
SHADOW_GO = 4589435207084740305
SHADOW_GO_SHA = "02d62a4575d74cbbde891768bac4eb2fd5c0477d20cfef254790493c5f77404f"
CLIP = -6228981631371845295
SCOPE = "Rusty source LOD0 and Mask_F, one authored Transform take; LOD1 stored hidden"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def inert_weights(weights, shape_arrays):
    """Exact seven zeroes and four explicitly empty arrays, not generic omission."""
    return (type(weights) is list and len(weights) == 7
            and all(type(x) is float and x == 0. for x in weights)
            and len(shape_arrays) == 4 and all(type(x) is list and not x for x in shape_arrays))


def sha_bytes(reader):
    return sha256(reader.get_raw_data()).hexdigest()


def file_sha(path):
    require(path.is_file() and not path.is_symlink(), f"not a regular input: {path.name}")
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verify_source(root):
    for suffix, digest in PINNED.items():
        p = root / (BUNDLES + suffix)
        require(p.resolve() == p and file_sha(p) == digest, f"wrong pinned bundle: {suffix}")


def find_city(graph, pid, kind, digest=None):
    reader, = (r for r in graph.readers if r.type.name == kind and r.path_id == pid
               and tuple(graph.sources[r.assets_file]) == (BUNDLES + "basecityofsun", MEMBER))
    require(digest is None or sha_bytes(reader) == digest, f"source bytes changed: {kind} {pid}")
    return reader


def stage_source(source, legacy, stage):
    for filename in ("unity.py", "blender_worker.py", "shader_passes.py"):
        require((legacy / "gametoblend" / filename).is_file(), "legacy reader/worker is required")
    from stage_manifest import legacy_digest, seal_stage
    check = legacy_digest(legacy)
    require(check == "50e40ab6e0b8cf0bb51d51d0e35ce9f9f9a106775703b5d58e9041f0ff13b1af",
            "trusted legacy package differs from reviewed version")
    sys.path.insert(0, str(legacy))
    import UnityPy
    from gametoblend.unity import Package, UnityCache, UnityGraph
    from clip_gate import omit_redundant_endpoint, raw_playback_oracle, select_rusty_action

    require(UnityPy.__version__ == "1.25.4", "UnityPy version is not pinned")
    verify_source(source)
    require(not stage.is_relative_to(source) and not stage.is_relative_to(legacy), "stage overlaps input")
    stage.mkdir(mode=0o700)
    graph = UnityGraph(source, [BUNDLES + f for f in PINNED])
    require(not graph.errors, "legacy graph has unresolved input")
    cache = UnityCache(graph, stage, material_preview=True)
    root = find_city(graph, ROOT_PID, "GameObject", ROOT_SHA)
    tr = find_city(graph, ROOT_TRANSFORM, "Transform")
    require(graph.identity(root) == ROOT_ID and tr in cache.components(root)
            and graph.resolve(graph.get(tr).m_GameObject, "GameObject", origin=tr) == root
            and not graph.get(tr).m_Father, "Rusty root Transform ownership differs")

    body = find_city(graph, LOD0, "SkinnedMeshRenderer", LOD0_SHA)
    mesh = find_city(graph, LOD0_MESH, "Mesh", LOD0_MESH_SHA)
    body_obj = graph.get(body)
    require(graph.resolve(body_obj.m_Mesh, "Mesh", origin=body) == mesh, "Rusty LOD0 mesh link differs")
    original = body_obj.m_BlendShapeWeights
    shapes = graph.get(mesh).m_Shapes
    require(inert_weights(original, [shapes.vertices, shapes.shapes, shapes.channels, shapes.fullWeights]),
            "unproven blend shape weights; no safe target omission")

    # The legacy renderer reader expects identical array lengths. Give only this
    # exact record a read-side view with the seven inert orphan zeroes removed.
    # Never alter a source file or shared cached object. Original data is recorded.
    package_body = copy(body_obj)
    package_body.m_BlendShapeWeights = []
    get = graph.get
    graph.get = lambda reader: package_body if reader is body else get(reader)
    shadow = find_city(graph, SHADOW, "MeshRenderer", SHADOW_SHA)
    shadow_go = find_city(graph, SHADOW_GO, "GameObject", SHADOW_GO_SHA)
    shadow_tr = find_city(graph, 8812806498426336751, "Transform", "bbfde13429d0b8580e5cf0077a6eee11246d90d7bf1d2672023435a6d2b2cc7f")

    class RustyPackage(Package):
        selected = None
        other_animators = None
        omitted_shadow = False

        def renderer(self, reader, node, game_object, components, renderer_id, *, shadow_candidate=False):
            if reader is shadow:
                obj = self.require_owner(reader, game_object)
                require(game_object is shadow_go and shadow_tr in components
                        and node["name"] == "ShadowPlane" and not graph.get(shadow_tr).m_Children
                        and len(obj.m_Materials) == 1, "only the pinned decorative AO leaf may be omitted")
                mat = graph.resolve(obj.m_Materials[0], "Material", origin=reader)
                require(mat.path_id == -2435722053037345947 and graph.get(mat).m_Name == "shadow 1",
                        "shadow-only material ownership changed")
                self.omitted_shadow = True
                return
            return super().renderer(reader, node, game_object, components, renderer_id,
                                    shadow_candidate=shadow_candidate)

        def original_animations(self):
            require(not self.legacy and len(self.animators) == 3
                    and {r.path_id for r, _ in self.animators} == {ANIMATOR, *OTHER_ANIMATORS},
                    "Rusty animator set changed")
            self.other_animators = []
            for component, owner in self.animators:
                if component.path_id == ANIMATOR:
                    require(owner == graph.identity(tr), "selected owner is not the prefab root")
                    self.selected = select_rusty_action(self, component, owner)
                else:
                    require(sha_bytes(component) == OTHER_ANIMATORS[component.path_id], "other Animator changed")
                    self.other_animators.append(graph.reference(component))

    package = RustyPackage(graph, cache, graph.object_record(root))
    spec = package.extract(tr)
    require(not package.issues and not spec.get("color_review") and package.selected
            and package.omitted_shadow, "Rusty extraction HOLD: " + "; ".join(package.issues))
    require(len(spec["actions"]) == 1 and int(spec["dependencies"][spec["actions"][0]["id"]]["path_id"]) == CLIP
            and spec["actions"][0]["wrap"] == 1, "expected one direct nonlooping authored clip")
    removed_anchors = omit_redundant_endpoint(spec["actions"][0], package.selected)
    renderers = {int(spec["dependencies"][r["id"]]["path_id"]): r for n in spec["nodes"] for r in n["renderers"]}
    require(set(renderers) == {LOD0, LOD1, MASK} and renderers[LOD0]["enabled"]
            and renderers[MASK]["enabled"] and not renderers[LOD1]["enabled"], "incorrect preview renderer set")
    for pid, size, faces, bones in ((LOD0, 5331, 2450, 25), (LOD1, 2498, 2450, 25), (MASK, 242, 112, 0)):
        r = renderers[pid]
        m = spec["meshes"][r["mesh"]]
        require(len(m["vertices"]) == size and len(m["faces"]) == faces and set(m["slots"]) == {0}
                and len(r["materials"]) == 1 and m["normals"] and "UV0" in m["uvs"]
                and not m["blend_shapes"] and len((r["skin"] or {}).get("bones", [])) == bones,
                f"source geometry or skin changed: {pid}")
    mids = [renderers[pid]["materials"][0] for pid in (LOD0, MASK)]
    require(len(set(mids)) == len(spec["materials"]) == 2 and len(spec["images"]) == 2,
            "two independently linked used materials required")
    for mat in spec["materials"].values():
        require(mat["approximation"]["reviewed_forward_pass"] == "clamped-diffuse-v1"
                and mat["base"] and "image" in mat["base"], "unreviewed exact material mapping")
    spec["preview_reasons"].extend([
        "Pinned authored single-pass Transform take. Other Animator owners and gameplay are not executed.",
        "The exact decorative AO shadow leaf was not reconstructed. This is not complete Unity runtime parity.",
        "Seven serialized zero blend shape weights are retained as evidence; the pinned LOD0 mesh has no morph targets.",
    ])
    metadata = {
        "schema": "gdatb.rusty.source.v1", "scope": SCOPE, "status": "SOURCE_STAGE",
        "legacy_reader": "GameToBlend UnityPy Package", "unitypy": UnityPy.__version__, "source_bundles": PINNED,
        "root": graph.reference(root), "root_sha256": ROOT_SHA, "action": package.selected,
        "omitted_animators": package.other_animators, "omitted_ao_shadow_path_id": str(SHADOW),
        "omitted_ao_shadow_sha256": SHADOW_SHA,
        "orphan_shape_weights": original, "lod0_renderer_sha256": LOD0_SHA, "lod0_mesh_sha256": LOD0_MESH_SHA,
        "removed_redundant_generated_anchors": removed_anchors,
        "runtime_verified": False, "ready": False,
    }
    verify_source(source)
    oracle = raw_playback_oracle(package, package.selected)
    oracle["asset_id"] = ROOT_ID
    for name, data in (("spec.json", spec), ("source-evidence.json", metadata),
                       ("action-oracle.json", oracle)):
        with (stage / name).open("x", encoding="utf-8") as target:
            json.dump(data, target, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    seal_stage(stage, legacy)
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("legacy_checkout", type=Path)
    parser.add_argument("new_stage", type=Path)
    args = parser.parse_args()
    try:
        source = args.source.resolve(strict=True)
        legacy = args.legacy_checkout.resolve(strict=True)
        stage = args.new_stage.parent.resolve(strict=True) / args.new_stage.name
        stage_source(source, legacy, stage)
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        parser.exit(1, f"HOLD: {exc}\n")
    print("SOURCE_STAGE", args.new_stage)


if __name__ == "__main__":
    main()
