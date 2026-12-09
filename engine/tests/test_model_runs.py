"""Spec 003: runs use only what is present (AC5). The files check comes after the fit and the
runtime check and before any process starts; a cached result needs no files; a node reads its
files through ctx.file; the fit never changes to a checkpoint that is not downloaded, and never to
one just because it is on disk."""

from __future__ import annotations

import copy
import errno
import json
import logging
import os
import re
import shutil
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import HOLD_CODE, Events, Gates, HostRuntimes, MakeNode, call, hold_manifest, wait_until
from fixtures import fit_node, machines
from fixtures.hosts import Hosts
from fixtures.store import commit_of, hub_folder, put, sha, url_file

from oneframe import BUILTIN_NODES_DIR, bench_fit
from oneframe.cache import Cache
from oneframe.files import write_json
from oneframe.graph import Graph
from oneframe.layout import Layout
from oneframe.models import runs
from oneframe.models import store as store_module
from oneframe.models.runs import READING, READING_FORMAT, in_use, reading
from oneframe.models.store import Store
from oneframe.registry import discover
from oneframe.runtimes.manager import Runtimes
from oneframe.scheduler import Scheduler, for_root
from oneframe.scratch import Scratch
from oneframe.server import Engine

SMALL = b"small weights " * 4000
LARGE = b"large weights " * 9000
CONFIG = b'{"layers": 4}\n'

# Reads its files through ctx.file and says what it read, and that it was listed as reading them.
READER = """
import hashlib, json, os
from pathlib import Path

def run(ctx):
    ctx.stage("pid", str(os.getpid()))
    seen = {}
    for name in ("config", "weights"):
        path = ctx.file(name)
        seen[name] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "path": str(path)}
    listed = Path(os.environ.get("READING_LIST", "")) if os.environ.get("READING_LIST") else None
    seen["listed"] = json.loads(listed.read_text())["sha256"] if listed and listed.is_file() else None
    try:
        ctx.file("other")
    except Exception as exc:
        seen["other"] = str(exc)
    out = ctx.path("read.json")
    out.write_text(json.dumps(seen), encoding="utf-8")
    ctx.output("text", out)
"""


def reader_node(make_node: MakeNode, memory: dict[str, Any] | None = None, default: str = "small") -> None:
    manifest: dict[str, Any] = {
        "id": "test.reader",
        "version": "1",
        "title": "Reads its files",
        "category": "evaluate",
        "outputs": {"text": "Text"},
        "params": {"checkpoint": {"type": "choice", "choices": ["small", "large"], "default": default}},
        "run": {"where": "runtime", "runtime": "tiny", "entry": "node.py:run"},
        "devices": ["cpu"],
        "files_by": "checkpoint",
        "files": [
            url_file("config", CONFIG, format="other"),
            url_file("weights", SMALL, format="other", checkpoints=["small"]),
            {
                **url_file("weights-large", LARGE, format="other", checkpoints=["large"]),
                "name": "weights_large",
            },
        ],
    }
    if memory is not None:
        manifest["memory"] = memory
    make_node(manifest, READER)


def graph(**params: Any) -> Graph:
    return Graph.from_json(
        {"version": 1, "nodes": {"n": {"node": "test.reader", "params": params}}, "edges": []}
    )


def scheduler(data: Path, node_root: Path, machine: dict[str, Any] | None = None) -> Scheduler:
    return for_root(
        data,
        discover([node_root]),
        HostRuntimes(),
        Cache(data / "cache" / "objects", data / "cache" / "tmp"),
        machine=(lambda _cards: machine)
        if machine is not None
        else lambda _cards: machines.get("no GPU, 32 GB"),
        tmp_root=data / "cache" / "tmp" / "0",
    )


def failure(events: Events) -> dict[str, Any]:
    return events.of("node.failed")[0]


