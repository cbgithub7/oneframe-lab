# 028: First-run and error polish

Status: in progress ([PR #98](https://github.com/cbgithub7/oneframe-lab/pull/98))
Owner approval: 2026-12-05, to run alongside 025; this revision folds the UX Reviewer's
2026-12-05 wording into the approved criteria; the UX Reviewer's two #79 follow-ups
(a run's end and the bar; card wording) are added as requirement 8 and in requirement 3

A coherent pass, alongside [025](../025-segment-from-clicks/spec.md), that a single
coding agent can do. It lands after spec 023 is merged (recommended: after the #79 fix-up).
Pointers into 023 code are as of #79's head and may shift; read them after #79 merges.
The #79 fix-up covers the 9th-run refusal, the "Stop all" / "Starting another run…" /
"The runs were stopped." copy, the card-0 naming fix and its test, the late-start card bug,
and the four races; this spec does not repeat those fixes or their tests.

## Problem

A person on a clean Windows 10 PowerShell machine cannot reach a running app from the README
alone: it is not a first-run guide, commands and env vars are bash-only, and errors often
show stack traces, raw ids or a banner that does not explain what to do. Install and
download do not always state sizes or refuse when the drive is short.

## Requirements

1. **The README is a user first-run guide**: it opens with what the app is, a screenshot, and
   a quick start of at most 5 lines, PowerShell first, with first-run steps and download sizes
   (MoGe-2 weights are 1.3 GB, `1,323,815,904` bytes in `nodes/depth.moge2/node.json`). It has
   a Windows/PowerShell and winget route, says system Python is unused, and does not require
   `engine:sync` (`npm start` already runs `uv run --frozen` in `app/main/paths.js`). Developer
   content moves to `docs/development.md` (or the existing `docs/` pattern), not deleted. Every
   command and env var appears in both bash and PowerShell; `ONEFRAME_DATA` is documented;
   `ONEFRAME_NO_SANDBOX`, `ONEFRAME_NODES` and `ONEFRAME_GRAPHS` lose their bash-only
   `VAR=x cmd` form. The `npm run <tool> -- <args>` rule is stated once at the top. The default
   first-run graph uses a permissive model (MoGe). Licences are shown, never used to block;
   weights are never bundled. Copy is plain and friendly.
2. **Existing developer CLI tools** (no new end-user CLI): every tool supports `--help` with a
   one-line description, an example, and help for each argument. Output is human text with no
   JSON dumps (`models:download` included). Long operations state size, destination and
   completion. Not-found errors list the valid choices. Exit codes are 0 ok, 1 failed, 2 bad
   input and 130 stopped, and they are documented. No stack traces, exception names or internal
   ids appear where a title would do; every message says what happened and what to do next.
   `scripts/tool.js:79` (`mkdirSync` of the tools temp under `--data`) must not throw a raw
   Node trace when the folder cannot be created (`npm run diagnose -- --data <unwritable>`).
   A bad `ONEFRAME_UV` shows the `no_uv` message, not `spawn ENOENT` (`app/main/paths.js`
   returns the missing path today).
3. **Unavailable actions are disabled**, with a tooltip explaining why, reachable from the
   keyboard: Run when the graph cannot run, Install when a runtime is in use, and so on.
   Friendly titles come first; technical names and raw facets such as
   `Camera[model=pinhole]` (`app/renderer/viewers/camera.js`) sit behind hover or an Advanced
   toggle. At 800×600 the graph, cards, Run/Install/Stop, banners and tooltips stay visible
   and usable; no horizontal overflow hides a primary control (today `app/renderer/styles.css`
   uses three columns that need about 980 px). Changing the graph, including New, clears the
   old run status (`newGraph` in `app/renderer/main.js` does not clear the status line that
   `openNamed` does). "Warning: slow" is explained as
   `This may take about {N} seconds on this machine, from the last fit.` A queued card names
   its graphics card (`slotText` in `app/renderer/run-view.js`) as "the card" when the
   hardware profile has exactly one card, and "card N" (1-based) when it has more than one.
4. **The can't-run banner** uses the visible label (for example "Photo"), not the internal
   param name (`engine/src/oneframe/graph.py`, `parameter {name} needs a value` for
   `source.image`'s `path`), links to the card, and Run is disabled with a tooltip. Wording:
   `Photo still needs a file. Pick one on the Photo card.` That refusal stays until the person
   acts, and remains visible after the next `renderBar` or status update. It is announced
   through `aria-live`.
5. **Install and Download** state sizes and show progress. The page has both an
   "Install everything this graph needs" action (total size, and the free-space check) and
   the per-card Install buttons. Install and failure messages do not repeat themselves or use
   raw ids such as `depth_pro`.
6. **Before any install or weight download**, the app and `models:download` check free space
   on the target drive through `files.free_bytes` (`engine/src/oneframe/files.py`). If there
   is not enough room, they refuse with a plain message that states the needed size, the free
   space and the drive, and what to do next, for example `This download needs 1.3 GB, but the
   drive has only 400 MB free (D:\OneFrame). Free some space, or choose another folder, then
   try again.`, and never start a download that cannot fit. Tests fake the free-space figure.
   (A check already exists in `transport.py`; its message names a source and raw byte counts,
   and it is skipped when the size or the reader is missing.)
7. **Install-over and remove-while-in-use** (after #79 merges: `server.py` `_refuse_if_running`):
   no hex run ids or raw runtime ids. Wording: `A run is using this runtime. Press Stop, then
   install it.` And for remove: `A run is using this runtime. Press Stop, then remove it.`
   When several items are listed, join them in natural English with "and", not a bare comma
   list. Each of these refusals, the can't-run banner, and free-space refusals, stays until
   the person acts, and remains visible after the next `renderBar` or status update. They are
   announced through `aria-live`.
8. **A run's end replaces a success notice in the bar** (after #79 merges). Today a bar
   notice beats run status (`statusLine` in `app/renderer/run-view.js`), so "Saved as …"
   can hide "The run is done." or "The run ended with a failure: …" until the next click.
   When a run ends, its end line replaces a success notice; refusals and the broken-graph
   warning still stay until the person acts. `acted()` counts keyboard shortcuts as acting,
   not only click, change and submit.

## Acceptance criteria

- [ ] AC1: `test_the_readme_is_a_first_run_guide` (`scripts/check-docs.js` or a docs test):
  the README opens with what the app is, a screenshot, and a PowerShell-first quick start of
  at most 5 lines that names download sizes (MoGe-2 1.3 GB) and does not require
  `engine:sync`; every command and env var, including `ONEFRAME_DATA`, has bash and PowerShell
  forms; the `npm run <tool> -- <args>` rule is stated once at the top; developer content
  lives under `docs/` and is still linked.
- [ ] AC2: `test_each_dev_tool_helps_and_exits_cleanly` (engine and `tests/app/tool.test.js`):
  each existing CLI tool's `--help` has a one-line description, an example and help for each
  argument; output is human text with no JSON dump; long operations state size, destination
  and completion; every message says what happened and what to do next; not-found lists valid
  choices; exit codes are 0, 1, 2 and 130 as documented; an unwritable `--data` and a bad
  `ONEFRAME_UV` print the stated messages and no stack trace.
- [ ] AC3: `test_unavailable_actions_and_the_page_chrome` (`tests/app/page.test.js`): Run is
  disabled with a tooltip when the graph cannot run, and that tooltip is reachable from the
  keyboard; the banner says `Photo still needs a file. Pick one on the Photo card.`, not
  `path`, links to the card, and is announced through `aria-live`; New clears a stale failure
  banner; "Warning: slow" is `This may take about {N} seconds on this machine, from the last
  fit.`; titles come first and facets/ids are behind hover or Advanced; at 800×600 the graph,
  cards, Run/Install/Stop, banners and tooltips stay visible and usable, and no horizontal
  overflow hides a primary control; Install is disabled with a keyboard-reachable tooltip
  when the runtime is in use; a queued card says "Queued for the card" on a one-card
  hardware profile, and "Queued for card 1" / "card 2" when there are more (`slotText`,
  `test_a_queued_card_says_the_card_only_on_a_one_card_machine`).
- [ ] AC4: `test_install_everything_states_size_and_checks_space` (page plus
  `test_model_transport.py` or `test_model_runs.py`): "Install everything this graph needs"
  shows the total size and, with free space faked below it, refuses with the needed size, the
  free space and the drive, and a next step, matching the pattern in requirement 6, and starts
  no download; the per-card Install buttons remain; `models:download` does the same check;
  install messages do not use raw ids.
- [ ] AC5: `test_install_and_remove_refusals_stay_on_screen` (`tests/app/page.test.js`):
  install-over and remove-while-in-use use `A run is using this runtime. Press Stop, then
  install it.` and `A run is using this runtime. Press Stop, then remove it.`, join several
  items with "and", and, with the can't-run banner and free-space refusals, stay until the
  person acts and remain visible after the next `renderBar` or status update. Can't-run,
  free-space and in-use refusals are announced through `aria-live`. Tooltips on those disabled
  actions are reachable from the keyboard.
- [ ] AC6: a Windows report under `specs/028-first-run-and-error-polish/reports/`: on a clean
  Windows 10 PowerShell machine with Node and uv, the README alone reaches a running app;
  one error path (unwritable data folder or a short-drive download) is recorded.
- [ ] AC7: `npm audit` has no critical finding for `cross-spawn` (a dev dependency, 7.0.6 in
  the lock at the time of writing).
- [ ] AC8: `test_a_runs_end_replaces_a_success_notice` (`tests/app/page.test.js`): with
  "Saved as …" in the bar, a run's end replaces it with "The run is done." or "The run
  ended with a failure: …"; a refusal or the broken-graph warning stays; a keyboard
  shortcut counts as acting, as a click, a change or a submit does.

## Design

README and `docs/development.md` (move, do not delete); `scripts/tool.js` and `app/main/paths.js`
for the data-folder and `ONEFRAME_UV` paths; `graph.py` problem text uses the param's `label`;
`app/renderer/main.js` for tooltips, New, `renderBar` (after #79 merges), and "Install
everything this graph needs"; `styles.css` for 800×600; `files.free_bytes` and the download
`_check_space` for the space check, with a human message naming the drive and a next step, and
no silent skip. Copy is plain and friendly.
Risks: a docs test that is too brittle on wording (assert structure and required facts, not
a golden file); e2e timing on Install-everything (deadlines name what they wait for).

## Tests

- Added: the tests the criteria name.
- Removed: none
- Renamed: none

## Verification

AC1 to AC5 and AC8 in `npm run check` and `npm run engine:check`, in CI on Windows and Ubuntu.
AC7 in the same PR (`npm audit`). AC6 a local session with `/local-session`, report under
`specs/028-first-run-and-error-polish/reports/`.

## Decisions taken

- Developer CLI only: the owner deferred an end-user CLI, so this pass polishes the tools
  that already exist.
- Both an "Install everything this graph needs" action and the per-card Install buttons
  (owner decision 2026-12-05). Installer versus portable is 030, not this spec.
- Free space is read through the existing `files.free_bytes`, not a second helper.
- The first-run graph is a new shipped graph, `graphs/first-depth.json` (MoGe-2 alone, MIT), which
  sorts first and so opens first; `first-light` stays byte for byte, since spec 031 relies on it.
- AC1 is held by `scripts/check-docs.js` (`readmeProblems`, so `npm run check` holds it), its test
  in `tests/app/docs.test.js`; the variables it requires are the `ONEFRAME_*` the code reads.
- The README names what a person sets; `HF_ENDPOINT` replaces a token, which no download reads.
- One size formatter: `files.size_text` (beside 025's `space_short`) replaces `runs._mb` and
  `bench_runtime._mb`; the page's `words.js` mirrors it, as `paths.js` mirrors the layout.
- A choice param may give `choice_labels` ("Base+" for `base_plus`), shown by the page, the
  engine's messages and SAM 2's Loading text; the value stays the choice, so no format changes.
- The engine's tools share `oneframe/cli.py` and the Node scripts `scripts/cli.js` (help, exit
  codes, endings); one per language, since a Node script cannot import the Python one.
- An `ONEFRAME_UV` naming no file finds no uv (`paths.findUv`), and PATH is not tried behind
  the person's back; a bare name in it (`uv`) is looked up on PATH, as the engine starts it;
  `uvMissing` words it for the app and `tool.js` alike.
- `models:pin` prints no JSON; its tests read the pin.done event from the journal it writes.
- A new engine method, `graph.needs` (`oneframe/needs.py`), answers what a graph lacks, sizes and
  the space refusal, alone and together: the engine knows each step's files and runtime build.
- A runtime's size is its build's `disk_mb`, said "not yet measured" until a bench report gives
  it; none is added here, since a definition's edit makes installed runtimes out of date.
- An unmeasured runtime is never counted as zero: the free-space check uses the known bytes
  only, and `files.size_with_runtime` (mirrored by `sizeWithRuntime`) says the plus phrase; when
  those bytes fit, the install may go ahead and `notice` is the room sentence, and a refusal says
  that too.
- An unavailable action is `aria-disabled` (it keeps the keyboard's focus) and described by a
  tooltip shown on hover and focus; a press of it is refused before any handler hears it.
- The can't-run check runs on the page from the form model, answering at once; the engine's plan
  says the same thing in the same words (`graph.py`) when Run is pressed.
- Ids and facets sit behind a "Technical details" toggle; port types show their name, the full type
  on hover. Under 1000 px wide the cards sit beside a 200 px catalogue, with the results below.
- A notice is `success` only for what an action did ("Saved as …"); a keyboard shortcut is a key
  with Ctrl, Alt or the system key, or Escape.
- Runtime failures name the runtime by its title and say what to do once, as `next`; several
  runs using a runtime read "2 runs are using this runtime.".
- The page rounds an exact half to even, as Python's format does, so a size reads the same in
  the page and the engine; a runtime and files on one drive are refused once, together
  ("install and download"), and an install already going is not counted again.
- The tools' help examples say `<node>` and `<runtime>`, and the docs check reads the first
  run's model and size from the first graph, so nothing outside a node's folder names a model.
- "Install everything" starts the runtimes, then the files, one at a time, and stops at a failure.
- Tasks 3 to 6 landed as two commits, the engine's and the page's: `main.js` holds all four.

## Out of scope

- The 9th-run refusal, the "Stop all" / "Starting another run…" / "The runs were
  stopped." copy, the card-0 naming fix and its test, the late-start card bug, and the
  four 023 races: the #79 fix-up.
- An end-user CLI and a light theme: deferred (roadmap).
- Installer versus portable packaging: spec 030, near public release; an open question
  there, and it must not bundle weights.
- Click-and-mask editing: spec 026.

## Open questions

None. The owner's 2026-12-05 UX decisions that apply here (disabled actions with a tooltip,
friendly titles first, plain copy, a split README) are taken as requirements. Install UX
(owner decision 2026-12-05): both kinds of button, one "Install everything this graph needs"
button plus the per-card Install buttons.
