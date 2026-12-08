"""The runtime methods over the engine's NDJSON server: list, plan, install (with its events), stop
and remove; an engine killed in the middle of an install; and listing and planning with the network
shut (AC4, AC6)."""

from __future__ import annotations

import hashlib
import json
import socket
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pytest
from conftest import (
    HOLD_CODE,
    NO_GPU,
    Events,
    Gates,
    MakeEngine,
    MakeNode,
    StartEngine,
    add_source,
    hold_manifest,
    upstream_archive,
    wait_until,
)
from fixtures import fit_node, machines
from fixtures.engine_process import EngineProcess
from fixtures.hosts import TRANSFER, Hosts, Stall

from oneframe import BUILTIN_NODES_DIR
from oneframe.errors import Stopped
from oneframe.models.store import Store
from oneframe.models.transport import Policy
from oneframe.runtimes import install as runtime_install
from oneframe.server import Engine

WAIT_S = 180  # the first install in a session fetches Python 3.11
# The engine as a process, trusting the test hosts' CA for downloads.
SERVE = Path(__file__).parent / "fixtures" / "serve.py"


def _serve(start: StartEngine, data: Path, runtime_root: Path, uv: str, uv_home: Path) -> EngineProcess:
    """The engine as the app runs it, on the built-in nodes and this runtime root, once it is ready."""
    argv = [sys.executable, str(SERVE), "--data", str(data), "--runtimes", str(runtime_root)]
    argv += ["--nodes", str(BUILTIN_NODES_DIR), "--uv", uv, "--uv-home", str(uv_home)]
    server = start(argv, wait_s=WAIT_S)
    server.event("engine.ready")
    return server


def _stalled_source(tiny: Path, hosts: Hosts) -> int:
    """Give the tiny runtime a source whose first download stops halfway and is held there; how
    many bytes it sends first."""
    archive = upstream_archive()
    url = hosts.add_file("/up.tar.gz", archive)
    half = len(archive) // 2
    hosts.fault(url, Stall(at=half))
    add_source(tiny, url, archive)
    return half


def test_the_runtime_methods_work_over_the_server(
    tmp_path: Path, tiny: Path, uv_exe: str, uv_home: Path, engine_process: StartEngine
) -> None:
    data = tmp_path / "data"
    server = _serve(engine_process, data, tiny.parent, uv_exe, uv_home)
    try:
        hello = server.call("engine.hello")["result"]
        assert {
            "runtimes.list",
            "runtimes.plan",
            "runtimes.install",
            "runtimes.stop",
            "runtimes.remove",
        } <= set(hello["methods"])
        [row] = server.call("runtimes.list")["result"]["runtimes"]
        assert row["id"] == "tiny" and row["status"] == "not_installed"
        build = row["plan"]["build"]
        assert build in ("cpu", "cu130")  # whatever this machine runs

        plans = server.call("runtimes.plan", {"runtime": "tiny", "refresh": True})["result"]
        assert plans["plans"][0]["build"] == build and "raw" not in plans["profile"]
        assert (
            server.call("runtimes.plan", {"runtime": "nope"})["error"]["message"]
            == "No runtime called 'nope' is defined."
        )
        assert server.call("runtimes.stop", {"runtime": "tiny"})["result"] == {"stopping": False}

        assert server.call("runtimes.install", {"runtime": "tiny"})["result"] == {
            "runtime": "tiny",
            "build": build,
        }
        server.event("runtime.start", runtime="tiny")
        done = server.event("runtime.done", "runtime.failed", "runtime.stopped", runtime="tiny")
        assert done["event"] == "runtime.done", done
        assert server.call("runtimes.list")["result"]["runtimes"][0]["status"] == "installed"
        assert server.call("runtimes.install", {"runtime": "tiny"})["result"] == {
            "runtime": "tiny",
            "already": True,
        }

        removed = server.call("runtimes.remove", {"runtime": "tiny"})["result"]
        assert removed == {"runtime": "tiny", "removed": str(data / "runtimes" / "tiny")}
        assert server.call("runtimes.list")["result"]["runtimes"][0]["status"] == "not_installed"
    finally:
        server.close()


