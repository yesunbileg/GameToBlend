"""Build a private Blender spec from one of two reviewed serialized selections."""
import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sys

from profiles import BUNDLES, CLIP, LEGACY_PACKAGE, PROFILES

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rusty"))
from stage_manifest import encode, legacy_digest, regular_bytes, sha, stable_json

FILE_SCOPE = "gdatb.scoped-characters.stage.v1"
STAGE_JSON = ("spec.json", "action-oracle.json", "source-evidence.json")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def hash_file(path):
    require(path.resolve(strict=True) == path and path.is_file(), "expected exact plain source file")
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verify_bundles(source, profile):
    for name, check in profile["bundles"].items():
        require(hash_file(source / (BUNDLES + name)) == check, "pinned source mismatch: " + name)


def scope_stage(stage, legacy, profile):
    raws = {name: regular_bytes(stage / name, 24 << 20) for name in STAGE_JSON}
    spec, oracle, evidence = (stable_json(raws[key]) for key in STAGE_JSON)
    require(spec["asset"]["id"] == oracle["asset_id"] == evidence["root"]["id"] == profile["asset"]
            and evidence["ready"] is False and evidence["runtime_verified"] is False,
            "unexpected stage owner/scope")
    require(legacy_digest(legacy) == LEGACY_PACKAGE, "unreviewed legacy package")
    require(len(spec["images"]) == profile["pack_count"], "wrong packed image count")
    files = {name: sha(raw) for name, raw in raws.items()}
    for item in spec["images"].values():
        path = Path(item["path"])
        require(not path.is_absolute() and len(path.parts) == 2 and path.parts[0] == "images"
                and path.suffix == ".png" and item["path"] not in files, "wrong image path")
        checksum = sha(regular_bytes(stage / path, 16 << 20))
        require(checksum == item["sha256"], "packed input changed")
        files[item["path"]] = checksum
    doc = {"schema": FILE_SCOPE, "asset_id": profile["asset"], "legacy_package_sha256": LEGACY_PACKAGE, "files": files}
    return doc, spec, oracle, evidence


def reader_sha(reader):
    return sha256(reader.get_raw_data()).hexdigest()


