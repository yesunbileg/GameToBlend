"""Conservative per-Action eligibility, not a READY publisher.

Inputs are a verified local-rig dossier and a fresh observation produced by
the pinned offline Player reader below. An eligible Action remains scoped to
its exact editable rig and unchanged file; other takes, controller behavior,
scene placement and runtime effects receive no claim.
"""
import hashlib
import json
from pathlib import Path

from adapters.blender.rig_contract import take_set

from . import dots_v2, rig_complete
from .dots import require
from .library_gate import BUILD, GAME, baseline, file_hash, hex_id

SOURCE_SCHEMA = "gdatb.action-source-observation.v1"
ELIGIBILITY_SCHEMA = "gdatb.action-eligibility.v1"
SOURCE_READ_LIMIT = 128 << 20
SCOPE = "Authored single-pass local Action with its exact editable rig; not its controller or runtime."
FEATURES = {
    "generic_root_transform": "generic_root_transform_not_replayed",
    "motion_float_curves": "motion_float_curves_not_replayed",
    "loop_blend": "loop_blend_not_replayed",
    "mirror": "mirrored_motion_not_replayed",
}
SKIN_DIGESTS = ("joint_order_sha256", "inverse_binds_sha256", "vertex_records_sha256", "morph_sha256")
LAYOUT_DIGESTS = ("layout_sha256", "controls_sha256", "sparse_sha256")


def _selected(takes, clip_id, get_id):
    matches = [take for take in takes if get_id(take) == clip_id]
    require(len(matches) == 1, "Action is missing or ambiguous")
    return matches[0]


def _expected_source(doc, job, take, clip_id):
    ids = doc["direct_ids"]
    dep = _selected([row for row in job["dependencies"] if row["role"] == "clip"],
                    clip_id, lambda row: row["id"])
    layout = _selected(job["portable_actions"]["takes"], clip_id, lambda row: row["source_clip"])
    return {
        "schema": SOURCE_SCHEMA,
        "game_id": GAME,
        "build_id": BUILD,
        "runtime_verified": False,
        "packet_sha256": job["packet_sha256"],
        "owner_id": doc["owner_id"],
        "renderer_id": doc["renderer_id"],
        "mesh_id": ids["mesh"][0],
        "animator_id": ids["animator"][0],
        "avatar_id": ids["avatar"][0],
        "controller_id": ids["controller"][0],
        "base_controller_id": ids.get("base_controller", [None])[0],
        "controller_table_sha256": dots_v2.digest(job["controller_table"]),
        "original_table_sha256": dots_v2.digest(job["original_table"]),
        "clip_id": clip_id,
        "clip_sha256": dep["sha256"],
        "positions": take["positions"],
        "fps": take["fps"],
        "stop": take["stop"],
        "times_sha256": dots_v2.digest(take["times"]),
        "binding_sha256": take["binding_sha256"],
        "scalars": take["scalars"],
        "records": job["records"],
        "source_apply_root_motion": job["source_apply_root_motion"],
        "loop_time": take["loop_time"],
        **{k: job[k] for k in SKIN_DIGESTS},
        **{k: layout[k] for k in LAYOUT_DIGESTS},
    }


def _check_source(source, expected):
    require(isinstance(source, dict) and set(source) == set(expected) | {"event_count", *FEATURES},
            "incomplete independent source Action")
    for key, value in expected.items():
        actual = source[key]
        valid_type = type(actual) is type(value)
        if key in {"fps", "stop"}:
            valid_type = type(actual) in (int, float)
        elif key == "positions":
            valid_type = isinstance(actual, list) and all(type(x) is int for x in actual)
        require(valid_type and actual == value, "independent Action source mismatch: " + key)
    require(type(source["event_count"]) is int and source["event_count"] >= 0
            and all(type(source[k]) is bool for k in FEATURES), "unknown source Action features")


def assess_action(doc, clip_id, *, artifact, source=None):
    """Return eligibility only. Inconsistent evidence raises; missing evidence holds."""
    rig_complete.validate_report(doc)
    require(doc["blender"] == "5.3.1", "unsupported Action playback verifier")
    clip_id = hex_id(clip_id)
    job = doc["exchange"]["job"]
    take = _selected(job["takes"], clip_id, lambda row: row["id"])
    artifact = Path(artifact).absolute()
    require(artifact.name == doc["file"] and not artifact.is_symlink() and artifact.is_file()
            and artifact.resolve(strict=True) == artifact and file_hash(artifact) == doc["sha256"],
            "wrong or changed Action Blender artifact")
    blockers = []
    if source is None:
        blockers.append("missing_independent_source")
    else:
        _check_source(source, _expected_source(doc, job, take, clip_id))
        if source["event_count"]:
            blockers.append("authored_events_not_replayed")
        blockers.extend(reason for flag, reason in FEATURES.items() if source[flag])
    if job["source_apply_root_motion"]:
        blockers.append("root_motion_not_replayed")
    if take["loop_time"]:
        blockers.append("loop_replay_not_verified")
    if any(doc["placement"]["center_offset"]) or doc["placement"]["ancestors"]:
        blockers.append("exact_standalone_placement_not_verified")
    return dict(schema=ELIGIBILITY_SCHEMA, eligible=not blockers, blockers=blockers, scope=SCOPE,
                runtime_verified=False, clip_id=clip_id, name=take["name"], renderer_id=doc["renderer_id"],
                artifact_sha256=doc["sha256"], active_on_open=job["takes"][0]["id"] == clip_id)


