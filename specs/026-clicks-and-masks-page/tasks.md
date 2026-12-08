# 026: Tasks

Each task leaves `npm run check` and `npm run engine:check` green. Tick as they land.

- [ ] 1. **Coordinate mapping** as a pure function, with tests at fit, 100% and 800%, letterbox
  (the stated hint, staying until the person acts), high-DPI and resize, and a 4032×3024
  fixture: the mask is shown downscaled, clicks and the (x, y) readout stay in the full-size
  photo's pixels, and the downscaling never reaches the mask sent to the engine. Required CI
  may use a loose input bound of about 500 ms, not 100 ms. AC1.
- [ ] 2. **Clicks editor**: place, select, move, delete, toggle by the visible mode control
  (no modifier-click); save and reload; undo/redo and Clear all. AC2.
- [ ] 3. **Keyboard, focus and shortcuts**: arrows, Shift 10 px, Enter, Delete/Backspace, N
  to toggle mode (not inside text fields), `aria-live` for clicks, mask count, letterbox
  ignores and run failures, and the "?" list under Ctrl with no clashes with text fields. AC3.
- [ ] 4. **Mask viewer**: outline plus tint, contrast, dash option, opacity, one item at a
  time; Confidence under Advanced; `MASK_BUDGET` (2048×2048) in code, display only. AC4.
- [ ] 5. **Which photo**, by port types, with the no-photo sentence; the starter graph (Run
  hint as stated) and empty/error states (failures stay until the person acts; bad-photo
  wording as stated); 800×600 usability; cache re-run. AC5, AC6, AC7.
- [ ] 6. **Docs and the end.** The handoff; the full checks; `/code-review`. AC8 waits on a
  Windows local session: the opt-in 100 ms input check on the real card, and the recorded
  `MASK_BUDGET` figures.