def extract(target, root, legacy, stage):
    profile = PROFILES[target]
    verify_bundles(root, profile)
    require(legacy_digest(legacy) == LEGACY_PACKAGE, "unreviewed legacy package")
    require(not stage.is_relative_to(root) and not stage.is_relative_to(legacy), "stage overlaps input")
    sys.path.insert(0, str(legacy))
    # The character-specific selector is always exactly this pilot's helper, not
    # the other Rusty profile with the same module filename.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import UnityPy
    from gametoblend.unity import Package, UnityCache, UnityGraph, streamed_scene_evidence
    from clip_gate import omit_redundant_endpoint, raw_playback_oracle, select_pinned_action
    require(UnityPy.__version__ == "1.25.4", "unexpected UnityPy build")
    names = [BUNDLES + k for k in profile["bundles"]]
    scoped = BUNDLES + profile["bundle"]

    class ScopedGraph(UnityGraph):
        def _load_input(self, name):
            if name != scoped or "scene_members" not in profile:
                return super()._load_input(name)
            require(self._admit_input(name), "scene UnityFS intake rejected")
            loaded = self.env.load_file(str(self.root / name))
            require(set(loaded.files) == profile["scene_members"]
                    and all(type(row).__name__ == "SerializedFile" for row in loaded.files.values())
                    and any(x["value"] is True for x in streamed_scene_evidence(loaded)),
                    "wrong exact scene member set")
            self._index_file(loaded, name)

        def _index_container_paths(self):
            # For a pinned scene slice, select only by exact member, owner
            # and typed pointers. The global asset-container catalogue is
            # irrelevant to this selection and may have unrelated null rows.
            for serial in self.sources:
                if "scene_members" in profile and self.sources[serial][0] == scoped:
                    continue
                bundle = serial.assetbundle
                if bundle:
                    for path, info in bundle.m_Container:
                        self.containers[self.identity(self.resolve(info.asset))].add(path)

    g = ScopedGraph(root, names)
    require(not g.errors, "source archive rejected")
    stage.mkdir(mode=0o700)
    cache = UnityCache(g, stage, material_preview=True)
    serial, = (s for s in g.sources if g.sources[s] == (scoped, profile["member"]))

    def exact(pid, kind, digest=None):
        reader = serial.objects[pid]
        require(reader.type.name == kind and (digest is None or reader_sha(reader) == digest),
                "raw identity or type mismatch: " + kind)
        return reader

    root_go = exact(profile["root"], "GameObject", profile["root_sha"])
    root_tr = exact(profile["transform"], "Transform", profile["transform_sha"])
    require(root_tr in cache.components(root_go) and g.identity(root_go) == profile["asset"]
            and g.resolve(g.get(root_tr).m_GameObject, "GameObject", origin=root_tr) is root_go
            and g.get(root_go).m_IsActive, "wrong source root")
    entry = g.object_record(root_go) | {"category": "Characters", "category_basis": "pinned_character_sample"}

    # The authored Springfield root is not an ordinary prefab. Refuse to
    # reinterpret an inactive/nonidentity parent chain as a standalone root.
    parent = root_tr
    ancestry = []
    for pid in profile.get("ancestors", ()):
        prev, parent = parent, g.resolve(g.get(parent).m_Father, "Transform", origin=parent)
        require(parent is exact(pid, "Transform"), "wrong scene ancestry")
        parsed = g.get(parent)
        owner = g.resolve(parsed.m_GameObject, "GameObject", origin=parent)
        require(g.get(owner).m_IsActive and sum(g.resolve(p, "Transform", origin=parent) is prev
                for p in parsed.m_Children) == 1
                and [getattr(parsed.m_LocalPosition,k) for k in "xyz"] == [0.,0.,0.]
                and [getattr(parsed.m_LocalRotation,k) for k in "xyzw"] == [0.,0.,0.,1.]
                and [getattr(parsed.m_LocalScale,k) for k in "xyz"] == [1.,1.,1.], "inactive or nonidentity scene ancestry")
        ancestry.append(g.reference(parent) | {"sha256": reader_sha(parent)})
    require(not g.get(parent).m_Father, "unexpected further source ancestor")
    shadow_r, shadow_go, shadow_t = profile["shadow"]
    shadow = exact(shadow_r, "MeshRenderer", profile.get("shadow_sha"))
    guard_go = exact(shadow_go, "GameObject")
    guard_tr = exact(shadow_t, "Transform")
    palette = None
    if "palette_material_pid" in profile:
        import awake_palette_a as palette

    class SelectedPackage(Package):
        selected = None
        removed_shadow = False

        def renderer(self, reader, node, game_object, components, renderer_id, *, shadow_candidate=False):
            if reader is shadow:
                original = self.require_owner(reader, game_object)
                require(game_object is guard_go and guard_tr in components
                        and node["name"] == "ShadowPlane" and not g.get(guard_tr).m_Children
                        and len(original.m_Materials) == 1, "scene AO owner differs")
                mat = g.resolve(original.m_Materials[0], "Material", origin=reader)
                sh = g.resolve(g.get(mat).m_Shader, "Shader", origin=mat)
                source_shader = g.get(sh)
                require(mat.path_id == -2435722053037345947 and g.get(mat).m_Name == "shadow 1"
                        and source_shader.m_ParsedForm.m_Name == "Custom/AO shadow",
                        "non-AO geometry must be mapped or held")
                self.removed_shadow = True
                return
            return super().renderer(reader, node, game_object, components, renderer_id,
                                    shadow_candidate=shadow_candidate)

        def original_animations(self):
            wanted = {profile["main_animator"], *profile["other_animators"]}
            require(not self.legacy and len(self.animators) == len(wanted)
                    and {a.path_id for a, _ in self.animators} == wanted, "unexpected source Animator set")
            self.unselected_animators = []
            for r, uid in self.animators:
                if r.path_id == profile["main_animator"]:
                    require(uid == g.identity(root_tr), "incorrect source Action owner")
                    self.selected = select_pinned_action(self, r, uid, pinned=profile["action_profile"])
                else:
                    require(reader_sha(r) == profile["other_animators"][r.path_id], "changed unselected Animator")
                    self.unselected_animators.append(g.reference(r))

        def material(self, reader):
            if palette is not None and reader.path_id == profile["palette_material_pid"]:
                require(palette.plan_material(self, reader), "wrong scoped Awake material")
                return
            return super().material(reader)

        def check_material_inputs(self, converted, mesh):
            if palette is not None and converted.get("vertex_color") == "UnityAwakePaletteRGB":
                mesh["awake_palette_rgb"] = palette.palette_rows(self, mesh, converted)
                return super().check_material_inputs({**converted, "vertex_color": None}, mesh)
            return super().check_material_inputs(converted, mesh)

    pack = SelectedPackage(g, cache, entry)
    spec = pack.extract(root_tr)
    require(not pack.issues and not spec.get("color_review") and pack.selected and pack.removed_shadow,
            "selected source HOLD: " + "; ".join(pack.issues))
    require(len(spec["actions"]) == 1 and spec["actions"][0]["wrap"] == 1
            and int(spec["dependencies"][spec["actions"][0]["id"]]["path_id"]) == CLIP, "wrong selected clip")
    dropped = omit_redundant_endpoint(spec["actions"][0], pack.selected)
    rows = {int(spec["dependencies"][r["id"]]["path_id"]): r for n in spec["nodes"] for r in n["renderers"]}
    require(set(rows) == set(profile["renderers"]), "renderer set differs from exact scope")
    visible_mats = set()
    for pid, (v, f, b, visible, mpid, shapes) in profile["renderers"].items():
        r = rows[pid]
        m = spec["meshes"][r["mesh"]]
        require(len(m["vertices"]) == v and len(m["faces"]) == f and len(m["blend_shapes"]) == shapes
                and len((r["skin"] or {}).get("bones", [])) == b
                and set(m["slots"]) == {0} and "UV0" in m["uvs"]
                and r["enabled"] is visible and len(r["materials"]) == 1,
                "exact geometry/slots changed")
        mid, = r["materials"]
        require(int(spec["dependencies"][mid]["path_id"]) == mpid
                and bool(spec["materials"][mid]["base"]), "exact authored source mat changed/missing")
        if visible:
            visible_mats.add(mid)
    require(len(visible_mats) == len(spec["materials"]) == 2, "two distinct co-visible materials required")
    parked_lod1 = None
    if target == "ruby-springfield":
        pid = 21365
        r = rows[pid]
        hidden = exact(pid, "SkinnedMeshRenderer")
        require(r["enabled"] is False and g.get(hidden).m_BlendShapeWeights == []
                and all(r["mesh"] != other["mesh"] for n, other in rows.items() if n != pid),
                "hidden LOD1 source state changed")
        parked_lod1 = g.reference(hidden) | {"sha256": reader_sha(hidden),
            "reason": "Source hidden at LOD0, 7 actual shapes but no authored weight vector; not exported"}
        for node in spec["nodes"]:
            node["renderers"] = [r0 for r0 in node["renderers"] if r0["id"] != r["id"]]
        del spec["meshes"][r["mesh"]]
        # WzCoreWar's exact Ruby brace material uses the proved Back-facing
        # cull pass. Preserve the authored source mapping without assuming
        # the whole shader family shares the same compiled state.
        brace_mid, = rows[15583]["materials"]
        mat = spec["materials"][brace_mid]
        mref = spec["dependencies"][brace_mid]
        mread, = (q for q in g.readers if q.type.name == "Material"
                  and q.path_id == 3635747343032837672 and g.reference(q) == {k: mref[k]
                  for k in ("id","file","container_chain","path_id","class","version")})
        shader = g.resolve(g.get(mread).m_Shader, "Shader", origin=mread)
        require(reader_sha(shader) == "16fe9617da4d53deab56f7e0afc60afe4dc7e066e10298f3796af8a0f9dc202a"
                and mat["approximation"]["reviewed_forward_pass"] == "wzcorewar-forward-v1",
                "wrong source brace pass")
        mat["cull"] = "Back"
        mat["approximation"]["cull"] = {"mode":"Back","scope":"rendered_surface_only"}
        spec["preview_reasons"].append("Selected authored LOD0, hidden LOD1 with no authored weights is not exported.")
    spec["preview_reasons"].extend([
        "Pinned scene or prefab authored Transform Action; not full Unity controller or runtime.",
        "Explicit decorative AO shadow leaf omitted, no renderer-enabled values inferred.",
    ])
    neutral_morph_preview = None
    if target == "genericman-a":
        skinned = exact(6078151150677369583, "SkinnedMeshRenderer")
        source_weights = g.get(skinned).m_BlendShapeWeights
        planned = rows[6078151150677369583]["blend_weights"]
        require(source_weights == [] and planned == [0.] * 7,
                "GenericMan A neutral source basis scope differs")
        neutral_morph_preview = {"serialized_initial_weights": [],
                                 "morph_targets_preserved": 7,
                                 "initial_policy": "neutral authored base mesh, not a runtime default claim"}
        spec["preview_reasons"].append(
            "All 7 authored morph targets are retained; the serialized weights array is empty. "
            "This starts from the neutral source base mesh, not a claim about Unity runtime weights.")
    if palette is not None:
        spec["preview_reasons"].append("Isolated authored Awake palette, not later shared writes or runtime mask changes.")
    oracle = raw_playback_oracle(pack, pack.selected) | {"asset_id": profile["asset"]}
    summary = {"schema": "gdatb.scoped-characters.source.v1", "candidate": target,
               "root": g.reference(root_go), "ancestor_chain": ancestry, "action": pack.selected,
               "scene_root_position_retained": bool(ancestry), "unselected_animators": pack.unselected_animators,
               "removed_redundant_generated_stop_anchors": dropped,
               "omitted_shadow": g.reference(shadow) | {"sha256": reader_sha(shadow)},
               "omitted_hidden_lod1": parked_lod1, "neutral_morph_preview": neutral_morph_preview,
               "ready": False, "runtime_verified": False}
    if palette is not None:
        summary["source_palette_evidence"] = pack._gdatb_awake_a
    verify_bundles(root, profile)
    for name, doc in zip(STAGE_JSON, (spec, oracle, summary), strict=True):
        with (stage/name).open("xb") as out:
            out.write(encode(doc))
    doc, *_ = scope_stage(stage, legacy, profile)
    with (stage/"stage-manifest.json").open("xb") as out:
        out.write(encode(doc))
    print("SOURCE_STAGE", target, len(spec["images"]), len(rows), sorted(visible_mats), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", choices=PROFILES)
    parser.add_argument("source", type=Path)
    parser.add_argument("legacy", type=Path)
    parser.add_argument("new_stage", type=Path)
    a = parser.parse_args()
    extract(a.candidate, a.source.resolve(strict=True), a.legacy.resolve(strict=True),
            a.new_stage.parent.resolve(strict=True)/a.new_stage.name)
