from __future__ import annotations

import ast
import json
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from conftest import (
    HOLD_CODE,
    MASKS,
    Events,
    Gates,
    HostRuntimes,
    MakeEngine,
    MakeNode,
    StartEngine,
    call,
    hold_manifest,
    wait_until,
)
from fixtures import machines
from PIL import Image

from oneframe import BUILTIN_NODES_DIR, ENGINE_DIR, REPO_ROOT
from oneframe.cache import Cache
from oneframe.graph import Graph
from oneframe.memory.estimate import Target
from oneframe.processes import wait_gone
from oneframe.registry import discover
from oneframe.scheduler import Scheduler
from oneframe.server import MAX_RUNS, Engine, Requests, _Going


def test_importing_the_server_loads_no_numeric_or_model_library() -> None:
    probe = (
        "import sys, oneframe.server\n"
        "heavy = ('numpy', 'PIL', 'torch', 'cv2', 'transformers', 'truststore')\n"
        "heavy = [m for m in heavy if m in sys.modules]\n"
        "print(','.join(heavy))"
    )
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == ""


def test_reading_a_manifest_loads_only_the_memory_model() -> None:
    probe = (
        "import sys, oneframe.manifest\n"
        "print(','.join(sorted(m for m in sys.modules if m.startswith('oneframe.'))))"
    )
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True)
    loaded = set(out.stdout.strip().split(","))
    assert "oneframe.manifest" in loaded
    assert {m for m in loaded if m.startswith("oneframe.memory.")} == {"oneframe.memory.model"}
    assert not loaded & {"oneframe.files", "oneframe.layout", "oneframe.errors"}, sorted(loaded)


@pytest.mark.parametrize("package", ["memory", "runtimes", "models"])
def test_a_package_root_holds_only_its_docstring(package: str) -> None:
    tree = ast.parse((ENGINE_DIR / package / "__init__.py").read_text(encoding="utf-8"))
    assert ast.get_docstring(tree), f"oneframe/{package}/ says what it holds"
    assert len(tree.body) == 1, f"oneframe/{package}/ re-exports nothing: callers import its modules"


def _photo(path: Path, focal_35: int | None = 26) -> Path:
    image = Image.new("RGB", (8, 6), (200, 100, 50))
    exif = Image.Exif()
    if focal_35:
        exif.get_ifd(0x8769)[0xA405] = focal_35  # Exif IFD, FocalLengthIn35mmFilm
    image.save(path, exif=exif)
    return path


def test_the_server_answers_and_runs_a_graph(tmp_path: Path, engine_process: StartEngine) -> None:
    client = engine_process([sys.executable, "-m", "oneframe.server", "--data", str(tmp_path / "data")])
    client.event("engine.ready")
    try:
        hello = client.call("engine.hello")["result"]
        assert hello["python"].startswith("3.15") and "graph.run" in hello["methods"]
        listed = client.call("nodes.list")["result"]
        assert {n["id"] for n in listed["nodes"]} >= {"source.image", "convert.depth_to_points"}
        assert "Depth" in client.call("ports.list")["result"]["types"]
        assert "Unknown method" in client.call("nope")["error"]["message"]

        bad = client.call(
            "graph.run", {"graph": {"version": 1, "nodes": {"x": {"node": "no.such"}}, "edges": []}}
        )
        assert bad["error"]["problems"][0]["node"] == "x"

        photo = _photo(tmp_path / "p.jpg")
        imported = client.call("inputs.import", {"path": str(photo)})["result"]
        assert imported["name"] == "p.jpg"
        graph = {
            "version": 1,
            "nodes": {"p": {"node": "source.image", "params": {"path": imported["id"]}}},
            "edges": [],
        }
        run = client.call("graph.run", {"graph": graph})["result"]["run"]
        done = client.event("run.done", "run.failed")
        assert done["event"] == "run.done" and done["run"] == run
        image = done["outputs"]["p"]["image"]
        assert image["facets"] == {"alpha": "none"} and image["trust"] == "measured"
        assert image["meta"]["focal_px_exif"] == round(26 / 36 * 8, 2)
        # The import's name travels with the result; the photo's folders, and so the person's user
        # name, do not.
        assert image["meta"]["source"] == f"{imported['id']}.jpg"
        assert str(tmp_path) not in json.dumps(image["meta"])
    finally:
        client.close()