def test_before_any_download_the_node_fails_with_kind_files_and_no_process_starts(
    tmp_path: Path, make_node: MakeNode, node_root: Path, events: Events
) -> None:
    reader_node(make_node)
    result = scheduler(tmp_path / "data", node_root).run(graph(), events.append)
    assert result.status == "failed" and events.of("stage") == [] and events.of("node.start") == []
    failed = failure(events)
    assert (failed["kind"], failed["reason"], failed["retry"]) == ("files", "not_downloaded", False)
    assert failed["bytes_left"] == len(CONFIG) + len(SMALL)
    assert [(f["name"], f["state"]) for f in failed["files"]] == [
        ("config", "not_downloaded"),
        ("weights", "not_downloaded"),
    ]
    assert failed["next"] == "npm run models:download -- test.reader"
    assert "present_checkpoint" not in failed
    # a partial download, with no job running, is incomplete
    store = Store(tmp_path / "data")
    store.partial(sha(SMALL)).parent.mkdir(parents=True)
    store.partial(sha(SMALL)).write_bytes(SMALL[:1000])
    events.clear()
    scheduler(tmp_path / "data", node_root).run(graph(), events.append)
    assert failure(events)["reason"] == "incomplete"
    assert failure(events)["bytes_left"] == len(CONFIG) + len(SMALL) - 1000


def test_with_the_runtime_missing_too_the_failure_is_kind_runtime(
    tmp_path: Path, make_node: MakeNode, node_root: Path, events: Events
) -> None:
    reader_node(make_node)
    data = tmp_path / "data"
    found = for_root(
        data, discover([node_root]), None, Cache(data / "cache" / "objects", data / "cache" / "tmp")
    )  # no runtime installed
    found.run(graph(), events.append)
    assert failure(events)["kind"] == "runtime"


def test_after_the_download_the_node_reads_through_ctx_file_and_a_cached_result_needs_no_files(
    tmp_path: Path, make_node: MakeNode, node_root: Path, events: Events, monkeypatch: pytest.MonkeyPatch
) -> None:
    reader_node(make_node)
    data = tmp_path / "data"
    put(data, CONFIG, SMALL)
    listed = data / "cache" / "tmp" / "0" / READING
    monkeypatch.setenv("READING_LIST", str(listed))
    result = scheduler(data, node_root).run(graph(), events.append)
    assert result.status == "done", result.error
    seen = json.loads(result.outputs["n"]["text"].path.read_text(encoding="utf-8"))
    store = Store(data)
    assert seen["config"] == {"sha256": sha(CONFIG), "path": str(store.blob(sha(CONFIG)))}
    assert seen["weights"]["sha256"] == sha(SMALL)
    assert seen["listed"] == sorted([sha(CONFIG), sha(SMALL), sha(LARGE)])  # all it could read, while it ran
    assert "'other' is not a file this run reads (it reads: config, weights)" in seen["other"]
    assert not listed.exists()  # and no longer
    # The cached result is served even with the files gone.
    store.drop(sha(SMALL))
    events.clear()
    again = scheduler(data, node_root).run(graph(), events.append)
    assert again.status == "done" and events.kinds()[1] == "node.cached"


def test_a_changed_file_reads_as_changed(
    tmp_path: Path, make_node: MakeNode, node_root: Path, events: Events
) -> None:
    reader_node(make_node)
    data = tmp_path / "data"
    put(data, CONFIG, SMALL)
    blob = Store(data).blob(sha(SMALL))
    blob.chmod(0o644)
    info = blob.stat()
    os.utime(blob, ns=(info.st_atime_ns, info.st_mtime_ns + 5 * 10**9))  # a new modification time
    scheduler(data, node_root).run(graph(), events.append)
    failed = failure(events)
    assert (failed["reason"], failed["files"][0]["why"]) == (
        "changed",
        "it was modified after it was checked",
    )
    assert failed["next"].startswith("Download again (npm run models:download -- test.reader)")
    assert "drive" not in failed["message"], "re-checking a changed file writes nothing, so needs no space"
    blob.write_bytes(SMALL[:-10])  # truncated
    events.clear()
    scheduler(data, node_root).run(graph(), events.append)
    assert failure(events)["reason"] == "changed"
    # a change that keeps both the size and the time is models.verify's to catch (test_model_jobs)


