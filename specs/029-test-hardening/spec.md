# 029: Test hardening

Status: approved
Owner approval: 2026-12-05, to run after 026 and 027; this revision folds the QA Lead's
2026-12-05 review into the approved criteria; three test gaps from the QA Lead's review of
the #79 fix-up (2026-12-07) are folded into AC4, AC7 and AC8

A test-only pass from the QA Lead's gaps, including follow-ups from the review of PR #79
that are not part of that PR's fix-up. It adds no product behaviour except the coverage
report and an opt-in GPU suite. It lands after [026](../026-clicks-and-masks-page/spec.md)
and [027](../027-store-view/spec.md). The #79 fix-up owns the late-start card bug, the four
races, the 9th-run refusal, the "Stop all" / starting / stopped copy, the card-0 naming fix
and its test; this spec does not repeat them.

## Problem

Several runtime and page paths are thinly tested, `usage.py` covers 51.61 % of its statements
(48/93 on main `84f413f`), CI publishes no coverage figure, and PR #79 left follow-up gaps
around failed, stopped and overlapping runs. Those gaps let regressions land unnoticed.

## Requirements

1. **Child and process runtime paths** have thin in-process coverage: `child.main`,
   `process.open_protocol`, `process.exit_with_parent`, `process.forbid_network` and
   `process.report_tqdm`, plus the Windows `processes.alive` / `_watch` / `_kill_tree`
   (taskkill) branches, gain in-process tests that do not start uv or a GPU (Windows APIs
   faked so they run on Ubuntu).
2. **`engine/src/oneframe/node/usage.py`**: `cap_allocator`, `peak_vram_mb` (allocated and
   reserved, including the exception path), `release`, `resident_mb`, and
   `_windows_resident_mb` (success, API failure, and the non-Windows early return) are
   exercised in-process, with torch and the Windows ctypes APIs faked so the tests run on
   Ubuntu and Windows. Coverage of this file, measured 51.61 % (48/93) on main, rises; the
   PR records the measured figure.
3. **`runtime_check.py` is run with a temporary installed runtime** (the existing tiny/test
   runtime is enough; do not add a heavy models-job step): `runtime_check.main` (or
   `check_with_pyright`) fails on a planted problem and passes on a clean one, without
   requiring a GPU.