@pytest.mark.usefixtures("basic_nodes")
def test_a_graph_round_trips_over_the_protocol(
    tmp_path: Path, node_root: Path, engine_process: StartEngine
) -> None:
    shipped = tmp_path / "shipped"
    shipped.mkdir()
    data = tmp_path / "data"
    argv = [sys.executable, "-m", "oneframe.server", "--data", str(data), "--nodes", str(node_root)]
    client = engine_process([*argv, "--graphs", str(shipped)])
    client.event("engine.ready")
    graph = {
        "version": 1,
        "title": "Mine",
        "nodes": {
            "p": {"node": "test.image", "params": {}, "page": {"at": [10, 20]}},
            "d": {"node": "test.const_depth", "params": {}},
        },
        "edges": [],
        "page": {"shown": [{"step": "d", "port": "depth"}]},
    }
    try:
        assert client.call("graphs.list")["result"] == {"graphs": [], "problems": {}}
        saved = client.call("graphs.save", {"name": "mine", "graph": graph})["result"]
        assert saved == {"name": "mine", "source": "saved", "title": "Mine"}
        assert (data / "graphs" / "mine.json").is_file()
        listed = client.call("graphs.list")["result"]["graphs"]
        assert listed == [{"name": "mine", "source": "saved", "title": "Mine"}]
        assert client.call("graphs.get", {"name": "mine"})["result"]["graph"] == graph
        # What fits here answers over the same protocol: the image feeds the depth node's input.
        fitted = client.call("graph.fits", {"graph": graph, "port": "p.image"})["result"]
        assert [(a["step"], a["port"], a["how"]) for a in fitted["graph"]] == [("d", "image", "direct")]
        removed = client.call("graphs.remove", {"name": "mine"})["result"]
        assert removed == {"name": "mine", "removed": True, "now": None}
        assert client.call("graphs.list")["result"]["graphs"] == []
        gone = client.call("graphs.get", {"name": "mine"})["error"]
        assert (gone["kind"], gone["reason"]) == ("request", "bad_params")
    finally:
        client.close()


def test_an_engine_process_that_says_nothing_fails_the_wait_by_name(engine_process: StartEngine) -> None:
    """A wait ends at its deadline while the engine is silent, naming what it waited for; once the
    engine has ended, at once."""
    silent = engine_process([sys.executable, "-c", "import sys; sys.stdin.read()"])
    with pytest.raises(AssertionError, match=r"waited 0\.5 s for engine\.ready; the engine's log is "):
        silent.event("engine.ready", seconds=0.5)
    assert silent.process.poll() is None  # still running: the fixture kills it at teardown
    assert silent.close() == 0
    with pytest.raises(AssertionError, match=r"the engine ended before engine\.ready"):
        silent.event("engine.ready", seconds=60)


def test_depth_to_points_unprojects_through_the_pinhole(tmp_path: Path) -> None:
    sched = Scheduler(
        discover([BUILTIN_NODES_DIR, tmp_path / "extra"]),
        Cache(tmp_path / "cache" / "objects", tmp_path / "cache" / "tmp"),
    )
    extra = tmp_path / "extra" / "test.depth_and_camera"
    extra.mkdir(parents=True)
    (extra / "node.json").write_text(
        json.dumps(
            {
                "id": "test.depth_and_camera",
                "version": "1",
                "title": "t",
                "category": "evaluate",
                "outputs": {
                    "depth": "Depth[kind=metric, measure=z]",
                    "camera": "Camera[model=pinhole, source=given]",
                },
            }
        ),
        encoding="utf-8",
    )
    (extra / "node.py").write_text(
        "import json, numpy as np\n"
        "def run(ctx):\n"
        "    d = np.full((2, 4), 2.0, dtype=np.float32); d[0, 0] = 0\n"
        "    p = ctx.path('d.npz'); np.savez(p, depth=d); ctx.output('depth', p)\n"
        "    c = ctx.path('c.json')\n"
        "    c.write_text(json.dumps({'fx': 2, 'fy': 2, 'cx': 2, 'cy': 1, 'width': 4, 'height': 2}))\n"
        "    ctx.output('camera', c)\n",
        encoding="utf-8",
    )
    sched.registry = discover([BUILTIN_NODES_DIR, tmp_path / "extra"])
    graph = Graph.from_json(
        {
            "version": 1,
            "nodes": {"s": {"node": "test.depth_and_camera"}, "u": {"node": "convert.depth_to_points"}},
            "edges": [{"from": "s.depth", "to": "u.depth"}, {"from": "s.camera", "to": "u.camera"}],
        }
    )
    result = sched.run(graph, lambda e: None)
    assert result.status == "done", result.error
    data = np.load(result.outputs["u"]["points"].path)
    points, valid = data["points"], data["valid"]
    assert points.shape == (2, 4, 3)
    assert not valid[0, 0] and valid[1, 3]
    # pixel (u=3, v=1) has centre (3.5, 1.5): X = (3.5 - 2) * 2 / 2, Y = (1.5 - 1) * 2 / 2, Z = 2
    assert np.allclose(points[1, 3], [1.5, 0.5, 2.0])
    assert result.outputs["u"]["points"].facets == {"frame": "camera", "scale": "metric"}