def _scoped_player(source_root, refs):
    """Use the established Player methods, but load only the pinned referenced bundles."""
    import UnityPy
    from UnityPy.files import SerializedFile

    from examples.rig_source.check_player import Player

    root = Path(source_root).absolute()
    require(UnityPy.__version__ == "1.25.4" and root.is_dir() and root.resolve(strict=True) == root,
            "unsupported independent Action reader")
    prefix = "mognol/StreamingAssets/Standalone/Bundles/"
    hashes = {ref["source_sha256"] for ref in refs}
    entries = [
        (name, size, sha)
        for name, (size, sha) in baseline().items()
        if sha in hashes and name.startswith(prefix) and not name.endswith(".manifest")
    ]
    require({sha for _, _, sha in entries} == hashes and len(entries) == len(hashes)
            and 0 < sum(n for _, n, _ in entries) <= SOURCE_READ_LIMIT, "scoped Action bundle budget")
    reader = Player.__new__(Player)
    reader.files, reader.hashes = {}, {}
    for name, size, sha in entries:
        path = root / name
        require(path.is_file() and path.resolve(strict=True) == path and path.stat().st_size == size,
                "wrong scoped Action source bundle")
        raw = path.read_bytes()
        require(len(raw) == size and hashlib.sha256(raw).hexdigest() == sha, "changed Action source bytes")
        for member in UnityPy.load(raw).cabs.values():
            if isinstance(member, SerializedFile):
                require(member.unity_version == "2019.4.26f1" and member.name not in reader.files,
                        "ambiguous Action serialized member")
                reader.files[member.name] = member
                reader.hashes[member.name] = sha
    return reader


def observe_action_source(source_root, row, clip_id):
    """Re-open two or more bounded pinned bundles; never trust preview labels.

    Exact transforms, Animator/controller/override tables, raw clip curves,
    independent numeric samples and renderer skin are checked with the same
    Player used by the separate rig verifier.
    """
    clip = _selected(take_set(row), hex_id(clip_id), lambda take: take["source"]["id"])
    controller = row["controller"]
    primary = controller["override"] or controller["source"]
    refs = [row[k] for k in ("root", "renderer_owner", "renderer", "mesh", "animator", "avatar")]
    refs.extend([clip["source"], controller["source"]])
    if controller["override"]:
        refs.append(controller["override"])
    reader = _scoped_player(source_root, refs)
    nodes = reader.tree(row)
    scalars = reader.motion(dict(row, clip=clip), nodes)
    records = reader.skin(row, [])
    renderer = reader.obj(row["renderer"])
    owner = reader.edge(renderer, renderer.read().m_GameObject, "GameObject")
    require(owner is reader.obj(row["renderer_owner"]), "wrong independent Action renderer owner")
    native = reader.obj(clip["source"]).read()
    muscle = native.m_MuscleClip
    events = native.m_Events
    require(isinstance(events, (tuple, list)), "unknown source AnimationClip events")
    layout = _selected(rig_complete.action_layout(row)["takes"], clip_id,
                       lambda take: take["source_clip"])
    raw_row = json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
    return {
        "schema": SOURCE_SCHEMA,
        "game_id": GAME,
        "build_id": BUILD,
        "runtime_verified": False,
        "packet_sha256": hashlib.sha256(raw_row).hexdigest(),
        "owner_id": reader.uid(owner),
        "renderer_id": row["renderer"]["id"],
        "mesh_id": row["mesh"]["id"],
        "animator_id": row["animator"]["id"],
        "avatar_id": row["avatar"]["id"],
        "controller_id": primary["id"],
        "base_controller_id": controller["source"]["id"] if controller["override"] else None,
        "controller_table_sha256": dots_v2.digest(row["clip_ids"]),
        "original_table_sha256": dots_v2.digest(controller["originals"]),
        "clip_id": clip_id,
        "clip_sha256": clip["source"]["sha256"],
        "positions": [i for i, key in enumerate(row["clip_ids"]) if key == clip_id],
        "fps": native.m_SampleRate,
        "stop": muscle.m_StopTime,
        "times_sha256": dots_v2.digest(clip["times"]),
        "binding_sha256": dots_v2.digest(clip["bindings"]),
        "scalars": scalars,
        "records": records,
        "joint_order_sha256": dots_v2.digest(row["joint_ids"]),
        "inverse_binds_sha256": row["skin"]["inverse_binds_sha256"],
        "vertex_records_sha256": row["skin"]["vertex_records_sha256"],
        "morph_sha256": dots_v2.digest(row["morphs"]),
        "source_apply_root_motion": reader.obj(row["animator"]).read().m_ApplyRootMotion,
        "loop_time": muscle.m_LoopTime,
        "event_count": len(events),
        "generic_root_transform": native.m_HasGenericRootTransform,
        "motion_float_curves": native.m_HasMotionFloatCurves,
        "loop_blend": muscle.m_LoopBlend,
        "mirror": muscle.m_Mirror,
        **{k: layout[k] for k in LAYOUT_DIGESTS},
    }
