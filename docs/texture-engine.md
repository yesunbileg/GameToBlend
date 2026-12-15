# Texture transport and evidence

This lane converts **images**, not finished objects. No result here implies
renderer, material, UV, runtime, GPU compression or library READY status.

## Native commands

Use a checked, complete `extract-native` output. All output paths below must
be **new** directories outside the input, repository and any delivery folder.
Do not write archives to disk unless needed. The 110 BC6H base levels alone
contain 942,276,608 texels; uncompressed half-float EXR expands each to 8 bytes.

```sh
cargo build --release --locked --offline -p gda-cli
"$CLI" convert-preview "$RAW" "$WORK/preview"
"$CLI" package-textures "$RAW" "$WORK/preview" "$WORK/dds"
```

- `$CLI` is the release `game-direct-api` binary. The existing `manifest.jsonl`
  retains one row per mesh or texture including HOLD reasons. A nonempty
  `Textures/manifest.json` is a typed `gdatb.manifest.v1` packet of successful
  images only, suitable for `game_direct_api.dots.read_manifest`.
- Texture IDs use `(game_id, build_id, source_sha256, member, path_id)`
  and no media ID. Path IDs are nonzero signed decimal strings. Only a
  complete set of the exact pinned source path/SHA pairs is given the native
  build ID. Other dumps are scoped separately. Raw dumps are intermediate
  data, not authenticated replacements for the original verified Source.
- `gdatb.texture.v1` carries the original payload SHA-256 (entire chain),
  output SHA-256, dimensions, source format and channels, source/file mip
  counts, color space, alpha convention and Blender orientation. PNG and
  EXR are base levels in top-first file order (`identity`); DDS retains
  source block order (`flip_v`). Apply `1 - (v * scale_y + offset_y)`
  only to DDS, **after** the authored UV transform, once at the material.
- SDR outputs are 8-bit RGBA PNG. Alpha8's RGB padding is not color; only A
  exists. BC4 has R, BC5 has RG, RGB24 has RGB. Never use a missing channel
  as a substitute for an authored texture. RGBA storage is straight alpha,
  not premultiplied. Consumers reading packed channels must preserve the RGB
  bytes even at zero alpha.
- HDR transport is single-part, uncompressed OpenEXR v2, four planar HALF
  channels. RGBAHalf retains all finite bits; BC6H uses unsigned HALF RGB
  and opaque alpha. No display transform, exposure adjustment or clamping
  is applied. EXR is for transport, not a claim of material support.
- DDS archives use DX10 DXGI 71/77/95/98/10 for BC1/BC3/BC6H/BC7/RGBAHalf.
  The 148-byte header precedes the exact original payload. Color management
  is in the descriptor, not a reinterpretation of those original bytes.
  `package-textures` checks both raw and preview evidence, can read legacy
  PNG rows, and keeps its list-shaped `manifest.json`. Images with no DDS
  route are counted separately in `not_dds`; missing data remains HOLD.
- Do **not** auto-enable DDS just because it is smaller or opens. The
  default is PNG/EXR until pixel parity, a sampled material test, and the
  full latency and resource gates all pass for the same recipe, format,
  color space and Blender build. Existing static packets keep their legacy
  PNG proof unchanged.

### Optional, offline Unity Crunch

The native command never starts a codec process, loads a library, fetches
a package or guesses a block format. Unity 28/29 have a separate, optional
source-specific verification path. The eight compressed inputs are keyed by
SHA-256 **and** texture ID, format, dimensions and mip count. Each output
chain is also SHA-256 pinned in [the ledger](texture-crunch-v1.json).
Unknown, missing, short or modified chains stay on HOLD.

```sh
# After the first convert-preview run above:
"$CODEC_PYTHON" -I -B examples/texture_engine/prepare_crunch.py "$WORK/preview/Crunch" "$WORK/blocks"
"$CLI" convert-preview "$RAW" "$WORK/expanded" "$WORK/blocks"
```

The initial preview stages only known CRN payloads in a dedicated private
`Crunch/` directory. They remain HOLD, never images or a manifest success.
To stage just those inputs with the bounded census instead, use a new
directory, then replace `"$WORK/preview/Crunch"` with `"$WORK/crn/Crunch"`:

```sh
GDATB_TEST_SOURCE="$SOURCE_ROOT" GDATB_TEXTURE_SAMPLE="$WORK/crn" \
  cargo test --offline --release --locked -p gda-cli --bin game-direct-api \
  pinned_textures_have_identity_exact_ranges_and_dds -- --ignored --test-threads=1
```

