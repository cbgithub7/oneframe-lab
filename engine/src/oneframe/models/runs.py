"""What a run asks of the store (spec 003, requirement 5): files that are present, or a failure
that says what is missing and how to get it.

Before a node's process starts, after the fit and the runtime check, every file the run reads at its
fitted values (the shared files, and its checkpoint's) must be present: checked once, and its size
and modification time unchanged since. Otherwise the node fails with kind `files`, naming each file,
the bytes left to fetch and a checkpoint that is downloaded, if there is one, and no process starts.

While a run's node reads files, its process lists them in its own folder under `cache/tmp/`
(`reading.json`), so a remove or verify in any process can tell which files a run is using. One
process may run several graphs at once (spec 023): its list is the union of what each reads,
written again as each starts and ends.
"""

from __future__ import annotations

import contextlib
import json
import logging
import threading
from collections import Counter
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from oneframe.errors import Failure
from oneframe.files import is_free, lock_file, size_text, space_short, write_json
from oneframe.layout import Layout
from oneframe.manifest import Manifest
from oneframe.memory.fit import Checkpoints
from oneframe.models.store import Presence, Store, view_id

LOGGER = logging.getLogger(__name__)
READING = "reading.json"
READING_FORMAT = 1
_VIEW = "view:"  # how a view is told apart from a file in the process's count
# The reason a node gives when several of its files are missing for different reasons: the one a
# person must act on first.
ORDER = ("changed", "downloading", "incomplete", "not_downloaded")
# What this process's runs read, by list: each file with how many runs read it, under one lock;
# and a second lock that one writer of a list holds at a time.
_LISTED: dict[Path, Counter[str]] = {}
_LISTING = threading.Lock()
_WRITING = threading.Lock()


class FilesMissing(Failure):
    """A run's files are not all present: kind `files`, with the files, the bytes left to fetch and
    a checkpoint that is downloaded."""

    kind = "files"

    def __init__(
        self,
        message: str,
        reason: str,
        next: str | None,
        files: list[dict[str, Any]],
        bytes_left: int,
        present: str | None,
    ):
        super().__init__(message, reason=reason, next=next)
        self.files = files
        self.bytes_left = bytes_left
        self.present = present

    def to_json(self, **extra: Any) -> dict[str, Any]:
        row = {"files": self.files, "bytes_left": self.bytes_left}
        if self.present is not None:
            row["present_checkpoint"] = self.present
        return super().to_json(**row, **extra)


def state_of(found: Presence, downloading: bool) -> str:
    """A file's state, as a run's failure and models.list both name it: present, not_downloaded,
    downloading, incomplete, changed, newer (a newer app wrote the store or its record) or
    unreadable (the store's format file)."""
    if found.status == "missing":
        return "not_downloaded"
    if found.status == "partial":
        return "downloading" if downloading else "incomplete"
    return found.status  # present, changed, newer, unreadable


def _reason(state: str) -> str:
    """The `files` reason for a state: a file a newer app recorded, or in a store this one cannot
    read, is not one this run can trust, as a changed one is not."""
    return "changed" if state in ("newer", "unreadable") else state


def _mb(size: int) -> str:
    return f"{size / 1e6:.1f} MB" if size < 10**9 else f"{size / 1e9:.2f} GB"


def checkpoints_for(store: Store | None, manifest: Manifest) -> Checkpoints | None:
    """Which of a node's checkpoints have every file present, and what each other one would take to
    download; None for a node without checkpoints."""
    if manifest.files_by is None:
        return None
    present: set[str] = set()
    to_fetch: dict[str, int] = {}
    state = store.state() if store is not None else None
    for choice in manifest.params[manifest.files_by].choices:
        left = 0
        for spec in manifest.files_for(choice):
            found = (
                store.presence(spec.sha256, spec.size, state) if store is not None else Presence("missing", 0)
            )
            if found.status != "present":
                left += spec.size - (found.have if found.status == "partial" else 0)
        if left == 0:
            present.add(choice)
        else:
            to_fetch[choice] = left
    return Checkpoints(manifest.files_by, frozenset(present), to_fetch)


def check_files(store: Store | None, manifest: Manifest, values: Mapping[str, Any]) -> dict[str, str]:
    """Each file a run at `values` reads, by name, at its path in the store; FilesMissing unless
    every one is present. Costs a stat per file."""
    if not manifest.files:
        return {}
    checkpoint = str(values[manifest.files_by]) if manifest.files_by else None
    wanted = manifest.files_for(checkpoint)
    paths: dict[str, str] = {}
    missing: list[tuple[Any, Presence]] = []
    state = store.state() if store is not None else None
    for spec in wanted:
        found = store.presence(spec.sha256, spec.size, state) if store is not None else Presence("missing", 0)
        if found.status == "present" and store is not None:
            paths[spec.name] = str(store.blob(spec.sha256))
        else:
            missing.append((spec, found))
    if not missing:
        return paths
    downloading = store is not None and not is_free(lock_file(store.layout.locks, "models"))
    rows: list[dict[str, Any]] = []
    for spec, found in missing:
        have = found.have if found.status == "partial" else 0
        rows.append(
            {
                "name": spec.name,
                "sha256": spec.sha256,
                "size": spec.size,
                "have": have,
                "state": state_of(found, downloading),
                **({"why": found.why} if found.why else {}),
            }
        )
    reason = next(r for r in ORDER if any(_reason(row["state"]) == r for row in rows))
    left = sum(row["size"] - row["have"] for row in rows)
    present = None
    if manifest.files_by is not None:
        found_checkpoints = checkpoints_for(store, manifest)
        others = sorted((found_checkpoints.present if found_checkpoints else set()) - {checkpoint})
        present = others[0] if others else None
    described = "; ".join(
        f"{row['name']} ({row['state'].replace('_', ' ')}, {_mb(row['size'] - row['have'])} to fetch"
        + (f": {row['why']}" if row.get("why") else "")
        + ")"
        for row in rows
    )
    at = f" at {manifest.files_by} {checkpoint}" if checkpoint is not None else ""
    message = f"{manifest.id}{at} reads files that are not ready: {described}."
    if present is not None:
        message += f" Its {manifest.files_by} {present} is downloaded."
    fetch = sum(found.to_fetch(spec.size) for spec, found in missing)
    if store is not None and fetch and reason != "downloading" and state not in ("newer", "unreadable"):
        message += _space(store, fetch)
    command = f"npm run models:download -- {manifest.id}"
    if checkpoint is not None and checkpoint != manifest.default_checkpoint:
        command += f" --checkpoint {checkpoint}"
    nexts = {
        "downloading": "Wait for the download to finish, then run again.",
        "changed": f"Download again ({command}); it checks the file and fetches it again if it must.",
    }
    if state in ("newer", "unreadable"):
        nexts["changed"] = "Use the newer version of the app, or another data root."
    raise FilesMissing(message, reason, nexts.get(reason, command), rows, left, present)


