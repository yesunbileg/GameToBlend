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

### Optional offline census phase

Append '--census' to 'static-worker SOURCE_ROOT PRIVATE_WORK' to reuse one
verified native index for both metadata and export. Wait for CENSUS_READY
with the pinned build and verified_sources. Send newline-delimited JSON:

    {"endpoint":"/v1/status","query":""}
    {"endpoint":"/v1/scenes","query":""}
    {"endpoint":"/v1/instances","query":"offset=0&limit=32"}
    {"endpoint":"/v1/assets","query":"offset=0&limit=200"}
    {"finish":true}

Read one flushed reply before the next request. Page replies carry code
and data matching the local GET metadata shapes. A 400 or 422 response
has null data; retry a failed page with smaller ranges. Replies are capped
at 32 MiB, requests at 8 KiB, query at 2,048 bytes; the phase permits 200,000
requests including finish. No network or live event provider is used.
Finish returns the ordinary INDEX_READY message. The original job protocol
then starts at seq=0 on the same process, with no second index load.