def test_shutdown_stops_a_running_graph_and_its_node_process(
    tmp_path: Path,
    make_node: MakeNode,
    scheduler_for: Callable[..., Scheduler],
    events: Events,
    make_engine: MakeEngine,
) -> None:
    """The app quitting closes the engine's stdin, and the engine shuts down: a node still loading
    a model must not outlive it holding the card."""
    make_node(
        {
            "id": "test.hang",
            "version": "1",
            "title": "hang",
            "category": "evaluate",
            "outputs": {"text": "Text"},
            "run": {"where": "runtime", "runtime": "test", "entry": "node.py:run"},
        },
        "import os, time\ndef run(ctx):\n    ctx.stage('hang', str(os.getpid()))\n    time.sleep(60)\n",
    )
    engine = make_engine(tmp_path / "data", [tmp_path / "nodes"], events.append, runtime_roots=[])
    engine.scheduler = scheduler_for()  # runtime nodes run in this test's own Python
    graph = {"version": 1, "nodes": {"h": {"node": "test.hang"}}, "edges": []}
    reply = engine.handle({"id": 1, "method": "graph.run", "params": {"graph": graph}})
    assert reply is not None and "result" in reply, reply
    wait_until(lambda: events.of("stage"), lambda: f"the node's stage: {events}", 30)
    pid = int(events.of("stage")[0]["message"])

    engine.shutdown(timeout=20)
    assert events.of("run.stopped")
    assert wait_gone(pid)


DEPTH_RUN = {
    "version": 1,
    "nodes": {"i": {"node": "test.image"}, "d": {"node": "test.const_depth"}},
    "edges": [{"from": "i.image", "to": "d.image"}],
}


# The engine as the app starts it, but for a dump of every thread's stack into its log should it
# hang: the dump names where, and then ends it, so the wait below fails with the dump.
HANG_DUMP_S = 40
DUMPING_ENGINE = (
    f"import faulthandler, sys; faulthandler.dump_traceback_later({HANG_DUMP_S}, exit=True); "
    "from oneframe.server import main; sys.exit(main())"
)


@pytest.mark.usefixtures("basic_nodes")
def test_an_engine_node_that_imports_numpy_runs_through_the_server(
    tmp_path: Path, node_root: Path, engine_process: StartEngine
) -> None:
    """A node that runs in the engine's process imports numpy on the worker while the loop blocks
    reading the requests, as in the app. On Windows numpy's start asked about fd 0 and waited for
    that read, so the run never ended (spec 017's e2e test found it), until the requests came on a
    copy of stdin and fd 0 read nothing."""
    argv = [sys.executable, "-c", DUMPING_ENGINE, "--data", str(tmp_path / "data"), "--nodes", str(node_root)]
    client = engine_process(argv)
    try:
        client.event("engine.ready")
        run = client.call("graph.run", {"graph": DEPTH_RUN})["result"]["run"]
        try:
            ended = client.event("run.done", "run.failed", seconds=HANG_DUMP_S + 20, run=run)
        except AssertionError as failed:
            tail = client.log.read_text(encoding="utf-8", errors="replace")[-6000:]
            raise AssertionError(f"{failed}\nThe engine's log ends:\n{tail}") from None
        assert ended["event"] == "run.done", ended
        assert ended["outputs"]["d"]["depth"]["type"] == "Depth"
    finally:
        client.close()


