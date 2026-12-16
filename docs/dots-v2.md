# DOTS worker exchange v2

GDATB base: `2889df211d26283f4a8fcc3eee740f03dfc93df2`. Existing [v1](dots-v1.md)
assets, HTTP endpoints, manifests and catalog readers remain valid. New workers may
supply this envelope in addition to their original receipts. The synthetic
[examples](dots-v2.json) intentionally qualify no real asset.

- A job binds a nonempty recipe and one of texture/material/static/rig/scene to
  the requested game, build, source owner, renderer (required for a static or
  material job), slot (nonnegative integer, or null for whole objects) and
  nonempty ordered dependencies. Each dependency records its role, original
  source (member, signed decimal PathID string, source-file digest, game and
  build), reconstructed v1 ID and object SHA-256. Keep source ordering and
  repeated references. Never identify by display name.
- Hash canonical UTF-8 JSON (sorted keys, no whitespace or trailing newline,
  finite values only). The dependency hash covers the ordered list. The job
  hash covers every job field, including lane-specific proof references.
- A receipt binds the whole job digest to a reason and offline status
  (`runtime_verified=false`). PREVIEW requires an artifact SHA-256 and named
  evidence hashes. Missing source evidence is HOLD. Technical failure is
  FAILED. Deferred jobs are NOT_RUN_BUDGET. The latter three have no artifact.
- A receipt is not authority. Only the library may derive READY after source
  comparison, isolated checks of a relocated copy, saved edits and independent
  validation. A worker declaring READY is invalid. Preserve originals on error.