def test_a_killed_install_is_not_installed_and_a_second_install_completes(
    tmp_path: Path, tiny: Path, uv_exe: str, uv_home: Path, hosts: Hosts, engine_process: StartEngine
) -> None:
    half = _stalled_source(tiny, hosts)
    data = tmp_path / "data"
    server = _serve(engine_process, data, tiny.parent, uv_exe, uv_home)
    build = server.call("runtimes.install", {"runtime": "tiny"})["result"]["build"]
    # uv sync has finished and the source is half downloaded: the marker cannot have been written
    server.event("runtime.progress", runtime="tiny", step="sources")
    server.kill()

    env = data / "runtimes" / "tiny" / build
    assert (env / "pyvenv.cfg").is_file()
    assert not (env / runtime_install.MARKER).exists()

    again = _serve(engine_process, data, tiny.parent, uv_exe, uv_home)
    try:
        assert again.call("runtimes.list")["result"]["runtimes"][0]["status"] == "not_installed"
        second = again.call("runtimes.install", {"runtime": "tiny"})
        # A refusal fails here, by name, rather than as a wait for an ending that never comes.
        assert "result" in second, f"the second runtimes.install was refused: {second}"
        done = again.event("runtime.done", "runtime.failed", "runtime.stopped", runtime="tiny")
        assert done["event"] == "runtime.done", done
        assert again.call("runtimes.list")["result"]["runtimes"][0]["status"] == "installed"
        assert (env / runtime_install.MARKER).is_file()
        assert hosts.requests("files")[-1].headers["range"] == f"bytes={half}-"  # resumed, not again
    finally:
        again.close()


def test_stop_ends_an_install_and_installs_run_one_at_a_time(
    tmp_path: Path, tiny: Path, uv_exe: str, uv_home: Path, hosts: Hosts, engine_process: StartEngine
) -> None:
    _stalled_source(tiny, hosts)
    data = tmp_path / "data"
    server = _serve(engine_process, data, tiny.parent, uv_exe, uv_home)
    try:
        build = server.call("runtimes.install", {"runtime": "tiny"})["result"]["build"]
        server.event("runtime.progress", runtime="tiny", step="sources")

        second = server.call("runtimes.install", {"runtime": "tiny"})
        # By its title, never its id; what to do said once, as `next` (spec 028).
        assert (
            second["error"]["message"]
            == "The Tiny test runtime is being installed; runtimes are installed one at a time."
        )
        removing = server.call("runtimes.remove", {"runtime": "tiny"})
        assert removing["error"]["message"] == "The Tiny test runtime is being installed."
        assert removing["error"]["next"] == "Stop the install, then remove it."
        assert server.call("runtimes.list")["result"]["runtimes"][0]["status"] == "installing"

        assert server.call("runtimes.stop", {"runtime": "tiny"})["result"] == {"stopping": True}
        ended = server.event("runtime.done", "runtime.failed", "runtime.stopped", runtime="tiny")
        assert ended["event"] == "runtime.stopped", ended
        assert not (data / "runtimes" / "tiny" / build / runtime_install.MARKER).exists()
        assert server.call("runtimes.list")["result"]["runtimes"][0]["status"] == "not_installed"
    finally:
        server.close()


def test_listing_and_planning_touch_no_network(
    tmp_path: Path,
    tiny: Path,
    uv_exe: str,
    uv_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    make_engine: MakeEngine,
) -> None:
    engine = make_engine(
        tmp_path / "data", [BUILTIN_NODES_DIR], Events().append, [tiny.parent], uv_exe, uv_home
    )
    assert engine.runtimes.install("tiny") is not None  # the network is open for the install
    engine.runtimes._profile = None  # read the machine again, under watch

    connects: list[Any] = []
    started: list[str] = []

    def refuse(*args: Any, **_kw: Any) -> Any:
        connects.append(args)
        raise OSError("the network is closed for this test")

    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    real_popen = subprocess.Popen

    class Watched(real_popen):  # type: ignore[misc, valid-type]
        def __init__(self, args: Any, *rest: Any, **kw: Any) -> None:
            started.append(Path(str(args[0] if isinstance(args, list | tuple) else args)).stem.lower())
            super().__init__(args, *rest, **kw)

    monkeypatch.setattr(subprocess, "Popen", Watched)

    listed = engine.handle({"id": 1, "method": "runtimes.list"})
    planned = engine.handle({"id": 2, "method": "runtimes.plan", "params": {"refresh": True}})
    one = engine.handle({"id": 3, "method": "runtimes.plan", "params": {"runtime": "tiny"}})

    assert listed is not None and listed["result"]["runtimes"][0]["status"] == "installed"
    assert planned is not None and "result" in planned and one is not None and "result" in one
    assert connects == []
    assert set(started) <= {"nvidia-smi"}, started