@pytest.mark.usefixtures("basic_nodes")
def test_values_are_located_only_when_committed(
    tmp_path: Path, node_root: Path, make_engine: MakeEngine, events: Events
) -> None:
    engine = make_engine(tmp_path / "data", [node_root], events.append)
    result = engine.scheduler.run(Graph.from_json(DEPTH_RUN), events.append)
    assert result.status == "done", result.error
    depth = result.outputs["d"]["depth"]
    entry = depth.key.partition(":")[0]  # a value's key is its entry's, and its port
    assert entry == next(e["key"] for e in events.of("node.done") if e["step"] == "d")

    found = call(engine, "values.locate", key=entry, port="depth")["result"]
    assert found == {"path": str(depth.path), "type": "Depth", "carrier": "npz"}
    assert Path(found["path"]).is_relative_to(engine.layout.objects)

    for params in (
        {"key": "0" * 64, "port": "depth"},  # no entry has this key
        {"key": entry, "port": "image"},  # the entry has no such port
        {"key": depth.key, "port": "depth"},  # a value's own key is not its entry's
        {"key": "../" * 8 + "etc/passwd", "port": "depth"},  # a path is no key
        {"key": entry.upper(), "port": "depth"},
        {"key": entry, "port": 3},
        {"port": "depth"},
    ):
        refused = call(engine, "values.locate", **params)["error"]
        assert (refused["kind"], refused["reason"]) == ("request", "bad_params"), params


@pytest.mark.usefixtures("basic_nodes")
def test_upto_names_steps_the_graph_has(
    tmp_path: Path, node_root: Path, make_engine: MakeEngine, events: Events
) -> None:
    """Spec 022, AC3: through the server, graph.run and graph.validate up to a step the graph does
    not have are refused, kind graph, the problem naming the step; a step it has is planned alone
    with what it needs, and `upto` that is no list of names is the request's fault."""
    engine = make_engine(tmp_path / "data", [node_root], events.append)
    graph = {**DEPTH_RUN, "nodes": {**DEPTH_RUN["nodes"], "e": {"node": "test.const_depth"}}}
    for method in ("graph.validate", "graph.run"):
        refused = call(engine, method, graph=graph, upto=["d", "ghost"])["error"]
        assert refused["kind"] == "graph", method
        assert [p["node"] for p in refused["problems"]] == ["ghost"], method
        assert "ghost" in refused["problems"][0]["message"], method
        wrong = call(engine, method, graph=graph, upto="d")["error"]
        assert (wrong["kind"], wrong["reason"]) == ("request", "bad_params"), method
    assert not events.of("run.start"), "no run started"
    planned = call(engine, "graph.validate", graph=graph, upto=["d"])["result"]
    assert planned["order"] == ["i", "d"]
    assert call(engine, "graph.validate", graph=graph)["error"]["kind"] == "graph"  # e is not fed


def test_an_item_is_located_by_its_key(
    tmp_path: Path, node_root: Path, make_node: MakeNode, make_engine: MakeEngine, events: Events
) -> None:
    """An item a run made is read by its own key, `<entry>:<port>:<index>`, as the page splits it
    (spec 021): values.locate answers it when the port names it, and nothing past the end."""
    make_node(MASKS["manifest"], MASKS["code"])
    engine = make_engine(tmp_path / "data", [node_root], events.append)
    result = engine.scheduler.run(Graph.from_json({"nodes": {"m": {"node": "test.masks"}}}), events.append)
    assert result.status == "done", result.error
    second = result.collections["m"]["masks"][1]
    entry, _, port = second.key.partition(":")
    assert port == "masks:1"
    found = call(engine, "values.locate", key=entry, port=port)["result"]
    assert found == {"path": str(second.path), "type": "Mask", "carrier": "png"}
    for wrong in ("masks", "masks:3", "masks:-1", "masks:x", "other:0"):
        refused = call(engine, "values.locate", key=entry, port=wrong)["error"]
        assert (refused["kind"], refused["reason"]) == ("request", "bad_params"), wrong


