"""Failures leave evidence (AC7 of spec 006): every event of a run or an install in its journal,
in order; journals and step logs pruned to their bound; and `npm run diagnose`, which holds no
environment variable, no path that names the user, and no hub token."""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import NO_GPU, Events

from oneframe import diagnose, journal
from oneframe.cache import Cache
from oneframe.executors import ProcessExecutor, _Tail
from oneframe.graph import Graph
from oneframe.journal import Journal, prune
from oneframe.layout import Layout
from oneframe.node.job import Job
from oneframe.runtimes import install as runtime_install
from oneframe.runtimes.manager import Runtimes
from oneframe.scheduler import Scheduler


def _journal_events(folder: Path) -> list[dict[str, Any]]:
    [path] = list(folder.glob("*.ndjson"))
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert all("at" in row for row in rows)
    assert (rows[0]["event"], rows[0]["format"]) == ("journal", journal.JOURNAL_FORMAT)  # it says its format
    return [{k: v for k, v in row.items() if k != "at"} for row in rows[1:]]


@pytest.mark.usefixtures("basic_nodes")
def test_a_runs_events_are_in_its_journal_in_order(
    tmp_path: Path, scheduler_for: Callable[..., Scheduler], events: Events
) -> None:
    folder = tmp_path / "journal"
    graph = Graph.from_json(
        {
            "version": 1,
            "nodes": {"i": {"node": "test.image"}, "d": {"node": "test.const_depth"}},
            "edges": [{"from": "i.image", "to": "d.image"}],
        }
    )
    result = scheduler_for(journal_dir=folder).run(graph, events.append)
    assert result.status == "done", result.error
    assert len(events) > 4
    assert _journal_events(folder) == json.loads(json.dumps(events, default=str))


