# OneFrame Lab: state, roadmap, draft specs, decisions (DRAFT for the Product Lead)

Prepared 2026-12-05 (US Eastern) from `github.com/cbgithub7/oneframe-lab` only, then updated the
same day as Cody's decisions, QA and UX reviews, and PR status landed. Nothing was opened,
commented, pushed or changed on GitHub; the repo was cloned read-only to `/workspace/oneframe-lab`
(main at `84f413f`, 2026-11-21 12:43 EST). `lab/integration` now exists at the same commit.
Specs 025–029 are written under `/workspace/oneframe-lab-pl/specs/` in the repo's format; they
are not in the GitHub repo yet. No other project of Cody's is mixed in.

All times are US Eastern (EST, UTC-5 at these dates), converted from GitHub's UTC.

**Update (Sat Dec 5, late morning ET).** Cody approved 025–027 as a batch and settled the
direction questions. Test counts on main: `npm test` reports 73 Node tests (the earlier "100"
overcounted); test-guard counts 788. The 023 hardware session (Depth Pro + MoGe-3 side by
side) is parked until the RTX 5080 GPU session.

**Update (Sat Dec 5, 11:43 ET).** Cody's decisions: the #79 fix-up goes to Fable once the
spec 024 agent finishes (one Fable at a time; #79 stays unmerged until that lands and passes
review); spec 028 is approved to run alongside 025; spec 029 is approved to run after 026 and
027 (the QA Lead reviewed the draft at 11:50 ET; those edits are folded); Node policy changes
to track Electron's bundled Node (chore brief:
`/workspace/oneframe-lab-pl/chores/node-policy-track-electron.md`; must land before Dec 14);
Install UX is both kinds of button, one labelled "Install everything this graph needs" plus
the per-card Install buttons. Engine statement coverage, measured by QA (Linux, Python 3.15.2,
full `pytest engine` including `real_uv`): **90.22 % on main `84f413f` (7482/8293)**,
**90.29 % on 023 `13ca90f` (7672/8497)**; `usage.py` **51.61 % (48/93)** on main.

---------------------------------------------------------------------------------------------------

## Part 1. Where the project stands

### 1.1 What it is, and its stated goals

Correction to the brief: it is not "a Python project" alone. It is an **Electron app (JS, 47 files,
about 3.4k lines in `app/`) around a Python 3.15 engine run by uv (about 14.5k lines in
`engine/src`, 16.2k lines of tests)**, with model "nodes" declared by `node.json` manifests and run
in per-family Python runtimes (`runtimes/`). MIT for the app's own code.

Stated goals (README, `docs/handoff.md`, `AGENTS.md`):

- A local playground for making 3D from **one photo**. A person builds a graph of nodes, saves it,
  shares it, and compares results side by side. Everything is a node; nothing is hard-coded.
- **Two loops.** *Generate*: photo to a depth scene, mesh, splat, or segmented objects placed in a
  scene; at its fullest, "a world from one image" (environment as a splat, objects as meshes placed
  by depth, with sound; sound is in scope since 2026-10-05). *Improve*: photo or first result
  rendered along a camera path, synthesised extra views, reconstruction, a better result compared
  with the first.
- Personal, free, non-commercial and **local only**: no hosted models, no accounts, no network
  during a run; weights download only when the person presses Download. Non-commercial model
  licences are fine; licence data is shown, never used to block.
- v1 platform: Windows or Linux on x86-64, NVIDIA card or processor. Works for any machine from no
  GPU up; hardware choices come from what the machine reports, never a card name. The owner's
  GTX 1070 (8 GB, compute 6.1) is the only card tested on and "never the target".
- **A public release is a goal** (owner, 2026-10-03).

### 1.2 What is built and working (merged to `main`)

Specs 001 to 022 are done (64 merged PRs, see 1.6). In capability terms:

- **Engine core:** manifests, typed ports with facets (`Image`, `Mask`, `Depth`, `PointMap`,
  `Camera`, `Normals`, `Mesh`, `GaussianSplat`, `Scene`, `Audio`, `Clicks`, ...), graph planning with
  converters, content-addressed cache, scheduler (in-process or per-run process), NDJSON server,
  one failure model, journals, `diagnose`.
- **Runtimes (001):** torch builds planned from what the machine reports, install, remove, bench.
- **Fit to memory (002, 024 pending):** a memory model per node, fit before each load, learned
  corrections per machine, `bench:fit`.
- **Model store (003 core):** pinned files by sha256, healing downloads, offline runs via `ctx.file`.
- **Three real model nodes (005):** `depth.depth_pro`, `depth.moge3` (no refinement), `depth.moge2`;
  plus `source.image`, `source.clicks`, `convert.depth_to_points`. Measured on the GTX 1070: Depth
  Pro 114.6 s fp32 on the processor and 13.2 s fp16 on the card; MoGe-3 22.7 s on the card.
- **Graph model 2 (019 to 022):** vocabulary/contract files, structured JSON params, **collections
  and "for each"** (`Mask*`), **run up to a node**.
- **The first page (015 to 018, 017):** a graph opened, edited, saved and run; Run, Run to here and
  Stop; Install/Download offered from a failure's kind; viewers by port type (image, depth, point
  cloud with linked cameras, camera) side by side; one sandboxed door to the engine with a
  declared protocol; a first e2e test that starts the app.
- **Process machinery:** specs with acceptance criteria, a test guard (no test removed without a
  spec line), docs check, version-policy check with dated exceptions, Claude Code hooks and
  `/cloud-session` and `/local-session` skills.

First light (Depth Pro and MoGe-3 from the page, side by side) passed on the GTX 1070 on 2026-11-11
(spec 017 AC8 report).

### 1.3 In progress or half-done

| Item | State |
| --- | --- |
| **Spec 023, several runs at once** (a slot per device) | **Implemented in open PR #79** (opened 2026-11-21 13:17 EST; 10 commits, +1431/-144, 25 files; mergeable, CI on head `13ca90f` green; PR says AC1 to AC8 pass, 720 engine tests locally). Waiting only for the owner to merge. On `main` the spec still says `Status: approved`, and the handoff still says "023 is next". It ends step 3c. |
| **Spec 024, memory model's larger-of** | Approved 2026-11-21, **not started** (no branch). Tasks 1 to 3 are code and CI-testable; its last task needs a real card (GTX 1070 or other) to refit MoGe and write the report (AC5, AC6). |
| **Handoff and README are stale** | `docs/handoff.md` says "State (2026-11-11)" and "023 is next"; the README status paragraph stops at spec 017 and does not mention 019 to 022. The handoff is 155 lines / about 3,200 words against a target of about 80 lines set by the 2026-11-07 review. |
| **Dependabot backlog** | Still open: #76 (engine: numpy, pytest, ruff) and #81 (npm group: playwright, @types/node, electron, eslint), targeting `lab/integration`. #82 merged the setup-node / setup-uv pins; #80 was closed as superseded. Earlier Dependabot PRs #73, #55, #54 and ten others were closed unmerged (superseded). |
| **Not started, in the handoff's order** | 3b model-store view per runtime (TripoSR needs it); step 4 SAM 2.1 and an object generator with a compiled extension; step 5 spec 004 keep-models-loaded worker; step 6 Improve-loop spike (waiting on an RTX 5080 the owner may reach; no rented GPU, decided 2026-11-05); step 7 the editor proper; step 8 rest of 003 plus packaging. |

