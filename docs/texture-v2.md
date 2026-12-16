# DOTS v2 texture lane

Scope: [pinned Source 7434ed2](https://github.com/yesunbileg/Source/tree/7434ed26b262e759e3f68fed759dfc77f2ca73c0), scoped game build
**938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549**.
Only the 77 selected source files are in scope (784,682,521 bytes).
Textures are image evidence, not a READY asset, game render, or final material count.

## Native and coordinator contract

- `texture-census SOURCE NEW_WORK` reads the pinned source and writes a fresh
  private census. Integrators call `texture_v2.prepare(binary, source, cache, report,
  complete=True)`; the coordinator holds the private cache lock and keeps
  output and cache outside Source and the repository. It never mutates Source.
- 674 Texture2D: 219 inline, 450 streamed (310 archive + 140 standalone,
  14 at offset zero), five empty. Range groups: 15, checked for overlap.
  Per-row evidence records the exact source/member/PathID and object hash,
  stream path, byte offset, length, full payload SHA, channel format, mip
  layout, and incoming material graph references. Inline offsets refer to the
  uncompressed serialized member. Source bytes remain in the separate pinned
  source. Optional `GDATB_TEXTURE_KEEP_PAYLOADS=1` makes physical private
  copies of 450 compressed payloads (1,676,049,312 bytes); this copy was not
  run in the capacity-limited verification.
- 669 images, 1,913 original mips. Base export: 557 PNG + 112 half-EXR.
  SDR PNG and HDR EXR have identity orientation in Blender, straight storage
  and authored sRGB or Non-Color. No DDS publishing. The optional DDS probe
  flips V **once**, after authored UV scale/translation and before wrapping.
  Preserve PNG identity in native packets; do not flip mesh UVs.
- Eight Crunch textures expand to verified BC1/BC3 chains, 22 mips,
  705,472 compressed bytes → 4,115,168 block bytes. Configure the proven
  offline helper using `GDATB_CODEC_PYTHON` (texture2ddecoder 1.0.6 and
  extension digest in `prepare_crunch.py`) or point `GDATB_TEXTURE_BLOCKS`
  to the matching eight complete chains. No codec download or native loading
  occurs in the Rust path. No Cargo dependencies or lock changes. A missing
  codec/blocks yields an explicitly degraded low-level 661 decoded/13 HOLD
  census; a configured wrong ABI or altered chain fails verification.
  `validate_census(data, complete=True)` rejects fallback reports. The
  digests of canonical JSON without line ending are:
  - 669/5: `4b796fdb14f0d4ab1a07206318b62e9b04c04f1c8f09143676d1a448f3c85302`
  - 661/13: `303f9d44bb0576cbb954ba5621276d8a0a3cae17b75177246d664db25358743c`
- `packet_roles` binds a graph-checked packet to trusted census rows, exact
  payload/output SHA, authored property, slot, color space and layout. Cache
  byte reuse is separately pinned to the original payload and output SHA.
  Blender image states are not shared just because the bytes match. The
  optional native `GDATB_TEXTURE_CACHE` is a read-only accelerator;
  corrupted/missing data falls back to trusted source decoding. The private
  cache revalidates all staged Crunch chains and 231 PNGs (at most 1 MiB
  each) and rechecks Source before warm reuse. An incomplete or corrupted
  working cache cannot stand in for a complete report.

## Five sources with no pixels

The texture has zero width, height, size, inline bytes, stream offset and
stream size; no stream path; exactly one incoming material reference. Neither
a null input nor an unresolved/empty texture is substituted with white.

| Texture ID | PathID | Incoming material ID |
|---|---:|---|
| `58a08dcd298be977767d26baf13734bd495e76b1a34549490b4fee13953c855e` | 120 | `a57eeb29b9a752bd31bf3d3ffd99916533ba395ef5c5af70371f436eeb6693ff` |
| `7545dbbd290b18945d466e100dafff15f269d48bc127784b14dd11a9a417bef5` | -264313937664234078 | `77d1f614e8ad4e1034172184dcdef35716a4a6d7004bbfc571566563d5ad534c` |
| `8e58d4741a0a0ab6ed94da4f75077070e26960a9bf59831063ba73c79d0ce3df` | 6 | `ad7795ebfcbc4067c26040c4f3e632326959ba818c755ef3a446527e081e78c5` |
| `e76c2f6cf5dde65de56ead34be1549b8276bf5c8e645c96bf31659474ba17f19` | 177 | `db2999c0eccbeff229e63caea8ca06fc68f8b1caf65e511ea4fe27d90155f49f` |
| `fcb41afefcf914c1ff4cc28d13b923b58a8d08fce68f197edcf51365c0f7abe4` | 30 | `4975fbb42450d5d922b2193f6a56e662b607e94da772da68c2e66d953d8fcd15` |

## Fresh reconstruction checks

- Rust release and adapter from the recreated branch: 57/57 Python tests,
  2/2 focused Rust tests, invalid-source native command failed before output.
  All 77 selected source path/size/hash checks passed before and after.
- Native census and warm cache: 669 decoded, 5 HOLD,
  1,913 mips, canonical full report byte-for-byte identical across
  both paths. Cold 93.186 s, warm
  1.576 s, peak child RSS 2,895,688 KiB.
  The recreated 661/13 control was derived from the exact report, not a
  second 661-image native run. Both digest mutations and use of 661 in
  complete mode were rejected.
- Fresh read-only v1 replay on the recreated checked catalog: 179/179 native
  packets, 326/326 exact source roles and nine texture IDs. Corrupted one
  disposable PNG copy, then recovered correct bytes from Source in the same
  worker. Worker and checks 19.146 s, warm verification
  1.401 s. Still not a final material-bearing library count.
- Restored the official Linux Blender 5.3.1 build 6dba84d904e6. Archive SHA
  32949925325bb85ee4273ea4c05841aa7abad81c5549c1543409f6824bc182fe; executable
  SHA f2def588f8a4e0e1c3f01216ea705779ea4a033d96714e6e9b6e1d86f8651998.
- On that Blender, 19/19 PNG/EXR
  controls passed again (57 trials; 11 distinct v1-used texture IDs). Raw
  RGBA buffer delta zero, max sampled shader error 2.09e-07. DDS
  matched 8/19. The paired sample scan checked
  19,689,472 base texels.
  The same eight successful inputs cost 3.768/2.778 s
  first composite/reused for PNG/EXR, versus 3.898/3.477 s
  for DDS. Blender trials 40.634 s, peak RSS 696,756 KiB.
  These 19 controls are not a full new all-image result.

## Before workspace recovery (historical observation)

- Cold native/codec/source checks 95.804 s, peak 2,874,648 KiB; warm
  authenticated read 1.554 s. 179 pinned v1 static jobs, 326 matching uses,
  nine distinct texture IDs, plus one corrupt-cache fallback replay, 20.208 s.
- Full independent OpenImageIO 3.1.16.0 comparison: 669 images,
  1,683,219,794 base texels. 385 files bit-exact, 284 files with
  94,825,433 differing texels, maximum one 8-bit code per component.
  BC6H, BC7, RGBAHalf and raw planes matched exactly. DXT1/5, BC4 and
  Crunch-expanded BC1/3 account for differences. Smaller mips were checked
  for size and identity but do not inherit these pixel assertions. Crunch
  uses independent BC decoding of known expanded blocks, not a second CRN
  decoder. 299.543 s total; Rust/oracle RSS 2,981,268 / 201,280 KiB.
- On Blender 5.3.1 build 6dba84d904e6, **19/19** PNG/EXR material controls
  passed pack/save/reopen/Append (57 trials, including all 11 distinct v1
  texture uses). Full-buffer RGBA error zero; max sampled shader error
  2.087e-7. DDS qualified for **8/19**; ten DXT inputs mismatched RGB (two
  also alpha), RGBAHalf DDS failed dimensions on load. On the same eight
  qualifying IDs: first composite / cached median sums 3.798/3.051 s
  PNG/EXR vs 3.723/3.360 s DDS. Use PNG/EXR, not a format chosen by smaller
  bytes or a single fast run.
- These numbers do **not** substitute for a run on the recreated branch
  or a count of material uses in the integrated library.

## Targeted prefab texture after recovery

`4e3d698b26ae23b0c4b7b25cf0f2eb3994f89de573d939a8990e00fe435d4ce5`:
sRGB DXT1 / BC1, 2048×2048, one mip, no alpha difference. Verified
original Texture2D object and 2,097,152-byte payload at archive resource
offset 25,302,548 with UnityPy 1.25.4. The DDS asset reconstructed by
the exact source layout matched the earlier DDS digest
`dc16df86fd236d431b3f7851e6dd7168511dd29a6eee7742dff6e4163765261c`.

Replay of the pinned native integer RGB565 / BC1 recipe versus OpenImageIO
3.1.16.0 found 944,392 / 4,194,304 differing texels (22.516%).
Maximum RGBA differences **[1, 1, 1, 0]** in raw 8-bit codes; zero texels
differ by more than one. No display transform or Blender rendering. The
recovered frozen Rust PNG and archive were then regenerated and matched
both prior encoded SHA values; all 4,194,304 native RGBA texels matched
the arithmetic replay. The canonical PNG digest is `b404d07b0054c7f1f1ed9eacec956d7510ec0996c2422c17a07ed77b33264c6b`.
This is evidence against exact DDS interoperation, not proof that any
material has the correct slots, sample graph, or source shader.

## Reproduce

Use Linux, Rust, Python 3.11+, Blender 5.3.1, and one shared lock for
builds, source probes and Blender. Store `WORK` in a private folder
outside this repository and Source. Do not run builds against writable
shared caches except one locked compilation target.

~~~sh
export SOURCE_ROOT WORK GDATB_CODEC_PYTHON BLENDER
cargo build --offline --release --locked -p gda-cli
export CLI="${CARGO_TARGET_DIR:-target}/release/game-direct-api"
cargo test --offline --release --locked -p gda-cli --bin game-direct-api texture_v2 -- --test-threads=1
python3 -B -m unittest discover -s tests -p test_texture_v2.py -v
umask 077
python3 -B - <<'PY'
import os
from pathlib import Path
from game_direct_api.texture_v2 import prepare
work, source, cli = (Path(os.environ[k]) for k in ("WORK", "SOURCE_ROOT", "CLI"))
prepare(cli, source, work / "cache", work / "census.json", complete=True)
PY
export GDATB_TEST_SOURCE="$SOURCE_ROOT"
export GDATB_TEXTURE_BLOCKS="$WORK/cache/textures-v2/blocks"
cargo test --offline --release --locked -p gda-cli --bin game-direct-api --no-run --message-format=json > "$WORK/build.jsonl"
TESTBIN=$(python3 -c 'import sys,json;print(next(r["executable"] for r in map(json.loads,sys.stdin) if r.get("executable") and r.get("profile",{}).get("test")))' < "$WORK/build.jsonl")
DIR=$(dirname "$BLENDER")
LD_LIBRARY_PATH="$DIR/lib" "$DIR/5.3/python/bin/python3.13" -B \
  examples/texture_engine/verify.py "$TESTBIN" "$WORK/qa" --samples
"$BLENDER" -b --factory-startup --disable-autoexec --threads 1 --python-exit-code 91 \
  --python examples/texture_engine/blender_material.py -- "$WORK/qa" "$WORK/material"
python3 -B examples/texture_engine/verify_cache.py --binary "$CLI" --source "$SOURCE_ROOT" \
  --cache "$WORK/cache" --work "$WORK" --library "$V1LIB"
~~~

To rerun only the 19 diagnostic pairs instead of full base level QA, add
the option --controls-census with the canonical census path to verify.py
(keep --samples). The resulting scope is paired-controls, not full coverage.

The cache replay accepts a separately verified rebuilt v1 SQLite catalog
with --catalog-sha256. The default expects the original sealed v1 catalog.

Keep generated files and native/Blender executable receipts outside
Git. Report separately: decoded IDs, exact/near comparisons, individual
Blender material controls and actual distinct texture uses in independently
verified shipped materials.
