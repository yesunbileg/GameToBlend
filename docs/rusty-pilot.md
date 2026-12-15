# One authored animated character: Rusty

This isolated GDATB pilot deliberately reuses the old GameToBlend UnityPy
reader and Blender worker. The 77-file GDATB index and the Rust static
exporter alone do not yet decode/assemble these skinned, animated objects.
The pilot reads only three exact local source bundles; it never launches
Unity or a game or downloads an asset. Use your authorized local source.

- Exact prefab: Rusty, GameObject PathID `1947668777166322497` in the
  `basecityofsun` bundle, legacy ID `d08f3d31d1c9c0c7612bfcee`.
- Its visible LOD0 skin and its head-attached Mask_F use two different
  materials and two packed base-color textures. LOD1 is stored hidden,
  not credited as another material. LOD0 has 5,331 vertices and 2,450
  faces, Mask_F has 242 vertices and 112 faces. The source rig has 25
  weighted joints.
- The one source Action keeps its actual name, `Male_walkWithGun`.
  The file has no weapon object; the take is the prefab's 294 authored
  Transform scalars (88 bindings, 30 target Transforms) only. It is
  enabled on open, 30 FPS, timeline 1–42. A generated rest-pose helper
  is not another authored clip. In a new file, Append the Rusty
  **Collection**, not individual meshes, and set the scene to 30 FPS.
- The exact reviewed clamped-diffuse pass provides packed RGB base
  color, UVs, tint and cull direction. This is usable editable Blender
  preview, not Unity runtime, lighting, material scripting, all Actions
  or camera-controlled LOD parity. The separate AO shadow leaf and the
  two other Animators on the LOD leaf nodes are outside this check.
- Only the pinned LOD0 record has seven orphan zero shape weights;
  the exact mesh has empty vertices/shapes/channels/fullWeights tables.
  All seven are recorded without altering the source. The converter's
  three redundant generated terminal anchors were removed only after
  checking the original raw constant holds; all authored keys and the
  exact original end time remain.

## Reproduce offline

Use a trusted old GameToBlend checkout with the reviewed color gates, not
a game-supplied script. The expected fingerprint of its `gametoblend`
package is `50e40ab6e0b8cf0bb51d51d0e35ce9f9f9a106775703b5d58e9041f0ff13b1af`.
It matches the archived adapter; an unmodified `a53316b` package has five
files with earlier gating behavior. The separately prepared source-only
legacy diff can reconstruct the tested package against that exact commit.
Use Python 3.12 with the legacy locked environment (UnityPy 1.25.4,
Pillow 13.0.0) and Blender 5.3.0.

From this GDATB checkout, put each of the following paths under your
control. Use a new `STAGE` outside both input trees; do not put generated
raw data, source assets or Blender files in the source repository.

```sh
PY=/path/to/legacy-venv/bin/python
LEGACY=/path/to/reviewed/GameToBlend
SOURCE=/path/to/authorized/Source
STAGE=/path/to/private/new-rusty-stage
BLENDER=/path/to/blender
P=examples/rusty

"$PY" -B "$P/source_stage.py" "$SOURCE" "$LEGACY" "$STAGE"
env HOME=/ XDG_CONFIG_HOME=/.config XDG_CACHE_HOME=/.cache XDG_DATA_HOME=/.local/share \
  "$BLENDER" -b --factory-startup --disable-autoexec -t 2 --python-exit-code 91 \
    --python "$P/build_blender.py" -- "$STAGE" "$LEGACY"
"$PY" -B "$P/source_geometry.py" "$SOURCE" "$STAGE/geometry.json"
"$PY" -B "$P/qa_source.py" "$SOURCE" docs/baseline.json "$STAGE/native-qa.json"
"$PY" -B "$P/rusty_texture_probe.py" "$SOURCE" "$STAGE"
"$BLENDER" -b --factory-startup --disable-autoexec -t 2 --python-exit-code 91 \
  --python "$P/qa_char.py" -- "$STAGE/native-qa.json" "$STAGE/spec.json" \
    "$STAGE/Rusty-Source-Walk.blend" --lod 0
"$BLENDER" -b --factory-startup --disable-autoexec -t 2 --python-exit-code 91 \
  --python "$P/verify_rusty_material.py" -- "$STAGE/spec.json" "$STAGE/geometry.json" \
    "$STAGE/native-qa.json" "$STAGE/Rusty-Source-Walk.blend"
"$BLENDER" -b --factory-startup --disable-autoexec -t 2 --python-exit-code 91 \
  --python "$P/verify_rusty_playback.py" -- "$STAGE/action-oracle.json" \
    "$STAGE/Rusty-Source-Walk.blend" "$STAGE/playback-proof.json"
```

Check the scripts-off open and true Collection Append of the same file hash,
and also check a moved copy alone without the staging textures. This tests
packed dependency portability. The producer intentionally calls the output
a **candidate** until those independent checks. The stage manifest detects
stale/mixed bytes and reader differences; it cannot authenticate untrusted
files. Do not treat the authored Rusty case as a universal skinned export.

For the validated single-file build, each reopen/Append pass tested 84 source
times including the exact float endpoint, 24,696 scalar samples and 468,132
all-vertex positions, with max world error `3.084063e-6` Blender units.
The two atlases' 5,242,880 source RGBA texels matched independent decoding,
and 2,562 evaluated color centroids passed the supported texture/tint path.
These are authored-data checks, not a comparison to live Unity lighting.
