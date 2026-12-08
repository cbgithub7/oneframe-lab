# 025: Tasks

Each task leaves `npm run check` and `npm run engine:check` green. Tick as they land.

- [x] 1. **Runtime and manifest.** `runtimes/sam2/` (on the torch family's pin and builds, wheels
  and a pinned source archive, nothing compiled) and `nodes/segment.sam2/` (`node.json`,
  `node.py`). Licences read at the pin; stop if they are not permissive. AC1, AC4.
- [x] 2. **Clicks in, masks out.** Grouping rule; refuse out-of-range clicks with the
  requirement 3 sentence (number, position, size, and the next step) and other-photo clicks
  with the other-photo sentence, never the click-outside wording; both before `load`, other
  clicks intact; no clicks is an empty collection with the hint; empty (0) and tiny (fewer
  than 32 marked pixels) masks use the stated sentences, held by
  `test_an_empty_or_tiny_mask_says_so` (0, 31 and 32 pixel fixtures). AC2, AC3, AC5 (fixture).
- [x] 3. **Download offer and space.** The card shows "needs download" with sizes; a download is
  refused when free space is faked short, naming needed size, free space and the drive, and
  what to do next (requirement 8's pattern), and writes no bytes (`files.free_bytes`, shared
  with 028). User-facing strings say click, object and mask. AC1, AC7 (space).
- [x] 4. **`run_on_cpu.py`** feeds a `Clicks` source by port types; the 512 px sidecar; the
  hard-coding test still passes. AC7 (tool).
- [x] 5. **CI `models (cpu)`** and `collected.txt`. AC5 (real weights), AC6.
- [x] 6. **Docs and the end.** nodes.md, the handoff; the full checks; `/code-review`. AC8 waits
  on a local session after a free-space check on the target drive. The handoff names step 4 in
  progress (PR #95) and lists 025 AC8 under Waiting on a local session.