The optional helper accepts only an already-installed Linux x86_64
`texture2ddecoder 1.0.6` extension with the exact ABI hash in the script,
under isolated Python. It validates the CRN checksum before unpacking,
checks level zero with the wrapper API and reads *all* mip levels through
that wheel's Unity Crunch API. Those two entry points are the same codec,
not independent witnesses. A different decoder can instead write its
matching chains as `<compressed-payload-sha256>.blocks`. The native Rust
decoder then validates the expanded BC1/BC3 layouts before writing PNG.
No provider binary, compressed texture, unpacked block or pixel data is in Git.
The already locked `bcdec_rs 0.2.1` and optional `texture2ddecoder 1.0.6`
packages both declare MIT licenses. No new Cargo dependency is needed.

## Reproducing the full transport checks

Build the release test binary in this checkout, not a different worktree
using a shared target. Use Blender's bundled Python with OpenImageIO and
NumPy. Keep all reports and samples in a private scratch directory.

```sh
export GDATB_TEST_SOURCE="$SOURCE_ROOT"
export GDATB_TEXTURE_BLOCKS="$WORK/blocks"  # unset for eight extra HOLDs
cargo test --offline --release --locked -p gda-cli --bin game-direct-api \
  --no-run --message-format=json > "$WORK/build.jsonl"
TESTBIN=$(python3 -c 'import sys,json; print(next(r["executable"] for r in map(json.loads,sys.stdin) if r.get("executable") and r.get("profile",{}).get("test")))' < "$WORK/build.jsonl")
BLENDER_DIR=$(dirname "$BLENDER")
LD_LIBRARY_PATH="$BLENDER_DIR/lib" "$BLENDER_DIR/5.3/python/bin/python3.13" \
  -B examples/texture_engine/verify.py "$TESTBIN" "$WORK/qa" --samples
for method in preview dds; do
  "$BLENDER" --background --factory-startup --disable-autoexec --threads 1 \
    --python-exit-code 91 --python examples/texture_engine/blender_bench.py \
    -- "$WORK/qa" "$WORK/bench-$method" "$method"
done
```

The offline test opens all 77 selected source files against the pinned
baseline. It checks source object and payload identities, inline/stream
ranges, complete declared mip layouts, original block bytes, empty texture
references and descriptor/file hashes. The independent checker reads
DDS and EXR/PNG in opposing row order. DXGI 10 cannot be opened by this
OpenImageIO build, so it compares the original half words directly with
the reopened EXR. For BC7 there is also a separate, pre-existing Pillow
reference test (`pinned_bc7_texels_match_independent_decoder`).

The checker writes one file pair at a time, waits for a matching acknowledgment,
and releases that pair before proceeding. `inventory.json` keeps the per-ID
results, `qa.json` records the aggregate, and optional `sample-*/pair.json`
holds a fresh ordered pair of descriptors, preview first. Expect large
temporary output and memory usage if running a complete unrestricted
`convert-preview` export instead of this streaming check.

## Measured results: source build `938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549`

674 distinct IDs, 219 inline, 450 streamed (14 at offset zero), five
empty. All 310 archive ranges name the matching member; the other 140
ranges point at three standalone resources. No overlap in the 450 ranges
within their 15 indexed resources. Of 674, 661 (98.07%) have a native preview path with no auxiliary
files. With the eight digest-matched chains, 669 (99.26%) were converted
in the streaming run: 557 PNG + 112 EXR, 1,913 source mip levels.
These are **transport counts**, not ready assets. The independent
cross-decoder comparisons below are of base levels. Smaller levels are
covered by layout, block validation and payload identity, not by a claim
that every possible sampler agrees.

| Unity type | Converted / source | DDS files | Base comparison or remaining HOLD |
|---|---:|---:|---|
| 1 Alpha8 | 80/81 | 0 | 1 empty atlas; mask only |
| 3 RGB24 | 31/31 | 0 | native channels, PNG |
| 4 RGBA32 | 106/110 | 0 | 4 empty font textures |
| 10 BC1 | 93/93 | 93 | 14,654,468 of 71,808,176 texels differ in 89 files |
| 12 BC3 | 93/93 | 93 | 73,403,985 of 497,336,256 texels differ in 90 files |
| 17 RGBAHalf | 2/2 | 2 | 1,064,960 texels bit-exact against original half values |
| 24 BC6H | 110/110 | 110 | 942,276,608 texels bit-exact at HALF precision |
| 25 BC7 | 48/48 | 48 | 74,109,184 texels bit-exact |
| 26 BC4 | 98/98 | 0 | R preserved, PNG |
| 27 BC5 | 0/0 | 0 | no source record, synthetic coverage only |
| 28 Unity Crunch BC1 | 4/4 | 0 | verified sidecars required; otherwise 4 HOLD |
| 29 Unity Crunch BC3 | 4/4 | 0 | verified sidecars required; otherwise 4 HOLD |