def test_a_runtime_a_run_is_using_is_neither_installed_over_nor_removed(
    tmp_path: Path,
    tiny: Path,
    uv_exe: str,
    uv_home: Path,
    make_node: MakeNode,
    node_root: Path,
    make_engine: MakeEngine,
) -> None:
    make_node(
        {
            "id": "test.waits_in_tiny",
            "version": "1",
            "title": "Waits",
            "category": "evaluate",
            "outputs": {"text": "Text"},
            "run": {"where": "runtime", "runtime": "tiny", "entry": "node.py:run"},
        },
        "import time\ndef run(ctx):\n    ctx.stage('wait')\n    time.sleep(120)\n",
    )
    events = Events()
    engine = make_engine(
        tmp_path / "data", [node_root], events.append, [tiny.parent], uv_exe, uv_home, lambda: NO_GPU
    )
    assert engine.runtimes.install("tiny") is not None
    graph = {"version": 1, "nodes": {"w": {"node": "test.waits_in_tiny"}}, "edges": []}
    reply = engine.handle({"id": 1, "method": "graph.run", "params": {"graph": graph}})
    assert reply is not None
    run = reply["result"]["run"]
    wait_until(lambda: events.of("stage") or events.of("run.failed"), "the node's stage", WAIT_S)
    assert events.of("stage"), events

    removing = engine.handle({"id": 2, "method": "runtimes.remove", "params": {"runtime": "tiny"}})
    installing = engine.handle({"id": 3, "method": "runtimes.install", "params": {"runtime": "tiny"}})
    assert removing is not None and installing is not None
    # Spec 028: no run id, no runtime id, and what to do.
    assert (removing["error"]["message"], removing["error"]["next"]) == (
        "A run is using this runtime.",
        "Press Stop, then remove it.",
    )
    assert (installing["error"]["message"], installing["error"]["next"]) == (
        "A run is using this runtime.",
        "Press Stop, then install it.",
    )
    assert run not in str(removing) + str(installing)

    engine.handle({"id": 4, "method": "run.stop", "params": {}})
    wait_until(
        lambda: events.of("run.stopped"), "run.stopped", WAIT_S
    )  # sent once the run let go of its runtime
    removed = engine.handle({"id": 5, "method": "runtimes.remove", "params": {"runtime": "tiny"}})
    assert removed is not None and removed["result"]["removed"] is not None


def _one(node: str, **params: Any) -> dict[str, Any]:
    return {"version": 1, "nodes": {"n": {"node": node, "params": params}}, "edges": []}


WRITES = "    p = ctx.path('t.txt')\n    p.write_text('x', encoding='utf-8')\n    ctx.output('text', p)\n"


