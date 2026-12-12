# GameToBlend Creator Library handoff

## What is complete

The Creator Library branch has been retested from `6a991a1`. This follow-up fixes a false HOLD that affected static previews with distant, nonuniformly scaled parents. The validator now checks the mesh's authored local basis and parent inverse rather than reconstructing its local transform from evaluated world matrices. It still requires identity and does not relax tolerances. A regression test covers the case.

- **Blender 5.3.1:** 823 tests and 10 subtests passed in the isolated cloud QA copy, including 126 focused tests. The unmodified branch passed 822 tests and 10 subtests in that same setup before the fix.
- **Runner limitation:** the stock runner cannot create its isolated network namespace on this cloud host (`NETLINK_ROUTE` permission denied). The passing QA used a read-only source mount and a socket-denying sandbox in a separate copy. No isolation changes are included in this commit.
- **Packaging:** Ruff, wheel/sdist build, and a clean wheel install with CLI smoke passed.
- **Source reindex:** 5,011 original roots, 4,220 SOURCE_PASS, 791 HOLD, and zero extraction errors. An additional 366 static drafts passed source checks; that is not Blender certification.
- **Real-source smoke:** two cellar alternates, `GenericTerrain_A_HouseWithCellar` and `GenericTerrain_B_RocksAndCellar`, now reach PREVIEW. Both passed scripts-off Blender 5.3.1 reopen and fresh Collection Append. The original prefab dispositions remain unchanged.

## How to resume

Use Linux x86-64, Python 3.12, uv, bubblewrap, and Blender 5.3.1 (build `6dba84d904e6`). Keep the supplied Unity source and all derived samples private. No source files or Blender assets are included in this follow-up.

```bash
git fetch origin
git switch cloud/creator-library-20261212
git pull --ff-only
./bin/setup
export GAMETOBLEND_BLENDER=/absolute/path/to/blender
./bin/gametoblend tools
.venv/bin/python -m pytest -q tests/test_static_preview.py \
  tests/test_texture_precision.py tests/test_native_payload_integrity.py \
  tests/test_source_graph_relative_paths.py tests/test_verified_reuse.py
.venv/bin/ruff check gametoblend tests
git diff --check
.venv/bin/python -m pytest -q
```

## What is still open

1. Validate the 366 static drafts in bounded batches with scripts-off reopen and clean Append. Verify source IDs and packed textures; retain separately reported omissions and original HOLD entries.
2. Investigate excluded mixed bundles and empty textures. Check mixed renderers, shadow planes, animation, lighting, VFX and vertex colors. Don't invent missing bindings or convert PREVIEW to READY on the strength of a source index.
3. Check Unity references for runtime shaders, reflections, blinking and wind before claiming parity. Recheck cold/warm speed and source-change cache invalidation separately.

The [previous handoff and historical logs](https://github.com/yesunbileg/GameToBlend/blob/6a991a18aacfb879fe8db728cf59cd864970f47f/HANDOFF.md) remain in Git history.