4. **Thin e2e and renderer coverage** is thickened for untested page paths: opening another
   graph while runs are going (cards clear, runs still going are still followed, Stop still
   stops them) and pressing the main Run button (not only Run to here) while a run is going.
   Also the bar's notices (`tell` in `app/renderer/main.js`): "Saved as …" stays through
   other runs' updates until the person acts or a run ends, and then the run's end replaces
   it (028 requirement 8); the broken-graph warning and the notStarted refusal stay until
   the person acts, even when a run ends. Keyboard-shortcut acting is 028's AC8.
   Waits use named deadlines (spec 014). Playwright retries stays 0; no pytest rerun plugin.
   (Stop-all wording is the #79 fix-up.)
5. **The checks job on Ubuntu and Windows prints an engine statement-coverage table in the
   job log** (and may upload the report as a CI artifact). No paid coverage service. Pin
   pytest-cov (MIT; it pulls coverage.py, Apache-2.0) in the engine dev group. The job fails
   if statement coverage drops below 90 % on that OS (measured 90.22 % on main `84f413f` and
   90.29 % on 023 `13ca90f`, Linux, Python 3.15.2, full pytest engine including `real_uv`).
   The first 029 CI run records the Windows figure; if it is below 90 %, the Windows floor
   is that run's integer percent, not 90. There is no JS coverage floor in this spec: unit
   tests never import `app/renderer/main.js`, `viewer.js`, `colour.js`, or `viewers/*`.
6. **An opt-in live GPU and multi-card fit suite** exists, documented, off by default, and
   not part of the default CI run (a pytest mark excluded from those commands). The
   documented opt-in invocation does not start unless a card is present, and does not
   download weights unless `files.free_bytes` on the models/data path is enough for them
   (tests fake `free_bytes`; on Cody's PC that path is on D:). No paid or rented GPU. No
   sleep as the only wait; deadlines name what they wait for; no retries masking flakes.
7. **023 follow-up tests** (engine): a second run started after the first fails; engine
   shutdown while several runs are going; a slot moved mid-fit; for-each items with a second
   run slipping between them. These four edge cases are not already tested on the 023 branch;
   they stay in this spec. Queued wording beyond 023's AC8 line is covered here only
   where 028 and the #79 fix-up do not already test it. A shutdown test goes through the
   real start path, checking a run is recorded and its thread started inside the lock,
   rather than inserting a never-started thread into `engine._runs`.
8. **The #79 round-3 leftovers (QA Lead, 2026-12-08).** Five tests for the gaps
   below. Each is mutation-checked so it fails on an assertion. They add no
   feature.

## Acceptance criteria

- [ ] AC1: In-process tests in `test_child.py` and/or `test_process.py` and `test_processes.py`,
  without `real_uv` or a card, exercise `child.main`, `process.open_protocol`,
  `process.exit_with_parent`, `process.forbid_network` and `process.report_tqdm`, plus the
  Windows `processes.alive` / `_watch` / `_kill_tree` (taskkill) branches with those APIs
  faked so they run on Ubuntu. Each fails if the existing behaviour regresses.
- [ ] AC2: `test_usage_vram_and_windows_resident` (new `test_usage.py`, preferred):
  `cap_allocator`, `peak_vram_mb` (allocated and reserved, including the exception path),
  `release`, `resident_mb`, and `_windows_resident_mb` (success, API failure, and the
  non-Windows early return) are exercised in-process, with torch and the Windows ctypes APIs
  faked so the tests run on Ubuntu and Windows. The PR reports `usage.py` coverage; it is
  above the 51.61 % (48/93) baseline on main.
- [ ] AC3: `test_runtime_check_with_runtimes_installed` (`test_runtime_check.py`):
  `runtime_check.main` (or `check_with_pyright`) against a temporary installed runtime (the
  existing tiny/test runtime is enough; do not add a heavy models-job step) fails on a
  planted problem and passes on a clean one, without requiring a GPU.
- [ ] AC4: `test_opening_a_graph_and_run_while_runs_go` (`tests/app/page.test.js` and/or
  `tests/e2e/first-page.test.js`): opening another graph while runs are going (cards clear,
  runs still going are still followed, Stop still stops them) and pressing the main Run
  button (not only Run to here) while a run is going, are covered and fail if that behaviour
  regresses. Waits use named deadlines (spec 014). Playwright retries stays 0; no pytest
  rerun plugin. (Stop-all wording remains the #79 fix-up.)
  `test_bar_notices_stay_until_the_person_acts_or_a_run_ends` (`tests/app/page.test.js`):
  "Saved as …" stays through other runs' updates until the person acts or a run ends, and
  then the run's end replaces it (agreeing with 028 requirement 8); the broken-graph warning
  and the notStarted refusal (`main.js`) stay until the person acts, even when a run ends.
- [ ] AC5: The checks job on Ubuntu and Windows prints an engine statement-coverage table in
  the job log (and may upload the report as a CI artifact). No paid coverage service. Pin
  pytest-cov (MIT; it pulls coverage.py, Apache-2.0) in the engine dev group. The job fails
  if statement coverage drops below 90 % on that OS (measured 90.22 % on main `84f413f` and
  90.29 % on 023 `13ca90f`, Linux, full pytest including `real_uv`). The first 029 CI run
  records the Windows figure; if it is below 90 %, the Windows floor is that run's integer
  percent, not 90.
- [ ] AC6: `test_the_opt_in_gpu_suite_is_skipped_by_default` (the new suite's harness):
  default `npm run engine:check` and CI `checks.yml` do not run it (a pytest mark excluded
  from those commands). The documented opt-in invocation does not start unless a card is
  present, and does not download weights unless `files.free_bytes` on the models/data path
  is enough for them (tests fake `free_bytes`; on Cody's PC that path is on D:). No paid or
  rented GPU. No sleep as the only wait; deadlines name what they wait for; no retries
  masking flakes.
- [ ] AC7: `test_runs_at_once_edge_cases` (`test_scheduler.py` / `test_server_and_nodes.py`):
  a second run after the first fails, shutdown while several runs are going, a slot moved
  mid-fit, and a second run slipping between for-each items, each behave as 023 requires.
  `test_shutdown_meets_a_run_started_inside_the_lock` (same files) starts runs through the
  real start path, where the run is recorded and its thread started inside the lock, and
  shuts the engine down meanwhile; it does not insert a never-started thread into
  `engine._runs`.
- [ ] AC8: `test_remove_tree_removes_a_read_only_file` (`test_files.py`): `remove_tree`
  deletes a tree that contains a read-only file. In-process tests fake FileLock's msvcrt
  acquire/release so those branches run on Ubuntu as well as Windows. Line-ending and
  lock-busy paths already covered in `test_files.py` are not repeated.
  `test_a_held_reading_list_is_written_empty_on_windows` (`test_model_runs.py`, Windows
  only, skipped elsewhere): a second real handle holds `reading.json` open (not a faked
  PermissionError); when the last run ends, the file is written empty and the run is not
  left marked in use.
- [ ] AC9: "a run.start nothing is pending for is held while a press is taken"
  (`tests/app/page.test.js`): a `run.start` from another app takes the only
  waiting press. The page's own later `run.start` is still owned, and the bar
  does not stay at "Starting the run…". Fix to try: hold that `run.start` in
  `early` when nothing is pending but `took` is non-empty. This cannot happen
  in today's app, because the engine has one parent over stdio, so it hardens
  against a second client and adds no feature. The test fails on an assertion
  if the later start is dropped.
- [ ] AC10: the `main.js` glue is under test, through a DOM harness or an e2e
  with an engine stub. Making the not-started call site always tell, never
  tell, or tell with the wrong press each fails a test on an assertion.
- [ ] AC11: "the bar follows the newest surviving run" (`tests/app/page.test.js`):
  the bar follows the newest surviving run. Switching it to pick the oldest
  fails the test on an assertion.
- [ ] AC12: R-b (opening another graph clears `took`) is checked through what
  the person sees, the cards and the bar, not only the internal `took` record
  (`tests/app/page.test.js`). The test fails on an assertion if the cards or
  the bar still show the cleared run.
- [ ] AC13: an Electron e2e (`tests/e2e/first-page.test.js`; xvfb on Ubuntu CI) for
  events that arrive before a run is owned: a held `run.start` and its later
  events end with the right card and the right bar text. It fails on an
  assertion if they do not.

## Design

In-process fakes already used in `test_child.py` are extended for usage and process paths.
Pin pytest-cov (MIT) in the engine dev group; coverage.py (Apache-2.0) comes in as its
dependency and is MIT-compatible. The GPU suite lives under `engine/tests/` marked so the
default run skips it, and under `specs/029-test-hardening/` for its README. No change to
product code except as the tests require. There is no JS coverage floor in this spec.
Risks: Windows statement coverage may sit below the Linux 90 % figure (the first 029 CI run
records it and, if lower, uses that run's integer percent as the Windows floor); flaky GPU
tests (the suite is opt-in and skipped in CI; no retries, no sleep as the only wait).

## Tests

- Added: the tests the criteria name, including `test_usage.py` and
  `test_remove_tree_removes_a_read_only_file`,
  `test_a_held_reading_list_is_written_empty_on_windows`,
  `test_shutdown_meets_a_run_started_inside_the_lock` and
  `test_bar_notices_stay_until_the_person_acts_or_a_run_ends`. `collected.txt` rewritten.
- Removed: none
- Renamed: none

## Verification

AC1, AC2, AC3, AC5, AC7 and AC8 run in `npm run engine:check`, in CI on Windows and Ubuntu.
AC4's page tests run in `npm run check` (`npm test`); any e2e part runs in `npm run e2e`,
already in CI on both OSes. AC6 is that the default commands skip the GPU suite (asserted in
CI). No paid service. The opt-in GPU suite is run only in a local session, and may share the
RTX 5080 session already scheduled.

## Decisions taken

- Pin pytest-cov (MIT) in the engine dev group; coverage.py (Apache-2.0) comes in as its
  dependency and is MIT-compatible.
- The engine statement-coverage floor is 90 % on each OS, from the measured 90.22 % on main
  `84f413f` and 90.29 % on 023 `13ca90f` (Linux, Python 3.15.2, full pytest including
  `real_uv`). The first 029 CI run records the Windows figure; if it is below 90 %, the
  Windows floor is that run's integer percent, not 90. Coverage is not report-only.
- Windows resident and FileLock msvcrt tests fake the APIs so they run on Ubuntu CI as well
  as Windows.
- There is no JS coverage floor in this spec: unit tests never import `app/renderer/main.js`,
  `viewer.js`, `colour.js`, or `viewers/*`. A JS floor is a later item, once that graph is
  defined.
- The #79 fix-up's tests and 028's install-over wording tests are not repeated here, except
  the three gaps from the QA Lead's review of the fix-up (AC4, AC7, AC8).
- AC7's four engine edge cases are kept: they are not already tested on the 023 branch.

## Out of scope

- The #79 fix-up (late-start cards, the four races, 9th-run refusal, Stop-all copy, the
  card-0 naming fix and its test) and its regression tests, except the three gaps named in
  AC4, AC7 and AC8.
- Install-over / remove wording (028).
- Hardware reports for 023 (Depth Pro + MoGe-3 side by side) and 024's refit: parked for
  the RTX 5080 session.
- A JS coverage floor (later, once unit tests import the renderer modules named above).
- New product features.

## Open questions

None.