@pytest.mark.parametrize(
    "ending", ["runtime.stopped", "runtime.failed", "run.done", "run.stopped", "run.failed"]
)
def test_an_ending_is_sent_after_its_place_is_free(
    ending: str,
    tmp_path: Path,
    tiny: Path,
    uv_exe: str,
    uv_home: Path,
    make_node: MakeNode,
    node_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    make_engine: MakeEngine,
) -> None:
    """A listener that acts on hearing an ending is answered, never refused busy or in_use: on an
    install's, the same install again; on a run's, removing a file it read and the runtime it used,
    and a next run."""
    weights = b"what the run reads\n" * 64
    sha = hashlib.sha256(weights).hexdigest()
    make_node(
        {
            "id": "test.reads_in_tiny",
            "version": "1",
            "title": "Reads",
            "category": "evaluate",
            "outputs": {"text": "Text"},
            "params": {
                "end": {"type": "choice", "choices": ["done", "stopped", "failed"], "default": "done"}
            },
            "run": {"where": "runtime", "runtime": "tiny", "entry": "node.py:run"},
            "devices": ["cpu"],
            "files": [
                {
                    "name": "weights",
                    "url": "https://files.example/w.pt",
                    "size": len(weights),
                    "sha256": sha,
                    "format": "other",
                }
            ],
        },
        "import time\n\ndef run(ctx):\n"
        "    ctx.file('weights').read_bytes()\n"
        "    if ctx.params['end'] == 'failed':\n        raise ValueError('as the test asks')\n"
        "    if ctx.params['end'] == 'stopped':\n        ctx.stage('wait')\n        time.sleep(60)\n"
        + WRITES,
    )
    make_node(
        {
            "id": "test.next",
            "version": "1",
            "title": "Next",
            "category": "evaluate",
            "outputs": {"text": "Text"},
        },
        "def run(ctx):\n" + WRITES,
    )
    events = Events()
    asked: dict[str, dict[str, Any]] = {}
    answered = threading.Event()

    def ask(method: str, **params: Any) -> dict[str, Any]:
        return engine.handle({"id": 1, "method": method, "params": params}) or {}

    def listen(event: dict[str, Any]) -> None:
        events.append(event)
        if event["event"] != ending or answered.is_set():
            return
        if ending.startswith("runtime."):
            asked["install"] = ask("runtimes.install", runtime="tiny")
        else:
            asked["file"] = ask("models.remove", node="test.reads_in_tiny")
            asked["runtime"] = ask("runtimes.remove", runtime="tiny")
            asked["run"] = ask("graph.run", graph=_one("test.next"))
        answered.set()

    engine = make_engine(
        tmp_path / "data", [node_root], listen, [tiny.parent], uv_exe, uv_home, lambda: NO_GPU
    )
    if ending.startswith("runtime."):

        def install(*_args: Any, **_kw: Any) -> dict[str, Any]:  # how the install ends, at once
            if ending == "runtime.stopped":
                raise Stopped()
            raise runtime_install.InstallFailed("as the test asks", "")

        monkeypatch.setattr(runtime_install, "install", install)
        assert "result" in ask("runtimes.install", runtime="tiny")
        assert answered.wait(30)
        assert "result" in asked["install"], asked
        wait_until(lambda: len(events.of(ending)) == 2, "the end of the install asked for", WAIT_S)
        return
    store = Store(engine.data)
    store.claim()
    store.partial(sha).parent.mkdir(parents=True, exist_ok=True)
    store.partial(sha).write_bytes(weights)
    store.place(store.partial(sha), sha)
    engine.runtimes.python_for = lambda _r: Path(sys.executable)  # type: ignore[method-assign]
    end = ending.removeprefix("run.")
    assert "result" in ask("graph.run", graph=_one("test.reads_in_tiny", end=end))
    if end == "stopped":
        wait_until(lambda: events.of("stage"), "the node's stage", WAIT_S)
        ask("run.stop")
    assert answered.wait(WAIT_S)
    assert [row["sha256"] for row in asked["file"]["result"]["removed"]] == [sha], asked
    assert asked["runtime"]["result"] == {"runtime": "tiny", "removed": None}, asked
    following = asked["run"]["result"]["run"]
    wait_until(
        lambda: any(e.get("run") == following and e["event"] == "run.done" for e in events),
        "a next run",
        WAIT_S,
    )


