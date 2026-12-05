# 026: Clicks on the photo, masks on the photo

Status: draft
Owner approval: 2026-12-05, with 025 to 027 as one decision (first draft); this revision
folds the UX Reviewer's wording and the QA Lead's 11:52 ET budget confirmation, and awaits
re-approval

The second of two specs for handoff step 4's first half; it needs
[025](../025-segment-from-clicks/spec.md) for a node that takes clicks and makes masks, and
builds on 017 (the page), 020 (the `Clicks` shape) and 021 (a pane shows one item of a
collection at a time).

## Problem

`source.clicks` is a JSON text box (020), so a person must type pixel coordinates to use a
segmenter, and the page has no viewer for `Mask`, so a result of 025 shows as nothing. The
editor's promise, "a person builds a graph and compares what it makes", does not yet reach
segmentation.

## Requirements

1. **A viewer for `Mask` and `Mask*`**: the mask drawn over the photo it is aligned to, by
   outline plus tint (never colour alone), with contrast on light and dark photos and a dash
   option, an opacity control, one item at a time in 021's pane. The item's score, when it has
   one, lives under Advanced, labelled "Confidence".
2. **Place, select, move, delete and toggle clicks on the photo**: a click adds a point in the
   current mode (positive or negative), a drag a box. Mode is set by a visible control and by
   the N key (N does not fire inside a text field). There is no modifier-click: Shift nudges
   10 px and Ctrl is shortcuts. Clicks save with the graph and reload exactly. Ctrl+Z and
   Ctrl+Y undo and redo per click and box; Clear all is undoable.
3. **Pixels are the photo's, not the screen's**: placement is exact at fit, 100% and 800%, on
   high-DPI displays and after a resize, with an (x, y) and zoom readout and constant-size
   markers. A click in the letterbox is ignored, with
   `That click was in the margin around the photo, so it was ignored. Click on the photo.`
   The hint stays on screen until the person acts.
4. **Keyboard and pointer parity**: arrow keys nudge 1 px, Shift 10 px; Enter places;
   Delete and Backspace remove the selected click; N (or the visible mode control) toggles
   positive/negative. Focus rings, aria-labels, `aria-live` announcements of clicks, the mask
   count, letterbox ignores and run failures, and `prefers-reduced-motion`. A "?" shortcut
   list uses Ctrl, not Cmd, with no clashes with text fields (`?` in a field types `?` and
   does not open the list).
5. **Which photo**: the Image the Clicks consumer takes, found from the graph by port types,
   never by node name. When none is wired, the control says
   `No photo is connected to these clicks. Connect a Photo, then try again.`
6. **Empty and error states**, in plain words: "Pick a photo to start" with a button; "Click
   the object you want"; "Run to see masks"; progress plus Stop during a run. Failures shown
   in the viewer with a next-step button, and they stay on screen until the person acts.
   An oversized photo: `{filename} is larger than the {N} limit. Pick a smaller photo.`
   An unreadable photo: `Couldn't open {filename}. Pick a different file.`
7. **A shipped starting graph** `graphs/objects-from-clicks.json`: the photo slot highlighted,
   Run disabled with the hint `Pick a photo in the highlighted slot, then press Run.`, a
   one-line description, and the needed installs and downloads with sizes. Editing clicks and
   pressing Run re-runs only the segmenter (existing cache behaviour).
8. **Budgets and a compact window.** Input is answered within 100 ms (the page rule in
   `AGENTS.md`). That 100 ms budget is an opt-in performance check on a real card, not a
   hard timing check in required CI, which keeps only a loose upper bound of about 500 ms
   to catch a gross regression (QA, 2026-12-05 11:52 ET). A mask over a photo larger than
   2048 on one side is drawn from a downsized display texture of at most 4,194,304 pixels
   (`MASK_BUDGET`, 2048×2048), at most 16 MB of RGBA in the pane; clicks and the (x, y)
   readout stay in the full-size photo's pixels, and the downscaling never reaches the mask
   sent to the engine. At 800×600 the editor, mask viewer, (x, y)/zoom readout, empty
   states, `?` list and Run/hint stay usable; no primary control is clipped or hidden by
   horizontal overflow.

## Acceptance criteria

- [ ] AC1: "a click maps to the photo's pixels at fit, 100% and 800%" (`tests/app/page.test.js`):
  display coordinates, zoom, pan, letterbox and device pixel ratio in; the photo's pixel out;
  a letterbox click is ignored with `That click was in the margin around the photo, so it was
  ignored. Click on the photo.`, and that hint stays until the person acts; markers stay
  constant-size; an (x, y) and zoom readout is shown; cases include high-DPI and a window
  resize, and a photo larger than the viewer. On a fixture photo larger than 2048 on one
  side (4032×3024), the mask is shown downscaled, clicks and the (x, y) readout stay in
  the full-size photo's pixels, and the downscaling never reaches the mask sent to the
  engine. Required CI may assert input is answered within about 500 ms, not 100 ms.
- [ ] AC2: "placing, selecting, moving, deleting and toggling clicks writes a valid `Clicks`
  param" (`tests/e2e/first-page.test.js`, CI): after pointer actions the saved graph's param
  passes the `Clicks` shape with the photo's width and height, and reloads exactly; Ctrl+Z and
  Ctrl+Y undo and redo a click and a box; Clear all is undoable.
