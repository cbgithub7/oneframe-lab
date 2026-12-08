# Handoff: where the project is and what comes next

Read this first in a new session, then [architecture.md](architecture.md) and [nodes.md](nodes.md).
The rules are in [AGENTS.md](../AGENTS.md); what is parked is in [roadmap.md](roadmap.md). The wider
proposal (why this design, the survey of about 50 models) is the doc "Oneframe Lab: foundation
proposal": https://claude.ai/code/artifact/9df2417a-7122-415a-8b5d-f65daf5bc123

## What it is

- **A playground for making 3D from one photo:** an editor where a person builds graphs of nodes
  and compares what they make (the owner, 2026-10-12). Personal, free, non-commercial and local
  only: no hosted models, no accounts, no network during a run; weights download when a person
  presses Download. Non-commercial model licences are fine; licence data is shown, not used to
  block.
- **Two loops.**
    - *Generate:* a photo → a depth scene, a mesh, a splat, or segmented objects placed in a scene.
      At its fullest, a world from one image: the environment as a splat and the movable objects
      as meshes placed by depth, seen together, with its sound: an ambient loop and the objects'
      own sounds (the owner, 2026-10-05). `neilsonnn/image-blaster` makes one with closed, paid
      services; here every step is a local, open node.
    - *Improve:* a photo, or a first result rendered along a camera path → synthesised views →
      reconstruction → a better result, compared against the first.
- **Who runs it:** Windows or Linux on x86-64, with an NVIDIA card or the processor. The owner's
  GTX 1070 (8 GB, compute 6.1) is the only card we test on, never the target. The cloud container
  has no GPU and cannot reach Hugging Face.
- **A public release is a goal;** the app's own code is MIT. `cbgithub7/depth-pro-gui`, the owner's
  earlier app, may be read for what it learned; nothing is ported or copied from it, and nothing
  here has to match it.

## State (2026-11-21)

Green in CI on Windows and Ubuntu, each spec with its reports:

