"""The store: each file once, named by its sha256, read-only, with a record of what was checked.

    models/oneframe-store.json     the store's format
    models/blobs/<2>/<sha256>      each file, read-only
    models/partial/<sha256>        a download not yet checked; url-<hash of the URL> while pinning
    models/records/<sha256>.json   the file's size and modification time when its sha256 matched

A file is present once its sha256 matched and its record holds its size and modification time;
a run compares both with the file, which costs a stat, and `models.verify` hashes again. The store
and each record say their format: an older app never rewrites a newer one, and a newer or unreadable
store refuses every change (`StoreRefused`) while runs treat its files as not present.

Only a download, verify, remove or pin changes the store, one at a time across processes (their
lock is the job's, in jobs.py), so nothing here locks. Every path is built from a checked sha256,
so a delete never leaves the store's own folders; a delete clears read-only first, and one the
system refuses keeps the file and its record (`os_refused`), never reported as an engine bug.

**Views** (spec 027). A node that reads a repository folder sees it in its runtime's view, in the
Hugging Face layout, which a library that looks a repository up by name reads offline:

    models/views/<runtime>/models--<owner>--<name>/refs/main                 the pinned commit
    models/views/<runtime>/models--<owner>--<name>/snapshots/<commit>/<path> each file

Each file is a hard link of the store's own (no second copy), or a read-only copy where the drive
refuses links (FAT32, exFAT). A view is per runtime, as a runtime's library decides what layout it
reads, and holds one commit of a repository (the registry's per-runtime commit rule). It is laid
out before a run's step takes its slot; a view that must move to another commit waits while a run
in any process lists the old one as read (runs.py), so a run never sees its files or its
`refs/main` change under it. A file dropped from the store takes its view's entries with it, so a
view never outlives its files. Only views change under the views lock (`views`), held for moments.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import stat
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from oneframe import files
from oneframe.errors import Failure, Stopped
from oneframe.files import (
    FileLock,
    NewerFormat,
    format_of,
    lock_file,
    replace,
    sha256_file,
    temporary_for,
    write_json,
    write_text,
)
from oneframe.layout import Layout

if TYPE_CHECKING:
    from oneframe.models.schema import FileSpec

STORE_FORMAT = 1
RECORD_FORMAT = 1
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
VIEWS_LOCK = "views"
VIEW_POLL_S = 0.1  # how often a view that waits for a run, or for the views lock, looks again
VIEW_LOCK_WAIT_S = 120.0  # a remove waits this long for a view being laid out (a copy can take a while)
_RUNTIME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
# The one call that links a view's file to the store's; a test replaces it to refuse links.
hard_link: Callable[[Path, Path], None] = os.link


def repo_folder(repo: str) -> str:
    """The hub's cache folder for a model repository: `models--<owner>--<name>`."""
    return "models--" + repo.replace("/", "--")


def view_id(runtime: str, repo: str, commit: str) -> str:
    """How a run lists a view it reads (runs.py), so a rebuild in any process waits for it."""
    return f"{runtime}/{repo_folder(repo)}@{commit}"


@dataclass(frozen=True)
class Snapshot:
    """A repository folder as a run sees it: its snapshot in the view, and its commit."""

    path: Path
    revision: str


class StoreRefused(Failure):
    """The store cannot do this now; what it holds is as it was."""

    kind = "store"

    def __init__(self, message: str, reason: str, next: str | None = None):
        super().__init__(message, reason=reason, next=next)


@dataclass(frozen=True)
class Record:
    sha256: str
    size: int
    mtime_ns: int


@dataclass(frozen=True)
class Presence:
    """What the store holds of one file.

    status: `present` (checked, and its size and modification time still match); `missing`
    (nothing); `partial` (a download not yet finished); `changed` (a file whose record is missing,
    unreadable, or no longer matches it); `newer` (a newer app recorded it, or wrote the store);
    `unreadable` (the store's format file cannot be read)."""

    status: str
    have: int  # bytes on disk: the whole file when present, else what a partial holds
    why: str = ""

    def to_fetch(self, size: int) -> int:
        """The bytes a download of this file would write (spec 025's space check): all of a missing
        one, what a partial lacks, and none for the rest, which a download checks again (changed),
        refuses (newer, unreadable) or has (present) without fetching."""
        if self.status == "missing":
            return size
        return size - self.have if self.status == "partial" else 0


