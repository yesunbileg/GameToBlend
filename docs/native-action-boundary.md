# Source Action and runtime boundary (read-only review)

## What the native slice proves

`crates/gda-cli/src/main.rs:40–45` dispatches `skin-source` to the exact profile
inspector. In `backend/skin_source.rs:46–73` the inputs are one hashed bundle,
one unique serialized member/typed signed PathID, and one class-43 object
slice. The remaining code emits its bind and influence bytes only. This path
does not index the whole game, resolve a renderer's Transform bones, select
an Animator Controller state, open a game, decode curves, or call bpy.

The supported source layouts match real authored Ruby Springfield and
GenericMan_A: 51 inverse bind matrices and 10,682 ordered 4-slot vertex
influence records across the two. Morph arrays are traversed only to reach
the bind table, not exported by the Rust slice. Prior Python QA separately
proved 7 shapes / 2,817 deltas (Ruby) and 7 shapes / 414 deltas (Generic);
Ruby serializes seven zero initial shape weights, and Generic stores no
initial per-renderer values. Neither statement establishes gameplay morphs.

## Gaps before native Action export

1. `crates/gda-unity/src/names.rs:9` and
   `crates/gda-cli/src/extract_native.rs:50–52` catalogue classes 74/91.
   `crates/gda-cli/src/native_graph.rs:135–150` does **not** parse either
   class as typed animation. Class-95 and class-221 pointers are parsed by
   `crates/gda-graph/src/animator.rs:135–143`. Class-91 controller clip
   membership and class-74 channels/curves are not thereby proved.
2. `crates/gda-cli/src/backend/graph.rs:12–22` deliberately follows mesh /
   materials, not class-137 bone edges; classes such as 91 are recorded
   unexpanded at 95–103. Do not broaden global graph traversal as a shortcut.
   A separate fixed packet can resolve an exact renderer's ordered bone
   PPtrs to typed Transform rows and confirm owner scope, rather than joining
   on names, bind index, or boneNameHash alone.
3. `examples/rusty/clip_gate.py:77–100,312+` remains the comparison
   implementation, not Rust exporter evidence. The existing exact comparison
   take is base / CAB-402b8a2afe05cda8cb99607455efc87b / signed PathID
   -6228981631371845295 / raw SHA-256
   2aeaa81d337c0b3d9d28d7c7990558a4bdccd8ad5e295e7142912026c5a39899.
   One native implementation should first structure and verify this pinned
   class-74 subset: 71 streamed and 223 constant scalars, zero dense,
   88 class-4 TRS groups only, no root/loop/callback claims, 30 Hz and
   source stop at 1.3666667938232422. Check the original streamed bytes,
   sentinel/start/terminal records, each lane's monotone clock, finite cubic
   coefficients, and exact CRC binding against the source hierarchy.
   Preserve the distinct 42 whole + 41 half-grid samples **and** floating
   source endpoint when comparing with prior QA. Report missing/duplicate
   path hashes as hold, never substitute another similarly named clip.

## Do not conflate runtime evidence

`inspect-events` dispatch (`main.rs:23–27`) consumes a bounded completed log
from a cooperating source. `backend/offline.rs` labels it provider-reported.
The owned Rust fixture proves transport and a local fixture instantiation,
not that the stock game emits these records. Static source transforms,
observed file reads, and simulation candidates do not prove engine
rendering, dynamic overrides, game-state transitions, or real gameplay.
No stock runtime access or automatic game progression has been verified by
the skin slice. A supported cooperating build or documented event feed is a
separate prerequisite.
