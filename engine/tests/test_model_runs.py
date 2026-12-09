"""Spec 003: runs use only what is present (AC5). The files check comes after the fit and the
runtime check and before any process starts; a cached result needs no files; a node reads its
files through ctx.file; the fit never changes to a checkpoint that is not downloaded, and never to
one just because it is on disk."""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import shutil
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import HOLD_CODE, NO_GPU, Events, Gates, HostRuntimes, MakeNode, call, hold_manifest, wait_until
from fixtures import fit_node, machines
from fixtures.hosts import Hosts
from fixtures.store import put, sha, url_file

from oneframe import BUILTIN_NODES_DIR, bench_fit
from oneframe.cache import Cache
from oneframe.files import write_json
from oneframe.graph import Graph
from oneframe.layout import Layout
from oneframe.models import runs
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
    # SAM 2's runtime has no measured size, so the refusal also says to leave room for it.
    from oneframe.files import UNMEASURED_ROOM

    assert end["next"] == f"Free some space, or choose another folder, then try again. {UNMEASURED_ROOM}"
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


def test_install_everything_states_size_and_checks_space(
    tmp_path: Path,
    make_node: MakeNode,
    node_root: Path,
    tiny: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec 028, AC4: what a graph needs is listed with each size and the total, by title, never
    by id; with free space faked below it, the refusal names the size needed, the space free, the
    drive and what to do, as 025's download check does; and models:download refuses the same way,
    once, starting no download."""
    from oneframe import files
    from oneframe.models import tools
    from oneframe.needs import graph_needs

    reader_node(make_node)
    data = tmp_path / "data"
    registry = discover([node_root])
    runtimes = Runtimes(data, [tiny.parent], profile=lambda: NO_GPU)
    store = Store(data)
    needs = graph_needs(graph(), registry, runtimes, store)
    by = {item["kind"]: item for item in needs["items"]}
    assert (by["runtime"]["title"], by["runtime"]["state"], by["runtime"]["bytes"]) == (
        "The Tiny test runtime",
        "not_installed",
        10**6,
    )
    fetch = len(CONFIG) + len(SMALL)
    assert (by["files"]["title"], by["files"]["state"], by["files"]["bytes"]) == (
        "Reads its files's files (small)",
        "not_downloaded",
        fetch,
    )
    assert by["files"]["checkpoint"] == "small" and by["runtime"]["steps"] == ["n"]
    assert needs["bytes"] == 10**6 + fetch and needs["unknown"] == []
    assert needs["text"] == (
        f"The Tiny test runtime ({files.size_text(10**6)}) and Reads its files's files (small) "
        f"({files.size_text(fetch)})"
    )
    assert needs["short"] is None, "the test's drive has room"
    assert "'tiny'" not in json.dumps(needs) and "test.reader" not in needs["text"]

    monkeypatch.setattr(files, "free_bytes", lambda _path: 400_000)
    short = graph_needs(graph(), registry, runtimes, store)["short"]
    assert short is not None
    assert re.fullmatch(
        # The runtime and the files share the test's drive, so the one refusal counts both.
        r"This install and download needs about 1(\.\d+)? MB, but the drive has only 400 KB free"
        r" \(.+\)\.",
        short["message"],
    ), short
    assert short["next"] == "Free some space, or choose another folder, then try again."

    # The files alone, on a drive too short for them: models:download refuses before any file.
    monkeypatch.setattr(Store, "free_bytes", lambda _self: 100)
    code = tools.download(data, [node_root], "test.reader", None)
    err = capsys.readouterr().err
    assert code == 1, err
    said = f"This download needs {files.size_text(fetch)}, but the drive has only 100 bytes free"
    assert err.count(said) == 1, err  # said once, not again for each file
    assert "Free some space, or choose another folder, then try again." in err
    assert (
        not list(store.layout.models.rglob("*.part"))
        and store.presence(sha(SMALL), len(SMALL)).status == "missing"
    )


def test_an_unmeasured_runtime_is_not_counted_as_zero(
    tmp_path: Path,
    make_node: MakeNode,
    node_root: Path,
    tiny: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A runtime whose build gives no disk_mb adds no bytes. The free-space check is the known
    weights only: exactly those free still fits, and the notice asks for room; it is not a
    weights-only "fits" that hides the runtime, and it is not a refusal of a terabyte. The page's
    button and needs.text share files.size_with_runtime, and models:download prints that phrase."""
    from oneframe import files
    from oneframe.files import UNMEASURED_ROOM
    from oneframe.models import tools
    from oneframe.needs import graph_needs

    definition = json.loads((tiny / "runtime.json").read_text(encoding="utf-8"))
    for build in definition["builds"]:
        build.pop("disk_mb", None)
    (tiny / "runtime.json").write_text(json.dumps(definition), encoding="utf-8")
    reader_node(make_node)
    data = tmp_path / "data"
    registry = discover([node_root])
    runtimes = Runtimes(data, [tiny.parent], profile=lambda: NO_GPU)
    store = Store(data)
    fetch = len(CONFIG) + len(SMALL)
    monkeypatch.setattr(files, "free_bytes", lambda _path: fetch)
    needs = graph_needs(graph(), registry, runtimes, store)
    by = {item["kind"]: item for item in needs["items"]}
    assert by["runtime"]["bytes"] is None and by["files"]["bytes"] == fetch
    assert needs["bytes"] == fetch, "the runtime's missing size is not added, and not as a terabyte"
    assert needs["short"] is None, needs["short"]
    assert needs["notice"] == UNMEASURED_ROOM
    phrase = files.size_with_runtime(fetch, True)
    assert "size not yet measured" in needs["text"], needs["text"]
    assert phrase in needs["text"], needs["text"]
    assert "and more" not in needs["text"]

    # Far below the weights, and far below a terabyte, so counting the runtime as 10**12
    # would name that instead of the known size.
    monkeypatch.setattr(files, "free_bytes", lambda _path: 100)
    short = graph_needs(graph(), registry, runtimes, store)["short"]
    assert short is not None
    assert files.size_text(fetch) in short["message"], short
    assert UNMEASURED_ROOM in short["next"], short
    assert "1000 GB" not in short["message"] and "1.0 TB" not in short["message"]

    monkeypatch.setattr(Store, "free_bytes", lambda _self: 100)
    code = tools.download(data, [node_root], "test.reader", None, runtime_roots=[tiny.parent])
    err = capsys.readouterr().err
    assert code == 1, err
    assert phrase in err, err
    assert UNMEASURED_ROOM in err, err
    assert "1000 GB" not in err and "1.0 TB" not in err
