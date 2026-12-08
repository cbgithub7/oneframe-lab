# 032: Run ownership tests

Status: draft
Owner approval: awaits the owner's approval

A test-only spec for five gaps the QA Lead and the Tech Lead left on PR #79
(2026-12-08). It adds no product feature. The second-client case cannot happen
in today's app.

## Problem

A run the page did not start can take the only waiting press, and the page's
own later `run.start` is then dropped, so the bar can stay at "Starting the
run…". The glue in `app/renderer/main.js` is untested, and nothing pins that
the bar follows the newest surviving run. Opening another graph clears `took`
only as internal state. Events that arrive before a run is owned are covered
only by page unit tests.

## Requirements

1. **Run ownership, tested.** Five gaps from the reviews of PR #79.
   (a) A `run.start` from another app can take the only waiting press, and the
   page's own `run.start` is then dropped. This cannot happen in today's app,
   since the engine has one stdio parent, so this hardens against a second
   client and adds no feature.
   (b) The `main.js` glue is untested.
   (c) Nothing pins that the bar follows the newest surviving run.
   (d) Opening another graph clears `took`, but only internal state shows it.
   (e) Events that arrive before a run is owned are tested only in page unit
   tests.

## Acceptance criteria

- [ ] AC1: "the page's own run.start arrives after the other app's and before
  its answer" (`tests/app/page.test.js`): the page's own `run.start` arrives
  after the other app's `run.start` and before its `graph.run` answer.
  `started()` then replays it from `early`, and the bar has left "Starting the
  run…" by `run.done`. Fix to try: hold the `run.start` in `early` when nothing
  is pending but `took` is non-empty. The test uses that order, and fails on
  an assertion if the later start is dropped.
- [ ] AC2: "the main.js glue" (a DOM harness or an e2e with an engine stub):
  the press is captured before the await (`app/renderer/main.js` line 241),
  both the `!answer` and answer branches run, and `refused` and `started` get
  the right press. Each of these mutations fails a test on an assertion:
  always tell, never tell, pass no press, pass `state.run.pressed`.
- [ ] AC3: "the bar falls back to the newest run left" (`tests/app/page.test.js`):
  there are two surviving runs and the newest one is disowned. The bar falls
  back to the newest run that is left. Switching the `disowned` reduce at
  `app/renderer/run-view.js` line 210 to pick the oldest fails the test on an
  assertion.
- [ ] AC4: "opening another graph clears took" (`tests/app/page.test.js`):
  opening another graph clears `took`. This test is white-box. It asserts that
  `took` is cleared, because no visible case was found where a stale record
  shows on the cards, the owner or the bar. Leaving `took` set fails the test
  on an assertion.
- [ ] AC5: "events before the answer" (`tests/e2e/first-page.test.js`, Electron,
  xvfb on Ubuntu CI): `run.start` and its events arrive before the `graph.run`
  answer. Afterwards the owned card shows the run's result (phase `done`) and
  the bar shows its finished text, "The run is done."

## Design

Page tests in `tests/app/page.test.js` drive `run-view.js`. The `main.js` glue
is reached by a DOM harness or an e2e with an engine stub, because no unit
test imports `app/renderer/main.js`. The early-event path also has an Electron
e2e. The only product change this allows is holding a `run.start` in `early`
when nothing is pending but `took` is non-empty (AC1). No other behaviour
changes.

## Tests

- Added: the tests AC1 to AC5 name.
- Removed: none
- Renamed: none

## Verification

AC1, AC2, AC3 and AC4 run in `npm run check` (`npm test`); an e2e part of AC2
runs in `npm run e2e` if that is how the glue is driven. AC5 runs in
`npm run e2e`, already in CI on both OSes (xvfb on Ubuntu). No hardware step.
No paid service.

## Decisions taken

- AC4 is white-box: no sequence was found where a stale `took` after opening
  another graph changes the cards, the owner or the bar, so the test asserts
  the record.

## Out of scope

- Spec 029's other coverage (the statement floor, `usage.py`, the GPU suite,
  the engine edge cases).
- The #79 fix-up's own regression tests.
- A second client as a product feature. Today's engine has one stdio parent.
- New product features.

## Open questions

None. This draft awaits the owner's approval.