def test_audio_is_a_type_the_value_protocol_can_serve(
    tmp_path: Path, node_root: Path, make_node: MakeNode, make_engine: MakeEngine, events: Events
) -> None:
    """Sound has a type, carried as WAV, which the value protocol serves (spec 019, AC7)."""
    make_node(
        {
            "id": "test.tone",
            "version": "1",
            "title": "Tone",
            "category": "sound",
            "outputs": {"sound": {"type": "Audio[channels=mono, loop=none]", "trust": "synthetic"}},
        },
        "import wave\n"
        "def run(ctx):\n"
        "    p = ctx.path('tone.wav')\n"
        "    with wave.open(str(p), 'wb') as w:\n"
        "        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)\n"
        "        w.writeframes(b'\\x00\\x00' * 800)\n"
        "    ctx.output('sound', p)\n",
    )
    engine = make_engine(tmp_path / "data", [node_root], events.append)
    result = engine.scheduler.run(Graph.from_json({"nodes": {"t": {"node": "test.tone"}}}), events.append)
    assert result.status == "done", result.error
    entry = result.outputs["t"]["sound"].key.partition(":")[0]
    found = call(engine, "values.locate", key=entry, port="sound")["result"]
    assert (found["type"], found["carrier"]) == ("Audio", "wav")
    contract = json.loads((REPO_ROOT / "contracts" / "port-types.json").read_text(encoding="utf-8"))
    assert contract["carriers"]["wav"] == {"mime": "audio/wav"}  # the media type the app serves it with


def test_source_clicks_gives_the_clicks_it_was_given(tmp_path: Path, engine_process: StartEngine) -> None:
    """Clicks reach a graph as a value on a port, through the shipped source.clicks (spec 020, AC6)."""
    clicks = {"width": 8, "height": 6, "points": [{"x": 1, "y": 2, "positive": True}], "boxes": []}
    client = engine_process(
        [
            sys.executable,
            "-m",
            "oneframe.server",
            "--data",
            str(tmp_path / "data"),
            "--nodes",
            str(BUILTIN_NODES_DIR),
        ]
    )
    try:
        client.event("engine.ready")
        graph = {"nodes": {"c": {"node": "source.clicks", "params": {"clicks": clicks}}}}
        run = client.call("graph.run", {"graph": graph})["result"]["run"]
        ended = client.event("run.done", "run.failed", run=run)
        assert ended["event"] == "run.done", ended
        value = ended["outputs"]["c"]["clicks"]
        assert value["type"] == "Clicks"
        assert json.loads(Path(value["path"]).read_text(encoding="utf-8")) == clicks
    finally:
        client.close()


HELD = "nodes.forget"  # a queued method, whose answer the contract declares (spec 018)


def _held(engine: Engine) -> tuple[threading.Event, threading.Event]:
    """HELD made to hold the worker until it is let go: (started, let go)."""
    started, let_go = threading.Event(), threading.Event()

    def hold(_params: dict[str, Any]) -> dict[str, Any]:
        started.set()
        assert let_go.wait(30), "the test never let the held request go"
        return {"node": None, "dropped": 0}

    engine.methods[HELD] = hold
    return started, let_go


def test_a_stop_is_answered_while_a_request_works(tmp_path: Path, make_engine: MakeEngine) -> None:
    replies: list[dict[str, Any]] = []
    engine = make_engine(tmp_path / "data", [], lambda _event: None)
    started, let_go = _held(engine)
    requests = Requests(engine, replies.append)
    try:
        requests.take({"id": 1, "method": HELD})
        assert started.wait(10), "the held request never began"
        requests.take({"id": 2, "method": "run.stop"})
        requests.take({"id": 3, "method": "engine.hello"})
        assert [r["id"] for r in replies] == [2, 3], "a stop and a hello wait for no other request"
        assert replies[0]["result"] == {"stopping": False}
    finally:
        let_go.set()
        requests.close()
    assert [r["id"] for r in replies] == [2, 3, 1]


