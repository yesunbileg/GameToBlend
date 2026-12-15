### Reuse one verified index for static packets

`game-direct-api static-worker SOURCE_ROOT PRIVATE_WORK` is an offline,
line-oriented API, not a second command or a game connection per candidate.
The caller creates one fresh, mode-0700, empty directory outside Source.
One process owns that directory and one verified Source index. Do not point
multiple processes at the same directory.

1. Wait for `{"status":"INDEX_READY","build":…,"verified_sources":…}` and
   match its build to the separately verified inventory.
2. Send one newline-terminated JSON object with only `owner_id` and
   `renderer_id` (64 lowercase hex characters each). Read its one flushed
   reply before sending another. Requests are limited to 8 KiB and 120,000
   rows in one process.
3. A `STATIC_INPUT` reply adds a zero-based `seq` to the existing native
   receipt. Read the packet in `PRIVATE_WORK/{seq:06}`, verify its manifest
   SHA and exact sidecar files, then run the existing Blender gates. Source
   `HOLD` has a reason and no job directory.
4. Output collisions, malformed framing, file writes, and a broken response
   stream are errors, not progress or READY. A complete private packet whose
   response could not be received is never published by the caller. Close
   stdin at a completed row for a clean stop. Remove only known private
   staging after the checked output or typed HOLD has been recorded.

The existing single-asset `static-packet` command has the same successful
receipt and source gates. The resident mode eliminates repeated indexing;
it neither broadens supported materials nor bypasses Blender reopens.
