# Two scoped source-character previews

These outputs come from fresh, pinned source, not previously saved .blend files.
The old GameToBlend UnityPy decoder and Blender worker are intentionally used
for this verified scope. This is not a replacement of GDATB's Rust engine,
Unity runtime, game behavior, complete LOD switching or all Actions.

| Candidate | Pinned authored owner | Visible result | Caveat |
|---|---|---|---|
| `ruby-springfield` | BuildPlayer-Springfield GO 2401, Transform 10316 | LOD0 skin and three active rigid brace meshes, 25 binds, 2 materials, 3 packed images | Hidden LOD1 wholly omitted; no invented default weights there. |
| `genericman-a` | basecityofsun CAB-6c8ca290717211f4e29460929bba8cb9 GO -750620414108137809 | Body, hair and mask, 26 binds (25 used), 2 materials, 1 packed atlas | The source initial morph array is empty, so this preview starts at the authored neutral base; all 7 source morphs are editable. Mask runtime toggles and Animator root motion are not reproduced. |

Ruby's ordinary prefab is **not** this output. Its three brace GameObjects
are inactive. The scene placement is a different exact owner with reciprocal,
active identity ancestors and distinct, enabled co-visible brace renderers.
Only two exact members of the reviewed Springfield scene bundle are admitted
for this profile, with typed links from the source object; there is no generic
streamed-scene bypass. The extra AO leaf and hidden LOD1 are omitted and
documented rather than accidentally promoted. The emitter texture is packed
and linked; the sampled brace surface's emission was source-zero.

GenericMan A's exact own enabled Awake component writes the shared material
used by the verified body and hair. The per-vertex palette attribute is derived
from the original UV2 bins while original UV0–2 and source colors stay intact.
No color from another character was substituted. The reviewed assembly hashes
refer to offline static proof; the game assembly is not required to run the
export or included in this code. The active scene and material are only a
bounded authored appearance witness, not later script effects.

Both files keep the same one authored `Male_walkWithGun` Transform Action.
The original name is preserved; neither asset contains a weapon object.
The Blender timeline is frames 1–42 at 30 FPS. There is one generated
rest helper and one authored take. Only three redundant generated terminal
anchors per take were omitted; actual source times and authored keys remain.

## Source → Blender

Use your authorized local source folder and the same verified legacy package
as [the Rusty pilot](rusty-pilot.md); the package fingerprint is pinned in
`profiles.py`. A trusted Blender 5.3.0 install and pinned UnityPy 1.25.4 are
expected. Use an empty private output location outside both inputs.

```sh
PY=/path/to/legacy-venv/bin/python
LEGACY=/path/to/reviewed/GameToBlend
SOURCE=/path/to/authorized/Source
STAGE=/path/to/new/private-character-stage
BLENDER=/path/to/blender
P=examples/character_pilot
CANDIDATE=ruby-springfield # or genericman-a

"$PY" -B "$P/source_stage.py" "$CANDIDATE" "$SOURCE" "$LEGACY" "$STAGE"
env HOME=/ XDG_CONFIG_HOME=/.config XDG_CACHE_HOME=/.cache XDG_DATA_HOME=/.local/share \
  "$BLENDER" -b --factory-startup --disable-autoexec -t 2 --python-exit-code 91 \
    --python "$P/write_blend.py" -- "$CANDIDATE" "$STAGE" "$LEGACY"
```

The stage manifest only proves its locally generated files still match.
Use the independent read-only source, geometry, material and playback
checkers in the same example before using a candidate. The strict generic
geometry gate rejects an undocumented morph-default substitute; use
`qa_generic.py` plus the explicit neutral-scope receipt for GenericMan A.
Pass `--legacy "$LEGACY"` to `verify_next_materials.py`, which checks the
reviewed package fingerprint before importing its node verifier. The private
witness files are not source code and must not be placed in a release patch. Verify
the moved `.blend` with no PNG sidecars. Append the **Collection**, not
independent mesh data, in a 30 FPS scene for correct source timing.

On the two verified final files, source comparisons ran through Blender 5.3
scripts-disabled open and fresh Collection Append. Each playback pass
sampled 84 original times and 24,696 source scalar values. Ruby checked
691,488 all-vertex samples, GenericMan A checked 323,232. Supported rendered
RGB witnesses covered respectively 3,326 and 2,194 native surface faces.
These checks do not imply a generic game-to-Blender solution.