### 1.4 Known bugs and tech debt (from `docs/roadmap.md`, `docs/handoff.md`, reviews)

Functional / correctness:
- **MoGe-3's refinement is unverified**: needs compute 8.0+ and FlexGEMM (Triton, Linux wheels only);
  ships with `refine_steps: 0` and a stand-in. Resolving it needs a newer card and probably WSL.
- **Depth Pro's fp32 card figure is the spike's** (allocated, not reserved memory); the safety margin
  is hiding the shortfall. "Derive the margin again" must wait for a measurement on a larger card.
- **Precision has no speed model**: the fit can pick fp16 on a card where it is far slower.
- **Memory model over-estimates MoGe** (sum instead of larger-of): up to 27 % high, so small cards
  lose quality; this is spec 024.
- **A runtime install started from inside Claude desktop fails on the owner's PC** (uv os error 32,
  an MSIX-package effect); all hardware steps now run outside it. The local-session skill still
  only sends footprint checks outside. Packaged builds as MSIX would redirect writes the same way.
- From the spec-006 review: a `memory` failure says `retry` even when the node can never run on this
  machine; step logs unbounded during a run; disk and lock errors reported as engine bugs; on
  Windows a library cache outside `child_env`'s variables still goes to the profile; a runtime
  node is not protected from remove/reinstall by another process.
- **The cache has no size cap.** `progress` / `runtime.progress` / `model.progress` events have
  inconsistent field names (the protocol is now declared, but not unified).