def _space(store: Store, left: int) -> str:
    """Whether the bytes a download of what a run lacks would write fit on the store's drive, as
    the free-space check before a download says it (spec 025), so the failure that offers the
    download says so first; nothing when the drive cannot be read."""
    try:
        free = store.free_bytes()
    except OSError:
        return ""
    short = space_short(store.layout.models, left, free)
    return f" {short}" if short is not None else f" The drive has room for it ({size_text(free)} free)."


def views_of(manifests: list[Manifest]) -> list[str]:
    """The views these nodes' repository folders are read through (spec 027), as a run lists them:
    each runtime's view of each repository, at its commit."""
    return sorted(
        {
            view_id(str(manifest.run.runtime), spec.repo, spec.revision)
            for manifest in manifests
            for spec in manifest.files
            if spec.folder is not None and spec.repo is not None and spec.revision is not None
        }
    )


@contextlib.contextmanager
def reading(folder: Path | None, shas: list[str], views: list[str] | None = None) -> Iterator[None]:
    """List the files a run is reading in this process's own folder for as long as the block runs,
    beside those of the process's other runs: the list goes only when the last of them ends. `views`:
    the views it reads its repository folders through (views_of), listed beside them, so a view
    is not moved to another commit under it."""
    read = set(shas) | {_VIEW + view for view in views or ()}
    if folder is None or not read:
        yield
        return
    path = folder / READING
    with _LISTING:
        _LISTED.setdefault(path, Counter()).update(read)
    try:
        _write_listed(path)
    except BaseException:  # a run that cannot list what it reads does not start, nor stays listed
        _unlisted(path, read)
        raise
    try:
        yield
    finally:
        _unlisted(path, read)


def _unlisted(path: Path, read: set[str]) -> None:
    """One run's files taken off the process's list: the list written again, or emptied with the
    last run. A list that cannot be written again is logged, never the run's failure."""
    with _LISTING:
        listed = _LISTED.get(path, Counter())
        listed.subtract(read)
        for sha in [sha for sha, runs in listed.items() if runs <= 0]:
            del listed[sha]
        if not listed:
            _LISTED.pop(path, None)
    try:
        _write_listed(path)
    except OSError as exc:
        LOGGER.warning("could not write the list of files this process reads, %s: %s", path, exc)


def _write_listed(path: Path) -> None:
    """Write what this process's runs read now, one writer at a time and outside `_LISTING`, so a
    write that waits for a held file (write_json retries for MOVE_WAIT_S on Windows) never holds up
    another run's count. Each writer reads the count as it writes, so the last write is the newest.
    With nothing read, the list goes; a list that will not go (a reader holds it on Windows) is
    written empty instead, so it never names a file after every run has ended."""
    with _WRITING:
        with _LISTING:
            read = sorted(_LISTED.get(path, ()))
        shas = [r for r in read if not r.startswith(_VIEW)]
        views = [r.removeprefix(_VIEW) for r in read if r.startswith(_VIEW)]
        if read:
            # `views` is new with spec 027; an older engine reads the files and leaves it, so the
            # list keeps its format.
            write_json(
                path, {"format": READING_FORMAT, "sha256": shas, **({"views": views} if views else {})}
            )
            return
        try:
            path.unlink(missing_ok=True)
        except OSError:
            write_json(path, {"format": READING_FORMAT, "sha256": []})


def in_use(layout: Layout) -> set[str]:
    """The sha256 of every file a run in any live process on this root is reading: the lists in
    `cache/tmp/<n>/` whose process still holds its folder's lock, this process's own included."""
    return _listed(layout, "sha256")


def views_in_use(layout: Layout) -> set[str]:
    """Every view a run in any live process on this root reads its repository folders through, as
    `in_use` reads the files (spec 027)."""
    return _listed(layout, "views")


def _listed(layout: Layout, key: str) -> set[str]:
    found: set[str] = set()
    try:
        folders = [p for p in layout.tmp.iterdir() if p.is_dir() and p.name.isdigit()]
    except FileNotFoundError:
        return found
    for folder in folders:
        listed = folder / READING
        if not listed.is_file() or is_free(lock_file(layout.locks, f"tmp-{folder.name}")):
            continue  # nothing read, or a process that ended: its list says nothing now
        try:
            data = json.loads(listed.read_text(encoding="utf-8"))
        except OSError, ValueError:
            continue  # being written or removed this moment
        values = data.get(key) if isinstance(data, dict) else None
        if isinstance(values, list):
            found.update(str(s) for s in values)
    return found
