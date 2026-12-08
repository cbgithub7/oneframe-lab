# 023: Tasks

Each task leaves `npm run check` and `npm run engine:check` green. Tick as they land.

- [x] 1. **Slots.** `oneframe/slots.py`: a slot for each card, the processor and the engine's
  process, taken first come first served, a wait that watches the run's stop; the `Scheduler` is
  given one set and `_step` takes the step's slot after the cache and before the fit, moving once
  to the slot its fit chose, and holds it to the attempt's end. `node.queued` in
  `contracts/protocol.json` (`app/protocol.d.ts`). A test node that holds until released, in
  `conftest.py`. AC2, AC3.
- [x] 2. **The same work once.** The scheduler keeps the key of each step being made across its
  runs; a step that finds its key there says `node.queued` behind it, waits, and takes the normal
  path. AC5.
- [x] 3. **What a process reads.** `models/runs.py`'s `reading()` lists the union of what this
  process's runs read, written under a lock as each starts and ends. AC7.
- [x] 4. **The server.** The runs by id, each with its stop and the runtimes it uses; `MAX_RUNS`;
  `run.stop` stops one run or every run, and takes queued runs off only when it names none, its
  answer listing the runs it stopped; the guards and `shutdown` read every run; `graph`/`busy`
  reads "too many runs are going". AC1, AC4, AC6, `test_runs_beyond_the_bound_are_refused`,
  `test_a_stop_that_names_a_run_leaves_queued_runs`, `test_a_stop_cancels_a_queued_run` changed.
- [x] 5. **The page.** Run and Run to here stay enabled while a run goes; the run view follows
  every run this page started, each card from the newest run that named it; `node.queued` is the
  phase `queued`, in words, behind what; Stop stops every run. "a newer run's state is not
  overwritten by an older run's events" (`tests/app/page.test.js`).
- [x] 6. **The e2e test.** A fixture graph with two cards on the engine's slot, and "a second run
  waits for the device and says so". AC8.
- [x] 7. **Docs and the end.** architecture.md (Events: `node.queued`, several runs; the server;
  the failures table), the handoff, the local step under "Waiting on a local session"; the full
  checks; `/code-review`; the spec marked done in the PR.
- [x] 8. **The PR's review, fixed.** A late run.start of an older run takes no card or bar back
  (runs in press order); a stopped step never takes a slot or a key; a reading list that will not
  go is written empty; journals and step logs listed open before they exist and until closed;
  shutdown joins only started runs; the ninth run's words, "Stop all", "Starting another run…" to
  its run.start, "The runs were stopped.", and refusals that stay until the person acts; card 0
  is "card 1"; `Slots.held` gone. Each with a test that fails without it.
- [x] 9. **The PR's second review, fixed.** A run's place is its press's number, a run.start that
  could be another press's held until its answer; Stop before a run starts says it was stopped;
  prune looks at the open list as it deletes, which counts its writers; a stop as a slot's line is
  joined, or as the same work is found, is seen before node.queued; journals named by thread; the
  spec's queued words. Each with a test that fails without it.
- [x] 10. **The PR's third review, a test gap.** Whether an empty graph.run answer tells "The run
  was not started." is `notStartedNotice` (run-view.js), held by "a press Stop took off the
  engine's queue is not told as not started" and "a press made after a Stop, answered empty, is
  told as not started". A run.start the answer does not name, or whose press is refused, gives
  back the cards it still holds as their run would show them now, and the bar its run before.
