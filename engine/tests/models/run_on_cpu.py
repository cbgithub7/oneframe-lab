"""Spec 005's check of the model nodes with their real weights (AC2), which CI's `models (cpu)` job
runs once every runtime and every node's files are in:

    node scripts/tool.js engine/tests/models/run_on_cpu.py [--data <root>] [--nodes <folder>]...
    uv run --project engine --frozen python engine/tests/models/run_on_cpu.py --cache-key

Every node that runs in a runtime is fed the 512 px photo beside this file, through the node that
brings a photo in (found by its ports, not its name), in a graph of the two. A node that also takes
Clicks is fed them through the node that brings clicks in (found the same way), once for each case
of the sidecar beside the photo, `photo-512.box.json` (spec 025): the clicks, and what each mask must
be, in order. Each run must end `done` on the processor, the scheduler having checked every output
against its port; every valid depth it gives must lie above 0 and below 1,000 m; and a node's masks
must be as many as the case says, each the photo's size and binary, each box's covering at least
COVERED of its box with at most OUTSIDE of its pixels outside it, and each click's holding that
click. It is for a machine with no card, as CI's are: where the fit puts a node on a card, the run
is a failure, since the processor's path went unchecked. A node that needs more than an image and
clicks, or whose runtime or files are missing, is a failure, named, as is a sidecar that is missing
or does not say what it must. Each run is bench:fit's: a cache of its own, so nothing is served,
and nothing is learned. Nothing here names a node or a runtime (spec 013).

`--cache-key` prints the key CI keeps the model store under: a hash of the sha256s of every file
the nodes pin, so the cache changes only when the files do.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from oneframe import BUILTIN_NODES_DIR, __version__, ports
from oneframe.bench_fit import make_scheduler
from oneframe.graph import Graph
from oneframe.inputs import import_file
from oneframe.layout import Layout, RootRefused, open_root
from oneframe.manifest import Manifest
from oneframe.node import Value
from oneframe.registry import Registry, discover
from oneframe.runtimes.manager import Runtimes, find_uv
from oneframe.scratch import for_tool

PHOTO = Path(__file__).resolve().parent / "photo-512.jpg"
SIDECAR = PHOTO.with_suffix(".box.json")  # the clicks a node that takes them is fed (spec 025)
DEPTH_M = (0.0, 1000.0)  # every valid depth lies strictly between these (spec 005, decisions)
# A box's mask covers at least COVERED of its box, with at most OUTSIDE of its marked pixels outside
# it (spec 025, AC5). Set from SAM 2.1 small's run on the processor: an aeroplane fills 28 % of the
# box drawn round it, a tail fin 57 %, and none spills out, so 20 % and 10 % leave room for another
# model or size while an empty or misplaced mask still fails.
COVERED = 0.20
OUTSIDE = 0.10


@dataclass(frozen=True)
class Case:
    """One run of a node that takes clicks: its name, the clicks, and what each mask must be, in
    order: `{"box": [x0, y0, x1, y1]}` for a box's object, `{"point": [x, y]}` for a click's."""

    name: str
    clicks: dict[str, Any]
    masks: list[dict[str, list[float]]]


def read_cases(sidecar: Path = SIDECAR) -> list[Case] | str:
    """The sidecar's cases, or why it cannot be used: missing, not JSON, or a case without a name,
    clicks of the Clicks shape, or a box or a point for each mask."""
    try:
        data = json.loads(sidecar.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return f"{sidecar.name} is missing"
    except (OSError, ValueError) as exc:
        return f"{sidecar.name} cannot be read: {exc}"
    rows = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not rows:
        return f"{sidecar.name} has no cases"
    found: list[Case] = []
    for i, row in enumerate(rows):
        where = f"{sidecar.name}, cases[{i}]"
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            return f"{where} has no name"
        problems = ports.check_shape("Clicks", row.get("clicks"), "clicks")
        if problems:
            return f"{where}: {'; '.join(problems)}"
        masks = row.get("masks")
        if not isinstance(masks, list) or not all(_wanted(m) for m in masks):
            return f"{where} should list each mask as a box [x0, y0, x1, y1] or a point [x, y]"
        found.append(Case(row["name"], row["clicks"], masks))
    return found


def _wanted(mask: Any) -> bool:
    if not isinstance(mask, dict) or len(mask) != 1:
        return False
    (kind, at), sizes = next(iter(mask.items())), {"box": 4, "point": 2}
    return (
        kind in sizes
        and isinstance(at, list)
        and len(at) == sizes[kind]
        and all(isinstance(n, int) for n in at)
    )


def cache_key(registry: Registry) -> str:
    pinned = sorted({f.sha256 for m in registry.nodes.values() for f in m.files})
    return "models-" + hashlib.sha256("\n".join(pinned).encode("utf-8")).hexdigest()[:16]


def _brings(manifest: Manifest, type_name: str) -> str | None:
    """The param a node that brings a value of this type in reads it from: a node with no inputs,
    one output of that type, and a file param (a photo) or a json param of that type (clicks)."""
    if manifest.inputs or [spec.type for spec in manifest.outputs.values()] != [type_name]:
        return None
    return next(
        (
            n
            for n, p in manifest.params.items()
            if p.type == "file" or (p.type == "json" and p.of == type_name)
        ),
        None,
    )


def source_of(registry: Registry, type_name: str) -> Manifest | None:
    """The one node that brings a value of this type in, found by its ports, or None."""
    found = [m for m in registry.nodes.values() if _brings(m, type_name) is not None]
    return found[0] if len(found) == 1 else None


def photo_source(registry: Registry) -> Manifest:
    """The node that brings a photo in: no inputs, one Image out, and a file to read it from."""
    found = source_of(registry, "Image")
    if found is None:
        raise SystemExit("Expected one node that brings a photo in.")
    return found


def takes_clicks(node: Manifest) -> bool:
    return any(spec.type == "Clicks" for spec in node.inputs.values())


def graph_for(
    source: Manifest,
    node: Manifest,
    photo: str,
    clicker: Manifest | None = None,
    clicks: dict[str, Any] | None = None,
) -> Graph | str:
    """The photo, imported as `photo`, wired to each of the node's Image inputs, and `clicks`,
    through `clicker`, the node that brings clicks in, to each of its Clicks inputs; or why these
    cannot feed it."""
    nodes: dict[str, Any] = {"photo": {"node": source.id, "params": {_brings(source, "Image"): photo}}}
    edges = []
    for port, spec in node.inputs.items():
        if spec.type == "Image":
            edges.append({"from": f"photo.{next(iter(source.outputs))}", "to": f"step.{port}"})
        elif spec.type == "Clicks" and clicker is not None and clicks is not None:
            nodes["clicks"] = {"node": clicker.id, "params": {_brings(clicker, "Clicks"): clicks}}
            edges.append({"from": f"clicks.{next(iter(clicker.outputs))}", "to": f"step.{port}"})
        elif not spec.optional:
            return f"it needs a {spec.type} on {port}, which a photo and clicks cannot give"
    if not any(edge["from"].startswith("photo.") for edge in edges):
        return "it takes no image"
    nodes["step"] = {"node": node.id}
    return Graph.from_json({"version": 1, "nodes": nodes, "edges": edges})


def masks_check(values: list[Value], case: Case, size: tuple[int, int]) -> tuple[str | None, str]:
    """Why a node's masks fail the case (None when they pass), and what they hold, as text: as many
    as the case says, each the photo's size and binary, each box's covering at least COVERED of its
    box with at most OUTSIDE of its pixels outside it, and each click's holding the click."""
    import numpy as np
    from PIL import Image

    if len(values) != len(case.masks):
        return f"{len(values)} masks, where the case wants {len(case.masks)}", ""
    held: list[str] = []
    for index, (value, want) in enumerate(zip(values, case.masks, strict=True), start=1):
        with Image.open(value.path) as image:
            pixels = np.asarray(image)
        if pixels.shape[:2] != (size[1], size[0]):
            return (
                f"mask {index} is {pixels.shape[1]}×{pixels.shape[0]}, not the photo's {size[0]}×{size[1]}",
                "",
            )
        if not set(np.unique(pixels).tolist()) <= {0, 255}:
            return f"mask {index} is not binary", ""
        mask = pixels > 0
        if "point" in want:
            x, y = want["point"]
            if not mask[y, x]:
                return f"mask {index} does not hold the click at ({x}, {y})", ""
            held.append(f"mask {index} holds its click, {int(mask.sum())} pixels")
            continue
        x0, y0, x1, y1 = want["box"]
        inside = int(mask[y0:y1, x0:x1].sum())
        covered = inside / ((x1 - x0) * (y1 - y0))
        outside = (int(mask.sum()) - inside) / max(int(mask.sum()), 1)
        held.append(f"mask {index} covers {covered:.0%} of its box, {outside:.0%} outside it")
        if covered < COVERED or outside > OUTSIDE:
            return f"mask {index} covers {covered:.1%} of its box and has {outside:.1%} outside it", ""
    return None, "; ".join(held)


