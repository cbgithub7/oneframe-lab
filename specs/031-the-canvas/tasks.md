# 031: Tasks

Each task leaves `npm run check` and `npm run engine:check` green. Tick as they land.

- [ ] 1. **Cards stay.** Cards kept by step and updated in place by a setting, a wiring change or
  a run event, rebuilt only when their node or manifest changes; wires in one SVG layer redrawn
  on their own. The page looks as it does today. AC3 (the held element and caret).
- [ ] 2. **Places and the maths.** `app/renderer/canvas.js`: automatic columns, unreadable places
  as none, fractions drawn and rounded at save, pointer and scroll to canvas units and back at
  every zoom and pixel ratio, the area with one card's room on every side, `Show everything`.
  `graph-model.js`: `moveCard`, `placeAll`. No DOM. AC1, AC2 (app), AC4 (maths).
- [ ] 3. **Places never reach a run.** `test_places_do_not_change_a_plan` and the extended
  round-trip in `engine/tests/test_graph.py`; no engine code changes for places. AC2 (engine).
- [ ] 4. **The canvas drawn.** The scrolling area, cards placed through `element.style`, a drag
  by CSS transform with one edit on release, pan, one-scale zoom with its buttons, keys and
  readout, the place saved. No new dependency. AC3, AC4.
- [ ] 5. **Wires.** `graph.fits` asked at drag start; marked handles; the refusals' words in
  `run-view.js` for both drag directions, "same card" checked before the reason, `No wire
  made…` and `Still checking…`; "Connect…" uses them and hides own ports; `connect` only for an
  allowed drop. The engine's one-line change in `fits` with its tests; the fixture graph. AC5.
- [ ] 6. **Keys and undo.** `app/renderer/keys.js`, the one key table and one `keydown` handler
  (created here or by 026, whichever lands first; the other adds its entries); arrows, Delete,
  Tab order, scroll into view, canvas pan and zoom keys; the undo stack in `graph-model.js`
  (every edit, cleared on open and New); focus kept, `aria-live`, aria-labels,
  `prefers-reduced-motion`; the `?` list built from the table. AC6.
- [ ] 7. **The window.** `styles.css` for 800×600 with 125 % and 150 % scale factors on 028's
  layout; the toolbar's zoom buttons; the canvas's least size; no clipped focus ring. AC7.
- [ ] 8. **Docs and the end.** `docs/architecture.md` and the handoff (step 7's first row);
  `docs/roadmap.md` keeps wiring aids layers 2 and 3; the full checks; `/code-review`. AC8
  waits on a Windows local session.