def test_an_installs_events_are_in_its_journal_failure_included(
    tmp_path: Path, tiny: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing(
        _runtime: Any, _build: str, _data: Path, _uv: str, emit: Callable[..., None], *_a: Any, **_k: Any
    ):
        emit({"runtime": "tiny", "build": "cpu", "event": "runtime.step", "step": "marker"})
        raise runtime_install.InstallFailed("uv sync failed (exit 2).", "the tail")

    monkeypatch.setattr(runtime_install, "install", failing)
    data = tmp_path / "data"
    manager = Runtimes(data, [tiny.parent], uv=os.devnull, profile=lambda: NO_GPU)
    manager.uv = __file__  # any file will do: install is replaced
    seen: list[dict[str, Any]] = []
    assert manager.install("tiny", emit=seen.append) is None
    kept = _journal_events(Layout(data).journals)
    assert kept == seen
    assert [e["event"] for e in kept] == ["runtime.start", "runtime.step", "runtime.failed"]
    assert (kept[-1]["kind"], kept[-1]["reason"], kept[-1]["retry"]) == ("runtime", "install_failed", True)


def test_pruning_keeps_its_bound(tmp_path: Path) -> None:
    for i in range(30):
        path = tmp_path / f"{i:02}.ndjson"
        path.write_bytes(b"x" * 100)
        os.utime(path, ns=(10**9 * i, 10**9 * i))
    gone = prune(tmp_path, keep=10, max_bytes=550, pattern="*.ndjson")
    left = sorted(p.name for p in tmp_path.iterdir())
    assert left == [f"{i:02}.ndjson" for i in range(25, 30)]  # the newest, within the size
    assert len(gone) == 25
    prune(tmp_path, keep=2, max_bytes=10**6, pattern="*.ndjson")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["28.ndjson", "29.ndjson"]
    big = tmp_path / "99.ndjson"
    big.write_bytes(b"x" * 5000)
    os.utime(big, ns=(10**12, 10**12))
    prune(tmp_path, keep=10, max_bytes=100, pattern="*.ndjson")
    assert [p.name for p in tmp_path.iterdir()] == ["99.ndjson"]  # the newest stays, whatever its size


def test_an_ending_the_journal_cannot_take_still_lets_go_and_is_sent(tmp_path: Path) -> None:
    """A message the journal cannot write (a lone surrogate, as an fsdecoded path can hold) still lets
    go of the place and reaches the listener, and the error goes on up."""
    released: list[bool] = []
    sent: list[dict[str, Any]] = []
    ending = {"event": "runtime.failed", "message": "bad path /data/\udcff"}
    with pytest.raises(UnicodeEncodeError):
        journal.end_when_free(
            sent.append,
            tmp_path,
            "install-x",
            lambda _emit: (None, ending),
            lambda: released.append(True),
            lambda exc: {"event": "runtime.failed", "message": str(exc)},
        )
    assert released == [True] and sent == [ending]
    assert "can't encode" in _journal_events(tmp_path)[-1]["message"]  # the journal keeps why


def test_a_new_step_log_prunes_the_old(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Step logs are bounded as journals are: the executor that opens one prunes the old first, so a
    bench's step logs are bounded too, not only a run's."""
    monkeypatch.setattr(journal, "STEP_LOGS_KEEP", 3)
    logs = tmp_path / "logs"
    logs.mkdir()
    for age in range(5):
        old = logs / f"old-{age}.log"
        old.write_text("x\n", encoding="utf-8")
        os.utime(old, ns=((age + 1) * 10**9, (age + 1) * 10**9))  # old-0 the oldest
    folder = tmp_path / "node"
    folder.mkdir()
    code = "import sys\n\ndef run(ctx):\n    print('into the log', file=sys.stderr)\n"
    (folder / "node.py").write_text(code, encoding="utf-8")
    job = Job(
        node="test.log", folder=folder, entry="node.py:run", out_dir=tmp_path / "out", run="r", step="s"
    )
    ProcessExecutor(Path(sys.executable), log_dir=logs).execute(job, lambda _e: None, threading.Event())
    assert sorted(p.name for p in logs.iterdir()) == ["old-3.log", "old-4.log", "r-s.log"]
    assert "into the log" in (logs / "r-s.log").read_text(encoding="utf-8")


def test_a_new_journal_prunes_the_old_and_a_full_one_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(journal, "JOURNALS_KEEP", 3)
    monkeypatch.setattr(journal, "JOURNAL_MAX_BYTES", 300)
    for i in range(5):
        one = Journal(tmp_path, f"run-{i}")
        one.write({"event": "run.start", "i": i})
        one.close()
    assert len(list(tmp_path.glob("*.ndjson"))) == 3
    full = Journal(tmp_path, "talkative")
    for i in range(50):
        full.write({"event": "runtime.log", "line": f"line {i}"})
    full.close()
    lines = full.path.read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[-1])["event"] == "journal.full"
    assert full.path.stat().st_size < 400


WINDOWS_HOME = "C:\\Users\\data"  # a user whose name is also an ordinary word
WINDOWS_SHORT = "C:\\Users\\DATA~1"
POSIX_HOME = "/home/data"
# Built here, so the source holds nothing a secret scanner takes for a real token.
TOKEN = "hf_" + "abcdefghij" * 3 + "ABCD"
SPELLINGS = [
    "C:\\Users\\data\\AppData\\Local\\OneframeLab",  # backslashes
    "C:/Users/data/AppData/Local/OneframeLab",  # forward slashes
    "c:\\USERS\\Data\\x",  # another case
    "C:\\Users\\DATA~1\\AppData",  # the 8.3 short name
    "\\Users\\data\\Desktop",  # no drive
    "/home/data/.local/share/oneframe-lab-dev",
    "/HOME/DATA/x",
]


def _planted_root(tmp_path: Path) -> Path:
    data = tmp_path / "root"
    layout = Layout(data)
    layout.journals.mkdir(parents=True)
    # Written as JSON, so each Windows spelling also lands JSON-escaped (C:\\Users\\data).
    rows = [{"event": "node.failed", "message": f"failed at {s}", "token": TOKEN} for s in SPELLINGS]
    rows.append({"event": "stage", "message": "the data root is fine; data is kept"})
    layout.journals.joinpath("20261003T000000Z-run-x.ndjson").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
    )
    layout.settings.write_text(
        json.dumps({"format": 1, "note": SPELLINGS[0], "hub": TOKEN, "where": "C:\\Users\\data"}),
        encoding="utf-8",
    )
    layout.step_logs.mkdir(parents=True)
    layout.step_logs.joinpath("r-n.log").write_text(f"{SPELLINGS[1]}\n{TOKEN}\n", encoding="utf-8")
    return data


def test_diagnose_removes_the_user_from_every_spelling_and_scrubs_tokens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ONEFRAME_DIAGNOSE_PROBE", "probe-value-8c1f")
    data = _planted_root(tmp_path)
    out = diagnose.write(data, tmp_path / "out.json", [WINDOWS_HOME, WINDOWS_SHORT, POSIX_HOME], [])
    text = out.read_text(encoding="utf-8")
    report = json.loads(text)  # still JSON after redaction
    assert set(report) >= {"versions", "machine", "runtimes", "settings", "learned", "journals", "logs"}
    lowered = text.lower()
    for needle in ("users\\\\data", "users/data", "users\\\\\\\\data", "data~1", "/home/data"):
        assert needle not in lowered, needle
    assert TOKEN not in text and "hf_<redacted>" in text
    assert "probe-value-8c1f" not in text  # no environment variable
    assert "the data root is fine; data is kept" in text  # the word is kept where it is only a word
    assert "<user>" in text


def test_redaction_leaves_other_users_and_longer_names_alone() -> None:
    text = "C:\\Users\\database\\x /home/dataset/y /srv/home/data/z C:\\Users\\data"
    got = diagnose.redact(text, [WINDOWS_HOME, POSIX_HOME])
    assert got == "C:\\Users\\database\\x /home/dataset/y /srv/home/data/z C:\\Users\\<user>"


def test_npm_run_diagnose_writes_one_file_to_reports(tmp_path: Path) -> None:
    data = _planted_root(tmp_path)
    home = str(Path.home())
    data.joinpath("logs", "app.log").write_text(f"started in {home}\n", encoding="utf-8")
    assert diagnose.main(["--data", str(data)]) == 0
    [written] = list(Layout(data).reports.iterdir())
    text = written.read_text(encoding="utf-8")
    assert json.loads(text)["format"] == diagnose.REPORT_FORMAT
    if Path(home).name not in ("", "root"):  # a container's home may be /root, a word everywhere
        assert home not in text


def test_a_journal_that_cannot_be_written_never_fails_the_run(tmp_path: Path) -> None:
    blocked = tmp_path / "journal"
    blocked.write_text("a file where the folder should be", encoding="utf-8")
    seen: list[dict[str, Any]] = []
    with journal.journalled(seen.append, blocked, "run-x") as emit:
        emit({"event": "run.start"})
    assert seen == [{"event": "run.start"}]


def test_diagnose_reports_on_a_root_the_engine_refuses_and_changes_nothing(tmp_path: Path) -> None:
    data = tmp_path / "root"
    data.mkdir()
    (data / "oneframe-root.json").write_text('{"format": 99}', encoding="utf-8")
    before = sorted(p.relative_to(data) for p in data.rglob("*"))
    assert diagnose.main(["--data", str(data)]) == 0
    [written] = list(Layout(data).reports.iterdir())
    assert json.loads(written.read_text(encoding="utf-8"))["root_file"] == {"format": 99}
    reports = Layout(data).reports
    after = sorted(p.relative_to(data) for p in data.rglob("*") if reports not in (p, *p.parents))
    assert after == before  # only reports/ was written


@pytest.mark.usefixtures("basic_nodes")
def test_an_engine_crash_is_the_last_line_of_the_runs_journal(
    tmp_path: Path, scheduler_for: Callable[..., Scheduler], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: object, **_kwargs: object) -> str:
        raise ValueError("a bug in the engine")

    monkeypatch.setattr(Cache, "key", broken)
    folder = tmp_path / "journal"
    graph = Graph.from_json({"version": 1, "nodes": {"i": {"node": "test.image"}}, "edges": []})
    with pytest.raises(ValueError, match="a bug in the engine"):  # the server reports it to the page
        scheduler_for(journal_dir=folder).run(graph, lambda _e: None, run_id="r1")
    last = _journal_events(folder)[-1]
    assert (last["event"], last["run"], last["kind"]) == ("run.failed", "r1", "engine")
    assert last["message"] == "ValueError: a bug in the engine" and "Traceback" in last["detail"]


def test_a_full_journal_still_keeps_how_the_run_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(journal, "JOURNAL_MAX_BYTES", 400)
    monkeypatch.setattr(journal, "ENDINGS_MAX_BYTES", 400)
    kept = Journal(tmp_path, "run-x")
    for i in range(50):
        kept.write({"event": "progress", "done": i})  # a fit that reports every iteration
    kept.write({"event": "node.failed", "kind": "oom", "message": "out of memory"})
    kept.write({"event": "progress", "done": 51})
    kept.write({"event": "run.failed", "kind": "oom"})
    for _ in range(50):
        kept.write({"event": "run.failed", "kind": "oom", "message": "x" * 40})  # bounded even so
    kept.close()
    events = [json.loads(line)["event"] for line in kept.path.read_text(encoding="utf-8").splitlines()]
    assert events.count("journal.full") == 1
    assert events[events.index("journal.full") + 1 :][:2] == ["node.failed", "run.failed"]
    assert "progress" not in events[events.index("journal.full") :]
    assert kept.path.stat().st_size <= 400 + 400 + 200


def test_redaction_catches_urls_and_wsl_spellings() -> None:
    home = "C:\\Users\\John Smith"
    text = (
        "at file:///C:/Users/John%20Smith/oneframe/app/main/main.js:39 "
        "and /mnt/c/Users/John Smith/.cache and /MNT/C/USERS/JOHN SMITH/x "
        "and C:\\Users\\John Smith\\AppData; John Smith himself is kept"
    )
    got = diagnose.redact(text, [home])
    assert "John%20Smith" not in got and "Users/John Smith" not in got and "USERS/JOHN SMITH" not in got
    assert "Users\\John Smith" not in got
    assert got.count("<user>") == 4 and got.endswith("John Smith himself is kept")
    # As Node's pathToFileURL writes them: a space and an accent encoded, ' ( ) left as they are
    for home, url in (
        ("C:\\Users\\Mary O'Neil", "file:///C:/Users/Mary%20O'Neil/app/main/main.js:39"),
        ("C:\\Users\\José (Work)", "file:///C:/Users/Jos%C3%A9%20(Work)/app/main/main.js:39"),
        ("C:\\Users\\José (Work)", "file:///C:/Users/Jos%c3%a9%20%28Work%29/x"),  # all encoded, lower case
    ):
        assert diagnose.redact(url, [home]).startswith("file:///C:/Users/<user>/"), url


def test_a_journal_still_open_is_never_pruned(tmp_path: Path) -> None:
    """Spec 023: several runs go at once, so the journal a later run's prune finds oldest may be an
    earlier run's, still open; it is kept until it closes, and pruned after."""
    folder = tmp_path / "journals"
    going = Journal(folder, "run-long")
    try:
        os.utime(going.path, (1, 1))  # the oldest of them
        for n in range(3):
            (folder / f"later-{n}.ndjson").write_text("{}\n", encoding="utf-8")
        gone = prune(folder, 1, 10**9, "*.ndjson")
        assert going.path not in gone and going.path.is_file(), "an open journal is never pruned"
        assert len(gone) == 2, "the others past the bound go"
    finally:
        going.close()
    os.utime(going.path, (1, 1))
    assert going.path in prune(folder, 1, 10**9, "*.ndjson"), "once closed, it is pruned like any other"


class _ClosedLate:
    """A file handle whose close first lets `before` run: another run's prune, at that moment."""

    def __init__(self, handle: Any, before: Callable[[], None]) -> None:
        self.handle, self.before = handle, before

    def write(self, text: str) -> int:
        return self.handle.write(text)

    def flush(self) -> None:
        self.handle.flush()

    def close(self) -> None:
        self.before()
        self.handle.close()


def test_a_journal_or_step_log_is_never_pruned_as_it_opens_or_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Another run's prune in the moment a journal or a step log is created, and in the moment it
    closes, finds it listed as open: it neither deletes it nor tries to (spec 023's fix-up)."""
    caplog.set_level(logging.WARNING, logger="oneframe.journal")
    folder = tmp_path / "logs"
    folder.mkdir()
    pruned: list[Path] = []

    def another_prune(path: Path) -> None:
        os.utime(path, (1, 1))  # the oldest, with a newer one beside it: the first a prune takes
        (folder / f"newer{path.suffix}").write_text("{}\n", encoding="utf-8")
        pruned.extend(prune(folder, 1, 10**9, f"*{path.suffix}"))

    opened = Path.open

    def opening(self: Path, *args: Any, **kw: Any) -> Any:
        handle = opened(self, *args, **kw)
        if self.parent == folder and not self.name.startswith("newer"):
            another_prune(self)  # created, and not yet written to
        return handle

    monkeypatch.setattr(Path, "open", opening)
    going = Journal(folder, "run-long")
    tail = _Tail(folder / "run-long-n.log")
    monkeypatch.setattr(Path, "open", opened)
    for path, owner in ((going.path, going), (folder / "run-long-n.log", tail)):
        assert owner._handle is not None, path
        late: Any = _ClosedLate(owner._handle, lambda path=path: another_prune(path))
        owner._handle = late
    going.close()
    tail.close()

    for path in (going.path, folder / "run-long-n.log"):
        assert path.is_file() and path not in pruned, f"{path.name} was pruned while it was open"
    tried = [r.getMessage() for r in caplog.records if "could not prune" in r.getMessage()]
    assert not tried, f"a prune tried to delete an open file: {tried}"
    for path in (going.path, folder / "run-long-n.log"):
        os.utime(path, (1, 1))
        assert path in prune(folder, 1, 10**9, f"*{path.suffix}"), "once closed, it is pruned like any other"


def test_a_file_listed_open_after_a_prune_began_is_not_pruned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A step log reused by an attempt's retry (`<run>-<step>.log`) is listed as open by `writing`
    while another run's prune is already going through the folder: that prune leaves it, since it
    looks at the list again as it deletes (spec 023's fix-up, round 2)."""
    folder = tmp_path / "steps"
    folder.mkdir()
    reused = folder / "run-n.log"
    reused.write_text("the first attempt\n", encoding="utf-8")
    os.utime(reused, (1, 1))  # the oldest: the first a prune takes
    (folder / "newer.log").write_text("x\n", encoding="utf-8")
    stat = Path.stat

    def looked_at(self: Path, *args: Any, **kw: Any) -> Any:
        found = stat(self, *args, **kw)
        if self == reused:
            journal.writing(reused)  # the retry lists it, between the prune's look and its delete
        return found

    monkeypatch.setattr(Path, "stat", looked_at)
    try:
        gone = prune(folder, 1, 10**9, "*.log")
    finally:
        monkeypatch.undo()
        journal.written(reused)
    assert reused not in gone and reused.is_file(), "a file listed open is never pruned"


def test_a_file_two_writers_open_stays_listed_until_both_are_done(tmp_path: Path) -> None:
    """Two `writing` of one path (two attempts' step log, say) need two `written` before a prune may
    take it; and a journal's name carries its thread, so two journals opened at once on two threads
    are never one file (spec 023's fix-up, round 2)."""
    folder = tmp_path / "steps"
    folder.mkdir()
    shared = folder / "run-n.log"
    shared.write_text("x\n", encoding="utf-8")
    (folder / "newer.log").write_text("x\n", encoding="utf-8")

    def pruned() -> bool:
        os.utime(shared, (1, 1))
        return shared in prune(folder, 1, 10**9, "*.log")

    journal.writing(shared)
    journal.writing(shared)
    journal.written(shared)
    assert not pruned(), "one writer still has it open"
    journal.written(shared)
    assert pruned(), "once both are done, it is pruned like any other"

    names: list[str] = []

    def opened() -> None:
        made = Journal(tmp_path / "journals", "run-same")
        names.append(made.path.name)
        made.close()

    threads = [threading.Thread(target=opened) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    idents = {str(thread.ident) for thread in threads}
    assert {name.split("-")[1] for name in names} == idents, names


def test_an_attempts_own_prune_keeps_the_log_an_earlier_attempt_wrote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A step's retry writes to the same log as its first attempt (`<run>-<step>.log`): the prune
    the retry makes before it opens the log never takes that log, however old it is among the
    others, so the first attempt's lines stay beside the retry's (spec 023's fix-up, round 2)."""
    monkeypatch.setattr(journal, "STEP_LOGS_KEEP", 2)
    logs = tmp_path / "logs"
    logs.mkdir()
    first = logs / "r-s.log"
    first.write_text("the first attempt\n", encoding="utf-8")
    os.utime(first, ns=(10**9, 10**9))  # the oldest
    for n in range(3):
        (logs / f"other-{n}.log").write_text("x\n", encoding="utf-8")
    folder = tmp_path / "node"
    folder.mkdir()
    code = "import sys\n\ndef run(ctx):\n    print('the retry', file=sys.stderr)\n"
    (folder / "node.py").write_text(code, encoding="utf-8")
    job = Job(
        node="test.log",
        folder=folder,
        entry="node.py:run",
        out_dir=tmp_path / "out",
        run="r",
        step="s",
        attempt=2,
    )
    ProcessExecutor(Path(sys.executable), log_dir=logs).execute(job, lambda _e: None, threading.Event())
    kept = first.read_text(encoding="utf-8")
    assert "the first attempt" in kept and "the retry" in kept, kept
