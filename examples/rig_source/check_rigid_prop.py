"""Independent offline second read for the single pinned rigid prop surface and clip."""

import sys
from pathlib import Path

from adapters.blender.rigid_contract import read_prop
from examples.rig_source.check_player import Player
from game_direct_api.dots_v2 import digest
from game_direct_api.library_gate import encode, file_hash, verify_source


def verify(source, packet, proof):
    before = verify_source(source)
    sha = file_hash(packet)
    row = read_prop(packet, sha)
    player = Player(source, [row])
    nodes = player.tree(row)
    (surface,) = row["surfaces"]
    scalars = player.motion(row, nodes)
    vertices = player.surface(row, surface)
    if before != verify_source(source):
        raise ValueError("offline source changed")
    evidence = {
        "schema": "gdatb.rigid-prop-source-witness.v1",
        "runtime_verified": False,
        "packet_sha256": sha,
        "source_files": len(before),
        "animator_id": row["animator"]["id"],
        "clip_id": row["clip"]["source"]["id"],
        "renderer_id": row["renderer_id"],
        "hierarchy_sha256": digest(row["nodes"]),
        "binding_sha256": digest(row["clip"]["bindings"]),
        "scalar_comparisons": scalars,
        "source_instants": len(row["clip"]["times"]),
        "vertices": vertices,
        "packed_map_deltas": player.peaks,
    }
    with proof.open("xb") as out:
        out.write(encode(evidence))
    print("SOURCE_RIGID_PROP_PASS", scalars, vertices, len(before), flush=True)


if __name__ == "__main__":
    verify(*(Path(s).resolve() for s in sys.argv[1:]))