def depth_check(value: Value) -> tuple[str | None, str]:
    """Why a Depth output fails the check (None when it passes), and what it holds, as text."""
    import numpy as np

    with np.load(value.path) as data:
        depth = data["depth"]
        valid = data["valid"].astype(bool) if "valid" in data else np.isfinite(depth)
    if valid.shape != depth.shape:
        return f"its valid mask is {valid.shape}, its depth {depth.shape}", ""
    shown = depth[valid]
    if shown.size == 0:
        return "no pixel has a valid depth", ""
    low, high = float(shown.min()), float(shown.max())
    held = f"{low:.2f} to {high:.2f} m, {valid.mean():.0%} valid"
    if not (np.isfinite(shown).all() and DEPTH_M[0] < low and high < DEPTH_M[1]):
        return (
            f"its valid depths run from {low:g} to {high:g} m, not within {DEPTH_M[0]:g} to {DEPTH_M[1]:g}",
            held,
        )
    return None, held


def runs_for(
    source: Manifest, clicker: Manifest | None, node: Manifest, photo: str, cases: list[Case] | str
) -> list[tuple[str, Case | None, Graph | str]]:
    """Each run a node gets: one on the photo, or, for a node that takes clicks, one for each case
    of the sidecar; each with what it is called, its case, and its graph or why it has none."""
    if not takes_clicks(node):
        return [(node.id, None, graph_for(source, node, photo))]
    if isinstance(cases, str):
        return [(node.id, None, f"it takes clicks, and {cases}")]
    if clicker is None:
        return [(node.id, None, "it takes clicks, and no one node brings clicks in")]
    return [(f"{node.id}, {c.name}", c, graph_for(source, node, photo, clicker, c.clicks)) for c in cases]