- [ ] AC3: "the same clicks can be placed from the keyboard" (`tests/e2e/first-page.test.js`):
  arrows nudge 1 px, Shift 10 px, Enter places, Delete and Backspace remove the selected
  click, and N (or the visible mode control) toggles positive/negative, matching AC2's param;
  N and `?` do not fire inside a text field (`?` in a field types `?` and does not open the
  list); every control found by role and name, with focus rings, aria-labels, `aria-live` for
  clicks, the mask count, letterbox ignores and run failures, and `prefers-reduced-motion`;
  "?" lists shortcuts under Ctrl, with no clashes with text fields.
- [ ] AC4: "a mask collection shows one item at a time over its photo" (`tests/e2e/first-page.test.js`,
  with a test node that makes masks): three items, next/previous by keyboard, overlay with
  outline plus tint (never colour alone), contrast on a light and a dark photo, a dash option,
  and opacity changing the tint's alpha. Confidence, when present, is under Advanced, not on
  the main chrome.
- [ ] AC5: `test_the_clicks_photo_is_found_by_port_types` (`tests/app/page.test.js`): in a graph
  with two photos, the control targets the one wired to the Clicks consumer; with none wired
  it says `No photo is connected to these clicks. Connect a Photo, then try again.`, and no
  node name is mentioned in the code (the hard-coding test still passes).
- [ ] AC6: "changing clicks re-runs only the segmenter" (`test_scheduler.py` or e2e): after a
  run, changed clicks run the segmenter once and answer the photo and other steps `node.cached`.
- [ ] AC7: `test_the_starter_graph_and_empty_states` (graph tests plus e2e, covering
  `objects-from-clicks.json`): it loads and `graph.fits` accepts every edge; the photo slot is
  highlighted, Run is disabled with `Pick a photo in the highlighted slot, then press Run.`,
  a one-line description is shown, and needed installs and downloads are listed with sizes;
  the empty and error strings in requirement 6 appear in the matching states, and failures
  stay on screen until the person acts. At 800×600 the editor, mask viewer, (x, y)/zoom
  readout, empty states, `?` list and Run/hint stay usable; no primary control is clipped or
  hidden by horizontal overflow.
- [ ] AC8: a Windows report (named machine): from the README, install, start, and one error
  path (an unreadable or oversized photo, with the wording in requirement 6); then the shipped
  graph opened, one box placed, Run, the mask drawn, with 025's weights downloaded from the
  page's offer. The same local session runs the opt-in 100 ms input check on the real card
  and records that the display texture was at most 4,194,304 pixels and 16 MB of RGBA
  (`MASK_BUDGET`). Required CI does not make 100 ms a hard timing check. Written under
  `specs/026-clicks-and-masks-page/reports/`.

## Design

`app/renderer/` gains `viewers/mask.js` (by port type, as `depth.js`) and `clicks-editor.js`;
the coordinate mapping is a pure function in `graph-model.js` so AC1 is a node test. Masks are
read by key through `oneframe-value://`; nothing holds a path. A downsized texture is used for
display only; the stored mask is untouched. `MASK_BUDGET` is kept in code beside 017's
`POINT_BUDGET`. No engine or contract change, so no new `protocol.json` method. Copy is plain
and friendly; titles first, technical names on hover or Advanced, as 028.
Risks: pointer maths on high-DPI Windows scaling (AC1 covers ratios, including 4032×3024);
e2e flake on drag (synthetic events with deadlines that name what they wait for, spec 014);
a hard 100 ms check in required CI would flake on shared runners (the 100 ms budget is
opt-in on a real card; CI uses about 500 ms).

## Tests

- Added: the tests named above, a 4032×3024 fixture photo, and a masks-making test node and
  graph in `tests/app/fixtures/`.
- Removed: none
- Renamed: none

## Verification

AC1 and AC5 in `npm run check` (AC1 includes the 4032×3024 downscale test and the ~500 ms
CI bound). AC2 to AC4 and AC7 in `npm run e2e` (CI on Windows and Ubuntu; locally
`xvfb-run -a npm run e2e`); AC6 in the engine tests; AC8 a local session with
`/local-session`, including the opt-in 100 ms check on the real card, report under
`specs/026-clicks-and-masks-page/reports/`.

## Decisions taken

- A box and points are placed on one photo at a time: matches 025's rule that clicks carry one
  photo's size.
- Negative mode by the visible toggle and the N key, not a modifier-click: Shift already nudges
  10 px and Ctrl is shortcuts; N does not fire inside a text field.
- The item's score is shown under Advanced as "Confidence", not on the main chrome.
- Masks are shown as overlay only; a side-by-side "cut-out" view is later.
- `MASK_BUDGET` is 4,194,304 pixels (2048×2048, 16 MB RGBA), confirmed by the QA Lead
  (2026-12-05 11:52 ET): a 4032×3024 test holds the display cap, full-size click and
  readout pixels, and that downscaling never reaches the engine; the 100 ms input budget
  is an opt-in check on a real card; required CI uses a loose bound of about 500 ms.

## Out of scope

- Editing a mask by hand (brush/eraser), tracking across several photos, and a mesh viewer (M2).
- Changing the `Clicks` contract: 020 holds it.
- First-run polish and the default permissive graph (MoGe): spec 028.

## Open questions (answered by the owner, 2026-12-05)

1. **Public-facing wording.** Plain, short labels, as the page's, saying click, object and
   mask. Answered: as recommended, and as 025 and 028.
