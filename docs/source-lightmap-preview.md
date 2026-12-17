# Offline baked color-atlas preview

This is a bounded export diagnostic for **two of the 532 renderers in
RoadCityOfSun**, not the whole map and not a READY asset. It reads the installed,
authorized offline source only. It neither launches the game nor claims dynamic
light, material override, LOD, terrain shader, or Unity light-render parity.

```sh
python -m game_direct_api.scene_lightmap \
  --binary /path/to/game-direct-api --source /path/to/authorized-source \
  --blender /path/to/blender-5.3 --scratch /path/to/existing-scratch \
  --output /path/to/new-lightmap-preview-folder \
  --member BuildPlayer-RoadCityOfSun --renderer 2645 --renderer 2648
```

The existing Rust `scene-census --uv1` reports serialized scale/offset for
lightmapped rows, distinct from the unchanged normal map eligibility gate.
Only active, unbatched single-slot renderer placements, one shared geometry and
material identity, authored UV1, and a single compatible baked color atlas are
admitted. The Rust `scene-lightmap SOURCE_ROOT MEMBER SLOT TEXTURE_ID NEW_EXR`
command checks the exact scene LightmapSettings tuple and textured PPtr. It
rejects direction/shadowmask and unsupported encoding, sampler, and storage.
It decodes the pinned 4096×4096 BC6H HDR atlas to half-float EXR in scratch,
then Blender packs that image once alongside the two native surface textures.
Original mesh, UV1, UV0, placements and base/emission connections remain
editable. Two object-linked shader variants keep each renderer's own UV1
transform. Multiplying RGB atlas data into base color is a clearly marked
Blender preview approximation, not a clone of Unity's lighting equation.

Budget for **209 MiB** of scratch and **161 MiB** at the output parent
(**370 MiB** if both locations are on one filesystem). Do not point either
location inside Source. The new output directory appears only after
scripts-disabled reopen, a fresh Collection Append, exact packed-byte checks,
and a bounded streamed private-path scan. Only one byte-identical,
SHA-256-verified native EXR span is treated as opaque texel data; private-path
checks still apply to all other saved bytes. Nothing is published as READY.
