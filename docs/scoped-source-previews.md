# Scoped, editable source previews

Each file covers its stated serialized source scope only. A .blend can retain
verified editable geometry, texture links and authored Actions without being a
complete in-game representation. A static prop never claims a whole prefab or
scene; a map subset never contains inferred edge connections. Do not compare
scene diagnostics to player lighting or treat playback as gameplay proof.

## WinterForest wheel

One object-local SM_Veh_Car_01_Wheel_fr from the pinned WinterForest source
owner/renderer (GO 1147, renderer 10260). Blender 5.3 can directly open the
one file in Material Preview or import it with File → Append → **Object**.
It is not currently marked as an Asset Browser asset. The saved asset has no
external dependency, collider, original scene placement, or rotation Action.

    python3 adapters/blender/export_static.py --binary /path/to/game-direct-api \
      --blender /path/to/blender /path/to/authorized/Source \
      7d2e7346ce76e381e3ca9e6806ee76d438cbf48f234cbbb22eed122c3cd38d5b \
      cee19ac86575c66affe648b33d08795600caf1776806119f7a4c62addeb68008 \
      /path/to/new-wheel-preview-dir

It preserves the 689 original local vertices, 432 triangles, UV0, the
reviewed WzDiffuse base-texture/tint mapping and a packed 512×512 source
atlas. The source-normal precision limit stays at 2×10⁻⁴. If legacy Blender
corner storage exceeds that limit, the worker may use float corner storage
only where verified; an unknown/incorrect result still fails. An independent
review compared actual source triangles, UV and normals, and the linked
base-color render diagnostic passed all 432 original face centroids.