def test_an_engine_that_shuts_down_stops_its_install(
    tmp_path: Path, tiny: Path, uv_exe: str, uv_home: Path, hosts: Hosts, make_engine: MakeEngine
) -> None:
    """The app closes the engine's stdin when it quits; an install still going must not outlive it."""
    _stalled_source(tiny, hosts)
    events = Events()
    engine = make_engine(
        tmp_path / "data",
        [BUILTIN_NODES_DIR],
        events.append,
        [tiny.parent],
        uv_exe,
        uv_home,
        lambda: NO_GPU,
        transfer={**TRANSFER, "policy": Policy()},  # the default policy: the stall holds the download
    )
    reply = engine.handle({"id": 1, "method": "runtimes.install", "params": {"runtime": "tiny"}})
    assert reply is not None and "result" in reply
    wait_until(lambda: events.of("runtime.progress") or events.of("runtime.failed"), "the install", WAIT_S)
    assert events.of("runtime.progress"), events

    closing = threading.Thread(target=engine.shutdown)
    closing.start()
    closing.join(60)
    assert not closing.is_alive()
    assert events.of("runtime.stopped") and engine.runtimes.installing() is None
    assert not (tmp_path / "data" / "runtimes" / "tiny" / "cpu" / runtime_install.MARKER).exists()


# -- spec 002 in the tiny runtime: the retry (AC3) and what a run sees (AC7) ---------------------

# The tiny runtime's cu130 build on a compute 7.5 card. Its system memory is small enough that the
# processor cannot fit the test node, so a retry stays on the card and takes the next change.
CARD_7_5 = machines.with_system(machines.get("6 GB, compute 7.5"), 5000, 8590)

FIT_SEEN = """
import json, os, weakref

class OutOfMemoryError(RuntimeError):
    pass

def run(ctx):
{extra}
    p = ctx.path("seen.json")
    p.write_text(json.dumps({{
        "params": ctx.params, "device": ctx.device, "attempt": ctx.attempt, "pid": os.getpid(),
        "cuda_visible": os.environ.get("CUDA_VISIBLE_DEVICES"), "tiny": os.environ.get("ONEFRAME_TINY"),
    }}))
    ctx.output("text", p)
"""


def _tiny_node(
    make_node: MakeNode,
    node_id: str,
    extra: str = "    pass",
    *,
    model: bool = True,
    devices: tuple[str, ...] = ("cuda", "cpu"),
) -> None:
    manifest: dict[str, Any] = {
        "id": node_id,
        "version": "1",
        "title": node_id,
        "category": "evaluate",
        "outputs": {"text": "Text"},
        "params": fit_node.PARAMS,
        "devices": list(devices),
        "run": {"where": "runtime", "runtime": "tiny", "entry": "node.py:run"},
    }
    if model:
        manifest["memory"] = fit_node.model()
    make_node(manifest, FIT_SEEN.format(extra=extra))


def _run_graph(engine: Engine, events: Events, node: str, **params: Any) -> list[dict[str, Any]]:
    """Run one node through the engine's own method; the events of that run."""
    engine.handle({"id": 0, "method": "nodes.reload"})  # the test wrote its node after the engine started
    graph = {"version": 1, "nodes": {"n": {"node": node, "params": params}}, "edges": []}
    reply = engine.handle({"id": 1, "method": "graph.run", "params": {"graph": graph}})
    assert reply is not None and "result" in reply, reply
    run = reply["result"]["run"]
    endings = ("run.done", "run.failed", "run.stopped")
    wait_until(
        lambda: any(e.get("run") == run and e["event"] in endings for e in events),
        f"run {run} to end",
        WAIT_S,
    )
    return [e for e in events if e.get("run") == run]


@pytest.fixture
def tiny_engine(
    tmp_path: Path, tiny: Path, uv_exe: str, uv_home: Path, node_root: Path, make_engine: MakeEngine
) -> tuple[Engine, Events]:
    events = Events()
    engine = make_engine(
        tmp_path / "data", [node_root], events.append, [tiny.parent], uv_exe, uv_home, lambda: CARD_7_5
    )
    installed = engine.runtimes.install("tiny")
    assert installed is not None and installed["build"] == "cu130", installed
    return engine, events


def _kinds(run: list[dict[str, Any]]) -> list[str]:
    return [e["event"] for e in run if e["event"].startswith("node.")]


