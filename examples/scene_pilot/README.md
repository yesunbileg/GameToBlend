# TrainStation Block6: source-authored static Blender collection

This is a bounded source-only witness, not a new native GDATB parser. It reuses
the exact audited GameToBlend reader/Blender worker and the existing CPU
WzCoreWar material diagnostic. Run on your authorized copy of Source
`7434ed26b262e759e3f68fed759dfc77f2ca73c0`. The source and the trusted
legacy checkout are read-only inputs; use private empty output directories.
Do not run the helper on an untrusted stage or untrusted worker code.

**In Blender:** Open `TrainStation-Block6-Power-Poles.blend`, or use
File → Append → Collection → `TrainStation | Block6 Power_poles`.
It opens in Material Preview, with both original texture channels packed.
The group preserves its exact scene-world transforms, including the two
nonuniform cable scales. Moving the top parent after append is optional.
The cables are their authored spans; neighboring blocks and cable endpoints
outside this group were not manufactured. Screenshot lighting is presentation
only and does not modify the saved mesh or material.

## Exact bound scope

TrainStation, Block6, source Transform 4866 / GameObject 196. Four visible
MeshRenderer components 9809, 9591, 9792, 9799; three distinct mesh IDs. Ten
Transforms are retained, including all five original scene ancestors. The
seven collider-only descendant objects and all MonoBehaviour/runtime effects
are omitted. No ground, map lighting, scripts, gamesim or full-scene support is
claimed. This static asset has no rig or Action.

PPtr closure matches reviewed WzCoreWar shader
`16fe9617da4d53deab56f7e0afc60afe4dc7e066e10298f3796af8a0f9dc202a`;
literal Back culling in all six serialized passes. Two independently decoded
2,048 × 2,048 BC7 texture payloads, original UV0 filter/wrap/ST, opaque RGB,
authored tint and emission inputs. Independent DDS decode agrees for all
8,388,608 RGBA texels. The emission branch is packed and active; each sampled
face center is zero emission. No claim about Unity post-effects or shared
runtime tint override.

## Replay

Set absolute paths to trusted inputs:
- `SOURCE`: the authorized pinned Source tree (contains `mognol`).
- `LEGACY`: audited GameToBlend legacy checkout (contains `gametoblend`, package digest `50e40ab6e0b8cf0bb51d51d0e35ce9f9f9a106775703b5d58e9041f0ff13b1af`).
- `GDATB`: GDATB checkout containing its `examples/character_pilot`.
- `BLENDER`: Blender 5.3 executable; `PYTHON`: UnityPy 1.25.4/Pillow environment.

```sh
"$PYTHON" -m unittest discover -v
"$PYTHON" source_map.py --source "$SOURCE" --legacy "$LEGACY" stage
HOME=/ XDG_CONFIG_HOME=/.config XDG_CACHE_HOME=/.cache XDG_DATA_HOME=/.local/share \
 "$BLENDER" -b --factory-startup --disable-autoexec --threads 1 --python-exit-code 91 \
 --python blender_map.py -- make stage TrainStation-Block6-Power-Poles.blend thumbnail.png \
 --legacy "$LEGACY" --character-witness "$GDATB/examples/character_pilot"
"$PYTHON" "$GDATB/examples/character_pilot/qa_privacy.py" TrainStation-Block6-Power-Poles.blend
mkdir relocated
cp TrainStation-Block6-Power-Poles.blend relocated/
"$BLENDER" -b --factory-startup --disable-autoexec --threads 1 --python-exit-code 91 \
 --python blender_map.py -- verify stage relocated/TrainStation-Block6-Power-Poles.blend receipt.json \
 --legacy "$LEGACY" --character-witness "$GDATB/examples/character_pilot"
```

Published code should not bundle any compiled game textures or model contents.
Staged .blend handles only this static subgroup; unsupported scopes remain
distinct. This exporter explicitly does not start or connect to a game.

## Verification of the delivered bytes

`265b528b3070360e1ab539a5360845436101c510b76c621f2a6ebfbf5aeb8096`,
985,814 bytes. Blender 5.3.0 scripts-off relocated reopen and fresh native
Collection Append agree on 2,305 placed vertices, 1,276 triangles, 5,346
UV-loop pairs and two exact packed textures. Max world vertex error
2.687e-6; max independently sampled RGB error 7.953e-8 over all 1,276 triangle
centroids; 1,012 are chromatic. Both cull controls pass. Decompressed file
1,790,713 bytes; no absolute privacy path patterns. Scope tests 7/7; no
claim of a new whole-repository test run.
