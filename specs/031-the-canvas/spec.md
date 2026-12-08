# 031: The canvas

Status: draft
Owner approval: awaiting (drafting approved by Cody 2026-12-08)

The first spec of handoff step 7, the editor, grown from [017](../017-first-page/spec.md)'s
page. 017 drew each node as a card in a column and said "the canvas is step 7's, and the cards
are what it will draw"; this one draws those cards on a canvas. It lands after
[029](../029-test-hardening/spec.md) (the owner, 2026-12-08), on [015](../015-graphs/spec.md)'s
graph format and `graph.fits`, [028](../028-first-run-and-error-polish/spec.md)'s 800×600
layout and [026](../026-clicks-and-masks-page/spec.md)'s `?` shortcut list.

## Problem

A graph is drawn as a column of cards, so a person cannot see its shape: what feeds an input is
a line of text, and wiring means pressing "Connect…" and choosing from a list. A person cannot
arrange the cards or drag a wire between two ports, and a refused connection shows a raw word
such as `mismatch`.

## Requirements

1. **Cards stay.** A card is one element kept by its step, updated in place by a setting, a
   wiring change or a run event, and rebuilt only when its node or manifest changes, so typing
   in a card is never interrupted (today `render()` replaces every card on every edit). The
   wires are one SVG layer, redrawn on its own.
2. **Cards on a canvas**, each today's card at a place. A node with no saved place is placed
   automatically: in columns by how many steps lie between it and a source, left to right, in
   graph order down each column; a graph with no wires is one column, as today. Placing writes
   nothing: a graph opened and saved with no move has no `page.at`. A place that is not two
   finite numbers, or is absurdly far, counts as none, never an error; a fraction such as
   `[1.5, 2]` is drawn as it is and rounded at the next save.
3. **Move by dragging** a card's title bar; the controls in it stay usable. The place is saved
   in the node's existing `page` field as `at: [x, y]`, whole canvas units that do not change
   with zoom or display scaling. The card follows the pointer by a CSS transform; the graph is
   edited once, on release, as one undo step. The first move writes a place for every card, so
   the layout stays put when cards are added; a new card on a placed graph lands on a free spot
   near the card it was wired to. Every other `page` field is kept. The engine keeps `page` and
   never reads it, so a place reaches no plan, cache key or run (checked, in Design).
4. **Pan and zoom.** The canvas scrolls (bars, wheel, dragging empty space). One scale on the
   canvas layer zooms it from 25 % to 200 % by Ctrl+wheel, buttons and the keys `=`, `+`, `-`,
   `0` and the numpad's, with a readout, `100%` and `Show everything`; pointer places are
   divided by the zoom. Zoom and scroll belong to the view, never saved.
5. **The canvas grows with the layout.** Its area is the cards' bounding box plus at least one
   card's width and height of room on every side, so a card can always be dragged past the
   outermost one, none is cut off, and `Show everything` brings every card into view.
6. **Wire by dragging**, from an output's handle to an input's, or the reverse. The rule is the
   engine's `graph.fits`, asked once when the drag starts; the page adds none and calls
   `connect` only for a drop `fits` allowed. While dragging, handles that fit are marked in
   words and the others give their reason on hover and focus. A refused drop makes no wire and
   says why in the bar until the person acts (`aria-live`), in words from type and card names,
   never the engine's raw text, with what to do next. A drop before the answer arrives makes no
   wire, now or later. Escape, or a drop on empty canvas, cancels. `fits` now answers a card's
   own ports, which it left out: `cycle`, or `taken` for an own input already fed; the page
   checks "same card" before mapping a reason. "Connect…" and "Disconnect" stay with the same
   words; "Connect…" hides the card's own ports and still lists every other `no`.