def test_ac3_out_of_memory_is_retried_once_in_a_new_process_with_the_next_change(
    make_node: MakeNode, tiny_engine: tuple[Engine, Events]
) -> None:
    _tiny_node(
        make_node,
        "test.tiny_fit",
        "    if ctx.attempt == 1:\n        raise OutOfMemoryError('CUDA out of memory')",
    )
    engine, events = tiny_engine
    run = _run_graph(engine, events, "test.tiny_fit")
    assert _kinds(run) == ["node.fit", "node.start", "node.oom", "node.fit", "node.start", "node.done"], run
    first, second = [e for e in run if e["event"] == "node.fit"]
    assert first["device"] == second["device"] == "cuda"
    assert [c["change"] for c in first["changes"]] == [0, 1]
    assert [c["change"] for c in second["changes"]] == [0, 1, 2]  # the next change: fp16
    assert [e["attempt"] for e in run if e["event"] == "node.start"] == [1, 2]
    # AC7: the tiny runtime has no torch, so a card fit with a cap runs uncapped, and says so.
    ceilings = [e for e in run if e["event"] == "ceiling"]
    assert [c["applied"] for c in ceilings] == [False, False] and ceilings[0]["budget_mb"] == 4389
    done = next(e for e in run if e["event"] == "node.done")
    assert done["made_with"]["precision"] == "fp16" and done["made_with"]["reduced"] is True
    seen = json.loads(Path(done["outputs"]["text"]["path"]).read_text(encoding="utf-8"))
    assert seen["attempt"] == 2 and seen["tiny"] == "on" and seen["device"] == "cuda"


def test_ac3_a_second_oom_another_failure_or_stop_ends_the_node(
    make_node: MakeNode, tiny_engine: tuple[Engine, Events]
) -> None:
    engine, events = tiny_engine
    _tiny_node(make_node, "test.tiny_oom", "    raise OutOfMemoryError('CUDA out of memory')")
    _tiny_node(make_node, "test.tiny_bad", "    raise ValueError('expected a square image')")
    _tiny_node(make_node, "test.tiny_wait", "    import time\n    ctx.stage('wait')\n    time.sleep(120)")
    engine.handle({"id": 0, "method": "nodes.reload"})

    twice = _run_graph(engine, events, "test.tiny_oom")
    failed = next(e for e in twice if e["event"] == "node.failed")
    assert failed["kind"] == "oom" and failed["message"].startswith("Ran out of memory twice")
    assert len(failed["fits"]) == 2 and [p["attempt"] for p in failed["peaks"]] == [1, 2]
    assert not list((engine.data / "cache" / "objects").glob("*/*/outputs.json"))  # nothing cached

    other = _run_graph(engine, events, "test.tiny_bad")
    assert _kinds(other) == ["node.fit", "node.start", "node.failed"]

    graph = {"version": 1, "nodes": {"n": {"node": "test.tiny_wait"}}, "edges": []}
    reply = engine.handle({"id": 2, "method": "graph.run", "params": {"graph": graph}})
    assert reply is not None
    run_id = reply["result"]["run"]
    wait_until(
        lambda: any(e.get("run") == run_id and e["event"] == "stage" for e in events), "a stage", WAIT_S
    )
    engine.handle({"id": 3, "method": "run.stop", "params": {}})
    wait_until(
        lambda: any(e.get("run") == run_id and e["event"] == "run.stopped" for e in events),
        "run.stopped",
        WAIT_S,
    )
    stopped = [e for e in events if e.get("run") == run_id]
    assert stopped[-1]["event"] == "run.stopped" and _kinds(stopped) == ["node.fit", "node.start"]


def test_ac3_fallbacks_move_to_the_next_way_in_the_same_process_after_releasing_the_first(
    make_node: MakeNode, tiny_engine: tuple[Engine, Events]
) -> None:
    extra = (
        "    held = []\n"
        "    class Tensor:\n"
        "        pass\n"
        "    def whole():\n"
        "        big = Tensor()\n"
        "        held.append(weakref.ref(big))\n"
        "        raise OutOfMemoryError('CUDA out of memory')\n"
        "    released = ctx.fallbacks('decode', [('whole', whole), ('tiled', lambda: held[0]() is None)])\n"
        "    if not released:\n"
        "        raise RuntimeError('the failed way was still held')"
    )
    _tiny_node(make_node, "test.tiny_ways", extra)
    engine, events = tiny_engine
    run = _run_graph(engine, events, "test.tiny_ways")
    assert _kinds(run) == ["node.fit", "node.start", "node.step_oom", "node.done"], run
    moved = next(e for e in run if e["event"] == "node.step_oom")
    assert (moved["stage"], moved["way"], moved["next"]) == ("decode", "whole", "tiled")
    assert next(e for e in run if e["event"] == "node.done")["made_with"]["ways"] == {"decode": "tiled"}


