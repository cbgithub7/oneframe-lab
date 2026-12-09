# 027: Tasks

Each task leaves `npm run check` and `npm run engine:check` green. Tick as they land.

- [x] 1. **Layout and `ctx`.** The view's path in `layout.py`, `contracts/layout.json` and
  `app/main/paths.js`, held equal; `ctx.snapshot` and `ctx.revision`. AC3, AC8.
- [x] 2. **The view builder** in `models/store.py`: hub layout, `refs/main`, hard links with a
  copy fallback. AC1, AC2.
- [x] 3. **Pin expansion and the code report**; a gated repo is refused with a clear message.
  AC4.
- [x] 4. **Remove and in-use**: removing a checkpoint removes only its view; a view a run reads
  is not rebuilt. AC5, AC6.
- [x] 5. **Offline load** from the view in a tiny test library. AC7.
- [ ] 6. **Docs and the end.** architecture.md, the handoff; `collected.txt`; the full checks;
  `/code-review`.
