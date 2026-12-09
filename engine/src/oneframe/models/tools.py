"""The model store's command-line tools (spec 003, requirement 8), started by `scripts/tool.js`:

    npm run models:download -- [--nodes <folder>] <node> [--checkpoint c ... | --all]
    npm run models:pin -- [--nodes <folder>] <node>

Each opens its data root as the engine does (`--data`, else the dev root), keeps its journal there,
and works in its own folder under `cache/tmp/`. Ctrl+C is a Stop, as `models.stop` is: the download
ends within a moment, keeping its partial, and the next one resumes it.

A tool that finds the store held by another process says so and waits up to LOCK_WAIT_S for it to
let go before it is refused `locked`; Ctrl+C ends that wait with nothing started. On Windows, npm
gives the prompt back as soon as Ctrl+C reaches it, before the tool it ran has finished stopping,
so a download typed again at once would otherwise meet the store still held (spec 003, AC8's
report, finding 3). The engine's own `models.*` methods still refuse at once.

Exit codes: 0 done, 1 failed, 2 refused before starting, 130 stopped.
"""

from __future__ import annotations

import signal
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from oneframe import BUILTIN_NODES_DIR, cli
from oneframe.errors import Failure, Stopped
from oneframe.files import UNMEASURED_ROOM, join_and, size_text, size_with_runtime
from oneframe.journal import engine_crash, journalled
from oneframe.layout import Layout
from oneframe.models.jobs import Jobs, claim_store, hub_endpoint
from oneframe.models.pin import find_manifest, pin
from oneframe.models.store import Store, StoreRefused
from oneframe.needs import runtime_unmeasured
from oneframe.node import Emit
from oneframe.registry import discover
from oneframe.runtimes.manager import Runtimes
from oneframe.scratch import for_tool

STOPPED = cli.STOPPED
PROGRESS_EVERY_S = 2.0
# How long a tool waits for a store another process holds. A tool stopped a moment ago usually lets
# go within 2 s; one stopped inside a TLS handshake or a name lookup can take longer, and then the
# refusal stands, as it did before the wait.
LOCK_WAIT_S = 10.0
LOCK_POLL_S = 0.1


def _print(text: str) -> None:
    cli.say(text)


def _once(text: str, last: dict[str, Any]) -> str:
    """`text` the first time a tool says it, then nothing: a refusal that fails every file of a
    download (a drive too short) is said once, not once a file (spec 028)."""
    said: set[str] = last.setdefault("said", set())
    if not text or text in said:
        return ""
    said.add(text)
    return text


def _phase(event: dict[str, Any], last: dict[str, Any] | None = None) -> str:
    """A file's phase in words: what it is doing, and from where or why, never a dump."""
    phase = str(event.get("phase", ""))
    hosts = event.get("hosts")
    if phase == "retrying":
        wait = f" in {event['wait_s']:g} s" if isinstance(event.get("wait_s"), int | float) else ""
        why = f" ({event['why']})" if event.get("why") else ""
        return f"retrying{wait}{why}"
    if phase == "failed":
        why = " ".join(str(event[k]) for k in ("message", "next") if event.get(k))
        return f"failed: {_once(why, last if last is not None else {})}".rstrip(": ")
    if phase == "downloading" and hosts:
        return f"downloading from {join_and([str(h) for h in hosts])}"
    return phase


def _shown(event: dict[str, Any], last: dict[str, Any]) -> None:
    """One line for a person, per event that says something new: no event is printed as data.
    `last` holds what the tool knows beyond the events: the node's `title` and the `store`."""
    kind = event.get("event", "")
    if kind in ("model.progress", "pin.progress"):
        now = time.monotonic()
        if now - last.get("progress", 0.0) < PROGRESS_EVERY_S:
            return
        last["progress"] = now
        total = event.get("total")
        share = f" ({100 * event['bytes'] / total:.0f}%)" if total else ""
        _print(f"  {event.get('file')}: {size_text(event['bytes'])} of {size_text(total)}{share}")
    elif kind in ("model.file", "pin.phase"):
        _print(f"  {event.get('file')}: {_phase(event, last)}")
    elif kind == "model.start":
        files = event.get("files") or []
        doing = "Downloading" if event.get("what") == "download" else "Checking"
        title = last.get("title", event.get("node"))
        raw = event.get("bytes")
        known = raw if isinstance(raw, int) and not isinstance(raw, bool) else None
        # The same phrase graph.needs and the page use (files.size_with_runtime).
        phrase = size_with_runtime(known, bool(last.get("unmeasured")))
        _print(
            f"{doing} {len(files)} file{'s' if len(files) != 1 else ''} of {title} "
            f"({phrase}) into the model store, {last.get('store')}."
        )
    elif kind == "pin.resolved":
        _print(f"  {event.get('repo')} at {event.get('revision')}: commit {str(event.get('commit'))[:12]}")
    elif kind == "pin.file":
        _print(f"  {event.get('file')}: pinned, {size_text(event.get('size'))}, {event.get('format')}")
    elif kind == "pin.file_failed":
        _print(f"  {event.get('file')}: {_phase({**event, 'phase': 'failed'}, last)}")
    elif kind in ("model.done", "model.failed", "model.stopped"):
        for row in event.get("files") or []:
            failure = row.get("failure") or {}
            why = " ".join(str(failure[k]) for k in ("message", "next") if failure.get(k))
            said = _once(why, last)
            outcome = str(row.get("outcome", "")).replace("_", " ")
            _print(f"  {row.get('name')}: {outcome}{f' ({said})' if said else ''}")
        title = last.get("title", event.get("node"))
        if kind == "model.done":
            # The download's own bytes fit. An unmeasured runtime was not part of that check.
            if last.get("unmeasured"):
                _print(UNMEASURED_ROOM)
            _print(f"Done: {title}'s files are in the model store, {last.get('store')}.")
        elif kind == "model.stopped":
            _print("Stopped; the partial download is kept, and the next download resumes it.")
        else:
            said = _once(" ".join(str(event[k]) for k in ("message", "next") if event.get(k)), last)
            _print(f"The download did not finish. {said or 'Why is said above.'}".strip())


