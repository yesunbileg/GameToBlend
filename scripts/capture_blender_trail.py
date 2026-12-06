r"""Record an explicitly instrumented trail from Blender's evaluated mesh.

Run with a trusted, already-authored .blend:
  blender -b --disable-autoexec trail.blend --python-exit-code 1 \
    --python scripts/capture_blender_trail.py -- OUTPUT --object Trail \
    --fixture-id CASE --emitter-motion-id MOTION --seed 7 --ticks 0 12 24

The mesh must preserve two named POINT attributes through evaluation:
  trail_order (integer): indices 0..N-1, oldest to newest
  trail_width_m (float): measured full width in world meters, not local scale/radius

Vertices/edges must form one ordered chain (an empty mesh means no active
trail). One tick is one scene frame from frame_start; step is fps_base/fps.
Points use evaluated world coordinates and scene unit scale (metric units
required). Capture producer must align reference axes/origin and drive the
scene with the stated seed/motion. This script neither creates/simulates a
trail nor proves these assumptions. It does not measure shader appearance,
rendered ribbon width, particles, or Unity parity.
"""

import argparse
import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_effect_reference import capture


def _point_attribute(mesh, name, data_type):
    attribute = mesh.attributes.get(name)
    if attribute is None or attribute.domain != "POINT" or attribute.data_type != data_type:
        raise ValueError(f"{name}: expected {data_type} POINT attribute on evaluated mesh")
    return attribute.data


def trail_points(obj, depsgraph, unit_scale):
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh(preserve_all_data_layers=True, depsgraph=depsgraph)
    try:
        if mesh.polygons:
            raise ValueError("expected an evaluated edge-chain trail, not a surface")
        count = len(mesh.vertices)
        if not count:
            return []
        order = _point_attribute(mesh, "trail_order", "INT")
        widths = _point_attribute(mesh, "trail_width_m", "FLOAT")
        indices = sorted(range(count), key=lambda index: order[index].value)
        if any(order[index].value != ordinal for ordinal, index in enumerate(indices)):
            raise ValueError("expected unique trail_order indices from zero to point count minus one")
        edges = {tuple(sorted(edge.vertices)) for edge in mesh.edges}
        chain = {tuple(sorted(edge)) for edge in zip(indices, indices[1:])}
        if edges != chain or len(mesh.edges) != len(chain):
            raise ValueError("expected a single evaluated trail chain in trail_order")
        matrix = evaluated.matrix_world
        return [{
            "position": [unit_scale * component for component in (matrix @ mesh.vertices[index].co)],
            "width": widths[index].value,
        } for index in indices]
    finally:
        evaluated.to_mesh_clear()


def sample(scene, obj, ticks, fixture_id, motion_id, seed):
    if scene.unit_settings.system != "METRIC":
        raise ValueError("scene must use metric units with a known unit scale")
    if obj.type != "MESH":
        raise ValueError("trail capture target must be a mesh")
    start = scene.frame_start
    step = scene.render.fps_base / scene.render.fps
    samples = []
    for tick in ticks:
        if not 0 <= tick <= scene.frame_end - start:
            raise ValueError(f"tick {tick} falls outside the scene frame range")
        scene.frame_set(start + tick)
        samples.append({
            "tick": tick, "time_seconds": tick * step,
            "items": trail_points(obj, bpy.context.evaluated_depsgraph_get(), scene.unit_settings.scale_length),
        })
    result = {
        "engine": "blender", "effect": "trail", "fixture_id": fixture_id,
        "emitter_motion_id": motion_id, "seed": seed, "coordinate_system": "world_xyz_m",
        "step_seconds": step, "sample_ticks": ticks, "samples": samples,
    }
    capture(result, "blender")
    return result


def main(argv):
    parser = argparse.ArgumentParser(description="Record evaluated Blender edge-chain trail samples.")
    parser.add_argument("output", type=Path)
    parser.add_argument("--object", required=True, dest="object_name")
    parser.add_argument("--fixture-id", required=True)
    parser.add_argument("--emitter-motion-id", required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--ticks", type=int, nargs="+", required=True)
    args = parser.parse_args(argv)
    scene = bpy.context.scene
    obj = scene.objects.get(args.object_name)
    if obj is None:
        parser.error(f"scene object not found: {args.object_name}")
    result = sample(scene, obj, args.ticks, args.fixture_id, args.emitter_motion_id, args.seed)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