- Windows: killed processes release locks late; Ctrl+C under `npm run` returns the prompt early.
- Page: "the card" for GPU index 0 is ambiguous on two-card machines (noted in PR #79).

Process / hygiene:
- **`main` has no branch protection**; "only through a PR with green CI" is a convention
  (owner decision pending since 2026-11-04).
- **`main`'s push CI is red** on one job: "versions follow the policy" / "Pins are current", on every
  main push since 2026-11-21 (#77 merge, #78 merge) and the weekly job on Mon 2026-11-30 14:27 EST.
  Cause: `npm run versions` fails when a pin is behind latest for more than 14 days with no
  exception. Reproduced locally on 2026-12-05: 5 pins fail (numpy 2.5.4 vs 2.5.5, pytest 9.1.1 vs
  9.2.0, ruff 0.17.2 vs 0.17.6, actions/setup-node v7.1.0 vs v7.2.0, astral-sh/setup-uv v10.3.3 vs
  v10.4.2); electron, playwright, eslint, globals, @types/node, uv and Node are in the grace period. The fix is merging the green
  Dependabot PRs (#76, #80, #81), after which newer releases will keep arriving weekly.
- `npm run versions` does not read runtime locks; a runtime's torch pin is checked by hand.
- The docs check proves paths, links and lengths only, not what docs say.
- The owner's review queue is the bottleneck (the 2026-11-07 review's own verdict).
- 1,270-word `AGENTS.md` (target was trimmed once; now over again).
- No Issues were ever used (0 issues; all 81 GitHub items are PRs). Many merged branches remain
  on the remote (`spec/0xx-*`, `claude/*`, `fix/*`, `docs/*`, and 4 dependabot branches).
- Roadmap's parked items: wiring aids and goal search, verification label per node, `.spz`/`.obj`
  export, token handling before any gated model, chosen-root checks (long paths, OneDrive, FAT32),
  licence pages opening in the browser, notices/signing/installer/accessibility baseline.

### 1.5 Tests and CI status

- **Tests on main:** test-guard counts **788**. `npm test` reports **73 Node tests** (an earlier
  figure of 100 overcounted fixture strings, `RegExp.test(` and Playwright). Four Playwright
  cases on main. Engine collected cases on main were previously listed as 711 functions/IDs;
  PR #79's clean local run was 723 pytest, 74 Node, 5 Playwright (test-guard 802 on that PR).
  Plus hardware reports under `specs/*/reports/` (GTX 1070). Lint/type unchanged.
- **CI** (`.github/workflows/checks.yml`, `versions-weekly.yml`, Dependabot): jobs on
  windows-latest and ubuntu-latest: engine checks, `npm run check`, Playwright e2e, test guard;
  `models (cpu)` on both OSes; `versions follow the policy` (full pin check on `main` / weekly;
  PRs run `--rules-only`).
- **Status now (late morning 2026-12-05 ET):** `lab/integration` exists (created from `main`
  at `84f413f`). [PR #82](https://github.com/cbgithub7/oneframe-lab/pull/82) is merged into
  it (all five checks green, including both `models (cpu)` jobs); #80 is closed as superseded.
  Remaining M0 work: #76, #81, the #79 fix-up (after the 024 agent finishes), the Node
  policy chore (track Electron's bundled Node, before Dec 14), and protecting `main`.
  #79 is changes-requested (blocking bug + races); QA withdrew approval until the fix-up.
  #76 must still land for a green full `npm run versions`. `main` versions job remains red
  on stale pins; the Node 24 vs LTS 26 grace (ending about Dec 14) is resolved by the
  policy change, not by bumping to Node 26. Last main commit 2026-11-21 12:43 EST.

### 1.6 Open and closed issues and PRs

- **Issues: none, ever** (open or closed).
- **Open PRs (as of late morning 2026-12-05 ET):** #79 spec 023 (changes requested, QA approval
  withdrawn); Dependabot #76 and #81, targeting `lab/integration`. #82 is merged into
  `lab/integration`; #80 is closed as superseded.
- **Closed PRs (77): 64 merged**, 13 closed unmerged (all Dependabot, superseded). Merged feature
  PRs, newest first: #78 spec 022, #77 021, #75 020, #74 019 (2026-11-20/21), #72 decisions of the
  2026-11-07 review, #71 specs 019 to 024 drafted, #70 and #69 spec 017 (first page), #67 018, #66
  016, #65 015, #63 review of 2026-11-07, #60 and #61 spec 005 (first models), #58/#59 step-3 specs
  and rules, #51 to #35 specs 014 down to 008, #28 007, #16/#20/#22 003, #7 006, #5 002, #3 001, #1
  foundation.
- Branches: ~18 remote branches, most already merged.

### 1.7 Recent commit history (main, US Eastern)

504 commits since the first on 2026-09-28; authors: "Claude" 370, cbgithub7 133, dependabot 1. Most
recent:

| When (ET) | Commit |
| --- | --- |
| 2026-11-21 12:43 EST | `84f413f` Merge spec 022: a run up to a node (#78) |
| 2026-11-20 23:10 EST | `0f3f467` Spec 022: done (PR #78); the handoff |
| 2026-11-20 23:07 EST | `677bcdf` spec 022 task 6: /code-review fixes |
| 2026-11-20 22:51 EST to 23:01 EST | spec 022 tasks 1 to 6 (graph walk, plan up to steps, `upto` through scheduler/server/protocol, Run to here on every card, e2e, docs) |
| 2026-11-20 22:50 EST | `d6356cf` Merge spec 021: collections and "for each" (#77) |
| 2026-11-20 21:16 EST to 21:51 EST | spec 021 tasks 1 to 7, plus #72 (review decisions) and #75 (spec 020) merges |

The pace is in bursts: specs 019 to 022 were implemented and merged in about 14 hours on 2026-11-20 to
21 once approved. The slow part is the owner's approval and merge step, not implementation.

---------------------------------------------------------------------------------------------------

## Part 2. The repo's spec format (precisely)

**Process** (`specs/README.md`, `AGENTS.md`): every change larger than a small fix starts as a spec.
Four stages: 1 Specify (`spec.md`, agent drafts, an agent reviews; **owner sets approval once**),
2 Tasks (`tasks.md`), 3 Implement (hooks + CI), 4 Validate (PR checks every AC by name; owner merges).

**Location and naming:** `specs/NNN-short-name/spec.md` and `tasks.md`, numbered as created
(001..024 so far; **next free number is 025**; 004 is reserved for "keep models loaded" and 003's
second part is unnumbered). Start by copying `specs/_template/`. Hardware reports go in
`specs/NNN-name/reports/<date>-local.md`; spikes in `specs/NNN-name/spike/`.

**Limits** (held by `npm run check`): aim 150 lines, never over 200 for a spec not yet done (the
"Decisions taken" section is not counted); only the owner can allow more
(`Length allowed: N lines (the owner, <date>)`). **At most 8 acceptance criteria**, each one check;
a criterion that hides a list is several. The limits are on the document, never the design: more
work means two specs. Mechanisms (retries, timeouts) belong in code and tests, not the spec. How
the work went belongs in the PR, not the spec.

**`spec.md` skeleton** (from `specs/_template/spec.md`, and used verbatim by 019 to 024):

```
# NNN: Title

Status: draft            (draft | approved | in progress | done (PR #n) | dropped)
Owner approval: (date, once approved; later "with 019 to 024 as one decision; every open question answered as recommended (date)")

<intro paragraph: place in a series, what review/finding it comes from, what it needs before it>

## Problem
## Requirements        (numbered statements; bold lead-in per item, e.g. "1. **Several runs go at once** (open question 1). ...")
## Acceptance criteria (- [ ] ACn: `test_name` (`test_file.py`): <the check, concrete and able to fail>)
## Design              (files touched and why, mechanisms, risks and what catches them)
## Tests               (- Added: ...  - Removed: none  - Renamed: none)
## Verification        (which AC is checked how; hardware steps = exact commands + the report they write)
## Decisions taken     (reversible agent choices, one line each: the choice and its reason)
## Out of scope        (what it does not do, and which later spec does)
## Open questions      (only what the owner must decide; answered before approval)
```

**How acceptance criteria are written:** `- [ ] ACn: <test name in backticks> (<file>): <check>`,
naming the test function and file, or a CI job, or for hardware "a report from a real card, named in
it". Good = "Planning a runtime for compute 6.1 with driver 560 picks the cu126 build (unit test)";
bad = "Picks a sensible torch build". Each states how it fails today where relevant. Examples from
spec 023:

```
- [ ] AC1: `test_two_runs_go_at_once_on_different_devices` (`test_server_and_nodes.py`): with test
  nodes that hold until released, a run whose step is on the processor and one whose step is on a
  card have both said `node.start` before either is released. Fails today: `busy`.
- [ ] AC8: "a second run waits for the device and says so" (`tests/e2e/first-page.test.js`, in CI): ...
```

`tasks.md`: `# NNN: Tasks`, then "Each task leaves `npm run check` and `npm run engine:check` green.
Tick as they land." and `- [ ] 1. **Bold title.** detail`, written after approval.

Other rules that shape a spec: a **model node alone needs no spec** (manifest, code, a processor test
with the collected list from `test-guard.js --write`, and a `bench:fit` report from a real card); a
**new runtime family, an engine/app/contract change, or a licence question needs a spec**;
tests removed/skipped/renamed need `- Removed:` / `- Renamed:` lines; "The owner decides product
behaviour, licences and money, the platform matrix, data formats hard to change, and the rules in
AGENTS.md; everything else an agent decides and logs under Decisions taken."

---------------------------------------------------------------------------------------------------

## Part 3. Prioritized roadmap (updated 2026-12-05)

The repo already has a numbered order (handoff steps 3c, 3d, 3b, 4, 5, 6, 7, 8). This roadmap
keeps it, regroups it into milestones, and adds the gaps the handoff does not name. Principle:
**finish the Generate loop end to end before the Improve loop.**

**M0 order (Cody, 2026-12-05 11:43 ET):** spec 024's agent runs first; the #79 fix-up goes to
Fable once that agent finishes (one Fable at a time). #79 stays unmerged until the fix-up
lands and passes review, then 023 merges into `lab/integration`. Spec 024 tasks 1–3 can run
in that window. Spec 028 is approved to run alongside 025, after 023 is merged. Rationale for
not stacking 028 on unmerged 023: 028 builds on 023's run and status-bar code.

**M0. Close step 3c and clear the versions queue** (days)

- **#79 fix-up, then merge 023.** Changes requested: a blocking bug (a late-starting older run
  takes back a newer run's cards; the status bar follows the wrong run, `run-view.js:191-203`)
  and four races (a waiting step can still start as Stop lands; a Windows unlink can leave files
  marked in use; a journal can be pruned before it is registered; shutdown can join a thread that
  has not started). The same fix-up also takes UX items 1 and 2 (the 9th-run refusal, and
  "Stop all" / "Starting another run…" / "The runs were stopped.") and the card-0 naming fix
  and its test. QA has withdrawn approval until the fix lands, with a regression test required
  for each of the five problems plus these UX items. The 023 hardware session (Depth Pro +
  MoGe-3 side by side) is parked until the RTX 5080 GPU session.
- **`lab/integration`** exists, created from `main` at `84f413f`. Approved, green PRs merge there;
  Cody merges to `main` at milestones. Protecting `main` still needs Cody's hand and remains
  outstanding M0 work.
- **Pin and dependency chores, all targeting `lab/integration`:**
  - [PR #82](https://github.com/cbgithub7/oneframe-lab/pull/82) (`setup-node` v7.2.0,
    `setup-uv` v10.4.2) is **merged**; all five checks were green, including both
    `models (cpu)` jobs. #80 is **closed as superseded** (it only went to setup-uv 10.4.0).
  - Remaining: [PR #76](https://github.com/cbgithub7/oneframe-lab/pull/76) (numpy 2.5.4→2.5.5,
    pytest 9.1.1→9.2.0, ruff 0.17.2→0.17.6) must land before the full `npm run versions`
    check goes green (PR CI is rules-only), and Dependabot #81 (npm group). Future patch and
    minor bumps auto-merge once checks pass, as already decided.
- **Node policy (owner decision 2026-12-05):** track Electron's bundled Node, not the latest
  Node LTS. Electron 45.2.3 bundles **Node 24.22.2**. Today `.node-version` and `engines.node`
  are `24.22.1` / `>=24.22.1`. The versions check still compares Node to the current LTS
  (26.x), which is in grace until about **Mon Dec 14, 2026**. The fix is the policy change
  (and aligning the pins to 24.22.2), not a bump to Node 26 and not a `versions.json`
  exception. Chore brief: `/workspace/oneframe-lab-pl/chores/node-policy-track-electron.md`.
  Must land before Dec 14.
- **Spec 024 tasks 1–3** after 023 is merged; task 4 (refit on a real card) waits for a local
  session, scheduled with the RTX 5080 work, with a free-space check on D: first.
- Outcome: green integration branch, 023 actually mergeable, Node policy following
  Electron's bundled Node, graph model 2 complete.

**M1. First-run polish, then objects from clicks (handoff step 4, first half)**

- **028** (first-run and error polish, approved) runs **alongside 025** (SAM 2.1), after 023
  is merged.
- Then **026** (clicks and masks on the photo) and **027** (model-store view per runtime).
- Then **029** (test hardening, approved to run after 026 and 027; QA's 2026-12-05 review is
  folded into the draft). Engine coverage floors use QA's measurements: 90.22 % on main
  `84f413f` (7482/8293) and 90.29 % on 023 `13ca90f` (7672/8497); `usage.py` 51.61 % (48/93).
  No JS coverage floor in 029.
- Outcome: a person can start from the README on Windows, click objects on a photo, and see
  masks; the store can serve a multi-file model; tests are harder to regress.

**M2. An object becomes a mesh, and joins the scene (steps 3b and 4, second half)**

- After 027: an object-to-mesh node (**TripoSR first**, a new runtime family with a compiled
  extension; **Hunyuan3D later** as an optional node), a **Mesh viewer** (GLB, three.js), and
  a **place-in-scene** node (`Scene` type: frame, scale).
- Outcome: depth scene plus segmented, meshed objects placed in it.

**M3. The splat half, and a world you can look at (steps 4/7 viewers)**

- A GaussianSplat generator, the Spark splat viewer, scene composition, export nodes. Sound
  last in this milestone and cuttable.
- Outcome: the Generate loop at its fullest.

**M4. Fast and pleasant to use (steps 5 and 7)**

- Spec 004 (long-lived worker) and the editor proper, as before.

**M5. The Improve loop (step 6 and after)**

- Spike on the RTX 5080 (also MoGe-3 refinement and Depth Pro's fp32 card figure, and the
  parked 023 side-by-side session). An **optional, clearly labelled WSL or Linux-only path**
  is allowed for Improve nodes. Then camera-path render, view synthesis, reconstruction,
  compare view.
- Deferred until later, not in 028: an end-user CLI, and a light theme.

**M6. A public release (step 8)**

- **Spec 030 (outline only):** packaging and release. Installer versus a portable build is an
  **open question**, not a decision. Must not bundle weights. Also: notices for third-party
  code, a cleared product name (start the name check now), user documentation, accessibility
  baseline, root checks, licence pages that open, the rest of 003 (import, a movable store, a
  queue). Licences are shown, never used to block; the default model is a permissive one
  (MoGe).
- Outcome: someone who is not Cody can install it and make 3D from a photo.

Gating facts: M1 to M3 are buildable without a big GPU; only measured memory models and
per-card reports need the GTX 1070 or the 5080. Sequencing risk is the owner's approval
bandwidth and the #79 fix-up landing cleanly.

## Part 4. Draft specs

**Canonical drafts** (repo format, under `/workspace/oneframe-lab-pl/specs/`):

| Spec | Folder | Status | Notes |
| --- | --- | --- | --- |
| 025 Segment from clicks: SAM 2.1 | `025-segment-from-clicks/` | draft (batch approved 2026-12-05; UX 11:45 ET wording folded, awaits re-approval) | SAM 2.1 only if the pinned licence is permissive; free-space check; UX messages |
| 026 Clicks on the photo, masks on the photo | `026-clicks-and-masks-page/` | draft (same re-approval) | Keyboard/pointer, mask viewer, starter graph; `MASK_BUDGET` provisional |
| 027 The model store's view per runtime | `027-store-view/` | approved 2026-12-05 | TripoSR is the first consumer; gated repos refused for now |
| 028 First-run and error polish | `028-first-run-and-error-polish/` | approved 2026-12-05, runs alongside 025 | After 023; UX wording folded; both install buttons; #79 items out of scope |
| 029 Test hardening | `029-test-hardening/` | approved 2026-12-05, runs after 026 and 027 | QA review folded; 90 % engine floor; no JS floor; no #79 fix-up tests |
| 030 Packaging (outline only, M6) | (roadmap only, no spec file yet) | not started | Installer vs portable is an open question; never bundle weights |

The inline 025–027 text that follows is the **first draft** as sent for the 2026-12-05 batch.
Do not implement from it; implement from the folders above.


### 4.1 Draft spec 025

```markdown
# 025: Segment from clicks: SAM 2.1

Status: draft
Owner approval: (date, once approved)

The first of two specs for handoff step 4's first half (segmentation); [026](../specs/026-clicks-and-masks-page/spec.md)
puts it on the page. It gives the first consumer to what 020 and 021 built: `source.clicks`,
`Clicks`, `Mask*` and "for each", none of which has a node that takes or makes them yet. It needs
none of 023 or 024 (it is fitted by `bench:fit` as the MoGe nodes were).

## Problem

Generate's "segmented objects placed in a scene" has no first step: the project has depth nodes only.
A person cannot say "this object" and get a mask, so nothing downstream (object meshes, placement,
repair) can be built or tested, and the collections work of 021 has been shipped without a real
model behind it. SAM 2.1 is the standard click-and-box segmenter and runs on the GTX 1070 and on
the processor.

## Requirements

1. **A node `segment.sam2` takes a photo and clicks and gives one mask per object**: inputs `image:
   Image` and `clicks: Clicks`; output `masks: Mask[kind=binary, marks=object]*`, in an order the
   clicks fix, each at the photo's size, `trust: predicted`, with the model's score in the item's meta.
2. **What makes an object** (decision taken): each box is one object, the points inside it refine
   it; the points outside every box together make one more object, if there are any. Positive points
   add, negative points remove.
3. **Clicks made on another photo are refused before any weights load**, naming both sizes
   (`Clicks` carries `width` and `height`).
4. **No clicks gives an empty collection**, done, with nothing run on the card.
5. **A new runtime family `sam2`**, on `runtimes/torch`'s torch pin and builds, from wheels and a
   sha256-pinned source archive only: the install compiles nothing, on Windows and Ubuntu.
   SAM 2's optional compiled kernel is not built **[verify it is optional in the pinned commit]**.
6. **Checkpoints pinned by `models:pin`** for sizes chosen by a `size` param (`files_by`); the
   default is `small` (decision taken). Memory model fitted on a real card by spec 005's rule.
7. **CI's `models (cpu)` runs it**: `run_on_cpu.py` learns to feed a node that needs clicks, found
   by port type through a `Clicks` source, still naming no node or runtime (spec 013), and checks
   each mask against the photo's size instead of the depth range.
8. **Licences stated**: code and weights licence read from the pinned repo and model card into the
   manifest's `licence` (expected Apache-2.0 for both **[verify]**), and the node's `_sources`.

## Acceptance criteria

- [ ] AC1: `test_the_segmenter_declares_clicks_in_and_masks_out` (`test_model_nodes.py`): the manifest
  loads; `graph.fits` offers `source.clicks.clicks` to `segment.sam2.clicks` and
  `source.image.image` to `segment.sam2.image`; its `masks` output is a `Mask*` collection.
- [ ] AC2: `test_clicks_for_another_photo_are_refused_before_loading` (`test_model_nodes.py`): clicks
  with width/height unlike the photo's end the step in the graph's failure kind naming both sizes,
  and the node's `load` is never called.
- [ ] AC3: `test_no_clicks_gives_an_empty_collection` (`test_model_nodes.py`): a run with no points
  and no boxes ends `done` with zero items and no `node.fit`.
- [ ] AC4: `test_a_runtime_for_sam2_plans_for_every_machine` (`test_runtime_plan.py`): planned for no
  card and for compute 6.1, 8.9 and 12.0 it picks a build each (the torch family's rule) and lists
  no source that needs compiling; `npm run runtime:check -- --every-runtime` passes in CI.
- [ ] AC5: "a box on the 512 px photo's subject gives one mask" (`run_on_cpu.py`, CI `models (cpu)` on
  Windows and Ubuntu, real weights): one item, the photo's size, binary, covering at least 30 % of
  the box and at most 10 % of its pixels outside it **[thresholds to be set from the spike's run]**.
- [ ] AC6: "two boxes and a stray point give three masks in order" (same job): three items, boxes
  first, in the order given.
- [ ] AC7: `test_run_on_cpu_feeds_a_node_that_needs_clicks` (`test_model_photos.py` or
  `test_model_nodes.py`): the tool's graph builder wires a `Clicks` source by port types and still
  passes `test_no_engine_module_names_a_runtime_a_node_or_the_tests`.
- [ ] AC8: a `bench:fit` report from a real card, named in it (the owner's GTX 1070 or another), for
  every `size` on the 768, 1536 px and full photos: every run ends `done` and every card peak is at
  most its estimate; the figures fitted on the first two are checked on the full photo.

## Design

**Node** (nodes/segment.sam2/): `node.json`, `node.py:load/run`; `run` gets `ctx.items` for nothing
and emits with `ctx.output_item` (021). **Runtime** (runtimes/sam2/): `runtime.json`, `pyproject.toml`,
`uv.lock`, a stand-in for anything not installable, and a `ruff.toml` for its Python, as `moge`.
**Tool**: `run_on_cpu.py` builds each node's inputs from its input port types: Image from the photo
node, `Clicks` from `source.clicks` with a box set from a sidecar next to the photo (the photo's
`photo-512.box.json`, committed). **Docs:** nodes.md (a collection output in practice), handoff.
Risks: SAM 2's video-oriented code pulls dependencies the image path does not need (the runtime
pins only what the image predictor imports); mask size on a 24 MP photo (the node works at the
model's input size and resizes masks back: memory model's pixel term catches it).

## Tests

- Added: the tests named above, a `Clicks`-bearing fixture next to `photo-512.jpg`, and the
  collected list from `node scripts/test-guard.js --write`.
- Removed: none
- Renamed: none

## Verification

AC1 to AC4 and AC7 are in `npm run engine:check`, in CI on Windows and Ubuntu. AC5 and AC6 are CI's
`models (cpu)`. AC8 needs a card: a local session (`/local-session`), outside Claude desktop's
package, `npm run bench:runtime -- sam2`, `npm run models:download -- segment.sam2 --all`, then
`npm run bench:fit -- --graph <graph> segment.sam2 --set size=<each>` for each photo graph, the
report committed under specs/025-segment-from-clicks/reports/. A cloud session marks AC8 "pending
hardware".

## Decisions taken

- Boxes are objects, points refine, stray points make one extra object: the simplest rule that
  gives a person every case SAM supports without a second input port.
- Default size `small`: the middle of the range on a card of 8 GB; the fit moves it for others.
- Masks are binary only in this spec (a soft mask is a later facet value): the `Mask` type allows it.
- No video, no automatic "segment everything" mode: those are other nodes.

## Out of scope

- Placing clicks on the photo and showing masks: spec 026. Turning a mask into a mesh: M2's specs.
- SAM 2's video predictor, automatic mask generation, and any text-prompted segmenter.

## Open questions

1. **Licence and weights.** SAM 2.1's code and weights licence read at the pinned revision; expected
   Apache-2.0, which is more permissive than Depth Pro's. Recommended: accept, as for MoGe.
```

### 4.2 Draft spec 026

```markdown
# 026: Clicks on the photo, masks on the photo

Status: draft
Owner approval: (date, once approved)

The second of two specs for handoff step 4's first half; it needs [025](../specs/025-segment-from-clicks/spec.md)
for a node that takes clicks and makes masks, and builds on 017 (the page), 020 (the `Clicks`
shape) and 021 (a pane shows one item of a collection at a time).

## Problem

`source.clicks` is a JSON text box (020), so a person must type pixel coordinates to use a
segmenter, and the page has no viewer for `Mask`, so a result of 025 shows as nothing. The editor's
promise, "a person builds a graph and compares what it makes", does not yet reach segmentation.

## Requirements

1. **A viewer for `Mask` and `Mask*`**: the mask drawn over the photo it is aligned to, with an
   outline as well as a tint (never colour alone), an opacity control, one item at a time in
   021's pane for a collection, and the item's score/meta when it has one.
2. **Place clicks on the photo**: on an Image pane whose graph has a `Clicks` param, a click adds a
   positive point, a modifier-click or a mode toggle a negative point, a drag a box. Each is listed
   and removable. The param is written through the page's existing edit path as `Clicks` with the
   photo's own `width` and `height`.
3. **Pixels are the photo's, not the screen's**: placement is exact at any zoom, window size and
   display scale, and for a photo larger than the viewer shows.
4. **Which photo**: the Image the Clicks consumer takes, found from the graph by port types, never
   by node name (AGENTS.md: nothing hard-coded). When none is wired, the control says so.
5. **Keyboard and screen reader**: every control reachable and named; a crosshair moved by arrow
   keys and placed by Enter does everything a pointer does; focus shown (the page rule).
6. **The change re-runs only the segmenter**: editing clicks and pressing Run (or Run to here)
   answers everything else from the cache (existing behaviour; asserted).
7. **A shipped starting graph** `graphs/objects-from-clicks.json`: photo, clicks, segmenter, with
   the masks shown, as data (the graph is the person's; nothing depends on it).
8. **Budgets**: input answered within 100 ms; a mask over a 24 MP photo is drawn from a downsized
   texture within a named point/memory budget kept in code (the page rule).

## Acceptance criteria

- [ ] AC1: "a click maps to the photo's pixels at any zoom" (`tests/app/page.test.js`): display
  coordinates, zoom, pan, letterbox and device pixel ratio in; the photo's pixel out, for three
  zoom/ratio combinations including a photo larger than the viewer.
- [ ] AC2: "placing a point, a negative point and a box writes a valid `Clicks` param"
  (`tests/e2e/first-page.test.js`, CI): after pointer actions on the photo, the saved graph's param
  passes the `Clicks` shape with the photo's width and height.
- [ ] AC3: "the same clicks can be placed from the keyboard" (`tests/e2e/first-page.test.js`): arrow
  keys and Enter make the same param as AC2's; every control found by role and name.
- [ ] AC4: "a mask collection shows one item at a time over its photo" (`tests/e2e/first-page.test.js`,
  with a test node that makes masks): three items, next/previous by keyboard, overlay present with
  an outline, opacity control changes the tint's alpha.
- [ ] AC5: `test_the_clicks_photo_is_found_by_port_types` (tests/app/graph-model.test.js or
  `page.test.js`): in a graph with two photos, the control targets the one wired to the Clicks
  consumer; with none wired it reports that, and no node name is mentioned in the code (the
  existing hard-coding test still passes).
- [ ] AC6: "changing clicks re-runs only the segmenter" (`test_scheduler.py` or e2e): after a run,
  changed clicks run the segmenter once and answer the photo and other steps `node.cached`.
- [ ] AC7: `test_every_shipped_graph_is_valid_and_fits` (existing graph tests, now covering
  `objects-from-clicks.json`): it loads and `graph.fits` accepts every edge.
- [ ] AC8: a hardware report (GTX 1070 or other, named): from `npm start` on a fresh data root, the
  shipped graph opened, one box placed with the pointer, Run, the mask drawn, within the stated
  budgets, with 025's weights downloaded from the page's offer.

## Design

`app/renderer/` gains `viewers/mask.js` (by port type, as `depth.js`) and `clicks-editor.js`;
the coordinate mapping is a pure function in `graph-model.js` so AC1 is a node test. Masks are read
by key through `oneframe-value://` (the one door); nothing holds a path. A downsized texture is
used for display only; the stored mask is untouched. The page's list of controls and its types come
from the existing config; no engine change, no contract change, so no new `protocol.json` method.
Risks: pointer maths on high-DPI Windows scaling (AC1 covers ratios); e2e flake on drag (the test
drives synthetic events with deadlines that name what they wait for, spec 014's rule).

## Tests

- Added: the tests named above, a masks-making test node and graph in `tests/app/fixtures/`.
- Removed: none
- Renamed: none

## Verification

AC1 and AC5 in `npm run check`; AC2 to AC4 in `npm run e2e` (CI on Windows and Ubuntu; locally
`xvfb-run -a npm run e2e`); AC6 and AC7 in the engine tests; AC8 a local session with `/local-session`,
its report under specs/026-clicks-and-masks-page/reports/.

## Decisions taken

- A box and points are placed on one photo at a time: matches 025's rule that clicks carry one
  photo's size.
- Negative point by modifier-click plus a visible mode toggle, so touch and keyboard users are not
  left out.
- Masks are shown as overlay only; a side-by-side "cut-out" view is later.

## Out of scope

- Editing a mask by hand (brush/eraser), tracking across several photos, and a mesh viewer (M2).
- Changing the `Clicks` contract: 020 holds it.

## Open questions

1. **Public-facing wording.** The viewer and the shipped graph will carry the first user-visible
   text about segmentation (labels, tooltips). None needs a decision unless the owner wants a style
   for user-facing copy before the public release. Recommended: plain, short labels, as the page's.
```

### 4.3 Draft spec 027

```markdown
# 027: The model store's view per runtime (Hugging Face layout)

Status: draft
Owner approval: (date, once approved)

The part of [003](../specs/003-model-store/spec.md) that its Decisions taken moved to "a short part before
step 4": "refs/main, hard links, `ctx.snapshot` and `ctx.revision`, the per-runtime commit rule, the
hub lookup tests, and the pin tool's folder expansion and code report". Handoff step 3b. TripoSR is
the first model that needs it (M2); Depth Pro, MoGe-2/3 and SAM 2.1 load one local file each.
Nothing a person sees changes. **[The section and decisions of 003 and its `research.md` are the
source for the mechanics; this draft names the contract and leaves them to be read, not repeated.]**

## Problem

Libraries such as `transformers` and `diffusers` load a model from a Hugging Face cache layout
(`models--org--name/snapshots/<commit>/...`), a folder of several files, never one path. The store
keeps single files by sha256 and `ctx.file` gives one path, so a multi-file model cannot load
offline, and a node cannot be written for it without breaking "no network during a run" and "one
data root".

## Requirements

1. **A node declaring a repository folder gets a read-only view in that layout** under the data
   root, per runtime (decision taken: per runtime, as 003 says), built from the store's files by hard
   links where the filesystem allows and copies where not, never a second download.
2. **`ctx.snapshot(name)` gives the view's folder; `ctx.revision(name)` its commit**; `ctx.file` is
   unchanged for single files.
3. **`refs/main` points at the pinned commit**, so a library asking for "main" offline finds it.
4. **The pin tool expands a repo folder** into per-file pins (size, sha256, format, `gated`) and
   reports the repo's code files, so a node's `trust_remote_code` need is visible and owned (the
   owner's rule: licences shown, never hidden).
5. **Removing a checkpoint removes its view** and nothing else; a view never outlives its files
   (rule: deletes stay inside the root).
6. **The view is rebuilt on a changed pin, never overwritten while a run reads it** (023's
   "in use" guard covers a view as it covers a file).
7. **No network during a run still holds**: a test library given the view and offline hubs loads.

## Acceptance criteria

- [ ] AC1: `test_a_view_has_the_hub_layout` (`test_model_files.py`): for a test node with three
  files in two subfolders, the view has `snapshots/<commit>/<paths>` and `refs/main` holding the commit.
- [ ] AC2: `test_a_view_costs_no_second_copy_where_links_work` (`test_model_files.py`): the view's
  files are hard links of the store's (same inode), and a fallback case copies where links are refused.
- [ ] AC3: `test_snapshot_and_revision_reach_a_node` (`test_model_nodes.py`): a test node's `load`
  gets the folder and the commit through `ctx`.
- [ ] AC4: `test_pin_expands_a_repo_folder_and_reports_code` (`test_model_pin.py`): given a fake hub
  listing, `models:pin` writes one pin per file with size, sha256 and `gated`, and lists the `.py` files.
- [ ] AC5: `test_removing_a_checkpoint_removes_its_view_only` (`test_model_files.py`): the view and
  its links are gone, the other checkpoints' views and the person's own files untouched.
- [ ] AC6: `test_a_view_a_run_reads_is_not_rebuilt` (`test_model_runs.py`): while a run lists it as
  read, a repin leaves it in place and the rebuild waits.
- [ ] AC7: `test_an_offline_library_loads_from_the_view` (`test_model_nodes.py`, in a runtime with a
  tiny hub-layout library, no network): the test library finds its config and weights through the
  snapshot and `refs/main`, with `HF_HUB_OFFLINE` set.
- [ ] AC8: `test_the_data_roots_layout_names_the_view` (`test_layout.py`, `test_footprint.py`):
  `layout.py`, `app/main/paths.js` and `contracts/layout.json` agree on the view's path, and nothing
  is written outside the root.

## Design

`oneframe/models/store.py` (the view builder beside the store's commit step), `models/pin.py`
(folder expansion, code report), `models/runs.py` (reading list includes views), `layout.py` +
`contracts/layout.json` + `app/main/paths.js` (one new path, the three held equal), `node/` (`ctx`
gets `snapshot` and `revision`). Windows: hard links need NTFS; FAT32/exFAT chosen roots take the
copy fallback (and the roadmap's open "chosen root checks" item gets one more reason). No change
to the port types or the protocol, so no `contracts/protocol.json` entry unless the download offers
list a folder (then one field, held by 018's generator).
Risks: libraries that refuse a read-only tree; case-insensitive filesystems with two paths that
differ in case (the pin tool refuses a repo it cannot lay out, naming the paths).

## Tests

- Added: the eight named, with a fake hub in `engine/tests/fixtures/`; `collected.txt` rewritten.
- Removed: none
- Renamed: none

## Verification

All eight run in `npm run engine:check`, in CI on Windows and Ubuntu (hard links on both; the copy
fallback is a unit case). No hardware step.

## Decisions taken

- View per runtime and not one shared view: a runtime's library version decides what layout it
  tolerates (003's own decision, kept).
- Hard links with a copy fallback: saves disk on the common case, works everywhere.
- The code report only reports; it never runs a repo's code at pin time.

## Out of scope

- TripoSR itself and its compiled extension (the M2 node spec). Import of files a person already has,
  a store on another drive, and a queue (003's "with the UI" part, M6).

## Open questions

1. **Gated models.** A repo folder may include gated files needing a hub token; the token part is
   parked by 003 "before any gated model". Recommended: refuse a gated repo in this spec with a clear
   message; the token spec comes before the first gated model, not now.
```

---------------------------------------------------------------------------------------------------

## Part 5. Decisions (updated 2026-12-05)

Cody has answered the original batch. Remaining or new items are marked below. The original
questions and recommendations are kept for the record.

**Still open or recommended, not yet confirmed**

- **Protect `main`** still needs Cody's hand (pending since 2026-11-04), unless already set
  in the repository Settings.
- **030 installer vs portable:** open question, not a decision.
- **Deferred:** end-user CLI, light theme.
- **026 `MASK_BUDGET`** (4,194,304 pixels / 16 MB RGBA) is provisional, for the Tech Lead and
  QA Lead to confirm.
- **A JS coverage floor** is a later item, not in 029: unit tests never import
  `app/renderer/main.js`, `viewer.js`, `colour.js`, or `viewers/*`.

**Decided (2026-12-05)**

- Merge policy: approved green PRs to `lab/integration`; Cody merges to `main` at milestones.
- 025–027 approved as a batch (025/026 UX revisions, now folded, need re-approval).
- 028 approved to run alongside 025; 029 approved to run after 026 and 027 (QA review folded).
- The #79 fix-up goes to Fable once the 024 agent finishes; #79 stays unmerged until it lands.
- Node policy: track Electron's bundled Node (not latest LTS). Chore before Dec 14.
- Install UX: both kinds of button, one "Install everything this graph needs" plus the
  per-card Install buttons (owner decision 2026-12-05).
- SAM 2.1 only if the pinned licence is permissive; licences shown, never used to block;
  weights never bundled; default model MoGe.
- TripoSR first for object-to-mesh; Hunyuan3D later.
- Optional labelled WSL/Linux-only Improve path; one RTX 5080 session; no rented GPU.
- Future specs in batches of 2–3.
- UX: disabled actions with a tooltip; friendly titles first; plain friendly copy; split
  README (user vs developer docs).
- Fable 5.2 only for real coding/design leaps, one at a time, high effort, standard context,
  fast mode off, with a gate through Grok Bot that is ON.


Routine product questions are decided in the drafts and logged under "Decisions taken" (clicks
grouping rule, SAM default size, masks binary only, view per runtime, links with copy fallback, order
of milestones, SAM before the store view). These are the ones that are genuinely Cody's, by the
repo's own rule ("the owner decides product behaviour, licences and money, the platform matrix,
data formats hard to change, and the rules"):

1. **Merge PR #79 (spec 023) and approve 024 to start now? (workflow, not a design call).**
   Recommend: merge #79 after a skim; start 024's tasks 1 to 3 immediately; schedule its card step
   with the RTX 5080 session (decision 8).
2. **Protect `main`** (a setting only Cody can change; pending since 2026-11-04). Recommend: yes: require
   a PR and the checks `ubuntu-latest`, `windows-latest`, `models (cpu), ubuntu-latest`,
   `models (cpu), windows-latest`, `versions follow the policy`. These are the names in the handoff
   and they pass on PRs (the stale-pin check runs only on `main` pushes).
3. **Dependabot policy and the red `main`.** Recommend: merge #76, #80, #81 now; then allow
   Dependabot's patch/minor PRs to merge themselves once checks pass (after decision 2). Without it
   the weekly "pins are current" job will keep failing.
4. **Approve 025 to 027 as one decision** (the project's own pattern for 015 to 018 and 019 to 024).
   Recommend: yes, 025 and 026 together, 027 right after; changes to requirements later need a
   re-approval line by the rules.
5. **New runtime family and licence for SAM 2.1** (spec 025's open question). Code and weights
   expected Apache-2.0 **[verify at pin time]**: permissive, no cost, no gating. Recommend: accept.
6. **Object-to-mesh model for M2: TripoSR first (MIT code and weights, expected) and Hunyuan3D-2mini
   only as an optional later node.** Reason: Hunyuan's community licence is understood to carry
   territory limits (it excludes some regions) and field-of-use terms **[verify]**, which matters
   for a public release; the project's rule that licence data is "shown, not used to block" still
   allows it, but a public release with a node that cannot be used by everyone is a product call.
   Recommend: TripoSR first; decide on Hunyuan when M6 nears.
7. **Public-release posture on non-commercial model licences.** The shipped `first-light` graph runs
   Depth Pro (Apple's sample-code licence, research use) beside MoGe. Recommend: keep the
   "licence shown, never blocked" policy for personal use, state plainly in the README and
   first-run screen that the app is MIT but several models are non-commercial, never bundle
   weights, and make the first-run default graph one of the permissively licensed ones
   (MoGe-2/MoGe-3 MIT). Also the **product name must be cleared** before any release (roadmap item):
   start the check now, it can fail late and cost a rename.
8. **Hardware: RTX 5080 session and WSL.** One session answers three open items (MoGe-3 refinement,
   Depth Pro fp32 on a card, the Improve-loop spike), and FlexGEMM/view-synthesis models are Linux
   only. Decision: is **WSL (or Linux-only for Improve) acceptable inside a "Windows or Linux" v1
   platform matrix**? Recommend: yes, as an optional, clearly labelled path (Improve nodes marked
   "needs WSL on Windows"); keep "no rented GPU" (2026-11-05) unless the 5080 stays out of reach
   past M3, then rent a few hours (a small, one-off cost).
9. **Scope: sound.** In scope since 2026-10-05, but it is a large product surface (audio nodes, a
   player, model licences for audio) and no node exists. Recommend: keep it in scope, schedule it as
   the last, cuttable part of M3, and do not let it delay M4 to M6.
10. **Scope: platform matrix beyond v1** (macOS, AMD GPUs are refused by name today).
    Recommend: keep v1 as is through M5; revisit after the first public build, since the engine
    already names devices in one place and refuses others on purpose.
11. **Breaking change watch: the manifest/memory-model format.** Spec 024 adds `larger_of` to a
    format a person's own node also writes (already approved). Recommend: announce in docs as an
    additive change and note a minimum app version for shared nodes/graphs once sharing is public.
12. **Public-facing sharing of graphs and nodes** (README says "builds, saves and shares"). No spec yet
    defines sharing (format signing, trust, where graphs come from). A shared graph can name a node
    that runs code, so this is a security and public-surface decision. Recommend: write it up as
    M4/M6 spec only after the editor stabilizes; until then, local folders only (`ONEFRAME_NODES`,
    `ONEFRAME_GRAPHS`), as today.
13. **Process load on the owner.** The repo's own reviews name the owner's queue as the bottleneck.
    Recommend: Cody (via the Product Lead) approves specs in batches of two or three, merges green
    PRs the same day, and the handoff is trimmed to about 80 lines in the next PR (decision
    already taken on 2026-11-12 but not done).

Not for Cody (decided inside the drafts): spec numbering (025 to 027), order of SAM before the store
view, UI interaction details, test names and thresholds, default model sizes.

---------------------------------------------------------------------------------------------------

## Appendix A. Sources read

README.md, AGENTS.md, CLAUDE.md, LICENSE (MIT), `docs/handoff.md` (156 lines), `docs/roadmap.md`,
`docs/architecture.md` (headings and ending), `docs/nodes.md` / `runtimes.md` / `versions.md`
(headings), `docs/reviews/2026-11-04.md` and `2026-11-07.md` (verdict, open findings,
recommendations, decisions), `specs/README.md`, `specs/_template/*`, specs 020 to 024 in full or in
part, spec 003's decisions, `package.json`, `versions.json`, `.github/workflows/*.yml`,
`.github/dependabot.yml`, `contracts/port-types.json`, `nodes/*/node.json` (licences), `runtimes/moge`,
`engine/tests/models/run_on_cpu.py`; GitHub: 81 issues/PRs (all PRs), PRs #76, #79, #80, #81 in
detail, workflow runs (checks and weekly versions), `main`'s check runs. `npm run versions` was run
locally on 2026-12-05 to confirm what fails; nothing was installed or built, and tests were not run.