def _claimed[T](claim: Callable[[], T]) -> tuple[T, bool] | None:
    """`claim()`, which takes the store's lock, and whether Ctrl+C was pressed while it ran, for the
    caller to stop what it started. While another process holds the store, say so and claim again
    every LOCK_POLL_S until LOCK_WAIT_S has passed; then the refusal stands, `locked` as before. A
    refused claim holds nothing, so the wait keeps the store from no one. Ctrl+C is held back
    meanwhile, so it never lands halfway through a claim; it ends the wait, and then this gives
    None, with nothing started."""
    pressed: list[bool] = []  # appended to by the signal handler: no lock, which it could deadlock on
    main = threading.current_thread() is threading.main_thread()
    previous = signal.signal(signal.SIGINT, lambda *_: pressed.append(True)) if main else None
    try:
        deadline = time.monotonic() + LOCK_WAIT_S
        said = False
        while not pressed:
            try:
                return claim(), bool(pressed)
            except StoreRefused as exc:
                if exc.reason != "locked" or time.monotonic() >= deadline:
                    raise
            if not said:
                _print(f"Another process is using the model store; waiting up to {LOCK_WAIT_S:g} s for it.")
                said = True
            time.sleep(LOCK_POLL_S)
        _print("Stopped while waiting; nothing was started.")
        return None
    finally:
        if main:
            signal.signal(signal.SIGINT, previous if previous is not None else signal.SIG_DFL)


def _wait(thread: threading.Thread, stop: Callable[[], object], pressed: bool = False) -> bool:
    """Wait for `thread`; Ctrl+C asks it to stop, as models.stop does, and so does `pressed`, a
    Ctrl+C that came while it was being started. Whether Ctrl+C was pressed."""
    if pressed:
        _print("Stopping; the partial download is kept, and the next download resumes it.")
        stop()
    while thread.is_alive():
        try:
            thread.join(0.2)
        except KeyboardInterrupt:
            if not pressed:
                _print("Stopping; the partial download is kept, and the next download resumes it.")
            pressed = True
            stop()
    return pressed


def download(
    data: Path,
    roots: list[Path],
    node: str,
    checkpoints: list[str] | str | None,
    transfer: dict[str, Any] | None = None,
    runtime_roots: list[Path] | None = None,
) -> int:
    """`transfer`: options for each download (a test's TLS context, policy or proxy)."""
    registry = discover(roots)
    if node not in registry.nodes:
        why = next((p for path, p in registry.problems.items() if Path(path).parent.name == node), None)
        if why:
            _print(
                f"The node {node!r} cannot be loaded: {'; '.join(why)}. Fix its node.json, then try again."
            )
        else:
            _print(cli.message_of(cli.not_found("node", node, registry.nodes)))
        return cli.BAD_INPUT
    ended: list[dict[str, Any]] = []
    manifest = registry.get(node)
    runtime_id = manifest.run.runtime if manifest.run.where == "runtime" else None
    unmeasured = runtime_unmeasured(Runtimes(data, runtime_roots), runtime_id)
    last: dict[str, Any] = {"title": manifest.title, "store": Layout(data).models, "unmeasured": unmeasured}

    def say(event: dict[str, Any]) -> None:
        _shown(event, last)
        if event.get("event") in ("model.done", "model.failed", "model.stopped"):
            ended.append(event)

    jobs = Jobs(data, say, transfer)
    try:
        claimed = _claimed(lambda: jobs.download(manifest, checkpoints, unmeasured_runtime=unmeasured))
    except Failure as exc:
        _print(cli.message_of(exc))
        return cli.BAD_INPUT
    if claimed is None:
        return STOPPED
    thread = jobs._thread
    assert thread is not None
    _wait(thread, jobs.stop, pressed=claimed[1])
    end = ended[-1]["event"] if ended else "model.failed"
    return {"model.done": cli.DONE, "model.stopped": STOPPED}.get(end, cli.FAILED)