def test_a_result_is_stored_under_the_manifest_the_run_used(
    tmp_path: Path, make_node: MakeNode, node_root: Path, events: Events
) -> None:
    reader_node(make_node)
    data = tmp_path / "data"
    put(data, CONFIG, SMALL, LARGE)
    loaded = scheduler(data, node_root)  # the registry as loaded: the old pins
    first = loaded.run(graph(), events.append)
    key = first.records["n"]["key"]
    # A re-pin on disk, without a reload: the weights now name the large file.
    path = node_root / "test.reader" / "node.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["files"][1] = url_file("weights", LARGE, format="other", checkpoints=["small"])
    path.write_text(json.dumps(manifest), encoding="utf-8")
    events.clear()
    second = loaded.run(graph(), events.append)
    assert second.records["n"] == {"cached": True, "key": key}  # it used the old pins, under their key
    events.clear()
    reloaded = scheduler(data, node_root).run(graph(), events.append)
    assert reloaded.records["n"]["key"] != key and not reloaded.records["n"]["cached"]
    seen = json.loads(reloaded.outputs["n"]["text"].path.read_text(encoding="utf-8"))
    assert seen["weights"]["sha256"] == sha(LARGE)


CHECKPOINT_MODEL: dict[str, Any] = {
    "precisions": {"fp32": {"cuda_min_capability": None, "cpu": True}},
    "weights_by": "checkpoint",
    "weights": {"small": {"fp32": 1000}, "large": {"fp32": 3000}, "source": fit_node.SOURCE},
    "working": {"mb": 100, "source": fit_node.SOURCE},
    "changes": [{"set": {"checkpoint": "small"}, "costs": "quality"}],
}
ROOMY = machines.machine([], 20000, 34360)
TIGHT = machines.machine([], 3500, 8000)  # margin 1.6 GB: small (1.1 GB) fits, large (3.1 GB) does not


@pytest.mark.parametrize(
    ("default", "params"),
    [("small", {"checkpoint": "large"}), ("large", {})],
    ids=["large set over a small default", "large by default"],
)
def test_the_engine_never_switches_to_a_checkpoint_because_it_is_on_disk(
    tmp_path: Path, make_node: MakeNode, node_root: Path, events: Events, default: str, params: dict[str, Any]
) -> None:
    reader_node(make_node, copy.deepcopy(CHECKPOINT_MODEL), default=default)
    data = tmp_path / "data"
    put(data, CONFIG, SMALL)
    scheduler(data, node_root, machine=ROOMY).run(graph(**params), events.append)
    fit = events.of("node.fit")[0]
    assert (fit["outcome"], fit["values"]["checkpoint"]) == ("fits", "large")
    failed = failure(events)
    assert (failed["kind"], failed["reason"], failed["present_checkpoint"]) == (
        "files",
        "not_downloaded",
        "small",
    )
    assert "Its checkpoint small is downloaded." in failed["message"]
    assert failed["next"] == "npm run models:download -- test.reader" + (
        " --checkpoint large" if default == "small" else ""
    )


def test_a_change_to_a_checkpoint_that_is_not_downloaded_is_skipped_and_named_when_only_it_fits(
    tmp_path: Path, make_node: MakeNode, node_root: Path, events: Events
) -> None:
    reader_node(make_node, copy.deepcopy(CHECKPOINT_MODEL), default="large")
    data = tmp_path / "data"
    put(data, CONFIG, LARGE)
    scheduler(data, node_root, machine=TIGHT).run(graph(), events.append)
    fit = events.of("node.fit")[0]
    assert fit["skipped"] == [{"change": 0, "why": "checkpoint small is not downloaded"}]
    failed = failure(events)
    assert failed["kind"] == "memory"
    assert (
        "Only checkpoint small would fit in the free memory, and it is not downloaded "
        f"({round(len(SMALL) / 1e6)} MB to download)" in failed["message"]
    )
    # With small downloaded too, the fit changes to it for memory, and the node runs.
    put(data, SMALL)
    events.clear()
    result = scheduler(data, node_root, machine=TIGHT).run(graph(), events.append)
    assert result.status == "done", result.error
    assert events.of("node.fit")[0]["values"]["checkpoint"] == "small"


def test_bench_fit_reads_files_too(tmp_path: Path, make_node: MakeNode, node_root: Path, tiny: Path) -> None:
    reader_node(make_node)
    data = tmp_path / "data"
    put(data, CONFIG, SMALL)
    manager = Runtimes(data, [tiny.parent], uv=sys.executable, profile=lambda: machines.get("no GPU, 32 GB"))
    manager.python_for = lambda _r: Path(sys.executable)  # type: ignore[method-assign]
    found = bench_fit.make_scheduler(data, discover([node_root]), manager, tmp_path / "bench-cache")
    report = bench_fit.bench_node(found, "test.reader", [{}])
    assert report["runs"][0]["status"] == "done", report["runs"][0]


