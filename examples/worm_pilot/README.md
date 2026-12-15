# Exact Worm CityOfSun Blender preview, offline replay

One original source skin and co-located authored local creep Action, not a game replay or runtime simulation. The saved Renderer directly points to exact WzZombieBat Material; no donor, aliases, or borrowed color. Blender 5.3 opens at frames 1–16, 30 fps, Material Preview, with playback active. One native Action (Worm_walk, 0.5 seconds, 11 local Transform targets) and one generated rest helper. Seven invariant opaque Animator records are noted in the receipt, not mapped to guessed curves. A separate Custom/AO shadow plane is omitted. No runtime loop, transitions, shaders across all passes or dynamic lighting are claimed.

## Checkpoint

- Source 7434ed26b262e759e3f68fed759dfc77f2ca73c0; exact archive bytes rehashed.
- Model 5fb3ed7c27d52be52fb38682; Clip 53bed5bb94b1fc9bc3324898.
- Verified artifact bd6271f12ddb1cec449d7c69db4740e6bfd2d3d4c7a5cef078fe533362290f60, 1,424,623 bytes. A future rebuild requires its own validation.
- 4,217 vertices, 3,898 triangles, 10 original joints, 1 authored material, 3 source PNGs packed with relative paths.
- Reopen and fresh Append in Blender 5.3 with scripts off: 31 times each (16 whole, 15 half, exact endpoint), 13,640 direct/evaluated scalar comparisons and 261,454 per-vertex comparisons combined, worst Action ~1.258e-7 and LBS ~3.325e-7. Source-less Append tested after removing the temporary imported copy. Exact material paths, UVs, packing and privacy also verified.

## Replay the exact workflow

Provide the authorized root of the original read-only Source, local v43 Python gametoblend package directory (digest 7d87834c1bb23e865855dab3e5ebf377662de51e84d62b815497ee1603ff1ce5), UnityPy 1.25.4, and Blender 5.3. One Blender worker, no downloads or game executable. Use new stage.

    python -B worm_stage.py "$SOURCE" "$V43" "$NEW_STAGE"
    "$BLENDER" -b --factory-startup --disable-autoexec -t 1 --python-exit-code 1 --python write_worm.py -- "$NEW_STAGE" "$V43"
    "$BLENDER" -b --factory-startup --disable-autoexec -t 1 --python-exit-code 1 --python verify_worm.py -- "$NEW_STAGE" "$V43" "$NEW_STAGE/Worm-CityOfSun-Source-Walk.blend" "$NEW_STAGE/verified.json"
    python -B qa_privacy.py "$NEW_STAGE/Worm-CityOfSun-Source-Walk.blend"
    PYTHONPATH="$V43" WORM_TEST_SOURCE="$SOURCE" python -B -m unittest -v test_worm_source

Only the final verified Blend is an artifact. The parked intermediate, source packets and decoded shader programs are private inputs and not for redistribution.

## Compiled color evidence

The direct slot's Unity DX11 archived WzZombieBlood raw SHA is 91a04edceab258590cec963cb8e0c53e0ce81a46fc021a97749d3f2d4af1dabe. Source default material has no keyword, _DISSOLVE=0, both vertex transforms and all three sampled texture transforms identity. Native DIRECTIONAL ForwardBase (VS #0 / PS #152) and no-keyword Deferred (VS #728 / PS #760) were re-extracted and SHA checked. Base RGB = clamp((lerp(Main.rgb * Tint, Mask.rgb * BloodColor.rgb, Mask.a * BloodColor.a) + E) * Wrap + (1-Wrap), 0.1, 3). E = Emission.rgb * EmisColor.rgb * 1.2000000477. Main/Emission sample UV0, Mask samples UV1. Only mask alpha is used for RGB mixing, not opacity. ForwardBase adds E after lighting; Deferred has a separate emission target. Both compiled pixel programs give alpha=1, backface cull, opaque blend and depth writes; neither samples dissolve in the pinned variants. Blender proof covers prepared base/emission inputs, not Unity lighting/framebuffer, runtime dissolve or native mip parity.