| Spec | What it gave | Done |
| --- | --- | --- |
| [001](../specs/001-runtime-manager/spec.md) | Runtimes: definitions, a build planned from what the machine reports, install, remove, `bench:runtime` | AC9 on the GTX 1070; [PR #3](https://github.com/cbgithub7/oneframe-lab/pull/3) |
| [002](../specs/002-fit-to-memory/spec.md) | Fit to memory: a node's memory model, the fit before each load, the cap, what each machine learns, `bench:fit` | AC8 on the GTX 1070; [PR #5](https://github.com/cbgithub7/oneframe-lab/pull/5) |
| [006](../specs/006-foundations/spec.md) | One data root, versioned files, locks, one failure model, journals, `diagnose`, cache keys from code | local checks on Windows; [PR #7](https://github.com/cbgithub7/oneframe-lab/pull/7) |
| [003](../specs/003-model-store/spec.md) (core) | The model store: pinned files kept once by sha256, a download that heals itself, runs offline through `ctx.file`, `models:pin` and `models:download` | AC8 against the real hosts on Windows; [PR #16](https://github.com/cbgithub7/oneframe-lab/pull/16), [PR #22](https://github.com/cbgithub7/oneframe-lab/pull/22) |
| [007](../specs/007-test-guard/spec.md) | The test guard sees every collected case, a skip or an emptied body, and renames; `engine/tests/collected.txt` is committed | CI on Windows and Ubuntu; [PR #28](https://github.com/cbgithub7/oneframe-lab/pull/28) |
| [008](../specs/008-processes/spec.md) | One module starts, reads and ends processes, and Stop ends a node's whole tree; one module names what a child inherits; one stop type; a hang names itself | CI on Windows and Ubuntu; [PR #35](https://github.com/cbgithub7/oneframe-lab/pull/35) |
| [009](../specs/009-node-api/spec.md) | The node API apart from the child script, which is a bootstrap; a typed job; node code loaded as a package named for the node; an optional `load` before `run`; `ctx` typed by `Context` and `LoadContext` | CI on Windows and Ubuntu; [PR #37](https://github.com/cbgithub7/oneframe-lab/pull/37) |
| [010](../specs/010-scheduler/spec.md) | The scheduler is given its executors (one process per run by default, so spec 004's worker pool can take its place); one `Emit`; one probe helper for the benches; `_attempt` in named steps; every ending sent after its place is free | CI on Windows and Ubuntu; [PR #39](https://github.com/cbgithub7/oneframe-lab/pull/39); the probes on the GTX 1070 ([report](../specs/010-scheduler/reports/2026-10-25-local.md)) |
| [011](../specs/011-files/spec.md) | One file hash, one move into place and one free space, in `files.py`; runtime sources fetched by the model store's transport (https only, retried, resumed), which now reads GitHub's archives; every path from the layout, `cache/objects` included | CI on Windows and Ubuntu; [PR #44](https://github.com/cbgithub7/oneframe-lab/pull/44) |
| [012](../specs/012-modules/spec.md) | Memory and runtimes as packages whose roots hold only a docstring, so reading a manifest loads only the memory model, and planning neither the manager nor the install; one way to read a definition (`reading.py`), where a malformed one is a problem, never a crash; `parse` and the install in named steps | CI on Windows and Ubuntu; [PR #47](https://github.com/cbgithub7/oneframe-lab/pull/47) |
| [013](../specs/013-hard-coded/spec.md) | Nothing in the engine names a runtime, a node or the tests, which a test holds; spec 002's check on a card lives with its node as `npm run bench:fit-check`, and `bench:fit` needs a node; names outside v1 (devices `mps`, `xpu`, `rocm`; vendors `amd`, `intel`; OS `macos`) refused | CI on Windows and Ubuntu; [PR #49](https://github.com/cbgithub7/oneframe-lab/pull/49); the check on a card on the GTX 1070 ([report](../specs/013-hard-coded/reports/2026-10-30-local.md)) |
| [005](../specs/005-first-models/spec.md) | The first model nodes, `depth.depth_pro`, `depth.moge3` (no refinement) and `depth.moge2`, and their runtimes; memory models fitted on a card; `bench:fit --graph`; each runtime's code checked at its Python; CI's `models (cpu)` runs them with the real weights | AC2 and AC3 in CI; AC6 and AC7 on the GTX 1070 ([AC6](../specs/005-first-models/reports/2026-11-06-ac6.md), [AC7](../specs/005-first-models/reports/2026-11-06-ac7.md)); [PR #60](https://github.com/cbgithub7/oneframe-lab/pull/60) |
| [014](../specs/014-tests/spec.md) | Each test helper once, in `conftest.py` and `engine/tests/fixtures/`; every engine a test starts, in-process or as a process, ended by a fixture, its whole tree; every wait with a deadline that names what it waited for; wall-clock bounds only where they are evidence, marked; the data root's exceptions as `outside` in `contracts/layout.json`, which the footprint test reads, and the real profile checked deep in our programs' default folders | CI on Windows and Ubuntu; [PR #51](https://github.com/cbgithub7/oneframe-lab/pull/51) |
| [015](../specs/015-graphs/spec.md) | Graphs as data: the page's own `page` fields kept; graphs found, saved and removed as files, the shipped ones in `graphs/` and the person's under the data root; `graph.fits`, by the rule `plan()` follows; `graphs/first-light.json`; a failure that stops only what depends on it (`node.skipped`) | CI on Windows and Ubuntu; [PR #65](https://github.com/cbgithub7/oneframe-lab/pull/65) |
| [016](../specs/016-door/spec.md) | Photos and results through the door: a photo picked in the main process's dialog and imported by its content (`inputs/`), so a `file` param holds an id, never a path; results read by key through `oneframe-value://`; no path in anything the page receives; stops answered while another request works; the page's method list grown | CI on Windows and Ubuntu; [PR #66](https://github.com/cbgithub7/oneframe-lab/pull/66) |
| [018](../specs/018-protocol/spec.md) | The protocol, declared: `contracts/protocol.json` names every method and event; the engine builds each event and checks each answer against it, a problem logged and kept, never refused, and the suite fails on one; the door strips by it what never reaches the page; the page's types are generated from it (`app/protocol.d.ts`) | CI on Windows and Ubuntu; [PR #67](https://github.com/cbgithub7/oneframe-lab/pull/67) |
| [017](../specs/017-first-page/spec.md) | The first page: a graph opened, changed (settings from manifests, wiring by `graph.fits`, nodes added and removed) and saved; Run and Stop with each card's state; Install, Download and Run again offered by a failure's kind and reason; viewers by port type side by side, point clouds with linked cameras; one bundle (esbuild, three.js); a type config per environment; `ONEFRAME_NODES` and `ONEFRAME_GRAPHS`; the first e2e test, which starts the app | AC1 to AC7 in CI on Windows and Ubuntu, the e2e test with them; AC8 on the GTX 1070 ([report](../specs/017-first-page/reports/2026-11-11-local.md)); [PR #69](https://github.com/cbgithub7/oneframe-lab/pull/69) |
| [019](../specs/019-contracts/spec.md) | Categories and param types from `contracts/vocabulary.json`, `test` no longer one; devices named once, in `oneframe/node/devices.py`; the port contract of a node's types in its cache key (`KEY_VERSION` 3); scene types with `frame` and `scale`; `Audio`, as WAV; every value names its sources | CI on Windows and Ubuntu; [PR #74](https://github.com/cbgithub7/oneframe-lab/pull/74) |
| [020](../specs/020-structured-params/spec.md) | A `json` param held to its port type's shape; the shapes of `Clicks` and `Camera`, which a value a node writes is held to as well; one grammar for records (`records.py`); what a node made checked in `outputs.py`; `source.clicks`; a text control for a json param | CI on Windows and Ubuntu; [PR #75](https://github.com/cbgithub7/oneframe-lab/pull/75) |
| [021](../specs/021-collections/spec.md) | Collections and "for each": a port of `Mask*`, given item by item (`ctx.output_item`) and read whole (`ctx.items`); a step whose single input is fed a collection runs once an item, cached and fitted per item, its events with `item` and `of`; collections line up by the step that made them, or the plan says so; `graph.fits` answers `each`; an item read by its own key; a card counts items, and a pane shows one at a time | CI on Windows and Ubuntu; [PR #77](https://github.com/cbgithub7/oneframe-lab/pull/77) |
| [022](../specs/022-run-to-a-node/spec.md) | A run up to a node: `graph.run` and `graph.validate` take `upto`, and only those steps and what they depend on are planned, so a problem elsewhere does not refuse them; one graph walk (`reaches`, `Graph.part`) for `fits`, `upto` and `bench:fit --graph`; Run to here on every card, the others keeping what they showed | CI on Windows and Ubuntu; [PR #78](https://github.com/cbgithub7/oneframe-lab/pull/78) |
| [023](../specs/023-runs-at-once/spec.md) | Several runs at once, up to eight: a slot for each card, the processor and the engine's process (`slots.py`), taken first come first served before the fit; `node.queued` names what a step waits behind; the same work in two runs done once; `run.stop` stops one run or all; what guards a run guards every run; on the page, Run while a run goes, each card from its newest run | CI on Windows and Ubuntu; [PR #79](https://github.com/cbgithub7/oneframe-lab/pull/79), with its reviews' fix-ups (tasks 8 and 9: runs in press order on the page, stop at the slot's hand-over and as its line is joined, the reading list, journal prunes, shutdown, the bar's words); two models side by side on a card waits on a local session |

Beside them: the engine's core (typed ports, manifests, graph planning with converters, the cache,
the scheduler, the NDJSON server); an Electron 45 shell whose sandboxed page lists nodes through
one door; two built-in nodes (`source.image`, `convert.depth_to_points`); one runtime, `torch`,
with no model code; spec 005's first model nodes and their runtimes (`depth_pro`, `moge`); spec 017's
first page, the editor's first shape, with viewers by port type.

## Next, in order

The [review of 2026-10-12](reviews/2026-10-12.md) set this order with the owner: clean code
before the first model node, and the Improve-loop spike now, beside first light. Steps keep the
numbers the reviews use; steps 1 and 2 (specs 006 and 003) are done, and so is 2a, the review's
small fixes and process rules ([PR #24](https://github.com/cbgithub7/oneframe-lab/pull/24)), and 2b, the clean-up
(specs 007 to 014), step 3, first light, and step 3c, graph model 2.

The order the owner decided on 2026-12-05, in work order: the
[PR #79](https://github.com/cbgithub7/oneframe-lab/pull/79) fix-up, then merge 023 (both done); then
[024](../specs/024-larger-of/spec.md) tasks 1 to 3; then
[025](../specs/025-segment-from-clicks/spec.md) alongside
[028](../specs/028-first-run-and-error-polish/spec.md); then
[026](../specs/026-clicks-and-masks-page/spec.md) and [027](../specs/027-store-view/spec.md); then
[029](../specs/029-test-hardening/spec.md); then [032](../specs/032-run-ownership-tests/spec.md),
run-ownership tests, beside 029 (approved 2026-12-08 (spec committed in
[PR #92](https://github.com/cbgithub7/oneframe-lab/pull/92)); not started); then step 7, the node
editor, as spec 031 "The canvas", approved 2026-12-08 ([PR #94](https://github.com/cbgithub7/oneframe-lab/pull/94)); then
step 5. Spec 030, packaging, comes later, near a public release.

The [review of 2026-11-04](reviews/2026-11-04.md) changed the order with the owner (every decision
as recommended): infrastructure and clean-up wait until first light passes on the 1070, but for
what blocks it; a local spike comes before spec 005's approval; the Improve-loop spike follows first
light; a "graph model 2" spec comes after first light and before step 4. Its rule changes (a light
path for model nodes, approval only on substance, `AGENTS.md` trimmed, rules for the page) come as
one PR for the owner to read.

The [review of 2026-11-07](reviews/2026-11-07.md)'s decisions, taken by the owner on 2026-11-12,
every one as recommended: the three rule wordings (decision 2: "any machine", "one data root" with
its new `outside` entries, "versions"); the spec length cap counts all but "Decisions taken"
(decision 3); the memory model gains a larger-of in its own spec, 024, drafted with step 3c's
(decision 4); the stop hook runs the engine's fast tier, `npm run engine:check:fast`, and the full
checks run before a PR and in CI (decision 5). Decision 6, protecting `main`, is still the owner's
to set (below).

| # | Step | Spec | Status |
| --- | --- | --- | --- |
| 2b | Clean-up: the review's sections 3 and 4 ([review](reviews/2026-10-12.md)), in eight specs worked in this order: [the test guard](../specs/007-test-guard/spec.md), [processes and Stop](../specs/008-processes/spec.md), [the node API](../specs/009-node-api/spec.md), [the scheduler and its executors](../specs/010-scheduler/spec.md), [files, hashes, downloads and paths](../specs/011-files/spec.md), [modules](../specs/012-modules/spec.md), [nothing hard-coded](../specs/013-hard-coded/spec.md), [tests](../specs/014-tests/spec.md). Nothing a person sees changes except where their open questions say; the node contract changes once (009), before any model node depends on it | 007 to 014 | approved 2026-10-18, every open question as recommended; six changed after `/code-review` (a line under each status) and approved again 2026-10-23; 007 done ([PR #28](https://github.com/cbgithub7/oneframe-lab/pull/28)); 008 done ([PR #35](https://github.com/cbgithub7/oneframe-lab/pull/35)); 009 done ([PR #37](https://github.com/cbgithub7/oneframe-lab/pull/37)); 010 done ([PR #39](https://github.com/cbgithub7/oneframe-lab/pull/39)); 011 done ([PR #44](https://github.com/cbgithub7/oneframe-lab/pull/44)); 012 done ([PR #47](https://github.com/cbgithub7/oneframe-lab/pull/47)); 013 done ([PR #49](https://github.com/cbgithub7/oneframe-lab/pull/49)); 014 done ([PR #51](https://github.com/cbgithub7/oneframe-lab/pull/51)); the clean-up is done |
| 3 | First light, in the editor's shape: Depth Pro and MoGe-3 (vitl) from the page, which holds a graph the person can change, two variants side by side; nodes listed by the engine, settings from manifests, graphs that ship as data and keep the page's own fields, viewers by port type, results served by key, a photo picked in a main-process dialog; "what fits here" answered by the engine. A local spike first, then five specs, worked in this order: [the first model nodes](../specs/005-first-models/spec.md), [graphs as data](../specs/015-graphs/spec.md), [photos and results through the door](../specs/016-door/spec.md), [the protocol, declared](../specs/018-protocol/spec.md), [the first page](../specs/017-first-page/spec.md) | spike, 005, 015, 016, 018, 017 | drafted and reviewed 2026-11-04, every open question answered as recommended; the [spike](../specs/005-first-models/spike/README.md) passed on the GTX 1070 on 2026-11-03, every setting ([report](../specs/005-first-models/reports/2026-11-03-spike.md)); 005 approved 2026-11-05, every open question answered (the 1070 a bench, never the target; the owner's photo for CI and the bench); its tasks 1 to 10 merged ([PR #60](https://github.com/cbgithub7/oneframe-lab/pull/60)): AC1 to AC5 pass, AC2 and AC3 in CI's `models (cpu)` job with the real weights on Windows and Ubuntu ([run](https://github.com/cbgithub7/oneframe-lab/actions/runs/42309103039)); AC6 and AC7, task 11, passed on the GTX 1070 on 2026-11-06, the figures fitted ([AC7 report](../specs/005-first-models/reports/2026-11-06-ac7.md)): 005 done; 015, 016, 018 and 017 approved 2026-11-08 as one decision, every open question as recommended; 015 done ([PR #65](https://github.com/cbgithub7/oneframe-lab/pull/65)); 016 done ([PR #66](https://github.com/cbgithub7/oneframe-lab/pull/66)); 018 done ([PR #67](https://github.com/cbgithub7/oneframe-lab/pull/67)); 017's AC1 to AC7 pass ([PR #69](https://github.com/cbgithub7/oneframe-lab/pull/69)), and its AC8 passed on the GTX 1070 on 2026-11-11 ([report](../specs/017-first-page/reports/2026-11-11-local.md)) |
| 6 | Improve-loop spike, after first light: one view synthesiser and one reconstructor, and whether WSL is needed, on a card larger than the 1070, which cannot run the view synthesisers | spike | agreed 2026-10-12; moved after first light 2026-11-04; no rented GPU (the owner, 2026-11-05): waiting on an RTX 5080 the owner may reach later |
| 3c | Graph model 2, before step 4 ([review of 2026-11-04](reviews/2026-11-04.md), section 5), in five specs worked in this order: [the contracts](../specs/019-contracts/spec.md) (categories and param types in `contracts/`, devices named once, the port contract in the cache key, scene facets and `Audio`, a value's sources), [structured params](../specs/020-structured-params/spec.md), [collections and "for each"](../specs/021-collections/spec.md), [a run up to a node](../specs/022-run-to-a-node/spec.md), [several runs at once](../specs/023-runs-at-once/spec.md) | 019 to 023 | agreed 2026-11-04; drafted and reviewed by an agent 2026-11-12; every open question answered as recommended 2026-11-12 (four in 019, three in 020, two in 021, two in 023); approved 2026-11-21, with 024, as one decision; 019 done ([PR #74](https://github.com/cbgithub7/oneframe-lab/pull/74)); 020 done ([PR #75](https://github.com/cbgithub7/oneframe-lab/pull/75)); 021 done ([PR #77](https://github.com/cbgithub7/oneframe-lab/pull/77)); 022 done ([PR #78](https://github.com/cbgithub7/oneframe-lab/pull/78)); 023 done ([PR #79](https://github.com/cbgithub7/oneframe-lab/pull/79)): graph model 2 is done |
| 3d | The memory model's larger-of, beside 3c: a formula that is the larger of several parts, and MoGe's working memory fitted again on photos up to 24 MP ([review of 2026-11-07](reviews/2026-11-07.md), decision 4) | [024](../specs/024-larger-of/spec.md) | decided and drafted 2026-11-12, its open question (the form in a manifest) answered as recommended; approved 2026-11-21; in progress ([PR #84](https://github.com/cbgithub7/oneframe-lab/pull/84)): tasks 1 to 3 landed, and task 4, the refit on a real card, is waiting on a local session |
| 3b | The model store's view per runtime, in the Hugging Face layout, which TripoSR is the first to need | [027](../specs/027-store-view/spec.md) (003's view part) | not started |
| 4 | SAM 2.1, and an object generator that needs a compiled extension (TripoSR or Hunyuan3D-2mini) | [025](../specs/025-segment-from-clicks/spec.md), [026](../specs/026-clicks-and-masks-page/spec.md) (segmentation); the object generator later | in progress ([PR #95](https://github.com/cbgithub7/oneframe-lab/pull/95)) |
| | First-run and error polish, alongside 025: the README as a first-run guide, the developer tools' help and exit codes, unavailable actions that say why, "Install everything this graph needs" with sizes and a free-space refusal, the bar when a run ends | [028](../specs/028-first-run-and-error-polish/spec.md) | approved 2026-12-05; in progress ([PR #98](https://github.com/cbgithub7/oneframe-lab/pull/98)): tasks 1 to 7 landed, AC1 to AC5, AC7 and AC8 pass; AC6 is waiting on a local session |
| | Run-ownership tests, beside [029](../specs/029-test-hardening/spec.md) | [032](../specs/032-run-ownership-tests/spec.md) | approved 2026-12-08 (spec committed in [PR #92](https://github.com/cbgithub7/oneframe-lab/pull/92)); not started |
| 7 | The editor, grown from step 3's page: a canvas, variants side by side, the three.js and Spark viewer; wiring aids as the owner decides (roadmap) | 031, "The canvas" | approved 2026-12-08 ([PR #94](https://github.com/cbgithub7/oneframe-lab/pull/94)) |
| 5 | Keep models loaded: a long-lived worker per runtime, sized by the load times steps 3 and 4 measure | 004 | not started |
| 8 | The rest of 003 (import, a movable store, a queue, the page's part), and packaging (installer, two-tier uninstaller, signing, updates) | new; packaging is spec 030, near a public release | not started |

## Waiting on a local session

What only real hardware can run, for `/local-session` (`.claude/skills/local-session/SKILL.md`)
to take up on the owner's PC, in this order; the owner picks which. Each item gives its branch,
its commands (run from the repo's root), what passing looks like and where its report goes, and
leaves this list in the PR that commits its report.

1. **Spec 023: two models side by side** ([spec](../specs/023-runs-at-once/spec.md), Verification).
   Branch: `lab/integration` (PR #79 merged 2026-12-08).
   On the GTX 1070, from a terminal outside Claude desktop's package: `npm start`; open the
   shipped graph, set Depth Pro to fp32 (the processor) and leave MoGe-3 on the card, and press
   Run to here on each, the second while the first goes.
   Passing: both end done, the second having started before the first ended, with each one's peaks
   and the free system memory before each. Report: `<date>-local.md`
   in a new `reports/` folder beside the spec.
2. **Spec 024's task 4, the refit of MoGe's working memory** (on
   `spec/024-larger-of`, [PR #84](https://github.com/cbgithub7/oneframe-lab/pull/84); the owner's
   GTX 1070 or another card). In a terminal outside Claude desktop's package, from the repo's
   root, on the data root spec 005's AC6 made (both runtimes installed, the files downloaded).
   The commands are spec 024's Verification, steps 1 to 5: make the 16 and 24 MP photos with
   `uv run --project engine --frozen python engine/tests/models/photos.py <the original>
   --megapixels 16 24 --out engine/tests/models`; `npm run bench:fit` on the 768 px, 1536 px and
   16 MP graphs for `moge3` and `moge2` at `resolution_level` 0, 5 and 9; fit the two parts into
   both manifests; run the same bench on the full photo and the 24 MP graph, which are never
   fitted on. Passing: every held-out run ends `done` and every card peak is at most its estimate
   (AC5; if 24 MP does not fit the card, the report names the largest size that ran), and on the
   full photo no estimate at levels 0, 5 or 9 is more than 15 % above its peak (AC6). The report
   is `<date>-local.md` in a reports folder under `specs/024-larger-of/`, with the bench's reports
   beside it, committed with the manifests. That change marks the spec done and takes this item,
   and the open item on MoGe's peak, out of the handoff.
3. **025 AC8 (GPU bench:fit for every size, memory model, Windows install and error-path report)**
   ([spec](../specs/025-segment-from-clicks/spec.md), Verification), next to 024's task 4. Branch:
   `spec/025-segment-from-clicks` ([PR #95](https://github.com/cbgithub7/oneframe-lab/pull/95)).
   On a real card, outside Claude desktop's package, after a free-space check on the target drive:
   `npm run bench:runtime -- sam2`, `npm run models:download -- segment.sam2 --all`, then
   `npm run bench:fit -- --graph <graph> segment.sam2 --set size=<each>` for the 768 px, 1536 px
   and full photo graphs, for every size. Passing: every run ends `done` and every card peak is at
   most its estimate; the figures fitted on the first two photos are checked on the full photo; the
   same Windows session installs, starts, and records the out-of-range click error path. The report
   is `<date>-local.md` in a reports folder under `specs/025-segment-from-clicks/`.
4. **028 AC6, the README alone on a clean Windows 10 machine**
   ([spec](../specs/028-first-run-and-error-polish/spec.md), Verification). Branch:
   `spec/028-first-run-and-error-polish` ([PR #98](https://github.com/cbgithub7/oneframe-lab/pull/98)). On a Windows 10 machine (or user account)
   that has never had the repo, with Node and uv from the README's winget line, in PowerShell,
   outside Claude desktop's package, after a free-space check: follow the README's quick start
   only, to a running app and the first graph's results; then record one error path, either
   `npm run diagnose -- --data <a folder under a file>` or a download with too little room.
   Passing: the app runs from the README alone, and the error path prints the stated message, with
   no stack trace, and the documented exit code. The report is `<date>-local.md` in a reports
   folder under `specs/028-first-run-and-error-polish/`.

The last item, the checks' times, was received on 2026-11-21: the engine's fast tier took
128.5 s against 276.5 s in full, so a turn's checks take about 3 minutes, not 5 and a half
([report](../specs/006-foundations/reports/2026-11-21-check-times-local.md)). Before it, on
2026-11-11 on the GTX 1070, spec 017's AC8 passed: first light from the page.
From a new data root outside Claude desktop's package, both runtimes were installed and both
models' files downloaded from the cards' offers. Depth Pro ran in 114.6 s at fp32 on the processor
and 13.2 s at fp16 on the card, and MoGe-3 in 22.7 s on the card, the two point clouds side by side
([report](../specs/017-first-page/reports/2026-11-11-local.md)). Before it, on 2026-11-06, spec
005's AC6 and AC7 passed: both runtimes installed and every peak on the full photo at most its
estimate ([AC6](../specs/005-first-models/reports/2026-11-06-ac6.md),
[AC7](../specs/005-first-models/reports/2026-11-06-ac7.md)), run by Grok Bot outside Claude
desktop's package. Before it, the owner put spec 005's photo in on 2026-11-04 (its task 10); on
2026-11-03, spec 005's spike passed, all 13 settings
([report](../specs/005-first-models/reports/2026-11-03-spike.md)); on 2026-10-30: spec 013's check on a card
([report](../specs/013-hard-coded/reports/2026-10-30-local.md)); on 2026-10-25: spec 010's probes on a card
([report](../specs/010-scheduler/reports/2026-10-25-local.md)) and the torch runtime's new lock
([report](../specs/001-runtime-manager/reports/2026-10-25-torch-lock-local.md)).

## Open, and in the way of the next steps

- **MoGe-3's refinement needs a newer card.** Its code imports FlexGEMM, built on Triton, which
  supports NVIDIA cards from compute 8.0 and publishes Linux wheels only; FlexGEMM runs only in
  MoGe-3's optional refinement, and the `moge` package requires it for every version. Spec 005's
  spike ran MoGe-3 without it (a stand-in for `flex_gemm`, `refine_steps=0`), and MoGe-2 from the
  same code, on the 1070 on Windows
  ([report](../specs/005-first-models/reports/2026-11-03-spike.md)). Spec 005's `depth.moge3`
  ships so, its refiner left unbuilt and every output's meta saying `refine_steps: 0`. The
  refinement itself is unverified until a card of compute 8.0 or newer reports.
- **MoGe's peak is a larger-of** ([AC7 report](../specs/005-first-models/reports/2026-11-06-ac7.md),
  finding 1): the larger of a part that grows with the level and one that grows with the photo,
  which a memory model's sum of terms over-estimates (at 7.2 MP, peaks of 79 to 80 % of the
  estimates at levels 5 and 9). Spec 024's form is in progress in
  [PR #84](https://github.com/cbgithub7/oneframe-lab/pull/84); this item stays until task 4's
  refit lands, on photos up to 24 MP. (Its finding 3, `bench:fit`'s report names, and the
  transport test's race it found are fixed: a report is named by card and node, never replaces
  another, and names the machine.)
- **A runtime install started from inside Claude desktop fails on the owner's PC** (2026-10-25):
  four times uv stopped with os error 32 on a folder it had just emptied, with uv 0.13.5 and
  0.12.20 and either lock, while the same installs from outside the package passed
  ([report](../specs/001-runtime-manager/reports/2026-10-25-torch-lock-local.md)). The
  local-session skill sends only footprint checks outside the package; whether installs go there
  too, and whether the engine's install should outlast such a refusal, is open.
- **Waiting on the owner:** `main` has no branch protection, so "only through a PR with green CI"
  is a convention (decided 2026-11-04 and again 2026-11-12; only the owner can set it). In the
  repository's Settings, Branches, add a rule for `main`: require a pull request before merging,
  and require the status checks `ubuntu-latest`, `windows-latest`, `models (cpu), ubuntu-latest`,
  `models (cpu), windows-latest` and `versions follow the policy`. It comes before Dependabot's
  minor updates may merge themselves.