def pin_tool(data: Path, roots: list[Path], node: str, transfer: dict[str, Any] | None = None) -> int:
    path = find_manifest(roots, node)
    if path is None:
        _print(cli.message_of(cli.not_found("node", node, discover(roots).nodes)))
        return cli.BAD_INPUT
    store = Store(data)
    try:
        claimed = _claimed(lambda: claim_store(store, None))
    except Failure as exc:
        _print(cli.message_of(exc))
        return cli.BAD_INPUT
    if claimed is None:
        return STOPPED
    held, pressed = claimed
    stop = threading.Event()
    result: dict[str, Any] = {}
    last: dict[str, Any] = {}
    _print(
        f"Pinning {node}'s files: each is fetched into the model store, {store.layout.models}, and hashed."
    )

    def work() -> None:
        def crashed(exc: BaseException) -> dict[str, Any]:
            return engine_crash(exc, event="pin.failed", node=node)

        try:
            with journalled(
                lambda e: _shown(e, last), Layout(data).journals, f"model-pin-{node}", crashed
            ) as emit:
                # A Stop and a declared failure end the journal as what they are; only a bug ends
                # it with an engine crash (journalled's own last line).
                try:
                    result["report"] = _pin(path, store, stop, emit, transfer)
                except Stopped:
                    result["stopped"] = True
                    emit({"event": "pin.stopped", "node": node, "message": "Stopped; pin again to carry on."})
                except Failure as exc:
                    result["failure"] = exc.to_json()
                    emit({"event": "pin.failed", "node": node, **result["failure"]})
        except Exception as exc:
            result["failure"] = crashed(exc)
        finally:
            held.release()

    thread = threading.Thread(target=work, name="pin", daemon=True)
    thread.start()
    _wait(thread, stop.set, pressed)
    if result.get("stopped"):
        _print("pin stopped; run it again to carry on.")
        return STOPPED
    if "failure" in result:
        failure = result["failure"]
        said = " ".join(str(failure[k]) for k in ("message", "next") if failure.get(k))
        _print(f"The pin did not finish. {said}".strip())
        return cli.FAILED
    report = result["report"]
    for row in report.changed:
        _print(f"{row['name']}: sha256 changed with the new pin, {row['old']} -> {row['new']}")
    for row in report.drifted:
        _print(
            f"{row['name']}: the source now gives {row['found']} under the same pin, not {row['recorded']}; "
            "the pin was left as it was"
        )
    for problem in report.problems:
        _print(f"{path}: {problem}")
    failed = [str(row.get("name")) for row in report.failed]
    if failed or report.problems:
        _print(
            f"Pinned what could be pinned in {path}; {join_and(failed) or 'the manifest'} could not be: "
            "see each line above for why, then pin again."
        )
        return cli.FAILED
    _print(f"Done: {len(report.files)} file(s) pinned in {path}.")
    return cli.DONE


def _pin(path: Path, store: Store, stop: threading.Event, emit: Emit, transfer: dict[str, Any] | None) -> Any:
    emit({"event": "pin.start", "manifest": str(path)})
    report = pin(path, store, hub_endpoint(), stop, emit, transfer)
    emit({"event": "pin.done", **report.to_json()})
    return report


def parser() -> cli.ToolParser:
    found = cli.ToolParser(
        "models",
        "The model store's tools: download a node's files, or pin them in its manifest.",
        "npm run models:download -- <node>",
    )
    tools = found.add_subparsers(dest="tool", required=True, metavar="TOOL", help="download or pin")
    for name, summary, example in (
        (
            "download",
            "Download a node's files into the model store, checking first that the drive has room.",
            "npm run models:download -- <node> --checkpoint <checkpoint>",
        ),
        (
            "pin",
            "Resolve a node's file sources to commits, fetch and hash each, and write them to its manifest.",
            "npm run models:pin -- <node>",
        ),
    ):
        sub = tools.add_parser(name, help=summary, summary=summary, example=example)
        sub.add_argument("node", help="the node whose files to " + name + ", by its folder in nodes/")
        cli.add_data(sub)
        cli.add_nodes(sub)
        if name == "download":
            group = sub.add_mutually_exclusive_group()
            group.add_argument(
                "--checkpoint",
                action="append",
                default=None,
                help="a checkpoint to download besides the shared files; repeat for more "
                "(default: the node's default checkpoint)",
            )
            group.add_argument("--all", action="store_true", help="download every checkpoint")
    return found


def main(argv: list[str] | None = None) -> int:
    """The tool, ended as every tool ends (oneframe/cli.py): its exit code, never a trace."""
    return cli.run(_run, argv)


def _run(argv: list[str] | None) -> int:
    args = parser().parse_args(argv)
    data = cli.open_tool_root(args.data)
    roots = [p.resolve() for p in args.nodes] if args.nodes else [BUILTIN_NODES_DIR]
    with for_tool(Layout(data)):
        if args.tool == "download":
            return download(data, roots, args.node, "all" if args.all else args.checkpoint)
        return pin_tool(data, roots, args.node)


if __name__ == "__main__":
    raise SystemExit(main())
