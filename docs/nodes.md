# Writing a node

A node is a folder in `nodes/` (or any folder the engine is pointed at) holding `node.json` and
the code it names. The folder is named after the node's id. A node that runs in a runtime also holds
a `ruff.toml` for that runtime's Python, since its code runs there and not in the engine's:

```toml
extend = "../../ruff.toml"
target-version = "py314"  # its runtime's "python" in runtime.json
```

`npm run runtime:check` holds the file to the runtime's Python, and runs pyright over the folder
with that runtime's interpreter where it is installed ([runtimes.md](runtimes.md#checks)).

## node.json

```json
{
  "id": "depth.example",
  "version": "1",
  "title": "Example depth",
  "category": "depth",
  "summary": "One line on what it does and what it is good at.",
  "inputs": {
    "image": "Image",
    "camera": { "type": "Camera[model=pinhole]", "optional": true, "doc": "Known intrinsics, if any." }
  },
  "outputs": {
    "depth": { "type": "Depth[kind=metric, measure=z]", "trust": "predicted" },
    "camera": { "type": "Camera[model=pinhole, source=estimated]", "trust": "predicted" }
  },
  "params": {
    "resolution": { "type": "int", "default": 1024, "min": 256, "max": 2048, "doc": "Longest side." },
    "tile_batch": { "type": "int", "default": 4, "min": 1, "affects": "speed" }
  },
  "run": { "where": "runtime", "runtime": "example", "entry": "node.py:run", "load": "node.py:load" },
  "devices": ["cuda", "cpu"],
  "licence": { "code": "MIT", "weights": "CC BY-NC 4.0", "commercial": false },
  "links": { "repo": "https://github.com/..." }
}
```

- **Ports** use the types in `contracts/port-types.json`. On an output, name each facet with the
  one value the node always produces. Leave a facet out only when it depends on a parameter; the
  node then sets it on the value (`ctx.output(..., facets={...})`) and the engine checks it.
- **Collections.** A trailing `*` makes a port a collection of its type: `"masks": "Mask[kind=binary]*"`
  ([spec 021](../specs/021-collections/spec.md)). A node gives one item by item, in order, with
  `ctx.output_item(port, path, facets, meta)`, each item checked as a single value is, and reads one
  with `ctx.items(port)`; `ctx.inputs` holds single inputs only. The collections one node gives have
  one length, so a segmenter's masks and boxes line up. A node needs no `*` to be run for each: an
  edge from `Mask*` to its `Mask` input runs it once an item. A memory model reads a collection
  input's size as `<input>.count`. A type carried as a folder (`ViewSet`) cannot be a collection.
- **trust** is `measured` (observed in the photo), `predicted` (inferred by a model) or `synthetic`
  (made from generated views). An output without one inherits the weakest trust of its inputs.
- **Params** with `"affects": "speed"` do not change the result, so they are not part of the
  cache key. Every other parameter is.
- **A `file` param** holds an import's id, the sha256 of a file the person picked, which the app
  copied into the data root's `inputs/`; never a path. The node is given that file's path in
  `ctx.params`, so it reads a file, and it is keyed by the file's content.
- **A `json` param** holds data a person authors, such as clicks: `{"type": "json", "of":
  "Clicks"}` names a port type carried as JSON whose contract gives it a `shape`, and its value,
  its default included, is held to that shape when a graph is planned. The node reads it parsed, in
  `ctx.params`. It always affects the output, and a memory model neither reads nor sets one.
  `source.clicks` gives such a value on a port, for a node that takes clicks as an input.
- **Shapes.** A JSON type's `shape` in `contracts/port-types.json` is a record in
  `contracts/protocol.json`'s grammar (`oneframe/records.py`), and may name the records under that
  file's `shapes`. A value a node writes on a port of such a type is held to it too: one that does
  not fit is the node's `contract` failure, naming the field. `Clicks` and `Camera` have shapes;
  `Camera`'s is open, so a node may add fields of its own.