def test_ac7_a_processor_run_in_a_gpu_build_sees_no_card(
    make_node: MakeNode, tiny_engine: tuple[Engine, Events]
) -> None:
    _tiny_node(make_node, "test.tiny_cpu", model=False, devices=("cpu",))
    engine, events = tiny_engine
    run = _run_graph(engine, events, "test.tiny_cpu")
    done = next(e for e in run if e["event"] == "node.done")
    seen = json.loads(Path(done["outputs"]["text"]["path"]).read_text(encoding="utf-8"))
    assert seen["device"] == "cpu" and seen["cuda_visible"] == "-1"
    assert not [e for e in run if e["event"] == "ceiling"]


def test_ac7_nodes_fit_and_forget_answer_without_the_network(
    make_node: MakeNode, tiny_engine: tuple[Engine, Events], monkeypatch: pytest.MonkeyPatch
) -> None:
    _tiny_node(make_node, "test.tiny_fit")
    engine, events = tiny_engine
    engine.handle({"id": 0, "method": "nodes.reload"})
    _run_graph(engine, events, "test.tiny_fit")  # something learned, to forget

    connects: list[Any] = []

    def refuse(*args: Any, **_kw: Any) -> Any:
        connects.append(args)
        raise OSError("the network is closed for this test")

    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)

    fitted = engine.handle({"id": 1, "method": "nodes.fit", "params": {"node": "test.tiny_fit"}})
    assert fitted is not None and "result" in fitted, fitted
    assert fitted["result"]["device"] == "cuda" and [c["change"] for c in fitted["result"]["changes"]] == [
        0,
        1,
    ]
    explicit = engine.handle(
        {"id": 2, "method": "nodes.fit", "params": {"node": "test.tiny_fit", "params": {"chunk_size": 8192}}}
    )
    assert explicit is not None and explicit["result"]["outcome"] == "fits"
    assert {"change": 0, "why": "the graph sets chunk_size"} in explicit["result"]["skipped"]
    wrong = engine.handle(
        {"id": 3, "method": "nodes.fit", "params": {"node": "test.tiny_fit", "params": {"steps": 3}}}
    )
    assert wrong is not None and "has no parameter steps" in wrong["error"]["message"]
    forgot = engine.handle({"id": 4, "method": "nodes.forget", "params": {"node": "test.tiny_fit"}})
    assert forgot is not None and forgot["result"]["dropped"] >= 1
    assert connects == []


def test_ac7_nodes_fit_and_forget_load_no_model_library(
    tmp_path: Path, node_root: Path, make_node: MakeNode
) -> None:
    make_node(
        {
            "id": "test.fit_engine",
            "version": "1",
            "title": "Fit",
            "category": "evaluate",
            "outputs": {"text": "Text"},
            "params": fit_node.PARAMS,
            "devices": ["cuda", "cpu"],
            "memory": fit_node.model(),
        }
    )
    probe = (
        "import json, sys\n"
        "from pathlib import Path\n"
        "from oneframe.server import Engine\n"
        f"engine = Engine(Path({str(tmp_path / 'data')!r}), [Path({str(node_root)!r})], lambda e: None)\n"
        "a = engine.handle({'id': 1, 'method': 'nodes.fit', 'params': {'node': 'test.fit_engine'}})\n"
        "b = engine.handle({'id': 2, 'method': 'nodes.forget', 'params': {'node': 'test.fit_engine'}})\n"
        "heavy = [m for m in ('numpy', 'PIL', 'torch', 'cv2', 'transformers') if m in sys.modules]\n"
        "print(json.dumps({'fit': 'result' in a, 'forget': 'result' in b, 'heavy': heavy}))"
    )
    out = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, check=True, timeout=120
    )
    assert json.loads(out.stdout.strip().splitlines()[-1]) == {"fit": True, "forget": True, "heavy": []}