def check_sha256(sha: str) -> str:
    if not _SHA256.match(sha):
        raise ValueError(f"not a sha256: {sha!r}")
    return sha


def _writable(path: Path) -> None:
    with contextlib.suppress(FileNotFoundError):
        path.chmod(stat.S_IREAD | stat.S_IWRITE)


def _delete(path: Path) -> None:
    """Delete one file, clearing read-only first (Windows refuses otherwise). Missing is fine."""
    if not path.exists():
        return
    try:
        _writable(path)
        path.unlink(missing_ok=True)
    except OSError as exc:
        raise StoreRefused(
            f"The system refused to delete {path} ({exc}); it and its record were kept.",
            "os_refused",
            "Close any program using the file, then try again.",
        ) from exc


class Store:
    def __init__(self, root: Path):
        self.layout = Layout(root)

    # where things are

    def blob(self, sha: str) -> Path:
        return self.layout.blobs / check_sha256(sha)[:2] / sha

    def record_path(self, sha: str) -> Path:
        return self.layout.records / f"{check_sha256(sha)}.json"

    def partial(self, sha: str) -> Path:
        return self.layout.partials / check_sha256(sha)

    def url_partial(self, url: str) -> Path:
        """Where a file whose sha256 is not known yet (while pinning) is downloaded."""
        return self.layout.partials / f"url-{hashlib.sha256(url.encode()).hexdigest()}"

    # the store's own format

    def state(self) -> str:
        """`absent` (nothing written yet), `ok`, `newer` or `unreadable`."""
        try:
            data = json.loads(self.layout.store_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return "absent"
        except OSError, ValueError:
            return "unreadable"
        found = format_of(data)
        if found is None:
            return "unreadable"
        return "newer" if found > STORE_FORMAT else "ok"

    def claim(self) -> None:
        """Before a download, verify, remove or pin changes anything: a newer or unreadable store is
        refused and left as it is; a store without a format file gets one."""
        found = self.state()
        where = self.layout.store_file
        if found == "newer":
            raise StoreRefused(
                f"The model store at {self.layout.models} was written by a newer version of Oneframe Lab; "
                "it was left as it is.",
                "newer_format",
                "Use the newer version of the app.",
            )
        if found == "unreadable":
            raise StoreRefused(
                f"{where} cannot be read, or does not say its format; nothing in the store was changed.",
                "unreadable",
                f"Look at {where}.",
            )
        if found == "absent":
            try:
                write_json(where, {"format": STORE_FORMAT}, indent=2)
            except NewerFormat as exc:  # written by a newer app a moment ago
                raise StoreRefused(str(exc), "newer_format", "Use the newer version of the app.") from exc

    # records

    def record(self, sha: str) -> Record | str:
        """The file's record, or why there is none: `missing`, `unreadable` or `newer`."""
        try:
            data = json.loads(self.record_path(sha).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return "missing"
        except OSError, ValueError:
            return "unreadable"
        found = format_of(data)
        if found is not None and found > RECORD_FORMAT:
            return "newer"
        size, mtime = data.get("size"), data.get("mtime_ns")
        if (
            found is None
            or data.get("sha256") != sha
            or not isinstance(size, int)
            or not isinstance(mtime, int)
        ):
            return "unreadable"
        return Record(sha, size, mtime)

    def presence(self, sha: str, size: int, state: str | None = None) -> Presence:
        """Whether a run may read this file now, without hashing it. `state`: the store's own, when
        the caller has read it once for many files."""
        state = state if state is not None else self.state()
        if state == "newer":
            return Presence("newer", 0, "the store was written by a newer version of the app")
        if state == "unreadable":
            return Presence("unreadable", 0, f"{self.layout.store_file} cannot be read")
        found = self.record(sha)
        try:
            info = self.blob(sha).stat()
        except FileNotFoundError:
            info = None
        if info is None:
            partial = self.partial(sha)
            with contextlib.suppress(FileNotFoundError):
                return Presence("partial", min(partial.stat().st_size, size))
            return Presence("missing", 0)
        if found == "newer":
            return Presence("newer", 0, "a newer version of the app recorded it")
        if not isinstance(found, Record):
            return Presence("changed", 0, f"its record is {found}")
        if info.st_size != found.size or found.size != size:
            return Presence("changed", 0, f"it holds {info.st_size} bytes, not {size}")
        if info.st_mtime_ns != found.mtime_ns:
            return Presence("changed", 0, "it was modified after it was checked")
        return Presence("present", size)

    def recorded(self, sha: str) -> Record:
        """Record a stored file whose sha256 the caller has just checked (verify)."""
        return self._write_record(sha, self.blob(sha))

    def _write_record(self, sha: str, path: Path) -> Record:
        info = path.stat()
        record = Record(sha, info.st_size, info.st_mtime_ns)
        write_json(
            self.record_path(sha),
            {
                "format": RECORD_FORMAT,
                "sha256": sha,
                "size": record.size,
                "mtime_ns": record.mtime_ns,
                "checked": datetime.now(UTC).isoformat(timespec="seconds"),
            },
            indent=2,
        )
        return record

    # changes: each one only under the job's lock

    def place(self, source: Path, sha: str) -> Record:
        """Move a file whose sha256 the caller has checked into the store, read-only, and record it.
        A record in a newer format is refused (`newer_format`), and nothing moves."""
        if self.record(sha) == "newer":
            raise StoreRefused(
                f"{sha[:12]}… was recorded by a newer version of the app; it was left as it is.",
                "newer_format",
                "Use the newer version of the app.",
            )
        target = self.blob(sha)
        target.parent.mkdir(parents=True, exist_ok=True)
        _writable(target)  # a leftover without a good record: replaced
        try:
            replace(source, target)  # waiting on Windows while another program holds it
        except OSError as exc:
            held = isinstance(exc, PermissionError)
            raise StoreRefused(
                f"The system refused to move {source.name} into the store ({exc}).",
                "os_refused",
                "An antivirus may be scanning it; try again in a moment." if held else None,
            ) from exc
        try:
            target.chmod(stat.S_IREAD)
            return self._write_record(sha, target)
        except NewerFormat as exc:
            raise StoreRefused(str(exc), "newer_format", "Use the newer version of the app.") from exc
        except OSError as exc:
            raise StoreRefused(f"The store could not record {sha[:12]}… ({exc}).", "os_refused") from exc

    def adopt(self, sha: str, stop: threading.Event | None = None) -> bool:
        """A stored file without a good record is hashed again: recorded if it matches, deleted
        if not. Whether it is present now. A newer record is left alone (False)."""
        found = self.record(sha)
        if found == "newer":
            return False
        blob = self.blob(sha)
        if not blob.is_file():
            if isinstance(found, Record) or found == "unreadable":
                _delete(self.record_path(sha))
            return False
        if sha256_file(blob, stop) != sha:
            self.drop(sha)
            return False
        self._write_record(sha, blob)
        return True

    def drop(self, sha: str) -> None:
        """Delete a file's entries in every view, then the file, then its record, so neither a view
        nor a record outlives its file. A delete the system refuses keeps the file and its record
        (`os_refused`). A newer record is refused (`newer_format`)."""
        if self.record(sha) == "newer":
            raise StoreRefused(
                f"{sha[:12]}… was recorded by a newer version of the app; it was left as it is.",
                "newer_format",
                "Use the newer version of the app.",
            )
        blob = self.blob(sha)
        if blob.exists() and self.layout.views.is_dir():
            with self._views_lock(None, VIEW_LOCK_WAIT_S):
                self._unview(blob)
        _delete(blob)
        _delete(self.record_path(sha))

    def drop_record(self, sha: str) -> None:
        """Forget that a file was checked, leaving the file: a run may still be reading it."""
        _delete(self.record_path(sha))

    def drop_partial(self, path: Path) -> None:
        if path.parent != self.layout.partials:
            raise ValueError(f"{path} is not a partial download")
        _delete(path)

    def partials(self) -> list[Path]:
        try:
            return sorted(p for p in self.layout.partials.iterdir() if p.is_file())
        except FileNotFoundError:
            return []

    def stored(self) -> list[str]:
        """The sha256 of every file in the store."""
        try:
            return sorted(
                p.name
                for folder in self.layout.blobs.iterdir()
                if folder.is_dir()
                for p in folder.iterdir()
                if _SHA256.match(p.name) and p.name[:2] == folder.name
            )
        except FileNotFoundError:
            return []

    def free_bytes(self) -> int:
        """Free space on the store's drive."""
        return files.free_bytes(self.layout.models)

    # views (spec 027): each runtime's read-only view of repository folders, in the hub's layout

    def view(self, runtime: str) -> Path:
        """A runtime's view: the hub's cache (HF_HUB_CACHE) for its runs."""
        if not _RUNTIME.match(runtime):
            raise ValueError(f"not a runtime's name: {runtime!r}")
        return self.layout.views / runtime

    def snapshot(self, runtime: str, repo: str, commit: str) -> Path:
        return self.view(runtime) / repo_folder(repo) / "snapshots" / commit

    def lay_out(
        self,
        runtime: str,
        specs: Iterable[FileSpec],
        in_use: Callable[[], set[str]],
        stop: threading.Event | None = None,
    ) -> dict[str, Snapshot]:
        """Lay out these repository folders' files in the runtime's view, each present one linked
        (or copied) from the store, and `refs/main` at their commit: each folder's snapshot, by its
        name. A view at another commit is replaced only once `in_use` (the views listed as read by
        a run in any process) no longer names it: until then this waits, and a Stop ends the wait
        (Stopped). A file that is not present is left out; the run's files check names it."""
        groups: dict[str, list[FileSpec]] = {}
        found: dict[str, Snapshot] = {}
        state = self.state()
        for spec in specs:
            if spec.folder is None or spec.repo is None or spec.revision is None:
                continue
            found[spec.folder] = Snapshot(self.snapshot(runtime, spec.repo, spec.revision), spec.revision)
            if self.presence(spec.sha256, spec.size, state).status == "present":
                groups.setdefault(f"{spec.repo}@{spec.revision}", []).append(spec)
        for group in groups.values():
            self._lay_out_one(runtime, group, in_use, stop)
        return found

    def _lay_out_one(
        self,
        runtime: str,
        specs: list[FileSpec],
        in_use: Callable[[], set[str]],
        stop: threading.Event | None,
    ) -> None:
        repo, commit = str(specs[0].repo), str(specs[0].revision)
        base = self.view(runtime) / repo_folder(repo)
        refs = base / "refs" / "main"
        while True:
            with self._views_lock(stop, None):
                current = _read_ref(refs)
                others = _snapshots_but(base / "snapshots", commit)
                stale = {view_id(runtime, repo, c) for c in {current, *others} if c and c != commit}
                if not stale or not (stale & in_use()):
                    self._link_all(self.snapshot(runtime, repo, commit), specs)
                    if current != commit:
                        write_text(refs, commit)  # as the hub writes it: the commit, no newline
                    for other in others:
                        self._remove_snapshot(base / "snapshots" / other)
                    return
            # A run in some process still reads the view at another commit: wait, outside the lock.
            if stop is not None and stop.wait(VIEW_POLL_S):
                raise Stopped()
            if stop is None:
                time.sleep(VIEW_POLL_S)

    @contextlib.contextmanager
    def _views_lock(self, stop: threading.Event | None, wait_s: float | None) -> Iterator[None]:
        """The views lock, across processes and this one's threads, polled for: a Stop ends the wait
        (Stopped), and so does `wait_s` passing (`locked`)."""
        lock = FileLock(lock_file(self.layout.locks, VIEWS_LOCK))
        deadline = None if wait_s is None else time.monotonic() + wait_s
        while not lock.acquire():
            if deadline is not None and time.monotonic() >= deadline:
                raise StoreRefused(
                    "Another run is laying out model files in a view; nothing was changed.",
                    "locked",
                    "Try again in a moment.",
                )
            if stop is not None and stop.wait(VIEW_POLL_S):
                raise Stopped()
            if stop is None:
                time.sleep(VIEW_POLL_S)
        try:
            yield
        finally:
            lock.release()

    def _link_all(self, snapshot: Path, specs: list[FileSpec]) -> None:
        """Each file at its path in the snapshot: a hard link of the store's, or a read-only copy
        where the drive refuses links. One already there and the same is left as it is."""
        for spec in specs:
            blob = self.blob(spec.sha256)
            target = snapshot.joinpath(*str(spec.path).split("/"))
            if target.exists() or target.is_symlink():
                if _same(blob, target):
                    continue
                self._unlink_entries([target])
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                hard_link(blob, target)
            except OSError:
                # The drive cannot link (FAT32, exFAT, another volume): a copy, read-only as the store's
                # own, written beside the target first so a reader never sees half of it. copy2 keeps
                # the modification time, which tells the copy apart from any other file (_same).
                temporary = temporary_for(target)
                try:
                    shutil.copy2(blob, temporary)
                    temporary.chmod(stat.S_IREAD)
                    replace(temporary, target)
                finally:
                    with contextlib.suppress(OSError):
                        _writable(temporary)
                        temporary.unlink(missing_ok=True)

    def _remove_snapshot(self, folder: Path) -> None:
        """A snapshot at another commit, gone with every file in it."""
        self._unlink_entries([p for p in folder.rglob("*") if p.is_file() or p.is_symlink()])
        files.remove_tree(folder)  # only its folders are left
        _prune(folder.parent, self.layout.views)

    def unview(
        self,
        repo: str,
        commit: str,
        paths: Iterable[str],
        in_use: Callable[[], set[str]],
        kept: Iterable[str] = (),
    ) -> None:
        """These paths of a repository's snapshot at `commit`, gone from every runtime's view but
        those `kept` names (a runtime a node that still reads them runs in), and the folders left
        empty with them: what removing a checkpoint takes of a file it keeps for another
        (catalog.py), since a view never outlives what pins it. A runtime's view that a run in any
        process lists as read (`in_use`, asked under the views lock, which a run's lay-out takes
        too) is left whole: the files kept are still the store's."""
        if not self.layout.views.is_dir():
            return
        paths, kept = list(paths), set(kept)
        with self._views_lock(None, VIEW_LOCK_WAIT_S):
            read = in_use()
            for runtime in self.layout.views.iterdir():
                if runtime.name in kept or view_id(runtime.name, repo, commit) in read:
                    continue
                snapshot = runtime / repo_folder(repo) / "snapshots" / commit
                entries = [snapshot.joinpath(*path.split("/")) for path in paths]
                entries = [e for e in entries if e.is_file() or e.is_symlink()]
                self._unlink_entries(entries)
                for entry in entries:
                    _prune(entry.parent, self.layout.views)

    def _unview(self, blob: Path) -> None:
        """Every view entry that is this stored file, a link or a copy, gone, and the folders left
        empty with them: a view never outlives its files. A copy is known by its bytes, hashed, at a
        size the file has or had: the stored file may have changed since it was copied (verify drops
        one so), and two files of one size can share a time on the drives that take copies (FAT32
        keeps it to 2 s), so neither its time nor the file's tells, and another's copies stay."""
        record = self.record(blob.name)
        sizes = {record.size} if isinstance(record, Record) else set()
        with contextlib.suppress(OSError):
            sizes.add(blob.stat().st_size)
        entries = [
            path
            for snapshot in self.layout.views.glob("*/models--*/snapshots/*")
            for path in snapshot.rglob("*")
            if path.is_file() and _is_of(blob, path, sizes)
        ]
        self._unlink_entries(entries)
        for path in entries:
            _prune(path.parent, self.layout.views)

    def _unlink_entries(self, paths: list[Path]) -> None:
        """Delete view entries. A read-only file only Windows refuses to delete, and its read-only
        mark belongs to the file, so a link shares it with the store's own: it is cleared to
        delete the link, then set again on the stored file it links."""
        cleared: set[tuple[int, int]] = set()
        try:
            for path in paths:
                try:
                    _unlink_entry(path, cleared)
                except OSError as exc:  # held open by another program: a refusal, never a crash
                    raise StoreRefused(
                        f"The system refused to delete {path}, a file in a model view ({exc}); the "
                        "stored file it is was kept.",
                        "os_refused",
                        "Close any program using the file, then try again.",
                    ) from exc
        finally:
            if cleared:  # even after a refusal: the store's files stay read-only
                self._read_only_again(cleared)

    def _read_only_again(self, cleared: set[tuple[int, int]]) -> None:
        for folder in self.layout.blobs.glob("*"):
            for blob in folder.iterdir() if folder.is_dir() else ():
                with contextlib.suppress(OSError):
                    info = blob.stat()
                    if (info.st_dev, info.st_ino) in cleared:
                        blob.chmod(stat.S_IREAD)


def _unlink_entry(path: Path, cleared: set[tuple[int, int]]) -> None:
    """Delete one view entry. Only Windows refuses a read-only one: its mark is cleared, noting the
    file it shares with a link first (in `cleared`), so it is set again even if the delete fails."""
    try:
        path.unlink(missing_ok=True)
    except PermissionError:
        info = path.stat()
        if info.st_nlink > 1:
            cleared.add((info.st_dev, info.st_ino))
        _writable(path)
        path.unlink(missing_ok=True)


def _read_ref(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _snapshots_but(folder: Path, commit: str) -> list[str]:
    try:
        return sorted(p.name for p in folder.iterdir() if p.is_dir() and p.name != commit)
    except FileNotFoundError:
        return []


def _linked(one: os.stat_result, two: os.stat_result) -> bool:
    return bool(two.st_ino) and (one.st_dev, one.st_ino) == (two.st_dev, two.st_ino)


def _same(blob: Path, entry: Path) -> bool:
    """Whether a view entry is already laid out as this stored file: a hard link of it, or a copy
    (the same size and the modification time copy2 kept). Laying out a snapshot trusts that: within
    one commit a path's bytes are the pin's."""
    try:
        one, two = blob.stat(), entry.stat()
    except OSError:
        return False
    if _linked(one, two):
        return True
    return two.st_nlink == 1 and (one.st_size, one.st_mtime_ns) == (two.st_size, two.st_mtime_ns)


def _is_of(blob: Path, entry: Path, sizes: set[int]) -> bool:
    """Whether a view entry is this stored file, for deleting it with the file: a hard link of it,
    or a copy holding the bytes its name (the sha256) names, at one of `sizes`, hashed to tell."""
    try:
        one, two = blob.stat(), entry.stat()
    except OSError:
        return False
    if _linked(one, two):
        return True
    if two.st_nlink != 1 or two.st_size not in sizes:
        return False
    try:
        return sha256_file(entry) == blob.name
    except OSError:
        return False


def _prune(folder: Path, views: Path) -> None:
    """Remove `folder` and each folder above it left empty inside its repository's folder in a view
    (`<runtime>/models--<owner>--<name>/`); that folder goes whole once it holds no snapshot, its
    `refs` with it, and the runtime's view once it holds nothing."""
    try:
        parts = folder.relative_to(views).parts
    except ValueError:
        return
    if len(parts) < 2:
        return
    runtime = views / parts[0]
    repo = runtime / parts[1]
    here = folder
    while here != repo and repo in here.parents and here.is_dir() and not any(here.iterdir()):
        here.rmdir()
        here = here.parent
    if repo.is_dir() and not any((repo / "snapshots").glob("*")):
        files.remove_tree(repo)
    if runtime.is_dir() and not any(runtime.iterdir()):
        runtime.rmdir()