- **run.where** is `engine` for light nodes that ship with the app, and `runtime` for anything
  that imports a model library; `runtime` names the environment it runs in, a folder in
  `runtimes/` ([runtimes.md](runtimes.md)). Until that runtime is installed on this machine, the
  node fails with kind `runtime` and a reason such as `not_installed`, `out_of_date` or `blocked`
  (every reason is in [architecture.md](architecture.md#failures)).
- **run.entry** names the function each run calls, `file.py:function` in the node's folder.
  **run.load**, optional and in the same form, names one called once before it, to load the model
  (below).
- **when_empty**, optional: `{"input": "clicks", "hint": "No clicks yet, ..."}` says that when this
  input holds nothing (every list of its JSON shape empty), the node has nothing to do. The step
  then ends `done` with every output an empty collection, and its record keeps the hint; nothing is
  fitted, loaded, downloaded or run, so a missing runtime or file is never asked for. The input
  must be single, required and of a type whose shape has lists; every output must be a collection
  ([spec 025](../specs/025-segment-from-clicks/spec.md)).
- **devices** lists where the node runs, in the order it prefers: `cuda` (an NVIDIA card) and
  `cpu`, the only devices of v1's platforms (`oneframe/node/devices.py`, which node code may import
  too); the processor alone when left out.
- **category** is one of those `contracts/vocabulary.json` names, each with what it is for; the
  param types are that file's too. `convert` is the one category the engine reads: a convert node
  of one input and one output is a converter the plan may insert.

## Files: weights and other downloads

A node that reads files from outside its folder (weights, configs) declares each one, with where to
fetch it and what its bytes must be ([spec 003](../specs/003-model-store/spec.md)):

```json
"files_by": "checkpoint",
"files": [
  { "name": "config", "hf": "Ruicheng/moge-3-vitl", "revision": "<full commit>", "path": "config.json",
    "size": 1024, "sha256": "<64 hex>", "format": "other" },
  { "name": "vitl", "hf": "Ruicheng/moge-3-vitl", "revision": "<full commit>", "path": "model.pt",
    "size": 1314651781, "sha256": "<64 hex>", "format": "pickle", "checkpoints": ["vitl"] },
  { "name": "depth_pro", "url": "https://ml-site.cdn-apple.com/models/depth-pro/depth_pro.pt",
    "size": 1904446787, "sha256": "<64 hex>", "format": "pickle", "gated": false }
]
```

- **The source** is a Hugging Face repository (`hf`) at a full commit (`revision`, never a
  branch) with the file's `path` in it, or an `https` `url`. It is only where the bytes come from:
  the `size` and `sha256` are the file's identity, so a file two nodes pin is stored and fetched
  once.
- **`format`** is read from the file's content: `safetensors`, `pickle` (torch's zip archives
  included, whatever the file's name) or `other`. **`gated`** is false, or the page where its
  licence is accepted.
- **`checkpoints`** names the values of the node's `files_by` choice param that read the file; a
  file without them is read by every run. `files_by` needs a default, must affect output, and must
  be the memory model's `weights_by` when there is one. `precision` never picks files.
- **Reading them.** A node reaches its files only through `ctx.file(name)`, which gives the store's
  read-only copy: a run at a checkpoint sees the shared files and that checkpoint's, nothing else.
  Before the node's process starts, after the fit and the runtime check, every one must be present
  (downloaded, checked, and unchanged since); otherwise the node fails with kind `files`, naming
  them, the bytes left to fetch and a checkpoint that is downloaded, and `next` gives the
  `npm run models:download` command; its message ends saying whether the store's drive has room for
  them. A cached result needs no files. The fit never changes to a checkpoint that is not downloaded
  (`node.fit` says so), and never to one just because it is.
- **Space.** A download is checked against the store's drive before its first file starts: all it
  has left to fetch together (a partial counts what it lacks). One that will not fit fails every
  file, `no_space`, writing nothing, in the words of `files.space_short`: the size it needs, the
  space free, the folder, and what to do next.
- **A repository folder** ([spec 027](../specs/027-store-view/spec.md)), for a library that loads
  a model by its repository id (`transformers`, `diffusers`): a row with `folder` (a folder of the
  repository, `""` for all of it) in place of `path`. The pin expands it into `files`, one pinned
  entry per file (`path`, `size`, `sha256`, `format`, `gated`), and lists its `.py` files under
  `code`, which a library would run with `trust_remote_code` and which the node that does owns; it
  shows the repository's licence and never blocks on it. A gated repository is refused until hub
  tokens come. The nodes of one runtime pin a repository's folders at one commit. Before the node
  starts, its files are laid out in its runtime's view, and the child's `HF_HUB_CACHE` names it, so
  the library finds them offline through `refs/main`; `ctx.snapshot(name)` gives the snapshot's
  folder and `ctx.revision(name)` its commit. The view is read-only: never write into it.
- **Write the sources, then pin.** `npm run models:pin -- <node>` resolves each commit and fills
  in the sizes, sha256s, formats and `gated`. Until then the manifest is refused, with every problem
  named at once; so is a file in a node that runs in the engine, and a `path` that cannot be a file
  on every system (absolute, `..`, a name Windows keeps for a device, a `:`, a step ending in a dot
  or a space, or two paths that differ only in case).

## The code

```python
from oneframe.node import Context, LoadContext


def load(ctx: LoadContext):
    return Model.from_file(ctx.file("weights")).to(ctx.device)  # the state `run` is handed


def run(ctx: Context, model):
    image = ctx.inputs["image"]  # Value: .path, .facets, .meta, .trust
    ctx.stage("infer", "Estimating depth")
    if image.meta["width"] < 256:
        ctx.fail("The photo is narrower than 256 pixels.")  # kind `node`, in these words
    for i, tile in enumerate(tiles):
        ctx.check_stop()  # in the engine's process, raises if Stop was pressed
        depth[tile.window] = model(tile.pixels)
        ctx.progress(i + 1, len(tiles))
    path = ctx.path("depth.npz")  # a file in this run's own folder
    np.savez(path, depth=depth)
    ctx.output("depth", path)
    return {"tiles": len(tiles)}  # stats, kept with the run record
```

A node whose manifest names `run.load` has it called once on each attempt, then `run(ctx, state)`
with what it returned; without it, `run(ctx)` alone. `load`'s context has everything `run`'s has but
the run's inputs, paths and outputs: what it returns may depend on the fitted settings
(`ctx.params`, `ctx.device`, `ctx.precision`), never on the photo or another node's output. Its
seconds count with the run's.

**What the page hears from a node.** `ctx.stage(name, message)` sends `stage`, with `stage` and
`message`; `ctx.progress(done, total, what)` sends `progress`, with the stage it is in, `done`,
`total` (or null) and `what`, and a tqdm bar in a runtime sends the same, at most four times a
second. The engine passes each on with the node's `step` and the `run`, checked against
`contracts/protocol.json` as it goes ([spec 018](../specs/018-protocol/spec.md)): a field the
contract does not declare is logged, never refused, so a node says nothing else through them.

Every single output in the manifest must be declared with `ctx.output` before `run` returns, and a
collection's items with `ctx.output_item` (none is an empty collection); the other way round, or two
collections of unequal length, is the node's `contract` failure. A node writes
only into `ctx.path(...)`. A failure the node understands goes through `ctx.fail(message)`: the run
fails with kind `node`, and the person reads the message as written, whatever words it uses. Called
while handling an out-of-memory error, it keeps kind `oom`, so the engine can retry with a smaller
fit; to refuse for good instead, call it after the `except` block. Any other error is reported with
its type. Stop ends a runtime node's process at once, with every process it started; a node in the
engine's process is stopped only where it calls `ctx.check_stop()`. Of the engine, node code imports
`oneframe.node` and nothing else: `Context` to type `ctx`, `Value`, and `Stopped` and `NodeFailed`
for an `except` to let through. The child makes that package, alone, importable in every runtime, so
in a runtime `import models` finds the runtime's package of that name. The node's folder is imported
as a package of its own, so a node imports its helpers relatively (`from . import utils`), and
`import utils` still finds the runtime's package of that name; the import path is never changed. A
process the node starts itself (a DataLoader worker) cannot import the node's modules by name. A run
is cached by its inputs and output-affecting params, so it must be deterministic for them (seed any
randomness from a `seed` parameter).

**Loading weights.** Prefer `.safetensors`. A `.pt`, `.pth`, `.ckpt` or `.bin` file is a pickle, and
the engine runs every runtime child with torch's `weights_only` loading forced on, so loading one
can unpickle tensors and plain containers only. A checkpoint that also holds other objects (a config
class, an enum) needs exactly those types allowed, in the node's own folder:

```python
import torch
from upstream.config import ModelConfig  # the one class this checkpoint holds besides tensors

torch.serialization.add_safe_globals([ModelConfig])
state = torch.load(ctx.file("weights"), map_location="cpu")  # a file the manifest names
```

Never turn `weights_only` off: the engine removes the variable that would, and a runtime may not
set it.

## The memory model

A node that loads a model declares what it needs, as data in `node.json`, so the engine can fit it
to the memory this machine has free before it loads, without running anything
([spec 002](../specs/002-fit-to-memory/spec.md)). The engine measures free memory, keeps a margin
(the larger of 1.5 GiB and 10% of the device, or the person's own), and changes only settings the
graph left alone: speed-only ones first, quality last, and it says which it changed.

```json
"memory": {
  "precisions": {
    "fp32": { "cuda_min_capability": null, "cpu": true },
    "fp16": { "cuda_min_capability": "6.0", "cpu": false },
    "bf16": { "cuda_min_capability": "8.0", "cpu": true }
  },
  "weights": { "fp32": 3000, "fp16": 1500, "bf16": 1500, "source": "specs/005-.../reports/....md" },
  "working": {
    "mb": 200,
    "terms": [
      { "coef": 0.00025, "of": ["resolution", "resolution", "bytes"] },
      { "coef": 0.25, "of": ["chunk_size"] }
    ],
    "source": "measured with bench:fit on <card>, at three settings"
  },
  "changes": [
    { "set": { "chunk_size": 2048 }, "costs": "speed" },
    { "set": { "precision": "fp16" }, "costs": "quality" },
    { "set": { "resolution": 512 }, "costs": "quality" }
  ],
  "upgrades": [ { "set": { "chunk_size": 32768 } } ],
  "time": { "cpu": { "seconds": 240, "at": { "resolution": 1024 }, "source": "..." } }
}
```

- **Precisions** are `fp32`, `fp16` and `bf16`. Each says the lowest compute capability it needs
  on a card (`null` for any card) and whether it runs on the processor, and may give `bytes`, the
  bytes per value of its working memory (4 at fp32 and 2 otherwise by default). The engine adds a
  `precision` param with these as its choices, the first being the default; the node reads it as
  `ctx.precision`. Do not declare a `precision` param yourself.
- **Weights** are MB per precision. With `"weights_by": "<choice param>"` they are given per
  checkpoint instead: `{ "small": { "fp32": ... }, "large": { ... } }`.
- **Working memory** is `mb` plus terms, each a coefficient times a product of factors. A factor
  is a numeric or bool param (bool as 0 or 1), `bytes`, `weights`, `<input>.<field>` (a number
  in that input's `meta`; `<input>.pixels` is width × height), or a choice param through a table:
  `"factors": { "pipeline": { "fast": 1, "full": 4 } }`. Coefficients may be negative; a result is
  never below 0. An optional input that is not connected counts as 0. Nothing is evaluated: it is
  numbers multiplied.
- **Other figures,** each a formula of the same form: `weights_on_device` (default: the weights;
  how offloading lowers the card's need, as `weights − 0.9 × weights × offload`), `system_mb`
  (default: the weights, which pass through system memory as they load) and `outside_torch_mb`
  (`mb` only: what the node's own extensions allocate on the card, default 0).
- **Changes** are what the engine may set to save memory, in order, each `costs` `speed` or
  `quality`, speed-only ones first. A speed change, and every **upgrade** (what the engine may set
  when there is room), may set only params marked `"affects": "speed"`. A quality change sets an
  output-affecting param or `precision`. The engine never changes a param the graph sets.
- **Time** is optional, per kind of device (`cpu`, `cuda`, or `cuda:8.6`): the seconds, the
  settings they were measured at, and their source. It is what the warning says when a node has
  to run on a slower device.
- **Sources.** Every figure names where it comes from: a report in this repo naming the card and
  settings, or a URL. A figure nobody has measured is `null`, with a source saying so, never a
  guess. An estimate that cannot be worked out is "unknown", and the node runs at its values.

**The larger of several parts** ([spec 024](../specs/024-larger-of/spec.md)). A peak is not always
a sum: a model may need one amount that grows with a setting and another that grows with the photo,
and peak at whichever is larger. `working`, `weights_on_device` and `system_mb` may then be written
as parts, each `mb` plus terms as above, beside the formula's one `source`:

```json
"working": {
  "larger_of": [
    { "mb": 100, "terms": [ { "coef": 0.00025, "of": ["resolution", "resolution", "bytes"] } ] },
    { "mb": 50, "terms": [ { "coef": 0.00007, "of": ["image.pixels"] } ] }
  ],
  "source": "measured with bench:fit on <card>, at three settings and three photo sizes"
}
```

Its value is the largest part's, and it is unknown when any part is (a part's `mb` is `null`, or an
input it reads does not say its size), for that part's reason. Use it when the runs show it: at
some settings the peak follows one factor and at others another, so a sum that covers every peak
comes out well above them, more so as both grow, and the fit gives up quality the machine could
have kept. Fit each part as the smallest line over the peaks where that part is the larger. Where
the needs do add up, a plain formula is the right one. Refused, each named with its formula:
fewer than two parts; a part that is itself a `larger_of` (there is one level); `mb` or `terms`
beside `larger_of`; and `larger_of` on `outside_torch_mb`, which is a number. A part needs no
`source`, and one written in a part is not read. Changing a formula's form changes the model, so
what a machine learned about the node starts over, as after any change to it.

A bad model is refused with every problem named. A node without one is not fitted, but a runtime
node still runs within a budget and under a cap. Each machine corrects a node's estimate from the
peaks its own runs measure (`<data>/memory/learned.json`, cleared by `nodes.forget`).

## What a node knows about its memory

```python
def run(ctx: Context):
    # Where it runs and at which precision; the fitted values are in ctx.params.
    device, precision = ctx.device, ctx.precision
    budget = ctx.memory_budget_mb  # the fit's budget on this device; None if not fitted
    left = ctx.memory_free_mb()  # what is left under the cap (on the processor, of the budget)
    attempt = ctx.attempt  # 1, or 2 on the engine's one retry after running out of memory
    image = ctx.fallbacks(
        "decode",
        [
            ("whole", lambda: decode(latents)),
            ("tiled", lambda: decode_tiled(latents, tile=256)),
        ],
    )
```

On a card, torch's allocator is capped before the node's code runs, at the smaller of the budget
and the free memory measured once CUDA has started (less 256 MB), less `outside_torch_mb`. An
estimate that is too low then becomes torch's `OutOfMemoryError`, not a slow spill into system
memory.

`ctx.fallbacks(step, ways)` retries one step a cheaper way in the same process. Only torch's
`OutOfMemoryError` moves it to the next way; the failed way is released first. Every way must give
the same result within rounding: a way that costs quality belongs in `changes`, where the fit can
weigh it. Each output records the way each step finished with in `meta.made_with`.

When a runtime node still runs out of memory, the engine retries it once, in a new process, with
a strictly smaller fit. A second time, it fails with kind `oom`.

## Measuring a node: bench:fit

```
npm run bench:fit -- <node> --set resolution=512 --set resolution=1024 --set resolution=2048
```

runs the node once per `--set` group (from an empty cache, with nothing learned) and writes a
report of each run's estimate, measured peak, ratio, the system memory's estimate and peak,
seconds and the free memory before, to the data root's `reports/` unless `--out` names a file or
folder. In a folder it is `<date>-<card>-<node>-fit.md` (`cpu` for the card when the node has none
here), numbered when that name is taken, so a report never replaces another; its heading names the
machine and the card. Measure a model's memory model at several settings this way, and name the
report in its `source`. The node is required: spec 002's hardware check (AC8) on this machine's card is its own
command, `npm run bench:fit-check`, which runs `engine/tests/fit_check.py` with the test node beside it.

A node that needs an input is measured inside a graph that gives it one:

```
npm run bench:fit -- --graph <graph.json> <step> --set precision=fp32 --set precision=fp16
```

`<step>` is then the key of the node in the graph. What it depends on runs once, a run up to those
steps (`upto`, as the page's Run to here), so the rest of the graph need not be complete; the step runs at
every group, over the graph's own params, and never from the cache. The report names the graph and
the size of each input.

## Windows: shared GPU memory

Since driver 536.40, a CUDA allocation that runs past the card can spill into shared system memory
instead of failing, and the run slows to a crawl. The engine's cap keeps a node's own allocations
inside the card, but not the CUDA context or other programs. To make the driver fail instead of
spilling, open the NVIDIA Control Panel, Manage 3D settings, and set "CUDA - Sysmem Fallback
Policy" to "Prefer No Sysmem Fallback", for everything or for the runtime's `python.exe`. The app
does not change this setting for you: it has no documented interface.

## File conventions per type

| Type | File | Contents |
| --- | --- | --- |
| Image | `.png` | sRGB |
| Depth | `.npz` | `depth`: float32 H x W; optional `valid` |
| PointMap | `.npz` | `points`: float32 H x W x 3; `valid` |
| Camera | `.json` | its shape: `fx`, `fy`, `cx`, `cy` and `width`, `height` (whole pixels); optional `pose` 4x4 world_from_camera |
| Clicks | `.json` | its shape: `width`, `height` of the image; `points` of `{x, y, positive}`, `boxes` of `{x0, y0, x1, y1}`, in its pixels |
| Normals, Confidence | `.npz` | `normals` / `confidence` |
| Mask | `.png` | 0/255, or 8-bit soft |
| Mesh | `.glb` | glTF's axes; `frame` (object, camera, world) and `scale` (metric, up_to_scale) on the port |
| GaussianSplat | `.ply` | Inria layout, raw (log scale, logit opacity, wxyz rotation), OpenCV's axes; `frame` and `scale` as a Mesh's |
| Pose, Scene, CameraPath | `.json` | OpenCV's axes; `frame` (camera, world) and `scale` on the port |
| Audio | `.wav` | PCM; `channels` (mono, stereo) and `loop` (seamless, none) on the port |
| ViewSet | folder | `views.json` plus images |

## Folders of your own

To try a node without adding it to `nodes/`, keep it in a folder of your own (one folder per node,
as here) and start the app with that folder in `ONEFRAME_NODES`; graphs of your own go in a folder
named by `ONEFRAME_GRAPHS`. Each is a list, as `PATH` is (`;` between folders on Windows, `:`
elsewhere), of absolute folders; a relative one is ignored. The app passes them to the engine as
`--nodes` and `--graphs`, after the repo's own (`engineCommand` in `app/main/paths.js`), and the
page lists them with the rest. The e2e test gives its test nodes and graphs this way.

## Testing a node

Put a test beside the engine tests that runs the node through the scheduler with tiny inputs. For
model nodes, keep a CPU path, and measure the memory model on a card with `bench:fit`. CI's
`models (cpu)` job runs every node that runs in a runtime with its real weights on the processor:
it installs every runtime and every node's files, then `engine/tests/models/run_on_cpu.py` feeds
each one a photo and fails a run that does not end `done`, or a depth outside 0 to 1,000 m. Its
sources are found by the port type they bring, never by name. A node that takes `Clicks` is run
once for each case of the photo's sidecar (`photo-512.box.json`), its clicks brought in by the node
that brings clicks, and each mask held to the case, in order: a box's covering enough of its box
and little outside it, a click's holding the click. A node fed by anything else needs its own
graph there.

In a test, a runtime node can run in the test's own process with its model library faked in
`sys.modules`: give the scheduler `executors` that return `EngineExecutor()` for every node (the
segmenter's tests in `test_model_nodes.py` do), so no runtime or real weights are needed.