def test_nodes_fit_refuses_what_a_graph_would_refuse(
    tmp_path: Path, make_node: MakeNode, node_root: Path, make_engine: MakeEngine
) -> None:
    make_node(
        {
            "id": "test.needs_value",
            "version": "1",
            "title": "Needs a value",
            "category": "evaluate",
            "outputs": {"text": "Text"},
            "params": {**fit_node.PARAMS, "prompt": {"type": "string"}},
            "devices": ["cuda", "cpu"],
            "memory": fit_node.model(),
        }
    )
    engine = make_engine(tmp_path / "data", [node_root], Events().append)
    missing = engine.handle({"id": 1, "method": "nodes.fit", "params": {"node": "test.needs_value"}})
    assert missing is not None and "prompt still needs a value." in missing["error"]["message"]
    given = engine.handle(
        {
            "id": 2,
            "method": "nodes.fit",
            "params": {"node": "test.needs_value", "params": {"prompt": "a chair"}},
        }
    )
    assert given is not None and "result" in given, given


def test_a_runtime_any_run_uses_is_not_removed(
    tmp_path: Path, tiny: Path, make_node: MakeNode, node_root: Path, gates: Gates, make_engine: MakeEngine
) -> None:
    """Spec 023, AC6: with two runs going, removing the runtime only the second uses is refused
    in_use, and is allowed once it has ended. Spec 028: in words that name no run id and no runtime
    id, and say what to do."""
    make_node(hold_manifest("test.hold"), HOLD_CODE)  # the first run's, in the engine
    in_tiny = hold_manifest("test.hold_in_tiny", where="runtime")
    make_node({**in_tiny, "run": {**in_tiny["run"], "runtime": "tiny"}}, HOLD_CODE)
    events = Events()
    engine = make_engine(tmp_path / "data", [node_root], events.append, [tiny.parent], profile=lambda: NO_GPU)
    engine.runtimes.python_for = lambda _r: Path(sys.executable)  # type: ignore[method-assign]

    def started(node: str, gate: str) -> str:
        graph = {"version": 1, "nodes": {"n": {"node": node, "params": {"gate": gates(gate)}}}, "edges": []}
        run = engine.handle({"id": 1, "method": "graph.run", "params": {"graph": graph}})
        assert run is not None and "result" in run, run
        held = lambda: [e for e in events.of("stage") if e["run"] == run["result"]["run"]]  # noqa: E731
        wait_until(held, lambda: f"run of {node} to hold: {events.kinds()}", WAIT_S)
        return run["result"]["run"]

    first = started("test.hold", "first")
    second = started("test.hold_in_tiny", "second")
    removing = engine.handle({"id": 2, "method": "runtimes.remove", "params": {"runtime": "tiny"}})
    assert removing is not None and (removing["error"]["kind"], removing["error"]["reason"]) == (
        "runtime",
        "in_use",
    )
    assert (removing["error"]["message"], removing["error"]["next"]) == (
        "A run is using this runtime.",
        "Press Stop, then remove it.",
    )
    installing = engine.handle({"id": 4, "method": "runtimes.install", "params": {"runtime": "tiny"}})
    assert installing is not None and (installing["error"]["message"], installing["error"]["next"]) == (
        "A run is using this runtime.",
        "Press Stop, then install it.",
    )
    assert second not in str(removing) + str(installing) and "tiny" not in removing["error"]["message"]
    gates.open("second")
    wait_until(
        lambda: [e for e in events.of("run.done") if e["run"] == second], "the second run to end", WAIT_S
    )
    removed = engine.handle({"id": 3, "method": "runtimes.remove", "params": {"runtime": "tiny"}})
    assert removed is not None and "result" in removed, removed
    assert not [
        e
        for e in events
        if e.get("run") == first and e["event"].startswith("run.") and e["event"] != "run.start"
    ]
    gates.open("first")
    wait_until(
        lambda: [e for e in events.of("run.done") if e["run"] == first], "the first run to end", WAIT_S
    )
