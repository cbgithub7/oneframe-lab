# 029: Tasks

Each task leaves `npm run check` and `npm run engine:check` green. Tick as they land.

- [ ] 1. **Coverage in CI.** Pin pytest-cov (MIT; it pulls coverage.py, Apache-2.0) in the
  engine dev group. The checks job on Ubuntu and Windows prints an engine statement-coverage
  table in the job log (and may upload the report as a CI artifact). The job fails if
  statement coverage drops below 90 % on that OS (measured 90.22 % on main `84f413f` and
  90.29 % on 023 `13ca90f`, Linux, full pytest including `real_uv`). The first 029 CI run
  records the Windows figure; if it is below 90 %, the Windows floor is that run's integer
  percent, not 90. No paid service. No JS coverage floor. AC5.
- [ ] 2. **In-process child/process paths**, `usage.py` VRAM / Windows resident tests, and
  `test_remove_tree_removes_a_read_only_file` (FileLock msvcrt branches faked on Ubuntu);
  `test_a_held_reading_list_is_written_empty_on_windows` (a second real handle holds
  `reading.json` open; Windows only). AC1, AC2, AC8.
- [ ] 3. **`runtime_check` with a temporary installed tiny/test runtime**, planted problem
  and clean path, no GPU and no models-job step. AC3.
- [ ] 4. **Page and e2e**: open another graph and press the main Run button while runs go;
  named deadlines; Playwright retries stays 0; no pytest rerun plugin.
  `test_bar_notices_stay_until_the_person_acts_or_a_run_ends`. AC4.
- [ ] 5. **023 engine edge cases**: second run after a failure, shutdown, mid-fit slot
  move, for-each slip; `test_shutdown_meets_a_run_started_inside_the_lock` through the real
  start path. AC7.
- [ ] 6. **Opt-in GPU suite**, skipped by default, documented; does not start without a
  card; does not download weights unless `files.free_bytes` on the models/data path is
  enough (faked in tests); no sleep as the only wait; no retries masking flakes. AC6.
  Docs, `collected.txt`, the full checks, `/code-review`.
- [ ] 7. **The #79 round-3 leftovers.** Folds the QA Lead's 2026-12-08 #79
  leftovers. AC9 to AC13, each mutation-checked so its test fails on an
  assertion: a `run.start` nothing is pending for is held while a press is
  taken; the `main.js` glue is under test; the bar follows the newest
  surviving run; R-b is what the person sees; an Electron e2e for events that
  arrive before a run is owned.