def outputs_check(result: Any, case: Case | None, size: tuple[int, int]) -> tuple[list[str], str]:
    """What fails in a run's values, and what they hold: its depths, and its masks against the case."""
    checked = {p: depth_check(v) for p, v in result.outputs.get("step", {}).items() if v.type == "Depth"}
    if case is not None:  # a node fed clicks: each collection it gives is its masks
        for port, values in result.collections.get("step", {}).items():
            checked[port] = masks_check(values, case, size)
    problems = [f"{port}: {why}" for port, (why, _held) in checked.items() if why]
    return problems, "; ".join(f"{port} {held}" for port, (_why, held) in checked.items())


def check(data: Path, registry: Registry, manager: Runtimes) -> int:
    from PIL import Image

    source = photo_source(registry)
    clicker = source_of(registry, "Clicks")
    nodes = sorted((m for m in registry.nodes.values() if m.run.where == "runtime"), key=lambda m: m.id)
    if not nodes:
        print("No node runs in a runtime: nothing to check.")
        return 1
    with Image.open(PHOTO) as image:
        size = image.size
    cases = read_cases()
    failed = 0
    photo, _name = import_file(Layout(data), PHOTO)  # as the page's dialog imports one
    runs = [run for node in nodes for run in runs_for(source, clicker, node, photo, cases)]
    with for_tool(Layout(data)) as mine:
        for name, case, graph in runs:
            if isinstance(graph, str):
                print(f"FAILED {name}: {graph}.")
                failed += 1
                continue
            events: list[dict[str, Any]] = []
            scheduler = make_scheduler(
                data, registry, manager, mine.make("cpu-") / "cache", tmp_root=mine.folder
            )
            print(f"{name}: running on the {PHOTO.name} photo", flush=True)
            result = scheduler.run(graph, events.append)
            done = next(
                (e for e in events if e.get("event") == "node.done" and e.get("step") == "step"), None
            )
            if result.status != "done" or done is None:
                error = result.error or {}
                print(f"FAILED {name}: {result.status}, {error.get('kind')}: {error.get('message')}")
                failed += 1
                continue
            problems, held = outputs_check(result, case, size)
            device = done.get("made_with", {}).get("device")
            where = f"on {device} in {done.get('seconds')} s"
            if device != "cpu":
                problems.append(f"it ran on {device}, not the processor: run this on a machine with no card")
            if problems:
                print(f"FAILED {name}, {where}: {'; '.join(problems)}")
                failed += 1
                continue
            print(f"ok {name}, {where}: {held or 'nothing to check beyond its ports'}")
    print(f"{len(runs) - failed} of {len(runs)} model runs passed.")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="run_on_cpu", description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--data", type=Path, default=None, help="data root (default: the dev root)")
    parser.add_argument(
        "--nodes", type=Path, action="append", default=None, help="node folders (default: nodes/)"
    )
    parser.add_argument("--runtimes", type=Path, action="append", default=None, help="runtime definitions")
    parser.add_argument("--cache-key", action="store_true", help="print the model store's cache key and end")
    args = parser.parse_args(argv)
    registry = discover(args.nodes or [BUILTIN_NODES_DIR])
    if registry.problems:
        for path, problems in registry.problems.items():
            print(f"{path}: {'; '.join(problems)}", file=sys.stderr)
        return 1
    if args.cache_key:
        print(cache_key(registry))
        return 0
    try:
        data, warnings = open_root(args.data.resolve() if args.data else None, version=__version__)
    except RootRefused as exc:
        print(exc, file=sys.stderr)
        return 1
    for warning in warnings:
        print(warning, file=sys.stderr)
    return check(data.resolve(), registry, Runtimes(data.resolve(), args.runtimes, uv=find_uv(None)))


if __name__ == "__main__":
    raise SystemExit(main())
