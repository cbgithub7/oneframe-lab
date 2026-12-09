"""The one JSON writer and the operating-system locks (spec 006, task 2), and the one file hash
(spec 011)."""

from __future__ import annotations

import errno
import hashlib
import json
import shutil
import sys
import threading
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest
from conftest import held_elsewhere, wait_free

from oneframe import files
from oneframe.errors import Stopped
from oneframe.files import (
    FileLock,
    LockBusy,
    NewerFormat,
    format_of,
    is_free,
    lock_file,
    sha256_file,
    write_json,
    write_text,
)
from oneframe.memory.learned import STORE_VERSION, LearnedStore, StoreKey


def test_a_write_lands_whole_and_leaves_no_temporary(tmp_path: Path) -> None:
    target = tmp_path / "deep" / "settings.json"
    write_json(target, {"format": 1, "x": "é"})
    write_json(target, {"format": 1, "x": 2}, indent=2)
    assert json.loads(target.read_text(encoding="utf-8")) == {"format": 1, "x": 2}
    assert [p.name for p in target.parent.iterdir()] == ["settings.json"]


def test_a_write_cut_short_leaves_the_old_file_whole(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An error or Ctrl+C before the new file lands leaves the old one as it was, and no temporary."""
    target = tmp_path / "node.json"
    target.write_text('{"id": "old"}\n', encoding="utf-8")

    def interrupted(_source: Path, _target: Path) -> None:  # written, and stopped before it lands
        raise KeyboardInterrupt

    monkeypatch.setattr(files, "replace", interrupted)
    with pytest.raises(KeyboardInterrupt):
        write_text(target, '{"id": "new"}\n')
    assert target.read_text(encoding="utf-8") == '{"id": "old"}\n'
    assert [p.name for p in tmp_path.iterdir()] == ["node.json"]


def test_a_file_written_in_one_step_ends_lines_in_lf_on_every_system(tmp_path: Path) -> None:
    """Its bytes, and so a manifest's digest and a node's cache key, do not depend on the system."""
    target = tmp_path / "node.json"
    write_text(target, '{\n  "id": "x"\n}\n')
    assert target.read_bytes() == b'{\n  "id": "x"\n}\n'


def test_a_newer_file_is_never_overwritten(tmp_path: Path) -> None:
    target = tmp_path / "learned.json"
    target.write_text('{"version": 9, "kept": true}', encoding="utf-8")
    before = target.read_bytes()
    with pytest.raises(NewerFormat) as caught:
        write_json(target, {"version": 1}, key="version")
    assert (caught.value.found, caught.value.known) == (9, 1)
    assert target.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["learned.json"]


def test_an_older_or_broken_file_is_replaced(tmp_path: Path) -> None:
    target = tmp_path / "f.json"
    target.write_text('{"format": 0}', encoding="utf-8")
    write_json(target, {"format": 1})
    target.write_text("{not json", encoding="utf-8")
    write_json(target, {"format": 1})
    assert format_of(json.loads(target.read_text(encoding="utf-8"))) == 1


def test_the_writer_must_be_told_the_format(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="format"):
        write_json(tmp_path / "f.json", {"x": 1})


def test_format_of_reads_only_whole_numbers() -> None:
    assert format_of({"format": 2}) == 2
    assert format_of({}, missing=1) == 1
    assert format_of({}) is None
    assert format_of({"format": "2"}, missing=1) is None
    assert format_of({"format": True}) is None
    assert format_of([1]) is None


def test_learned_memory_in_a_newer_format_is_left_alone_and_not_used(tmp_path: Path) -> None:
    path = tmp_path / "memory" / "learned.json"
    path.parent.mkdir()
    newer = {"version": STORE_VERSION + 1, "clock": 5, "entries": {"x|1|m||cuda": {"ratios": [{"ratio": 9}]}}}
    path.write_text(json.dumps(newer), encoding="utf-8")
    before = path.read_bytes()
    store = LearnedStore(tmp_path)
    key = StoreKey("x", "1", "m", "")
    assert store.view(key).corrections == {}
    store.record(key, "cuda", settings="a", ok=True, need_mb=100.0, working_mb=100.0, weights_mb=0.0)
    assert store.newer == STORE_VERSION + 1
    assert path.read_bytes() == before
    assert store.view(key).corrections == {"cuda": 1.0}  # learned in memory meanwhile


def test_a_lock_is_held_once(tmp_path: Path) -> None:
    path = lock_file(tmp_path / "locks", "runtime-tiny")
    first, second = FileLock(path), FileLock(path)
    assert first.acquire()
    assert not second.acquire()  # in this process too
    assert not is_free(path)
    with pytest.raises(LockBusy, match="in use"), second:
        pass
    first.release()
    assert is_free(path)
    with second:
        assert second.held
    assert path.exists()  # a lock file is never deleted


def test_lock_names_are_safe_file_names(tmp_path: Path) -> None:
    for bad in ("", "../x", "a/b", "A", "x y"):
        with pytest.raises(ValueError):
            lock_file(tmp_path, bad)


def test_a_dead_holder_releases_its_lock(tmp_path: Path) -> None:
    path = lock_file(tmp_path, "held")
    with held_elsewhere(path) as holder:
        assert not FileLock(path).acquire()
        holder.kill()
    wait_free(path)  # Windows lets go of a dead process's locks a little late


def test_a_lock_that_cannot_be_taken_at_all_is_an_error_not_busy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A share without locking says so with another error than a held lock; reading it as busy
    would make every slot look taken and every install look locked."""

    def unsupported(*_args: object) -> None:
        raise OSError(errno.ENOLCK, "No locks available")

    if sys.platform == "win32":
        import msvcrt

        monkeypatch.setattr(msvcrt, "locking", unsupported)
    else:
        import fcntl

        monkeypatch.setattr(fcntl, "flock", unsupported)
    with pytest.raises(OSError, match="No locks available"):
        FileLock(lock_file(tmp_path, "nfs")).acquire()


def test_hashing_stops_between_chunks(tmp_path: Path) -> None:
    path = tmp_path / "f"
    path.write_bytes(b"z" * (files.CHUNK * 3))
    assert sha256_file(path) == hashlib.sha256(path.read_bytes()).hexdigest()
    seen: list[int] = []
    stop = threading.Event()

    def progress(done: int) -> None:
        seen.append(done)
        stop.set()

    with pytest.raises(Stopped):
        sha256_file(path, stop, progress)
    assert seen == [files.CHUNK]


def test_a_move_onto_an_existing_folder_is_never_tried_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows refuses to replace a folder as it refuses a file another program holds, and never
    stops refusing: a cache entry another run finished first must not wait out the deadline."""
    source, target = tmp_path / "work", tmp_path / "final"
    for folder in (source, target):
        folder.mkdir()
        (folder / "outputs.json").write_text("{}", encoding="utf-8")
    real = Path.replace
    tries: list[Path] = []

    def refused(self: Path, other: Path) -> Path:
        tries.append(other)
        if sys.platform != "win32":  # what Windows says; elsewhere a folder with files is ENOTEMPTY
            raise PermissionError(13, "Access is denied", str(other))
        return real(self, other)

    def no_wait(_seconds: float) -> None:
        raise AssertionError("a move onto a folder waited")

    monkeypatch.setattr(Path, "replace", refused)
    monkeypatch.setattr(files.time, "sleep", no_wait)
    with pytest.raises(PermissionError):
        files.replace(source, target, windows=True)
    assert tries == [target]
    assert (source / "outputs.json").is_file() and (target / "outputs.json").is_file()


def test_free_space_is_read_from_the_nearest_folder_that_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = shutil.disk_usage
    asked: list[Path] = []

    def usage(path: Path) -> object:
        asked.append(Path(path))
        return real(path)

    monkeypatch.setattr(files.shutil, "disk_usage", usage)
    assert files.free_bytes(tmp_path / "not" / "yet" / "made") > 0
    (tmp_path / "made").mkdir()
    assert files.free_bytes(tmp_path / "made" / "file.part") > 0
    assert asked == [tmp_path.resolve(), (tmp_path / "made").resolve()]


def test_a_download_that_will_not_fit_says_what_it_needs_what_is_free_and_where(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 025, requirement 8: the needed size, the free space and the drive's folder, then what
    to do next; exactly as many bytes as are free fit. Sizes read as a person reads them, with more
    figures only where rounding would make the two the same."""
    where = PureWindowsPath("D:/OneFrame")
    short = files.space_short(where, 1_300_000_000, 400_000_000)
    assert short is not None
    assert str(short) == (
        "This download needs 1.3 GB, but the drive has only 400 MB free (D:\\OneFrame). "
        "Free some space, or choose another folder, then try again."
    )
    assert (short.message + " " + short.next) == str(short)
    assert files.space_short(where, 400_000_000, 400_000_000) is None
    assert files.space_short(where, 400_000_001, 400_000_000) is not None
    linux = files.space_short(PurePosixPath("/home/a/OneFrame"), 1_340_000_000, 1_310_000_000)
    assert linux is not None and linux.message == (
        "This download needs 1.34 GB, but the drive has only 1.31 GB free (/home/a/OneFrame)."
    )
    close = files.space_short(where, 1001, 1000)
    assert close is not None and "needs 1.001 KB, but the drive has only 1.000 KB free" in close.message
    same = files.space_short(where, 1_000_000_001, 1_000_000_000)
    assert same is not None
    assert "needs 1,000,000,001 bytes, but the drive has only 1,000,000,000 bytes free" in same.message
    assert files.size_text(184_416_285) == "184 MB" and files.size_text(999) == "999 bytes"
    # Rounding that would reach 1000 of a unit reads as the next unit up.
    assert (files.size_text(999_600_000), files.size_text(999_600)) == ("1.0 GB", "1 MB")
    up = files.space_short(where, 999_700_000, 400_000_000)
    assert up is not None and up.message.startswith(
        "This download needs 1.0 GB, but the drive has only 400 MB"
    )
    # with no figure given, the drive itself is read
    monkeypatch.setattr(files, "free_bytes", lambda _path: 10)
    assert files.space_short(tmp_path, 11) is not None and files.space_short(tmp_path, 10) is None


def test_a_size_is_written_one_way_exact_halves_included() -> None:
    """Spec 028: files.size_text, which the page's sizeText follows (tests/app/page.test.js holds
    the same list): exact halves to the even digit; "size not yet measured" for a size nobody
    measured, and "0 bytes" for zero, which is a measured size."""
    sizes = [184_500_000, 185_500_000, 1_250_000_000, 1_350_000_000, 999_500_000, 1_323_815_904, 400_000, 100]
    assert [files.size_text(s) for s in sizes] == [
        "184 MB",
        "186 MB",
        "1.2 GB",
        "1.4 GB",
        "1.0 GB",
        "1.3 GB",
        "400 KB",
        "100 bytes",
    ]
    assert files.size_text(None) == "size not yet measured"
    assert files.size_text(0) == "0 bytes"
    assert files.size_with_runtime(None, True) == "size not yet measured"
    assert files.size_with_runtime(0, False) == "0 bytes"
    assert files.size_with_runtime(1_300_000_000, False) == "1.3 GB"
    assert files.size_with_runtime(1_300_000_000, True) == (
        "1.3 GB, plus a runtime whose size isn't measured yet"
    )
    assert files.join_and(["a"]) == "a" and files.join_and(["a", "b", "c"]) == "a, b and c"
