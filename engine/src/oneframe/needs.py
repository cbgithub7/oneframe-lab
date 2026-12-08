"""What a graph needs before it can run (spec 028, requirement 5): each runtime its steps run in
that is not installed, and each node's files that are not in the model store, with the bytes each
would write, their total, and whether that fits on the drives they go to. The page's "Install
everything this graph needs" and its per-card Install and Download buttons read it, so each states
its size and refuses, before anything starts, when the drive is short. Nothing is fetched or
installed here, and nothing reads the network: a stat per file, and the runtimes' own plans.

A runtime's size is its build's `disk_mb` when its definition gives one; until a bench report
measures it, it is unknown, said as such, never counted as nothing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from oneframe import files
from oneframe.files import SpaceShort, join_and, size_text, space_short
from oneframe.graph import Graph
from oneframe.layout import Layout
from oneframe.models.runs import ORDER, state_of
from oneframe.models.store import Store
from oneframe.registry import Registry
from oneframe.runtimes.manager import Runtimes

# The runtime states an install mends; any other (installed, installing, newer_format) is not one
# the page offers to install.
INSTALLABLE = ("not_installed", "out_of_date", "moved")


def graph_needs(graph: Graph, registry: Registry, runtimes: Runtimes, store: Store) -> dict[str, Any]:
    """Each runtime and each node's files the graph's steps need and do not have; their sizes, the
    total, and `short`, the failure a press would meet when it would not fit (None when it fits, or
    when a drive cannot be read: each install and download checks again as it starts)."""
    wanted: dict[str, dict[str, Any]] = {}  # by `kind:id`, in the graph's order
    for step, row in graph.nodes.items():
        manifest = registry.nodes.get(row.node)
        if manifest is None:
            continue
        if manifest.run.where == "runtime" and manifest.run.runtime:
            _runtime(wanted, runtimes, str(manifest.run.runtime), step)
        if manifest.files:
            checkpoint = None
            if manifest.files_by is not None:
                checkpoint = str(row.params.get(manifest.files_by, manifest.default_checkpoint))
            _files(wanted, store, manifest, checkpoint, step)
    items = [item for item in wanted.values() if item["state"] != "ready"]
    known = [item["bytes"] for item in items if item["bytes"] is not None]
    unknown = [item["title"] for item in items if item["bytes"] is None and item["state"] != "blocked"]
    short = _short(items, runtimes, store)
    for item in items:  # each alone, for its own card's button
        alone = _short([item], runtimes, store)
        item["short"] = None if alone is None else {"message": alone.message, "next": alone.next}
    return {
        "items": items,
        "bytes": sum(known),
        "unknown": unknown,
        "text": join_and([_described(item) for item in items]),
        "short": None if short is None else {"message": short.message, "next": short.next},
    }


def _runtime(wanted: dict[str, dict[str, Any]], runtimes: Runtimes, runtime_id: str, step: str) -> None:
    key = f"runtime:{runtime_id}"
    if key in wanted:
        wanted[key]["steps"].append(step)
        return
    found = runtimes.definitions().runtimes.get(runtime_id)
    if found is None:
        title = runtimes.named(runtime_id)
        wanted[key] = _item("runtime", runtime_id, title, "unknown", None, step, f"{title} is not defined.")
        return
    plan = runtimes.plan_for(found)
    status = runtimes.status(found, plan)["status"]
    title = runtimes.named(runtime_id)
    if plan.blocked and status != "installed":
        wanted[key] = _item("runtime", runtime_id, title, "blocked", None, step, plan.blocked)
        return
    build = found.build(str(plan.build)) if plan.build else None
    size = build.disk_mb * 10**6 if build is not None and build.disk_mb else None
    state = status if status in (*INSTALLABLE, "installing") else "ready"
    wanted[key] = _item("runtime", runtime_id, title, state, size, step)


def _files(
    wanted: dict[str, dict[str, Any]], store: Store, manifest: Any, checkpoint: str | None, step: str
) -> None:
    key = f"files:{manifest.id}:{checkpoint}"
    if key in wanted:
        wanted[key]["steps"].append(step)
        return
    state = store.state()
    left, states = 0, set()
    for spec in manifest.files_for(checkpoint):
        found = store.presence(spec.sha256, spec.size, state)
        if found.status != "present":
            left += found.to_fetch(spec.size)
            states.add(state_of(found, downloading=False))
    by = manifest.params[manifest.files_by] if manifest.files_by else None
    title = f"{manifest.title}'s files" + (f" ({by.shown(checkpoint)})" if by is not None else "")
    # The state a person must act on first, as a run's failure names it.
    first = next((s for s in ORDER if s in states), min(states) if states else "ready")
    item = _item("files", manifest.id, title, first, left, step)
    item["checkpoint"] = checkpoint
    wanted[key] = item


def _item(
    kind: str, ident: str, title: str, state: str, size: int | None, step: str, why: str | None = None
) -> dict[str, Any]:
    return {
        "kind": kind,
        "id": ident,
        "title": title,
        "state": state,
        "bytes": size,
        "steps": [step],
        "why": why,
    }


def _described(item: dict[str, Any]) -> str:
    if item["state"] == "blocked" or item["why"]:
        return f"{item['title']} (cannot be installed here)"
    if item["state"] == "installing":
        return f"{item['title']} (being installed)"
    size = item["bytes"]
    return f"{item['title']} ({size_text(size) if size is not None else 'size not yet measured'})"


def _short(items: list[dict[str, Any]], runtimes: Runtimes, store: Store) -> SpaceShort | None:
    """Whether what would be written fits: the files on the model store's drive, the runtimes on
    the data root's; both on one drive when they share it."""
    installs = sum(i["bytes"] or 0 for i in items if i["kind"] == "runtime" and i["state"] in INSTALLABLE)
    downloads = sum(i["bytes"] or 0 for i in items if i["kind"] == "files")
    folders = {"install": Layout(runtimes.data).runtimes, "download": store.layout.models}
    try:
        if installs and downloads and _drive(folders["install"]) == _drive(folders["download"]):
            free = files.free_bytes(folders["install"])
            return space_short(folders["install"], installs + downloads, free, "install", about=True)
        for what, needed in (("install", installs), ("download", downloads)):
            short = space_short(
                folders[what], needed, files.free_bytes(folders[what]), what, what == "install"
            )
            if needed and short is not None:
                return short
    except OSError:
        return None
    return None


def _drive(folder: Path) -> int:
    """The device of the drive that holds `folder`, or will: that of its nearest folder that exists."""
    probe = Path(folder).resolve()
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    return probe.stat().st_dev
