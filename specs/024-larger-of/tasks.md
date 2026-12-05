# 024: Tasks

Each task leaves `npm run check` and `npm run engine:check` green. Tick as they land. A task that
adds a test rewrites `engine/tests/collected.txt` with `node scripts/test-guard.js --write` (007).

- [x] 1. **`larger_of` in the memory model** (requirements 1 to 3). `Formula` gains `larger_of`,
  empty for a plain one; `read_formula` reads each part with the code that reads a plain formula
  and names every refusal: fewer than two parts, a part that is a larger-of, `mb` or `terms`
  beside the parts, and `larger_of` on `outside_torch_mb`. `evaluate` answers the largest part,
  or unknown with the reason of the part that is. Nothing else changes: the estimate, the fit, the
  retry and `learned` call `evaluate`. `test_a_formula_may_be_the_larger_of_its_parts` (AC1),
  `test_a_malformed_larger_of_is_refused_by_name` (AC2),
  `test_the_fit_keeps_the_quality_a_sum_would_give_up` (AC3), and a case of
  `test_ac1_each_mistake_is_named` for `outside_torch_mb`.
- [x] 2. **The photo tool and the bench graphs** (requirement 5).
  `photos.py <original> --megapixels 16 24 --out <folder>` writes `photo-16mp.jpg` and
  `photo-24mp.jpg` there, by the filter the tool already uses, and none of the committed sizes;
  `.gitignore` gains `photo-*mp.jpg`; `specs/024-larger-of/bench/photo-16mp.json` and
  `photo-24mp.json`. `test_the_photo_tool_enlarges_to_megapixels` (AC4).
- [x] 3. **Docs and the PR.** nodes.md's memory model section (the form, when to use it, what is
  refused); the handoff (task 4 under "Waiting on a local session"; the open item on MoGe's peak
  stays until the refit lands); the full checks; `/code-review`; the PR, AC5 and AC6 pending
  hardware, the spec in progress.
- [ ] 4. **A local session: the refit** (requirement 4; AC5, AC6; Verification, steps 1 to 5).
  MoGe-2's and MoGe-3's working memory fitted as a larger-of from runs on a real card, on spec
  005's 768 and 1536 px photos and the 16 MP one; the full photo and the 24 MP one run with the new
  figures and never fitted on; the report under `specs/024-larger-of/reports/`, committed with the
  manifests. Its PR marks the spec done and takes the open item on MoGe's peak out of the handoff.
