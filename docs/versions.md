# Versions

Every language, tool and library is on its latest stable release. A pin that is behind is a
decision someone made for a stated reason, not something that happened because nobody looked.

## The rule

1. **Exact pins.** `package.json` pins exact versions; `package-lock.json` and `engine/uv.lock`
   lock everything underneath. CI installs with `npm ci` and `uv sync --frozen`, so what runs is
   exactly what is committed.
2. **Latest stable, checked by a machine.** `npm run versions` compares every pin with its latest
   release: npm packages, the engine's Python packages, the engine's Python minor version, uv,
   the Node version the pinned Electron bundles (`.node-version`, `engines.node`), and every
   GitHub Action. It runs in full on every push to `main` and every Monday. On other branches and
   pull requests it runs with `--rules-only`: the rules a change can break (exact pins, actions
   pinned by commit, `.node-version`, `engines.node` (the version after `>=`) and the Node version
   bundled by the pinned Electron agreeing, `@types/node` on that Node major, every workflow's
   `setup-uv` installing the uv `engine/pyproject.toml` requires, exceptions naming what is pinned)
   still fail, but being behind the latest release does not, so an upstream release never turns
   unrelated work red. Being behind the latest Node LTS is not a failure, on a pull request or on
   `main`. Run it yourself before adding a dependency.
3. **Fourteen days of grace.** A new release has 14 days for Dependabot's pull request to be merged.
   After that the check fails. Releases without a date (a new Python minor, an action tag) get no
   grace: the check fails at once and someone decides.
4. **Exceptions are written down.** To stay on an older version, add it to `versions.json` with the
   exact pin, a reason, and a `review_by` date. The check fails when the date passes, so the reason
   is looked at again rather than inherited.

```json
{ "name": "numpy", "pin": "2.5.4", "reason": "2.6.0 drops the wheels one runtime needs", "review_by": "2026-11-15" }
```

## What "latest" means for each part

| Part | Latest means | Why |
| --- | --- | --- |
| Engine Python | The newest stable CPython minor that uv can install | The engine imports no model libraries, so nothing holds it back |
| Model runtimes | The newest Python and torch each family's code and wheels support, per runtime, backed by a `bench:runtime` report. A build may keep an older torch line for cards a newer one drops | 3D research code often ships compiled wheels for older Pythons and torch lines only, and a new torch line can drop older cards; each runtime states its reason |
| Node | The Node version bundled by the pinned Electron (`.node-version`, `engines.node`) | The app runs Electron's Node, not the latest Node LTS. When Electron is upgraded, these pins follow that release's bundle. |
| `@types/node` | The newest release for the Node major the app runs on; another major fails `npm run versions` on any pull request, and Dependabot skips its majors | Types must describe Electron's bundled Node, the Node the code actually runs on, not a newer one |
| Electron | The newest stable release | Electron supports only its three newest majors; staying current is the main security measure |
| GitHub Actions | The newest tag, pinned by commit hash with the version in a comment | A tag can be moved; a commit cannot |

## Floors that are never crossed

- **torch ≥ 2.10** in every runtime. Earlier versions let a crafted weight file run code even with
  `weights_only=True`: CVE-2025-32434 before 2.6, and CVE-2026-24747 (memory corruption in the
  `weights_only` unpickler) before 2.10.
- **No end-of-life Python** anywhere, runtimes included.
- **Electron within its supported majors.**

## When something is behind

- A Dependabot pull request: read the changelog, run `npm run check` and `npm run engine:check`,
  merge.
- A breaking release: fix the code, or write an exception with a reason and a review date. Both
  are fine; silence is not.
- **An Electron upgrade** also checks, on Linux, that the single-instance socket still lies at
  `$TMPDIR/scoped_dirXXXXXX/SingletonSocket` (`SOCKET_SUFFIX` in `app/main/boot.js`): start the app
  headless with a 70-byte `TMPDIR` and see it run. A longer name in a new Electron would make a long
  `TMPDIR` crash the app at start. A bump that changes the bundled Node also bumps `.node-version`
  and `engines.node` in the same change; `--rules-only` fails until the three agree. Electron's own
  row is unchanged: the newest stable release, with the fourteen-day grace.