All five empty entries have width, height, declared bytes, stream offset
and size equal to zero, no path, no inline data, and one incoming material
texture reference each. They remain HOLD; the references are not pixels.
The eight CRN inputs total 705,472 bytes; the verified expanded chains
total 4,115,168 bytes (22 mip levels).

OpenImageIO 3.1.16.0 compared 1,586,595,184 texels across 346 pairs.
All 1,147 declared DDS levels retain their exact original bytes. All
1,017,450,752 texels across 160 BC7/BC6H/RGBAHalf comparisons matched
after accounting for row order, including 1,348,917,701 BC6H and
2,068,598 RGBAHalf components above 1.0. BC1 and BC3 differed by at
most one code value per component (1/255); these are real differences,
not exact parity. Keep PNG rather than silently accepting that tolerance.

The bounded verification run took 297.65 s including source indexing,
file handoff, validation and comparison (first verified pair at 16.50 s;
2.25 converted images/s). Peak RSS: 3,025,660 KiB for Rust, 199,892 KiB
for the oracle. The 669 images total 7,779,979,080 bytes before deletion
by the streaming check. For the same 346 inputs, preparation plus descriptor
hashing alone took 62.112 s (PNG/EXR, 7,731,577,934 bytes) vs 2.912 s
(DDS, 1,657,121,384 bytes). Those isolated preparation times exclude
Blender and QA and are **not** a reason to change the default format.

### Blender image-only qualification

Blender 5.3.1 `6dba84d904e6`, one thread, factory startup, auto-execution
disabled. One small input per available format and color-space pair:
`0` = Non-Color, `1` = sRGB. Separate Blender process per transport.
Each trial reads and hashes the input, loads the image with channels kept
separate, packs the original bytes, saves a compressed image-only project,
reopens it without scripts, then appends the image into a fresh scene.
Check the original bytes and finite Blender pixels on all three paths.
No dropped file caches or GPU claims. The first trial is cold at the Blender
image level; ten warm trials follow. Wall times include reopen and Append.
A failed trial stops that sample rather than dropping it from the report.

Each numeric cell: **first / median / p95** in ms, then **warm trials/s**
and compressed **.blend bytes**. The p95 is nearest rank (max of ten).
The last column compares float32 image hashes across transports after the
one row correction, not sampled shader output.

| Format-space (pixels) | PNG/EXR | DDS | Pixels |
|---|---|---|---|
| 10-0 (64×64) | 85.77 / 44.88 / 445.40 / 11.77 / 91,525 | 94.69 / 49.26 / 230.83 / 14.82 / 87,845 | different |
| 10-1 (256×256) | 49.25 / 50.63 / 64.06 / 18.96 / 86,614 | 61.18 / 56.07 / 64.22 / 17.52 / 86,169 | same |
| 12-0 (256×256) | 51.29 / 53.99 / 123.24 / 16.71 / 92,005 | 56.00 / 59.84 / 196.67 / 13.71 / 88,997 | different |
| 12-1 (64×64) | 43.84 / 46.02 / 52.41 / 21.28 / 90,943 | 46.75 / 47.97 / 54.70 / 20.65 / 88,182 | different |
| 17-0 (128×128) | 49.17 / 49.83 / 111.78 / 17.65 / 125,461 | not loaded | N/A |
| 24-0 (256×256) | 59.95 / 59.64 / 65.49 / 16.67 / 231,292 | 62.59 / 60.92 / 72.53 / 16.04 / 124,989 | same |
| 25-0 (64×64) | 48.41 / 50.01 / 381.90 / 11.99 / 86,061 | 47.33 / 48.17 / 50.82 / 20.61 / 86,050 | same |
| 25-1 (256×256) | 52.85 / 54.27 / 72.44 / 17.70 / 106,274 | 56.73 / 57.36 / 62.15 / 17.22 / 104,926 | same |

First verified image / total wall time / peak RSS:
PNG/EXR 0.125 s / 9.221 s / 314,492 KiB;
DDS 0.137 s / 7.747 s / 309,048 KiB.
The totals are not equal-work comparisons when a DDS fails to open.

All 88 preview image trials passed. DDS passed 77 image trials, failed
the first RGBAHalf load (unknown format, wrong dimensions) and skipped
that input's ten warm trials. BC7 Non-Color was the only sample with
a lower DDS median, on a single 64×64 file. The result is not a
production shader check or a multi-size performance qualification. Keep
the archive separate and the PNG/EXR defaults unchanged.
