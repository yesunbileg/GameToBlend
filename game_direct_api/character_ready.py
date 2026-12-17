"""Read-only custody and gap assessment for authored character previews.

This module never retags or calls a preview READY. Pass a checksum from the
trusted independent native packet oracle, not an arbitrary receipt.
"""
from copy import deepcopy
from pathlib import Path

from adapters.blender.rig_contract import read_packet

from . import rig_complete
from .dots import require
from .library_gate import file_hash, hex_id


def summarize_character(report):
    """Count portable producer proofs without inspecting artifact bytes."""
    rig_complete.validate_report(report)
    job = report["exchange"]["job"]
    place = report["placement"]
    graph = report["checks"]["reopen"]["material_proof"]
    takes = job["takes"]
    require(all(type(take["loop_time"]) is bool for take in takes),
            "invalid native loop flags")
    # The producer has local LOD0, evaluated skin and CPU swatches; it cannot
    # establish omitted renderers, runtime effects or standalone publication.
    # A later approved Blender shader approximation need not match lighting.
    missing = ["full_render_hierarchy", "approved_shader_scope", "final_isolated_relocation"]
    if job["held_clips"]:
        missing.append("held_controller_clips")
    if job["source_apply_root_motion"]:
        missing.append("root_motion_replay")
    if any(take["loop_time"] for take in takes):
        missing.append("loop_replay")
    if place["scene"]:
        missing.append("scene_parent_scope")
    if any(place["center_offset"]):
        missing.append("unchanged_origin")
    return {
        "schema": "gdatb.character-eligibility.v1",
        "scope": "authored local LOD0 character preview",
        "status": "PREVIEW",
        "ready": False,
        "runtime_verified": False,
        "source_bound": False,
        "renderer_id": report["renderer_id"],
        "sha256": report["sha256"],
        "coverage": {
            "transforms": job["transform_count"],
            "bones": job["joints"],
            "surfaces": len(graph),
            "vertices": job["vertices"],
            "triangles": sum(surface["triangles"] for surface in graph),
            "skinned_vertices": job["records"],
            "packed_images": len(job["images"]),
            "morphs": job["morphs"],
            "action_links_verified": len(takes),
            "action_links_held": len(job["held_clips"]),
        },
        "missing": missing,
    }


def review_character(report, *, source_packet, source_packet_sha256, blend):
    """Rebind prior reopen/Append proof to exact artifact and native bytes.

    This does not rerun Blender playback or certify packet provenance.
    """
    result = summarize_character(report)
    blend = Path(blend)
    require(blend.name == report["file"] and file_hash(blend) == report["sha256"],
            "character artifact digest mismatch")
    packet_sha = hex_id(source_packet_sha256)
    rows = read_packet(source_packet, packet_sha)
    matches = [row for row in rows if row["profile"] == report["profile"]
               and row["renderer_id"] == report["renderer_id"]]
    require(len(matches) == 1, "character not in independently verified source packet")
    # This rederives source identity, image roles, controller and sample counts.
    rebound = rig_complete._enrich(deepcopy(report), matches[0], report["player"], report["swatches"])
    require(rebound == report, "character report differs from independent native packet")
    require(file_hash(blend) == report["sha256"], "character artifact changed during custody check")
    return dict(result, source_bound=True, native_packet_sha256=packet_sha)