7. **Keyboard and undo.** Every pointer action has a keyboard one (WCAG 2.2, 2.5.7). A focused
   card moves with the arrows (10 units, Shift 50) and is removed with Delete; Tab visits cards
   in graph order; a card moved out of view is scrolled back. Wiring is "Connect…", a button on
   every port. A focused empty canvas pans with the arrows and zooms with requirement 4's keys.
   Ctrl+Z undoes the last edit to the graph (a move, add, wire, disconnect, removal or
   setting), Ctrl+Y or Ctrl+Shift+Z redoes (Ctrl, not Cmd); opening a graph or New clears the
   stack. Arrows, Delete and the zoom keys do nothing in a text, number or select field, which
   keep their own undo. Every page key lives in one table, `app/renderer/keys.js` (keys,
   action, label in 026's `?` list), read by one `keydown` handler; the `?` list is built from
   it, so no spec adds a second handler, and whichever of 026 and 031 lands first creates it.
   Focus stays on the card, with focus rings, aria-labels, `aria-live` for each action and
   `prefers-reduced-motion`.
8. **A usable window.** At 800×600 and at Windows display scaling of 125 % and 150 %, no page
   control is hidden by horizontal overflow, the toolbar and bar stay in view, the canvas is
   big enough to work in, every card is reachable, and no focus ring is clipped.
9. **No new dependency.** Plain DOM and SVG: no node-editor library, nothing added to
   `package.json`, and the page's content-security policy unchanged.

## Acceptance criteria

- [ ] AC1: `test_cards_without_a_place_are_put_in_columns` (`tests/app/canvas.test.js`): a graph
  with no `page.at` gets one column per depth, left to right, without overlap, in graph order,
  the same every time; a graph with no wires is one column; a card with a saved place keeps it
  and the others do not move; `[1.5, 2]` is drawn at 1.5, 2; `"a"`, `[1]`, `[NaN, 0]` and
  `[1e308, 0]` count as none; a graph opened, placed and saved with no move equals the file's,
  with no `page.at` (`first-light` byte for byte).
- [ ] AC2: `test_a_move_writes_every_place_and_nothing_else` (`tests/app/canvas.test.js`) and
  `test_places_do_not_change_a_plan` (`engine/tests/test_graph.py`): the first move writes whole
  numbers (`[1.5, 2]` as `[2, 2]`) on every card and changes nothing else (the graph's `page`,
  params, edges, the nodes' other `page` fields), through `forEngine` and a save and open; the
  place saved is the same at device scale 1 and 1.5; a graph with every node placed plans,
  orders and caches exactly as the same graph with none.
- [ ] AC3: "a card stays the same element" (`tests/e2e/canvas.test.js`, CI): with a handle on a
  card and the caret in one of its inputs, a card is moved, a setting is edited and a run event
  arrives; the card is the same element each time and the caret has not moved; a drag writes
  one undo step, on release, none during it.
- [ ] AC4: `test_the_canvas_maths_holds_at_every_zoom_and_scale` (`tests/app/canvas.test.js`) and
  "cards drag, pan and zoom, and a place is kept" (`tests/e2e/canvas.test.js`, CI): from the
  pointer's place, scroll, zoom (25 %, 100 %, 200 %) and pixel ratio (1, 1.25, 1.5, 2) to
  canvas units and back gives the same unit; the area is the bounding box plus one card's room
  on every side, also after a card moves past the edge, and `Show everything` holds every card;
  a card dragged with the pointer ends where dropped, also with a run going, Stop still works,
  and the place is the same after a restart; one zoom step past each end shows `25%` and
  `200%`; `=` and the numpad `+` zoom in.
- [ ] AC5: "a wire is made, or refused with what to do" (`tests/e2e/canvas.test.js`, CI, a node
  test of the drop handler, and `engine/tests/test_graph.py`): a drag to an input that fits
  makes the edge, in the saved graph. Four drags, each from an output and from an input, are
  refused with no edge, the bar saying (`{S}` the card that gives, `{D}` the one that takes):
  type: `That doesn't fit: {X} can't go into {Y}. Pick an input that takes {X}.` (from an
  input: `Pick an output that gives {Y}.`), X and Y type names without facets
  loop: `That would make a loop: {D} already feeds {S}, directly or through other cards. Pick a
  card that doesn't feed {S}.`
  fed: `{D}'s {input} is already fed by {C}. Press Disconnect on it, then wire this one.`, and
  the edges are deep-equal after the drop
  own: `A card can't feed itself. Pick a port on another card.`
  No text shows `mismatch`, `taken`, `cycle`, a facet or a type id. Escape, or a drop on empty
  canvas, says `No wire made. Drop it on a marked port.` A drop before `fits` answers makes no
  wire, now or later, and says `Still checking what fits. Try the drop again in a moment.`
  Engine tests: `fits(g, 's.rel')` lists `s` as `no`/`cycle`, `taken` for a fed input; `plan()`
  refuses the same self-edge with a cycle problem. "Connect…" uses the same words and lists no
  own port.
- [ ] AC6: "the same edits can be made from the keyboard, and undone" (`tests/e2e/canvas.test.js`,
  CI, and node tests of the undo stack): arrows move a focused card 10 units, Shift 50; Delete
  removes it and says `Removed {card}. Ctrl+Z brings it back.`; Tab visits cards in graph order;
  a move out of view scrolls the card in; "Connect…" makes the edge a drag makes; arrows, `+`,
  `-`, `0` and numpad `0` on the canvas pan and zoom; Ctrl+Y and Ctrl+Shift+Z redo. Node tests:
  redo after a new edit does nothing; removing a wired card and undoing restores its edges and
  panes; undo removes an added card; opening a graph or New clears the stack. Ctrl+Z, Delete,
  the arrows and the zoom keys do nothing in a text, number or select field.
- [ ] AC7: "the canvas works at 800×600 with scaling" (`tests/e2e/canvas.test.js`, CI):
  `setContentSize(800, 600)` with `--force-device-scale-factor` at 1.25 and at 1.5: the page's
  `scrollWidth` is at most its `clientWidth`; Save, Run, Stop, the zoom buttons and the bar are
  visible and not overlapped; the canvas is at least 400×300 CSS pixels; no control box or focus
  ring is clipped by the canvas edge; every card of a four-card graph is reachable by scrolling
  or `Show everything`; a drag, a wire and a refusal still work.
- [ ] AC8: a Windows report (named machine, a display at 125 % or 150 %), under
  `specs/031-the-canvas/reports/`: from the README, the app started and `first-light` opened;
  cards dragged, one wire made and one refused, a card removed and brought back, Save and a
  restart with the places kept, and the window at 800×600; wires, text and focus rings sharp,
  and any pointer drift, noted.

## Design

`app/renderer/canvas.js` (new; plain functions, as `graph-model.js`) holds the placement, units
and maths with no DOM. `graph-model.js` gains `moveCard`, `placeAll` and an undo stack of whole
graphs (each edit already returns a new one); `graph-model.connect` is unchanged and replaces a
fed input, so only an allowed drop reaches it. `main.js` keeps cards by step, each placed
through `element.style` (the page's `style-src 'self'` forbids style attributes, which `h()`
would set), under one SVG layer of wires whose ends are read from the port handles, so a card
that grows keeps its wires. Wires use `vector-effect: non-scaling-stroke`; pointer events with
capture serve mouse, pen and touch, with `touch-action: none` on the title bar only. `graph.fits`
is asked as 017 asks it; its answers are worded in `run-view.js` beside `REFUSALS`.

Checked in the code, and true: `GraphNode.page` (`engine/src/oneframe/graph.py`, "kept as they
are, never read") is an object or absent; `from_json` and `to_json` return it exactly
(`test_page_fields_survive_a_round_trip` uses `"at": [120.5, -40]`); nothing else in
`engine/src` reads it; `openGraph` spreads each node's row and `forEngine` passes it. So places
need no engine change. The validation lives in the engine (`connect`, `fits`), not the app. The
one engine change is a line in `fits`: the filter `other_key != key` leaves out a card's own
ports; `reaches()` puts a node in its own upstream and downstream, so without it they answer
`no`/`cycle` by the existing rule, or `taken` when fed (checked first). No new reason, no
protocol change; the existing fits-against-`plan()` test still agrees.

Risks: a drag held across a run's events (AC3); `graph.fits` waiting in the engine's request
queue; a card taller than the window; Windows scaling drifting the pointer (AC4, AC8).

## Tests

- Added: the tests the criteria name; `tests/app/canvas.test.js` and `tests/e2e/canvas.test.js`
  (new files); a fixture graph on the existing fixture nodes with a type mismatch, a loop, a
  fed input and a card's own port.
- Removed: none
- Renamed: none

## Verification

AC1, AC2 and the node and engine tests of AC4 to AC6 in `npm run check` and `npm run
engine:check`; the e2e parts of AC3 to AC7 in `npm run e2e` (CI on Windows and Ubuntu; locally
`xvfb-run -a npm run e2e`); AC8 a local session with `/local-session`, report under
`specs/031-the-canvas/reports/`.

## Decisions taken

- The place is `page.at: [x, y]` in whole canvas units: the engine's own test names the field,
  and units that ignore zoom and scaling cannot drift. A fraction read from a file is drawn as
  it is and rounded at the next save (QA, 2026-12-08).
- Only the title bar drags: the settings inside stay usable and touch can still scroll.
- The first move writes every place; before it nothing is written, so an untouched graph and
  the shipped files do not change.
- Undo is every edit to the graph, settings included, so undoing a move never reverts a later
  setting unseen; Delete asks nothing, and its announcement says how to get the card back.
- Keyboard wiring is the "Connect…" list, which already lists what fits and lets the person add
  a node that fits (017); it hides own-card refusals, which teach nothing (UX Reviewer).
- A refused drop never replaces a fed input, as `graph.fits` says (`taken`). The UX Reviewer
  agrees with all three open questions, and with undo, `Show everything` and the title bar.
- One key table and one handler for every page shortcut (Tech Lead, 2026-12-08).

## Out of scope

- The Spark splat viewer and its import map: a later spec of step 7.
- Wiring aids layers 2 and 3 (`docs/roadmap.md`): wiring a new node's input that exactly one
  output fits, and a goal search ("a photo to a splat"): later specs. Layer 1, "what fits
  here", is 015's, and the canvas only uses it.
- A node-editor library, a minimap, folding a card to its title, auto-arranging a graph, box
  select, copy and paste, and a run's state drawn on a wire.

## Open questions

1. **Zoom range.** Recommended 25 % to 200 %: 25 % shows the shape of a graph of twenty cards
   (text is not read there) and 200 % helps a low-vision person. The alternative, 50 % to
   200 %, keeps text readable but cannot show a big graph at once.
2. **Do the shipped graphs carry places?** A saved graph keeps its places. Recommended: no;
   `first-light` and `objects-from-clicks` stay auto-placed, and a place appears only once a
   person moves a card. The alternative is a hand-set place for each starter.
3. **Dropping a wire on an input that is already fed.** Recommended: refuse, with the AC5
   words, as `graph.fits` does, so no drag loses a wire unseen. The alternative is that the drop
   replaces the old wire, which is quicker and common.