def test_a_sam2_download_is_refused_when_the_drive_is_short(
    engine: Engine, events: Events, node_root: Path, hub: Hosts, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 025, AC7: with the store's drive faked below the pinned size, SAM 2.1's download is
    refused before a byte, with the size it needs, the space free, the drive and what to do next
    (requirement 8's pattern), and nothing is written or asked of the hub."""
    shutil.copytree(BUILTIN_NODES_DIR / "segment.sam2", node_root / "segment.sam2")
    call(engine, "nodes.reload")
    small = next(f for f in discover([node_root]).get("segment.sam2").files if f.name == "small")
    free = 100_000_000
    monkeypatch.setattr(Store, "free_bytes", lambda _self: free)

    def download() -> dict[str, Any]:
        job = call(engine, "models.download", node="segment.sam2")["result"]["job"]
        ends = ("model.done", "model.failed", "model.stopped")
        return wait_until(
            lambda: next((e for e in list(events) if e.get("job") == job and e["event"] in ends), None),
            "the download to end",
        )

    end = download()
    models = Layout(engine.data).models
    assert (end["event"], end.get("reason")) == ("model.failed", "no_space"), end
    assert end["message"] == (
        f"This download needs {round(small.size / 1e6)} MB, but the drive has only 100 MB free ({models})."
    )
    assert re.fullmatch(
        r"This download needs [\d.]+ [GMK]B, but the drive has only [\d.]+ [GMK]B free \(.+\)\.",
        end["message"],
    )
    assert end["next"] == "Free some space, or choose another folder, then try again."
    assert [(f["name"], f["outcome"]) for f in end["files"]] == [("small", "failed")]
    phases = [e["phase"] for e in events if e["event"] == "model.file"]
    assert phases == ["failed"], "no file started"
    store = Store(engine.data)
    assert store.presence(small.sha256, small.size).status == "missing"
    assert not store.partial(small.sha256).exists() and hub.requests() == []
    # with exactly enough free, it is not refused for space (the test hub has no such file)
    free = small.size
    events.clear()
    assert download().get("reason") != "no_space"


def test_in_use_reads_the_lists_of_live_processes_only(tmp_path: Path) -> None:
    from oneframe.files import FileLock, lock_file

    layout = Layout(tmp_path / "data")
    for slot in ("0", "1"):  # 0's process is alive (its lock held below); 1's has ended
        folder = layout.tmp / slot
        folder.mkdir(parents=True)
        (folder / READING).write_text(json.dumps({"format": 1, "sha256": [slot * 64]}), encoding="utf-8")
    lock = FileLock(lock_file(layout.locks, "tmp-0"))
    assert lock.acquire()
    try:
        assert in_use(layout) == {"0" * 64}
    finally:
        lock.release()
    assert in_use(layout) == set()


def test_in_the_tiny_runtime_a_node_reads_its_files_through_ctx_file(
    tmp_path: Path,
    make_node: MakeNode,
    node_root: Path,
    events: Events,
    tiny: Path,
    uv_exe: str,
    uv_home: Path,
) -> None:
    reader_node(make_node)
    data = tmp_path / "data"
    put(data, CONFIG, SMALL)
    manager = Runtimes(
        data, [tiny.parent], uv=uv_exe, profile=lambda: machines.get("no GPU, 32 GB"), uv_home=uv_home
    )
    assert manager.install("tiny") is not None
    found = for_root(
        data, discover([node_root]), manager, Cache(data / "cache" / "objects", data / "cache" / "tmp")
    )
    result = found.run(graph(), events.append)
    assert result.status == "done", result.error
    seen = json.loads(result.outputs["n"]["text"].path.read_text(encoding="utf-8"))
    assert (seen["config"]["sha256"], seen["weights"]["sha256"]) == (sha(CONFIG), sha(SMALL))


def test_a_file_any_run_reads_is_not_removed(
    tmp_path: Path,
    make_node: MakeNode,
    node_root: Path,
    events: Events,
    gates: Gates,
    stop_after: Callable[[float], threading.Event],
) -> None:
    """Spec 023, AC7: a file a first run reads is still listed as in use after a second run starts
    and after that second run ends, and no longer once the first has ended. Each run holds, then
    reaches a node that reads a file of its own (not downloaded, so that step fails files)."""
    first, second = b"what the first run reads", b"what the second run reads"
    make_node(hold_manifest("test.hold"), HOLD_CODE)  # the engine's slot
    make_node(hold_manifest("test.hold_cpu", where="runtime"), HOLD_CODE)  # the processor's
    for name, data in (("first", first), ("second", second)):
        make_node(
            {
                "id": f"test.reads_{name}",
                "version": "1",
                "title": name,
                "category": "evaluate",
                "inputs": {"text": "Text"},
                "outputs": {"text": "Text"},
                "files": [url_file(name, data, format="other")],
                "run": {"where": "runtime", "runtime": "test", "entry": "node.py:run"},
                "devices": ["cpu"],
            }
        )
    data = tmp_path / "data"
    layout = Layout(data)
    scratch = Scratch.claim(layout)  # this process's folder, its lock held, as the engine's is
    try:
        found = scheduler(data, node_root)
        found.tmp_root = scratch.folder
        stop = stop_after(60)

        def started(run_id: str, hold: str) -> threading.Thread:
            graph = Graph.from_json(
                {
                    "nodes": {
                        "h": {"node": hold, "params": {"gate": gates(run_id)}},
                        "r": {"node": f"test.reads_{run_id}"},
                    },
                    "edges": [{"from": "h.text", "to": "r.text"}],
                }
            )
            thread = threading.Thread(target=found.run, args=(graph, events.append, stop, run_id))
            thread.start()
            wait_until(lambda: [e for e in events.of("stage") if e["run"] == run_id], f"run {run_id} to hold")
            return thread

        def ended(run_id: str) -> list[dict[str, Any]]:
            return [e for e in events.of("run.failed") if e["run"] == run_id]

        one = started("first", "test.hold")
        assert in_use(layout) == {sha(first)}
        two = started("second", "test.hold_cpu")
        assert in_use(layout) == {sha(first), sha(second)}
        gates.open("second")
        wait_until(lambda: ended("second"), "the second run to end")
        two.join(30)
        assert in_use(layout) == {sha(first)}, "the first run still reads its file"
        gates.open("first")
        wait_until(lambda: ended("first"), "the first run to end")
        one.join(30)
        assert in_use(layout) == set()
        assert [e["kind"] for e in events.of("node.failed")] == ["files", "files"]
    finally:
        scratch.release()


# Reads its repository folder, then holds on its gate, if it has one, until the gate is opened.
VIEW_HOLD = """
import json, time
from pathlib import Path

def run(ctx):
    config = (ctx.snapshot("tiny") / "config.json").read_text(encoding="utf-8")
    if ctx.params["gate"]:
        gate = Path(ctx.params["gate"])
        ctx.stage("held", gate.name)
        while not gate.exists():
            ctx.check_stop()
            time.sleep(0.02)
    out = ctx.path("read.json")
    out.write_text(json.dumps({"config": config, "revision": ctx.revision("tiny")}), encoding="utf-8")
    ctx.output("text", out)
"""


def test_a_view_a_run_reads_is_not_rebuilt(
    tmp_path: Path,
    make_node: MakeNode,
    node_root: Path,
    events: Events,
    gates: Gates,
    stop_after: Callable[[float], threading.Event],
) -> None:
    """Spec 027, AC6: while a run reads a runtime's view at one commit, a run whose node pins the
    folder at another does not move the view: it waits, and can be stopped while it waits; once the
    first run ends, the view is rebuilt at the new commit, and the old snapshot is gone."""
    first = {"config.json": b'{"commit": 1}', "weights.bin": b"first weights " * 50}
    second = {"config.json": b'{"commit": 2}', "weights.bin": b"second weights " * 50}
    one, two = commit_of("view", "1"), commit_of("view", "2")

    def node(commit: str, files: dict[str, bytes]) -> None:
        make_node(
            {
                "id": "test.view_hold",
                "version": "1",
                "title": "Reads its folder, then holds",
                "category": "evaluate",
                "outputs": {"text": "Text"},
                "params": {"gate": {"type": "string", "default": ""}},
                "run": {"where": "runtime", "runtime": "test", "entry": "node.py:run"},
                "devices": ["cpu"],
                "files": [hub_folder("tiny", "Org/Tiny-Model", commit, files)],
            },
            VIEW_HOLD,
        )

    def graph(gate: str = "") -> Graph:
        return Graph.from_json(
            {"version": 1, "nodes": {"r": {"node": "test.view_hold", "params": {"gate": gate}}}, "edges": []}
        )

    def of_run(run_id: str, kind: str) -> list[dict[str, Any]]:
        return [e for e in events.of(kind) if e["run"] == run_id]

    data = tmp_path / "data"
    layout = Layout(data)
    view = layout.views / "test" / "models--Org--Tiny-Model"
    put(data, *first.values(), *second.values())
    node(one, first)
    scratch = Scratch.claim(layout)  # this process's folder, its lock held, as the engine's is
    stop, stopped = stop_after(60), threading.Event()
    threads: list[threading.Thread] = []
    try:
        reads_one = scheduler(data, node_root)
        reads_one.tmp_root = scratch.folder
        held = threading.Thread(
            target=reads_one.run, args=(graph(gates("first")), events.append, stop, "first")
        )
        threads.append(held)
        held.start()
        wait_until(lambda: of_run("first", "stage"), "the first run to hold")
        assert (view / "refs" / "main").read_text(encoding="utf-8") == one

        node(two, second)  # the node is pinned again, at the next commit
        reads_two = scheduler(data, node_root)
        reads_two.tmp_root = scratch.folder
        waiter = threading.Thread(target=reads_two.run, args=(graph(), events.append, stopped, "stopped"))
        later = threading.Thread(target=reads_two.run, args=(graph(), events.append, stop, "second"))
        threads += [waiter, later]
        waiter.start()
        later.start()
        wait_until(lambda: of_run("stopped", "run.start") and of_run("second", "run.start"), "both to start")
        time.sleep(1.0)  # long enough for a view that would be rebuilt to be
        assert (view / "refs" / "main").read_text(encoding="utf-8") == one
        assert sorted(p.name for p in (view / "snapshots").iterdir()) == [one]
        assert of_run("second", "node.start") == [] and of_run("stopped", "node.start") == []

        stopped.set()  # a run waiting for the view is stopped as any other
        wait_until(lambda: of_run("stopped", "run.stopped"), "the waiting run to stop")
        waiter.join(30)
        assert (view / "refs" / "main").read_text(encoding="utf-8") == one

        gates.open("first")
        held.join(30)
        assert of_run("first", "run.done"), events.of("run.failed")
        later.join(30)
        assert of_run("second", "run.done"), events.of("run.failed")
        assert (view / "refs" / "main").read_text(encoding="utf-8") == two
        assert sorted(p.name for p in (view / "snapshots").iterdir()) == [two]
        result = json.loads((view / "snapshots" / two / "config.json").read_text(encoding="utf-8"))
        assert result == {"commit": 2}
    finally:
        # A failed check leaves no run behind to hold the test session open: each is stopped first.
        stop.set()
        stopped.set()
        for thread in threads:
            thread.join(30)
        scratch.release()


def test_a_view_that_cannot_be_laid_out_fails_its_step_not_the_run(
    tmp_path: Path, make_node: MakeNode, node_root: Path, events: Events, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A drive that takes neither a link nor a copy (full, say) fails the step that reads the folder,
    kind `store`, and the run ends as a failed run, never as an engine bug."""
    files = {"config.json": b'{"commit": 1}'}
    make_node(
        {
            "id": "test.view_hold",
            "version": "1",
            "title": "Reads its folder",
            "category": "evaluate",
            "outputs": {"text": "Text"},
            "params": {"gate": {"type": "string", "default": ""}},
            "run": {"where": "runtime", "runtime": "test", "entry": "node.py:run"},
            "devices": ["cpu"],
            "files": [hub_folder("tiny", "Org/Tiny-Model", commit_of("full"), files)],
        },
        VIEW_HOLD,
    )
    data = tmp_path / "data"
    put(data, *files.values())

    def no_link(source: Path, target: Path) -> None:
        raise OSError(errno.EXDEV, "the drive cannot link these", str(target))

    def no_space(source: Path, target: Path, **_kw: Any) -> None:
        raise OSError(errno.ENOSPC, "No space left on device", str(target))

    monkeypatch.setattr(store_module, "hard_link", no_link)
    monkeypatch.setattr(store_module.shutil, "copy2", no_space)
    graph = Graph.from_json({"version": 1, "nodes": {"r": {"node": "test.view_hold"}}, "edges": []})
    result = scheduler(data, node_root).run(graph, events.append)
    assert result.status == "failed" and result.error is not None
    failed = failure(events)
    assert (failed["kind"], failed["reason"], failed["step"]) == ("store", "os_refused", "r"), failed
    assert "No space left" in failed["message"] and events.of("node.start") == []
    assert [e["kind"] for e in events.of("run.failed")] == ["store"]


def test_a_runtime_name_that_is_not_a_folder_fails_its_step_not_the_run(
    tmp_path: Path, make_node: MakeNode, node_root: Path, events: Events
) -> None:
    """A node reading a repository folder whose runtime's name could not be a view's folder (no
    runtime can have it) fails its step as an unknown runtime, never the run as an engine bug, and
    nothing is laid out."""
    files = {"config.json": b'{"commit": 1}'}
    make_node(
        {
            "id": "test.view_hold",
            "version": "1",
            "title": "Reads its folder",
            "category": "evaluate",
            "outputs": {"text": "Text"},
            "params": {"gate": {"type": "string", "default": ""}},
            "run": {"where": "runtime", "runtime": "my runtime", "entry": "node.py:run"},
            "devices": ["cpu"],
            "files": [hub_folder("tiny", "Org/Tiny-Model", commit_of("named"), files)],
        },
        VIEW_HOLD,
    )
    data = tmp_path / "data"
    put(data, *files.values())
    graph = Graph.from_json({"version": 1, "nodes": {"r": {"node": "test.view_hold"}}, "edges": []})
    result = scheduler(data, node_root).run(graph, events.append)
    assert result.status == "failed" and result.error is not None
    failed = failure(events)
    assert (failed["kind"], failed["reason"], failed["step"]) == ("runtime", "unknown", "r"), failed
    assert "'my runtime'" in failed["message"] and events.of("node.start") == []
    assert not Layout(data).views.exists()


def test_a_list_of_what_is_read_that_will_not_go_is_written_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """On Windows a reader (another process's in_use) can hold reading.json as the last run ends,
    so it cannot be deleted: it is written empty instead, and never names a file once every run has
    ended. When even that fails, it is logged, the run ends as it would, and nothing is left counted
    (spec 023's fix-up)."""
    folder = tmp_path / "tmp" / "1"
    folder.mkdir(parents=True)
    listed = folder / READING
    unlink = Path.unlink

    def held(self: Path, missing_ok: bool = False) -> None:
        if self == listed:
            raise PermissionError(13, "held by a reader", str(self))
        unlink(self, missing_ok=missing_ok)

    def shas() -> list[str]:
        return json.loads(listed.read_text(encoding="utf-8"))["sha256"]

    monkeypatch.setattr(Path, "unlink", held)
    with reading(folder, ["a", "b"]):
        with reading(folder, ["b", "c"]):
            assert shas() == ["a", "b", "c"]
        assert shas() == ["a", "b"], "b is still read by the first run"
    assert json.loads(listed.read_text(encoding="utf-8")) == {"format": READING_FORMAT, "sha256": []}
    assert listed not in runs._LISTED

    def nothing_written(path: Path, data: dict[str, Any], **kw: Any) -> None:
        if path == listed and not data["sha256"]:
            raise OSError("the disk is full")
        write_json(path, data, **kw)

    monkeypatch.setattr(runs, "write_json", nothing_written)
    caplog.set_level(logging.WARNING, logger="oneframe.models.runs")
    with reading(folder, ["d"]):
        assert shas() == ["d"]
    assert any("could not write the list" in r.getMessage() for r in caplog.records)
    assert listed not in runs._LISTED, "nothing is left counted"
    monkeypatch.undo()
    with reading(folder, ["e"]):
        assert shas() == ["e"], "the next run lists what it reads, and only that"
    assert not listed.exists()
