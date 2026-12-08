"""Failures leave evidence: every event of a run or an install, appended to a journal.

`Scheduler.run` and `Runtimes.run_install` wrap the `emit` they are given, so a run or an install
started by the app or by a command-line tool leaves the same file:
`logs/journal/<when>-<thread>-<what>.ndjson`,
one JSON object per line, each with the time it was written, in the order they were emitted, after
a first line that says the journal's format. A journal stops taking progress at JOURNAL_MAX_BYTES,
saying so, but still takes how the run or install ended (`*.failed`, `*.done`, `*.stopped`).

A run, an install and a model job end through `end_when_free`: the ending is written to the journal,
then the place it held is let go of, then the ending is sent, so a listener that acts on hearing it
is not refused.

Journals are pruned when one opens, and the per-step logs (`logs/steps/`) when one opens (by the
executor that opens it): the newest are kept, up to a count and a total size set here, so evidence
never fills the disk.
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import threading
import traceback
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

from oneframe.errors import failure
from oneframe.node import Emit

LOGGER = logging.getLogger(__name__)

JOURNAL_FORMAT = 1  # the first line: {"event": "journal", "format": 1, "what": ...}
JOURNALS_KEEP = 100
JOURNALS_MAX_BYTES = 64 * 2**20
JOURNAL_MAX_BYTES = 16 * 2**20  # one journal; uv can be talkative
ENDINGS = (".failed", ".done", ".stopped")  # node.failed, run.done, runtime.stopped, ...
ENDINGS_MAX_BYTES = 2**20  # what a full journal may still take of them
STEP_LOGS_KEEP = 200
STEP_LOGS_MAX_BYTES = 128 * 2**20

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")
# The journals and step logs this process is writing, each with how many writers have it open:
# several runs go at once (spec 023), and a prune for one never deletes another's while it is open.
_OPEN: dict[Path, int] = {}
_OPEN_LOCK = threading.Lock()


def writing(path: Path) -> None:
    """`path` is open for writing until `written`: no prune deletes it. Each `writing` is
    matched by its own `written`, so a path two writers open stays listed until both are done."""
    with _OPEN_LOCK:
        _OPEN[path] = _OPEN.get(path, 0) + 1


def written(path: Path) -> None:
    with _OPEN_LOCK:
        left = _OPEN.get(path, 0) - 1
        if left > 0:
            _OPEN[path] = left
        else:
            _OPEN.pop(path, None)


def prune(folder: Path, keep: int, max_bytes: int, pattern: str = "*") -> list[Path]:
    """Delete the oldest files in `folder` (by modification time) until at most `keep` remain and
    together they hold at most `max_bytes`. The newest file is always kept, and so is every file
    this process is writing. Returns what went."""
    try:
        files = [p for p in folder.glob(pattern) if p.is_file()]
    except OSError:
        return []
    rows = []
    for path in files:
        with contextlib.suppress(OSError):
            stat = path.stat()
            rows.append((stat.st_mtime_ns, path.name, path, stat.st_size))
    rows.sort(reverse=True)  # newest first
    gone: list[Path] = []
    total = 0
    for index, (_mtime, _name, path, size) in enumerate(rows):
        total += size
        if index == 0 or (index < keep and total <= max_bytes):
            continue
        # Looked at and deleted under the lock `writing` takes, so a file listed as open after this
        # prune began (a step log reused by an attempt's retry) is never deleted.
        with _OPEN_LOCK:
            if path in _OPEN:
                continue
            try:
                path.unlink()
            except OSError as exc:  # held open on Windows; the next prune tries again
                LOGGER.warning("could not prune %s: %s", path, exc)
                continue
        gone.append(path)
    return gone


class Journal:
    """One run's or install's journal, open until `close`. Its first line says its format. Thread
    safe: a node's events and an install's log lines arrive from reader threads. A journal that
    cannot be written is skipped, with a warning: evidence is never worth failing the run for."""

    def __init__(self, folder: Path, what: str):
        now = datetime.now(UTC)
        # The thread too: two runs' journals opened in the same microsecond are two files.
        when, thread = now.strftime("%Y%m%dT%H%M%S%fZ"), threading.get_ident()
        name = f"{when}-{thread}-{_SAFE.sub('-', what).strip('-') or 'journal'}.ndjson"
        self.path = folder / name
        self._lock = threading.Lock()
        self._written = 0
        self._full = False
        self._handle: TextIO | None = None
        writing(self.path)  # before it exists: another run's prune never finds it unlisted
        try:
            folder.mkdir(parents=True, exist_ok=True)
            prune(folder, JOURNALS_KEEP - 1, JOURNALS_MAX_BYTES, "*.ndjson")
            self._handle = self.path.open("a", encoding="utf-8")
        except OSError as exc:
            written(self.path)
            LOGGER.warning("could not start the journal %s: %s", self.path, exc)
            return
        self.write({"event": "journal", "format": JOURNAL_FORMAT, "what": what})

    def write(self, event: dict[str, Any]) -> None:
        row = {"at": datetime.now(UTC).isoformat(timespec="milliseconds"), **event}
        line = json.dumps(row, default=str, ensure_ascii=False) + "\n"
        # How a run or an install ended is what the journal is kept for: it is written past the cap.
        ending = str(event.get("event", "")).endswith(ENDINGS)
        with self._lock:
            if self._handle is None or (self._full and not ending):
                return
            if self._full and self._written + len(line) > JOURNAL_MAX_BYTES + ENDINGS_MAX_BYTES:
                return
            if not self._full and self._written + len(line) > JOURNAL_MAX_BYTES:
                self._full = True
                full = json.dumps({"at": row["at"], "event": "journal.full", "bytes": self._written}) + "\n"
                line = full + line if ending else full
            try:
                self._handle.write(line)
                self._handle.flush()  # a crash a moment later still leaves this line
                self._written += len(line)
            except OSError as exc:
                LOGGER.warning("could not write the journal %s: %s", self.path, exc)

    def close(self) -> None:
        with self._lock:
            handle, self._handle = self._handle, None
        try:
            if handle is not None:
                with contextlib.suppress(OSError):
                    handle.close()
        finally:
            written(self.path)  # only once closed: a prune may take it from then on

    def wrap(self, emit: Emit) -> Emit:
        def journalled(event: dict[str, Any]) -> None:
            self.write(event)
            emit(event)

        return journalled


@contextlib.contextmanager
def journalled(
    emit: Emit,
    folder: Path | None,
    what: str,
    crashed: Callable[[BaseException], dict[str, Any]] | None = None,
) -> Iterator[Emit]:
    """`emit`, also writing each event to a new journal in `folder` until the block ends; `emit`
    itself without a folder. When the block raises (an engine bug, which its caller reports to the
    page), `crashed(exc)` is written to the journal as its last line, so the journal ends with why."""
    if folder is None:
        yield emit
        return
    journal = Journal(folder, what)
    try:
        yield journal.wrap(emit)
    except Exception as exc:
        if crashed is not None:
            journal.write(crashed(exc))
        raise
    finally:
        journal.close()


def end_when_free[T](
    emit: Emit,
    folder: Path | None,
    what: str,
    work: Callable[[Emit], tuple[T, dict[str, Any]]],
    release: Callable[[], None],
    crashed: Callable[[BaseException], dict[str, Any]],
    *,
    under: contextlib.AbstractContextManager[Any] | None = None,
) -> T:
    """Run `work` with `emit` journalled, as `journalled` does, and end it: the ending it returns
    beside its result is written to the journal as its last line, then `release` lets go of the
    run's, install's or job's place, then the ending is sent, so whoever hears it may take the place
    at once. When `work` raises (an engine bug), the ending is `crashed(exc)`, ended the same way
    before the error goes on up. The place is let go of and the ending sent whatever the journal
    does, and an ending that cannot be journalled or sent leaves why in the journal. `under` is held
    while the place is let go of and the ending sent: an install's events carry no id, so the next
    install waits to start until this one's ending is out."""
    held = under if under is not None else contextlib.nullcontext()
    freed = False
    journal: Journal | None = None

    def end(ending: dict[str, Any]) -> None:
        nonlocal freed
        with held:
            try:
                if journal is not None:
                    journal.write(ending)  # the journal ends with it, before anyone has heard it
            finally:
                freed = True
                try:
                    release()
                finally:
                    emit(ending)

    try:
        journal = Journal(folder, what) if folder is not None else None
        try:
            result, ending = work(journal.wrap(emit) if journal is not None else emit)
        except Exception as exc:
            end(crashed(exc))
            raise
        try:
            end(ending)
        except Exception as exc:  # the ending could not be sent: the journal keeps why
            if journal is not None:
                journal.write(crashed(exc))
            raise
        return result
    finally:
        try:
            if not freed:  # whatever went wrong before the ending, the place is let go of
                with held:
                    release()
        finally:
            if journal is not None:
                journal.close()


def engine_crash(exc: BaseException, **fields: Any) -> dict[str, Any]:
    """The failure an engine bug is reported as, with its trace: call it while handling `exc`."""
    message = f"{type(exc).__name__}: {exc}"
    return {**fields, **failure("engine", message, detail=traceback.format_exc()[-4000:])}


def prune_step_logs(folder: Path | None) -> None:
    """Before a step's log opens, so that with it there are at most STEP_LOGS_KEEP."""
    if folder is not None:
        prune(folder, STEP_LOGS_KEEP - 1, STEP_LOGS_MAX_BYTES, "*.log")
