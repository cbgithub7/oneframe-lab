# 025: Segment from clicks: SAM 2.1

Status: in progress ([PR #95](https://github.com/cbgithub7/oneframe-lab/pull/95))
Owner approval: 2026-12-05, with 025 to 027 as one decision (first draft); re-approved by Cody 2026-12-08 as revised (folds the UX Reviewer's 2026-12-05 wording and criteria)
AC2's "the graph's failure kind" now names it, kind node (architecture.md's table), and the off-photo click and box sentences drop "or use a larger photo"; both are clarifications, no new approval (Product Lead, 2026-12-08).

The first of two specs for handoff step 4's first half (segmentation);
[026](../026-clicks-and-masks-page/spec.md) puts it on the page. It gives the first consumer to
what 020 and 021 built: `source.clicks`, `Clicks`, `Mask*` and "for each". It needs none of 023
or 024 (it is fitted by `bench:fit` as the MoGe nodes were). [028](../028-first-run-and-error-polish/spec.md)
is approved to run alongside it.

## Problem

Generate's "segmented objects placed in a scene" has no first step: the project has depth nodes
only. A person cannot say "this object" and get a mask, so nothing downstream can be built, and
the collections work of 021 has no real model behind it. SAM 2.1 is the standard click-and-box
segmenter and runs on the GTX 1070 and on the processor.

## Requirements

1. **A node `segment.sam2` takes a photo and clicks and gives one mask per object**: inputs
   `image: Image` and `clicks: Clicks`; output `masks: Mask[kind=binary, marks=object]*`, in an
   order the clicks fix, each at the photo's size, `trust: predicted`, with the model's score in
   the item's meta (026 shows it under Advanced as "Confidence").
2. **What makes an object** (decision taken): each box is one object, the points inside it refine
   it; the points outside every box together make one more object, if there are any. Positive
   points add, negative points remove.
3. **A click outside the photo, or clicks made on another photo, are refused before any weights
   load.** An out-of-range click names the click number, its position and the photo size, and
   says what to do next: `Click 2 is at (5200, 40); the photo is 4000×3000. Move that click onto
   the photo.` Clicks whose width and height do not match the photo use a
   different sentence: `These clicks were made for a 4000×3000 photo, but this photo is
   1920×1080. Place the clicks on this photo.` The other clicks stay intact. (`Clicks` carries
   `width` and `height`.)
4. **No clicks gives an empty collection**, done, with nothing run on the card, and the hint
   "No clicks yet, so nothing was segmented. Click the object on the photo."
5. **An empty mask, or a tiny one (fewer than 32 marked pixels), says so** and suggests a next
   step. Empty: `The mask for this object is empty. Try another spot, or a negative click to cut
   something out.` Tiny: the same sentence with `only a few pixels` in place of `empty`. Held by
   a fixture unit test, not only the real-weights CPU job. 32 marked pixels is not tiny.
6. **A new runtime family `sam2`**, on `runtimes/torch`'s torch pin and builds, from wheels and a
   sha256-pinned source archive only: the install compiles nothing, on Windows and Ubuntu. SAM 2's
   optional compiled kernel is not built (verify it is optional in the pinned commit).
7. **Checkpoints pinned by `models:pin`** for sizes chosen by a `size` param (`files_by`); the
   default is `small`. Memory model fitted on a real card by spec 005's rule. Weights are never
   bundled. The card shows "needs download" with sizes before Run.
8. **Before any of this node's weights download**, free space on the target drive is checked
   (the same check as 028, through `files.free_bytes`). If it will not fit, the download is
   refused with a plain message that states the needed size, the free space and the drive, and
   what to do next, for example `This download needs 1.3 GB, but the drive has only 400 MB free
   (D:\OneFrame). Free some space, or choose another folder, then try again.`, and never starts.
   The figures and path are a pattern; the message uses the real needed size, free space and
   drive. Tests fake the free-space figure.
9. **CI's `models (cpu)` runs it**: `run_on_cpu.py` learns to feed a node that needs clicks, found
   by port type through a `Clicks` source, still naming no node or runtime (spec 013).
10. **Licences:** the pinned revision is used only if its code and weights licences are
    permissive; if they are not, the work stops and asks the owner. Licences are shown, never used
    to block a run. User-facing strings say click, object and mask, never logits, prompts or tokens.

## Acceptance criteria

- [ ] AC1: `test_the_segmenter_declares_clicks_in_and_masks_out` (`test_model_nodes.py`): the
  manifest loads; `graph.fits` offers `source.clicks.clicks` to `segment.sam2.clicks` and
  `source.image.image` to `segment.sam2.image`; its `masks` output is a `Mask*` collection; the
  card's offer shows "needs download" with the pin sizes; user-facing strings in the node say
  click, object and mask, and never logits, prompts or tokens.
- [ ] AC2: `test_clicks_outside_the_photo_are_refused_before_loading` (`test_model_nodes.py`): a
  click past the photo's edge ends the step in kind `node`, with
  `Click 2 is at (5200, 40); the photo is 4000×3000. Move that click onto the photo.` (click
  number, position and photo size as in the fixture); the other clicks stay intact; `load` is
  never called. A `Clicks` width/height unlike the photo's is refused
  with a different sentence, `These clicks were made for a 4000×3000 photo, but this photo is
  1920×1080. Place the clicks on this photo.` (sizes as in the fixture), and must not reuse the
  click-outside sentence.
- [ ] AC3: `test_no_clicks_gives_an_empty_collection` (`test_model_nodes.py`): a run with no points
  and no boxes ends `done` with zero items, no `node.fit`, and the hint in requirement 4.
- [ ] AC4: `test_a_runtime_for_sam2_plans_for_every_machine` (`test_runtime_plan.py`): planned for
  no card and for compute 6.1, 8.9 and 12.0 it picks a build each and lists no source that needs
  compiling; `npm run runtime:check -- --every-runtime` passes in CI.
- [ ] AC5: `test_an_empty_or_tiny_mask_says_so` (`test_model_nodes.py`): a fixture mask of 0
  marked pixels ends `done` with `The mask for this object is empty. Try another spot, or a
  negative click to cut something out.`; a fixture mask of 31 marked pixels uses the same
  sentence with `only a few pixels` in place of `empty`; 32 marked pixels is not tiny and does
  not use either sentence. Also, "a box on the 512 px photo's subject gives one mask"
  (`run_on_cpu.py`, CI `models (cpu)` on Windows and Ubuntu, real weights): one item, the photo's
  size, binary, covering at least 20 % of the box and at most 10 % of its pixels outside it (set
  from SAM 2.1 small's CPU run, 28 % covered).
- [ ] AC6: "two boxes and a stray point give three masks in order" (same job): three items, boxes
  first, in the order given.
- [ ] AC7: `test_a_sam2_download_is_refused_when_the_drive_is_short` (`test_model_runs.py` or the
  028 free-space test): with free space faked below the pin size, the download is refused with
  the needed size, the free space and the drive, and a next step, matching the pattern in
  requirement 8, and no bytes are written. Also
  `test_run_on_cpu_feeds_a_node_that_needs_clicks`: the tool wires a `Clicks` source by port types
  and still passes `test_no_engine_module_names_a_runtime_a_node_or_the_tests`.
- [ ] AC8: a `bench:fit` report from a real card, named in it (the owner's GTX 1070 or another),
  for every `size` on the 768, 1536 px and full photos: every run ends `done` and every card peak
  is at most its estimate; the figures fitted on the first two are checked on the full photo. The
  same Windows session installs, starts, and records the out-of-range click error path under
  `specs/025-segment-from-clicks/reports/`.

## Design

**Node** (`nodes/segment.sam2/`): `node.json`, `node.py:load/run`; `run` gets `ctx.items` for
nothing and emits with `ctx.output_item` (021). **Runtime** (`runtimes/sam2/`): `runtime.json`,
`pyproject.toml`, `uv.lock`, a stand-in for anything not installable, and a `ruff.toml` for its
Python, as `moge`. **Space:** reuse `files.free_bytes` (`files.py:177`) and the download's
existing `_check_space` (`transport.py:563`); do not start when the figure (faked in tests) is
short; the message names needed size, free space and the drive, and what to do next, not a raw
URL and not "the folder" alone. **Tool:** `run_on_cpu.py` builds each node's inputs from its
input port types: Image from the photo node, `Clicks` from `source.clicks` with a box set from a
sidecar next to the photo (`photo-512.box.json`, committed). **Docs:** nodes.md, handoff. The pin
step reads the licences and stops if they are not permissive.
Risks: SAM 2's video-oriented code pulls dependencies the image path does not need (the runtime
pins only what the image predictor imports); mask size on a 24 MP photo (the node works at the
model's input size and resizes masks back: the memory model's pixel term catches it).

## Tests

- Added: the tests named above, including `test_an_empty_or_tiny_mask_says_so` with 0, 31 and 32
  pixel fixtures; `test_two_boxes_and_a_stray_click_give_three_objects_in_order`;
  `test_the_coverage_bar_is_20_percent_covered_and_10_percent_outside`;
  `test_a_mask_of_the_wrong_size_is_refused`; `test_each_size_is_built_from_its_sam21_config`;
  `test_a_run_that_cannot_fit_is_a_memory_failure`;
  `test_when_empty_names_a_single_input_with_lists_and_every_output_is_a_collection`;
  `test_a_download_is_checked_against_the_drive_as_a_whole_before_any_file_starts`;
  `test_a_download_that_will_not_fit_says_what_it_needs_what_is_free_and_where`;
  `test_the_space_check_counts_only_what_a_download_would_write`;
  `test_with_no_reader_given_the_drive_itself_is_read_before_the_first_byte`; a
  `Clicks`-bearing fixture next to `photo-512.jpg`; and the collected list from
  `node scripts/test-guard.js --write`.
- Removed: none
- Renamed: none

## Verification

AC1 to AC4, AC5's fixture test, and AC7 are in `npm run engine:check`, in CI on Windows and
Ubuntu. AC5's real-weights check and AC6 are CI's `models (cpu)`. AC8 needs a card: a local
session (`/local-session`), outside Claude desktop's package, after a free-space check on the
target drive, `npm run bench:runtime -- sam2`, `npm run models:download -- segment.sam2 --all`,
then `npm run bench:fit -- --graph <graph> segment.sam2 --set size=<each>` for each photo graph;
the report is committed under `specs/025-segment-from-clicks/reports/`. A cloud session marks
AC8 "pending hardware".

## Decisions taken

- Boxes are objects, points refine, stray points make one extra object: the simplest rule that
  gives a person every case SAM supports without a second input port.
- Default size `small`: the middle of the range on a card of 8 GB; the fit moves it for others.
- Masks are binary only in this spec (a soft mask is a later facet value): the `Mask` type allows it.
- No video, no automatic "segment everything" mode: those are other nodes.
- The free-space check is the existing `files.free_bytes` path, shared with 028, not a second reader.
- Empty is 0 marked pixels; tiny is fewer than 32; 32 is not tiny: a threshold a fixture can hold.
- Product Lead, 2026-12-08: (1) "no node.fit" holds through a generic skip: the manifest's
  `when_empty` says an empty Clicks gives an empty output, and the scheduler skips fit, load and
  run without naming the node; no clicks wins over the download offer. (2) AC2 reads "ends the
  step in kind `node`". (3) The hint is checked at engine level, with no protocol change; the
  engine's message is the final wording. (4) The offer is checked at engine level with pinned
  sizes; the page's before-Run display is 028's. Here the post-Run `files` failure is the offer: it
  names the size and the amount and says whether the drive has room, and Download stays. (5) All
  four sizes are pinned; CI downloads and runs only `small`. (6) Status is "in progress (PR #N)"
  until AC8 lands.
- Points and boxes are numbered apart, each from 1. A click is a pixel (x = width is off the
  photo); a box corner is an edge and may lie on it. The first box that holds a click takes it.
- The empty step's record keeps the hint (`hint`, `empty`); `node.done` is unchanged.
- The space check covers a whole download job before its first file: all it has left to fetch,
  a partial counting what it lacks; exactly the free space fits. `files.space_short` words it, for
  028 too. Its `size_text` is a second size formatter beside `runs._mb` (one decimal of MB): the
  space sentence needs requirement 8's rounding and two figures that never read the same; moving
  the older messages onto it is 028's error polish.
- `iopath` is a stand-in (used only to read a pretrained trunk when training); antlr4 4.9.3, an
  sdist only, is a pinned source kept out of the lock: the install compiles nothing.
- `run_on_cpu.py`'s thresholds, from SAM 2.1 small's CPU run (28 % and 57 % covered, 0 % outside):
  20 % covered and 10 % outside, leaving room for another size.
- The off-photo click and box sentences end at "onto the photo": a larger photo is never the fix (UX Reviewer, 2026-12-08).
- If a click is off the photo and the weights aren't downloaded yet, the download offer comes first; the click sentence still appears on the first run after the download (Product Lead, 2026-12-08).

## Out of scope

- Placing clicks on the photo and showing masks: spec 026. Turning a mask into a mesh: M2's specs.
- SAM 2's video predictor, automatic mask generation, and any text-prompted segmenter.
- First-run polish, including the default graph using a permissive model (MoGe): spec 028.

## Open questions (answered by the owner, 2026-12-05)

1. **Licence and weights.** Add SAM 2.1 only if the code and weights licences at the pinned
   revision are permissive (expected Apache-2.0). If they are not, stop and ask. Licences are
   shown, never used to block a run. Weights are never bundled. Answered: as stated.