@pytest.mark.usefixtures("basic_nodes")
def test_a_stop_cancels_a_queued_run(tmp_path: Path, node_root: Path, make_engine: MakeEngine) -> None:
    """A Stop that names no run, as the page's Stop is (spec 023), takes the runs still queued off
    the queue too, and they never start."""
    replies: list[dict[str, Any]] = []
    seen: list[dict[str, Any]] = []
    engine = make_engine(tmp_path / "data", [node_root], seen.append)
    started, let_go = _held(engine)
    requests = Requests(engine, replies.append)
    try:
        requests.take({"id": 1, "method": HELD})
        assert started.wait(10), "the held request never began"
        requests.take({"id": 2, "method": "graph.run", "params": {"graph": DEPTH_RUN}})
        requests.take({"id": 3, "method": "nodes.list"})  # not a run: it stays queued
        requests.take({"id": 4, "method": "run.stop"})
        assert replies == [
            {"id": 2, "result": {"stopped": True}},
            {"id": 4, "result": {"stopping": False}},
        ]
        let_go.set()
        wait_until(lambda: len(replies) == 4 or None, "the queued nodes.list's answer")
    finally:
        let_go.set()
        requests.close()
    assert [r["id"] for r in replies] == [2, 4, 1, 3]
    assert not [e for e in seen if e.get("event", "").startswith(("run.", "node."))], "the run never started"


# -- spec 023: several runs at once ---------------------------------------------------------------


def _ran(events: Events, run: str, kind: str) -> list[dict[str, Any]]:
    return [e for e in list(events) if e.get("run") == run and e["event"] == kind]


def _hold(node: str, gate: str) -> dict[str, Any]:
    return {"version": 1, "nodes": {"n": {"node": node, "params": {"gate": gate}}}, "edges": []}


def test_two_runs_go_at_once_on_different_devices(
    tmp_path: Path,
    node_root: Path,
    make_node: MakeNode,
    scheduler_for: Callable[..., Scheduler],
    events: Events,
    gates: Gates,
    make_engine: MakeEngine,
) -> None:
    """Spec 023, AC1: a run whose step is on the processor and one whose step is on a card have
    both said node.start before either is released."""
    make_node(hold_manifest("test.hold_cpu", where="runtime"), HOLD_CODE)
    make_node(hold_manifest("test.hold_card", where="runtime", devices=("cuda", "cpu")), HOLD_CODE)
    engine = make_engine(tmp_path / "data", [node_root], events.append, runtime_roots=[])
    card = machines.machine([machines.CARD_24GB], 50000, 68719)
    engine.scheduler = scheduler_for(
        machine=lambda _cards: machines.copy.deepcopy(card),
        runtimes=HostRuntimes(target=Target(card=0, lock="l")),
    )
    cpu = call(engine, "graph.run", graph=_hold("test.hold_cpu", gates("cpu")))["result"]["run"]
    gpu = call(engine, "graph.run", graph=_hold("test.hold_card", gates("card")))["result"]["run"]
    wait_until(
        lambda: _ran(events, cpu, "stage") and _ran(events, gpu, "stage"),
        lambda: f"both steps to hold their device: {events.kinds()}",
        30,
    )
    assert _ran(events, cpu, "node.start") and _ran(events, gpu, "node.start")
    assert not events.of("node.queued"), "neither waited for the other"
    assert (_ran(events, cpu, "node.fit")[0]["device"], _ran(events, gpu, "node.fit")[0]["device"]) == (
        "cpu",
        "cuda",
    )
    gates.open("cpu")
    gates.open("card")
    wait_until(
        lambda: _ran(events, cpu, "run.done") and _ran(events, gpu, "run.done"), "both runs to end", 30
    )


def test_stop_ends_one_run_and_leaves_the_others(
    tmp_path: Path,
    node_root: Path,
    make_node: MakeNode,
    events: Events,
    gates: Gates,
    make_engine: MakeEngine,
) -> None:
    """Spec 023, AC4: stopping, by its id, a run whose step waits ends it run.stopped within the
    test's deadline, while the run ahead of it goes on to run.done."""
    make_node(hold_manifest("test.hold"), HOLD_CODE)
    engine = make_engine(tmp_path / "data", [node_root], events.append)
    ahead = call(engine, "graph.run", graph=_hold("test.hold", gates("ahead")))["result"]["run"]
    wait_until(lambda: _ran(events, ahead, "stage"), lambda: f"the first run to hold: {events.kinds()}")
    behind = call(engine, "graph.run", graph=_hold("test.hold", gates("behind")))["result"]["run"]
    wait_until(lambda: _ran(events, behind, "node.queued"), "the second run's step to wait")
    stopped = call(engine, "run.stop", run=behind)["result"]
    assert stopped == {"stopping": True, "runs": [behind]}
    wait_until(lambda: _ran(events, behind, "run.stopped"), "the waiting run to stop", 5)
    assert not _ran(events, ahead, "run.stopped")
    gates.open("ahead")
    wait_until(lambda: _ran(events, ahead, "run.done"), "the run ahead to end done")
    assert not _ran(events, behind, "node.start"), "the stopped step never started"


