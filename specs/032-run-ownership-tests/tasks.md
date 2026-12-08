# 032: Tasks

Each task leaves `npm run check` and `npm run engine:check` green. Tick as they land.

- [ ] 1. **Run ownership tests.** From the QA Lead's and the Tech Lead's reviews
  of PR #79 (2026-12-08). AC1 to AC5, each mutation-checked so its test fails
  on an assertion: the page's own `run.start` after the other app's and before
  its answer, replayed from `early`; the `main.js` glue (always tell, never
  tell, pass no press, pass `state.run.pressed`); the bar falling back to the
  newest run left when the newest is disowned; opening another graph clears
  `took` (white-box); an Electron e2e for events that arrive before the answer.
