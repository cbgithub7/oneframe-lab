# 027: The model store's view per runtime (Hugging Face layout)

Status: in progress (PR #99)
Owner approval: 2026-12-05, with 025 to 027 as one decision; every open question answered
as recommended

The part of [003](../003-model-store/spec.md) that its Decisions taken moved to "a short part
before step 4": "refs/main, hard links, `ctx.snapshot` and `ctx.revision`, the per-runtime
commit rule, the hub lookup tests, and the pin tool's folder expansion and code report".
Handoff step 3b. TripoSR is the first model that needs it (M2, before any Hunyuan3D node);
Depth Pro, MoGe-2/3 and SAM 2.1 load one local file each. Nothing a person sees changes.
The section and decisions of 003 and its `research.md` are the source for the mechanics;
this spec names the contract and leaves them to be read, not repeated.

## Problem

Libraries such as `transformers` and `diffusers` load a model from a Hugging Face cache
layout (`models--org--name/snapshots/<commit>/...`), a folder of several files, never one
path. The store keeps single files by sha256 and `ctx.file` gives one path, so a multi-file
model cannot load offline, and a node cannot be written for it without breaking "no network
during a run" and "one data root".

## Requirements

1. **A node declaring a repository folder gets a read-only view in that layout** under the
   data root, per runtime (decision taken: per runtime, as 003 says), built from the store's
   files by hard links where the filesystem allows and copies where not, never a second
   download. Weights are never bundled.
2. **`ctx.snapshot(name)` gives the view's folder; `ctx.revision(name)` its commit**;
   `ctx.file` is unchanged for single files.
3. **`refs/main` points at the pinned commit**, so a library asking for "main" offline finds it.
4. **The pin tool expands a repo folder** into per-file pins (size, sha256, format, `gated`)
   and reports the repo's code files, so a node's `trust_remote_code` need is visible and
   owned. Licences are shown, never used to block a run, and never hidden.
5. **Removing a checkpoint removes its view** and nothing else; a view never outlives its
   files (rule: deletes stay inside the root).
6. **The view is rebuilt on a changed pin, never overwritten while a run reads it** (023's
   "in use" guard covers a view as it covers a file).
7. **No network during a run still holds**: a test library given the view and offline hubs
   loads.

## Acceptance criteria

- [x] AC1: `test_a_view_has_the_hub_layout` (`test_model_files.py`): for a test node with three
  files in two subfolders, the view has `snapshots/<commit>/<paths>` and `refs/main` holding
  the commit.
- [x] AC2: `test_a_view_costs_no_second_copy_where_links_work` (`test_model_files.py`): the
  view's files are hard links of the store's (same inode), and a fallback case copies where
  links are refused.
- [x] AC3: `test_snapshot_and_revision_reach_a_node` (`test_model_nodes.py`): a test node's
  `load` gets the folder and the commit through `ctx`.
- [x] AC4: `test_pin_expands_a_repo_folder_and_reports_code` (`test_model_pin.py`): given a
  fake hub listing, `models:pin` writes one pin per file with size, sha256 and `gated`, and
  lists the `.py` files.
- [x] AC5: `test_removing_a_checkpoint_removes_its_view_only` (`test_model_files.py`): the
  view and its links are gone, the other checkpoints' views and the person's own files
  untouched.
- [x] AC6: `test_a_view_a_run_reads_is_not_rebuilt` (`test_model_runs.py`): while a run lists
  it as read, a repin leaves it in place and the rebuild waits.
- [x] AC7: `test_an_offline_library_loads_from_the_view` (`test_model_nodes.py`, in a runtime
  with a tiny hub-layout library, no network): the test library finds its config and weights
  through the snapshot and `refs/main`, with `HF_HUB_OFFLINE` set.
- [x] AC8: `test_the_data_roots_layout_names_the_view` (`test_layout.py`, `test_footprint.py`):
  `layout.py`, `app/main/paths.js` and `contracts/layout.json` agree on the view's path, and
  nothing is written outside the root.

## Design

`oneframe/models/store.py` (the view builder beside the store's commit step), `models/pin.py`
(folder expansion, code report), `models/runs.py` (reading list includes views), `layout.py` +
`contracts/layout.json` + `app/main/paths.js` (one new path, the three held equal), `node/`
(`ctx` gets `snapshot` and `revision`). Windows: hard links need NTFS; FAT32/exFAT chosen
roots take the copy fallback. No change to the port types or the protocol, so no
`contracts/protocol.json` entry unless the download offers list a folder (then one field,
held by 018's generator).
Risks: libraries that refuse a read-only tree; case-insensitive filesystems with two paths
that differ in case (the pin tool refuses a repo it cannot lay out, naming the paths).

## Tests

- Added: the eight named, with a fake hub in `engine/tests/fixtures/`; `collected.txt` rewritten.
- Removed: none
- Renamed: none

## Verification

All eight run in `npm run engine:check`, in CI on Windows and Ubuntu (hard links on both; the
copy fallback is a unit case). No hardware step.

## Decisions taken

- View per runtime and not one shared view: a runtime's library version decides what layout it
  tolerates (003's own decision, kept).
- Hard links with a copy fallback: saves disk on the common case, works everywhere.
- The code report only reports; it never runs a repo's code at pin time.
- Licences are shown and never hidden; they are not used to block a run. Weights are never
  bundled.
- The manifest form is a `files` row with `folder` in place of `path`, its pinned `files` and
  `code` inside it, each file a `FileSpec` named `<row>/<path>`: download, verify, list, remove and
  the in-use guard then treat a folder's files as they treat any file, with no second path.
- `ctx.snapshot` gives the snapshot's root, as `snapshot_download` does, not the folder within it:
  a library given a repository id looks from the root.
- The view lives at `models/views/<runtime>/`, beside the store it links to, so a hard link never
  crosses a drive; `Store.view` refuses a runtime name that is not one folder.
- The scheduler lays out the view in the step, before it takes its slot (a view waiting for
  another run must not hold a slot that run needs), and again at each attempt for the fitted
  checkpoint's files; a view already right is left in a few `stat`s.
- A run lists the views it reads in `reading.json`'s new `views` key, format still 1: an older app
  knows no views, so it cannot misread one, and a new key is not a format change (architecture.md).
- `HF_HUB_CACHE` is set only for a job that reads a folder; other runs keep 006's environment.
- The per-runtime commit rule is a registry problem on each node that breaks it, naming the
  others, so the rest of the registry still loads; one manifest's own rows are held by the schema.
- The view has its own lock, `views`, apart from the store's, so a run laying out a view never
  waits on a download; a remove takes both, store first.
- A copy is recognised as already laid out by its size and modification time (a copy keeps the
  blob's), a link by its inode; anything else is replaced. Deleting a stored file knows its copies
  by their bytes, hashed, at a size the file has or had (`/code-review`): it may have changed since
  (verify drops it so), and two files of one size can share a time on FAT32.
- A view the system will not lay out (a full drive taking a copy, a file held open) fails its
  step, kind `store`, `os_refused`, and a view entry it will not delete refuses the remove so,
  keeping the stored file read-only (`/code-review`): never an engine bug.
- A remove takes a checkpoint's folders out of the views under the store's lock, after its files,
  and leaves whole a runtime's view a run lists by then (`/code-review`: checked under the views
  lock, which a run's lay-out takes too).
- The pin's tree listing refuses a next page it has already read (`/code-review`).
- On Windows, a hard link's read-only flag is the blob's, so deleting a link clears and restores
  it on the blob: the store's files stay read-only.
- Removing a checkpoint unlinks its files from every runtime's view, the files kept for another
  checkpoint included, but the views of the runtimes whose nodes still read that repository at that
  commit (a folder row both checkpoints read stays; `/code-review`: a node in another runtime keeps
  only its own runtime's view): a view is a whole snapshot or nothing.
- A runtime's name that is not one folder's fails the step that reads a folder as an unknown
  runtime (`/code-review`): no runtime can have it, and the view cannot be named by it.
- A run that must wait for a view says nothing new (the spec changes no protocol); it waits
  inside its step, watching Stop, as a queued step does.
- The pin refuses a folder it cannot lay out with kind `download` and no reason (no declared
  reason fits, and adding one is a protocol change); a gated one with `gated`, as a file.
- Licences are read from the hub's revision API (the card's `license`, or a `license:` tag), put
  in the pin's report and printed; nothing refuses on them.
- The offline test library is a fixture copied into the test node's folder, not a package in the
  tiny runtime: the runtime's lock stays as it is and no dependency is added.

## Out of scope

- TripoSR itself and its compiled extension (the M2 node spec, first; Hunyuan3D later). Import
  of files a person already has, a store on another drive, and a queue (003's "with the UI"
  part, M6).

## Open questions (answered by the owner, 2026-12-05: as recommended)

1. **Gated models.** A repo folder may include gated files needing a hub token; the token
   part is parked by 003 "before any gated model". Answered: refuse a gated repo in this spec
   with a clear message; the token spec comes before the first gated model, not now.
