# Read native source skin weights and inverse binds

Use the pinned, authorized local Source copy. This command reads only the one
selected archive, not every source file, and never starts Unity, a game, or
Blender.

```sh
game-direct-api skin-source /path/to/Source ruby-springfield
game-direct-api skin-source /path/to/Source genericman-a --bits > genericman-a-skin.json
```

Two reviewed Unity 2019.4.26f1 class-43 objects are supported. Selection is by
exact archive digest, serialized member, signed PathID, size, and object digest.
The report includes SHA-256 for both exact byte spans. `--bits` emits all four
source weight and index lanes in order for each vertex, including unused zero
slots. Weights and row-major 4×4 inverse binds use the original F32 bit words,
so no consumer has to guess whether a short decimal was rounded or normalized.

| Profile | Vertices | Ordered inverse binds | Positively used indices |
| --- | ---: | ---: | ---: |
| `ruby-springfield` | 7,367 | 25 | 25 |
| `genericman-a` | 3,315 | 26 | 25 |

The extra GenericMan_A index is an unused source bind marker. Its matrix and
ordinal remain present; it has no positive vertex weight. The decoder does not
rescale any matrix or remove padding slots. Positively weighted indices must
point into the decoded inverse-bind table, be unique within their vertex. Authored weights must sum to one within the
measured source floating-point tolerance.

Only the reviewed inline little-endian F32x4/UInt32x4 skin layout is supported.
Compressed, external, variable-count, index-only, and other layouts fail
closed. These are serialized mesh data, not matched renderer Transform
identities, morph targets, Actions, a Blender rig, or runtime visibility.

## Independent parity check

The optional verifier reads the two pinned archives with UnityPy 1.25.4,
compares the decoder's original order against source byte-span SHA-256s, and
leaves the authorized inputs unchanged. Store the generated JSON privately,
outside Source and outside the checked-in repository.

```sh
python3 -B examples/skin_source/qa_skin_slice.py source /path/to/Source /new/private/witness.json
python3 -B examples/skin_source/qa_skin_slice.py compare /new/private/witness.json generic-a /private/genericman-a-skin.json
python3 -B examples/skin_source/qa_skin_slice.py compare /new/private/witness.json ruby /private/ruby-springfield-skin.json
```

The reproducible slice compares 51 ordered inverse-bind matrices and 10,682
vertex influence records, including zero-weight slots. The Rust tests require
no game input by default; run the opt-in selected profiles with
`GDATB_TEST_SOURCE` pointing at the authorized source. This proof does not
accept a scene, character or AnimationClip as native Blender-ready.
