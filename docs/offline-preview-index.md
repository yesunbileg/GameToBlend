# Offline PREVIEW batches

Use the ordinary Blender route for small, source-backed batches. It is separate
from the library publisher. It does not certify READY, claim game parity,
or replace the existing output files.

1. Select exact native owner and renderer IDs and an already reviewed material
   profile. Export the source packet, then use the existing Blender exporter and
   its source-geometry, material and independent CPU color checks. A rig needs
   an exact source playthrough and editable Action/slot witness; a map needs
   exact placement, hierarchy, loop UV and slot receipts. Unsupported or
   unfinished items do not belong in a batch of successful outputs.
2. Place the new .blends and receipts in a new batch directory. For an object,
   include the exact case, native packet and CPU color receipt. Write a
   `gdatb.preview-batch.v1` JSON document with the existing `game_id` and
   `build_id`, an `observations` filename, and `rows`. Each row supplies
   `kind` (`object`, `actor`, `animated_prop` or `map`), exact `key`
   (variant ID, renderer ID or scene ID), `lane` (`static`, `material`,
   `rig`, `motion` or `scene`),
   `status: "PREVIEW"`, `asset`, `sha256`, `size_bytes`, `packed` (source
   texture ID to canonical encoded SHA-256), `source_receipt` and
   `source_receipt_sha256`. The object additionally supplies `mesh_id`,
   `packet_manifest`, `job`, `job_sha256`, `color` and `color_sha256`.
   An animated prop uses its renderer ID as `key` and includes `renderer_id`,
   `clip_id`, the bound `motion_packet`, `motion_witness` and `motion_scope`
   with their JSON report hashes. It is not counted as a static object or actor.
   A map supplies `placed`, `scene_total`, the original `placements`, and
   `previous_sha256` only when extending an existing map. A directly composed
   partial map also provides `scene_plan`, `scene_plan_sha256`, `scene_witness`
   and `scene_witness_sha256`: the path-free plan of its exact recorded source
   transforms and its geometry, material and playback observations. An
   extension also supplies `prior_scene_receipt` and
   `prior_scene_receipt_sha256` to bind inherited collection metadata. File names
   are relative to the batch. A batch has at most 32 rows.
3. Reopen and Append all assets in ordinary Blender. Run the following by
   itself or serialize it with other heavy local jobs. The command never
   saves a .blend file. Partial maps are checked against the bound source
   hierarchy, local/world transforms, stored winding, normals and UV channels,
   actual packed image roles and any existing embedded Action slots. This
   separate reader does not claim to replay Unity gameplay or recalculate the
   source motion; the source-backed per-take checks belong to the rig receipt.

   ```sh
   blender -b --factory-startup --disable-autoexec --threads 2 \
     --python-exit-code 1 --python adapters/blender/offline_preview_readback.py -- \
     batch/batch.json batch/observed.json
   ```

4. Bind the observed report using its verified `observations_sha256` in the
   batch document. Compile a new cumulative index alongside the read-only
   baseline and canonical decoded-texture census:

   ```sh
   python3 -m game_direct_api.offline_preview_index \
     --baseline baseline.json --baseline-sha256 "$BASELINE_SHA256" \
     --census textures.json --census-sha256 "$TEXTURE_CENSUS_SHA256" \
     --batch batch/batch.json --output next-index.json
   ```

   For an incremental update, add `--previous-index prior-index.json` and
   `--previous-sha256 "$PREVIOUS_INDEX_SHA256"`. Save the batch descriptor,
   artifact/source/Blender evidence and new index SHA separately. The previous
   index must have the same original baseline and texture census, and only the
   new batch is rechecked. The index is written atomically as a new file,
   retaining a 420 MiB free-space floor. It is a data-only manifest, not the
   asset store. Originals and superseded map files remain intact.

A map extension must retain the exact renderer, owner, mesh and ordered material
IDs of every existing placement, add at least one new placement, and keep the
same scene denominator. It replaces only the index's current view of that map,
not its previous file. The count of distinct current assets therefore differs
from the total number of verified file versions. Object-linked aliases are not
placed renderers. Packed texture IDs used by the indexed .blends are not the
whole decoded texture census.
