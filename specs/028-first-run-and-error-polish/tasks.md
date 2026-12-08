# 028: Tasks

Each task leaves `npm run check` and `npm run engine:check` green. Tick as they land.

- [x] 1. **README and docs.** Split the user README from developer docs (move, do not delete);
  PowerShell-first quick start, sizes, env vars, the `--` rule, `engine:sync` dropped from
  first-run. AC1.
- [ ] 2. **Developer CLI**: `--help`, human output, long operations state size, destination
  and completion, every message says what happened and what to do next, exit codes,
  unwritable `--data`, bad `ONEFRAME_UV`. AC2.
- [ ] 3. **Page chrome**: can't-run banner (`Photo still needs a file. Pick one on the Photo
  card.`), keyboard-reachable tooltips on disabled actions, `aria-live` for can't-run,
  New clears status, "Warning: slow" as stated, titles first, 800×600 (graph, cards,
  Run/Install/Stop, banners and tooltips visible and usable; no horizontal overflow hides a
  primary control), after #79 merges. A queued card says "the card" on a one-card hardware
  profile, and "card N" (1-based) when there are more. AC3.
- [ ] 4. **"Install everything this graph needs"** plus the per-card Install buttons; sizes;
  free-space refusal with the drive, needed size, free space and next step, faked figures;
  no raw ids. AC4.
- [ ] 5. **Install-over and remove refusals** (the stated wording, "and", stay until the
  person acts and remain visible after the next `renderBar` or status update, including
  free-space refusals; `aria-live`; keyboard-reachable tooltips). AC5.
- [ ] 6. **The bar when a run ends** (after #79 merges): a run's end line replaces a success
  notice such as "Saved as …"; refusals and the broken-graph warning stay until the person
  acts; `acted()` counts keyboard shortcuts. AC8.
- [ ] 7. **Docs, audit and the end.** `npm audit` for `cross-spawn`; the handoff; the full
  checks; `/code-review`. AC7. AC6 waits on a Windows local session.
