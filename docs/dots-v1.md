# DOTS v1 exchange

The executable [input and output examples](dots-v1.json) are synthetic, not
game assets. Use game_direct_api.dots.validate(record, build_id) for each new
record, dots.loads for strict JSON and dots.read_manifest(directory, build_id)
for packets. Legacy gdatb.static.v1 and gdatb.static.emission.v1 PNG packets
stay unchanged and must pass the original static graph/file proof. Existing
proof receipts stay with their own verifier. Never infer READY from a schema.

Every record is scoped to game_id and build_id. Resolve each asset reference
by its full stable ID against the corresponding source catalog. Source keys
are {game_id, build_id, source_sha256, member, path_id}; path_id is nonzero
signed decimal i64 **text**, member is the serialized file. dots.asset_id
matches the native asset key (optional unsigned 32-bit media ID, null by default).
Never join by display name.

- Texture: output SHA and encoding describe the selected file; payload_sha256
  describes exact original bytes. orientation is identity or flip_v as seen
  by Blender; only the material adapter applies flip_v after scale and offset.
- Material: one row per bound property and slot. Preserve shader spelling.
- Job, result and receipt share owner, renderer, dependency digest and recipe.
  The job key may additionally bind placement, encoding and toolchain.
  Output sha256 is null for non-file outcomes. Normalize ERROR to FAILED
  with dots.status before serialization. Intermediate states are not results.
- Rig joint_ids and clip_ids retain source order. Scene instances preserve
  parent_id explicitly (null for roots). No deduplication by name or mesh.
- Manifest files are typed, hash-bound basenames. The example data.json is
  exactly two bytes: {}. Unknown versions, symlinks, duplicate keys, missing
  or altered payloads and cross-build inputs fail closed.

This is a minimum exchange layer: keep lane-specific detail in additional
fields or map native outputs through a small adapter. Independent domain
proofs and portable Blender QA are required before library publication.
Offline runs always set runtime_verified to false.