def test_runs_beyond_the_bound_are_refused(
    tmp_path: Path,
    node_root: Path,
    make_node: MakeNode,
    events: Events,
    gates: Gates,
    make_engine: MakeEngine,
) -> None:
    """Spec 023, requirement 7: past MAX_RUNS a run is refused graph/busy; a Stop that names no run
    stops them all."""
    make_node(hold_manifest("test.hold"), HOLD_CODE)
    engine = make_engine(tmp_path / "data", [node_root], events.append)
    going = [
        call(engine, "graph.run", graph=_hold("test.hold", gates(str(n))))["result"]["run"]
        for n in range(MAX_RUNS)
    ]
    refused = call(engine, "graph.run", graph=_hold("test.hold", gates("over")))["error"]
    assert (refused["kind"], refused["reason"], refused["retry"]) == ("graph", "busy", True)
    assert f"{MAX_RUNS} runs are going" in refused["message"]
    assert f"{refused['message']} {refused['next']}" == (  # the page shows the two as one line
        "8 runs are going, which is as many as can go at once. "
        "Press Stop to end them, or wait for one to end."
    )
    stopped = call(engine, "run.stop")["result"]
    assert stopped["stopping"] and sorted(stopped["runs"]) == sorted(going)
    wait_until(
        lambda: len(events.of("run.stopped")) == MAX_RUNS, lambda: f"every run to stop: {events.kinds()}"
    )
    assert "result" in call(engine, "graph.run", graph=_hold("test.hold", gates("after")))


@pytest.mark.usefixtures("basic_nodes")
def test_a_stop_that_names_a_run_leaves_queued_runs(
    tmp_path: Path, node_root: Path, make_engine: MakeEngine
) -> None:
    """Spec 023: a Stop for one run leaves the runs still queued alone, and they start."""
    replies: list[dict[str, Any]] = []
    seen = Events()
    engine = make_engine(tmp_path / "data", [node_root], seen.append)
    started, let_go = _held(engine)
    requests = Requests(engine, replies.append)
    try:
        requests.take({"id": 1, "method": HELD})
        assert started.wait(10), "the held request never began"
        requests.take({"id": 2, "method": "graph.run", "params": {"graph": DEPTH_RUN}})
        requests.take({"id": 3, "method": "run.stop", "params": {"run": "another"}})
        assert replies == [{"id": 3, "result": {"stopping": False}}]
        let_go.set()
        wait_until(lambda: len(replies) == 3 or None, "the queued run's answer")
        run = next(r["result"]["run"] for r in replies if r["id"] == 2)
        wait_until(lambda: _ran(seen, run, "run.done"), "the queued run to end done")
    finally:
        let_go.set()
        requests.close()


@pytest.mark.usefixtures("basic_nodes")
def test_shutting_down_before_any_run_has_started(
    tmp_path: Path, node_root: Path, make_engine: MakeEngine
) -> None:
    """The engine's close with no run, and with a run recorded whose thread never started (the
    moment between the two, before they were recorded together): neither raises, and the process's
    folder is let go of after (spec 023's fix-up)."""
    idle = make_engine(tmp_path / "idle", [node_root], lambda _event: None)
    idle.shutdown(5)
    assert not idle.scratch.folder.exists(), "the process's folder was let go of"

    engine = make_engine(tmp_path / "data", [node_root], lambda _event: None)
    unstarted = threading.Thread(target=lambda: None, name="run-never-started", daemon=True)
    stop = threading.Event()
    engine._runs["unstarted"] = _Going(stop, set(), unstarted)
    engine.shutdown(5)
    assert stop.is_set(), "its stop was set like any other's"
    assert not engine.scratch.folder.exists(), "the joins went on, and the folder was let go of"
