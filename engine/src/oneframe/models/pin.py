"""Pinning a node's files (spec 003, requirement 8): `npm run models:pin -- <node>`.

A manifest is written with sources only: `hf` and `path` (with `revision` a branch, a tag or a
commit; `main` when left out), or a `url`. Pinning, for each file:

- resolves the repository's commit and canonical id, and whether it is gated, from the hub's API;
- fetches the file through the store, hashing it, unless the hub names its sha256 and the store
  already holds it, and reads its format from its content (a torch zip archive is a pickle,
  whatever its name);
- writes the commit, the canonical id, `gated`, the size, the sha256 and the format back.

Re-pinning to a new commit rewrites every entry of that source and reports each sha256 that
changed. A value that changed while its pin did not (a URL that now serves other bytes, a commit
whose file the hub describes otherwise) is reported and left as it was: the pin is the record of
what was checked, and only a person decides to trust the new bytes.

A URL is fetched again on every pin, since nothing but its bytes says whether it changed; a file at
a pinned commit is fetched only when the store does not hold it.

A repository folder (spec 027: a row with `folder` in place of `path`) is expanded from the hub's
tree API into a pin per file, each with its size, sha256, format and `gated`, and its `.py` files
are listed under `code` and in the report, so a node whose library would run them
(`trust_remote_code`) shows it. The pin never runs them. A folder it cannot lay out as files on
every system (an unsafe path, or two paths that differ only in case) is refused, naming the paths;
so is a gated repository, whose token part waits for a later spec.

Each repository's licence, as its card names it, is in the report and printed by the tool: shown,
never hidden, and never used to refuse a pin or a run.
"""

from __future__ import annotations

import json
import struct
import threading
import urllib.parse
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from oneframe.errors import Failure
from oneframe.files import write_text
from oneframe.manifest import ManifestError, load
from oneframe.models.schema import GATED_FOLDER, unsafe_path
from oneframe.models.store import Store
from oneframe.models.transport import Connector, DownloadFailed, Transfer
from oneframe.node import Emit

SAFETENSORS_HEADER_MAX = 100 * 2**20  # a header longer than this is not a safetensors file's


def sniff(path: Path) -> str:
    """A file's format, read from its content: `safetensors`, `pickle` (torch's zip archives and
    its older format included) or `other`."""
    with path.open("rb") as handle:
        head = handle.read(16)
    size = path.stat().st_size
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(path) as archive:
                if any(name.endswith("data.pkl") for name in archive.namelist()):
                    return "pickle"
        except OSError, zipfile.BadZipFile:
            return "other"
        return "other"
    if len(head) >= 2 and head[0] == 0x80 and 2 <= head[1] <= 5:
        return "pickle"
    if len(head) >= 9:
        (length,) = struct.unpack("<Q", head[:8])
        if 0 < length <= SAFETENSORS_HEADER_MAX and length + 8 <= size and head[8:9] == b"{":
            return "safetensors"
    return "other"


@dataclass
class Report:
    node: str
    path: Path
    files: list[dict[str, Any]] = field(default_factory=list)
    changed: list[dict[str, Any]] = field(default_factory=list)  # a new pin's new sha256
    drifted: list[dict[str, Any]] = field(default_factory=list)  # changed under an unchanged pin: left
    failed: list[dict[str, Any]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # the manifest's, once written
    code: list[dict[str, Any]] = field(default_factory=list)  # each repository folder's .py files
    licences: dict[str, str | None] = field(default_factory=dict)  # each repository's, as the hub names it

    def to_json(self) -> dict[str, Any]:
        return {
            "node": self.node,
            "manifest": str(self.path),
            "files": self.files,
            "changed": self.changed,
            "drifted": self.drifted,
            "failed": self.failed,
            "code": self.code,
            "licences": self.licences,
            "problems": self.problems,
        }


def licence(info: dict[str, Any]) -> str | None:
    """The licence a repository's card names, as the hub's revision API gives it (its card's
    `license`, or a `license:` tag); None when it names none. Shown, never used to refuse."""
    card = info.get("cardData")
    named = card.get("license") if isinstance(card, dict) else None
    if isinstance(named, list):
        named = ", ".join(str(n) for n in named) or None
    if isinstance(named, str) and named:
        return named
    tags = info.get("tags")
    found = (
        [t.removeprefix("license:") for t in tags if isinstance(t, str) and t.startswith("license:")]
        if isinstance(tags, list)
        else []
    )
    return ", ".join(found) or None


def find_manifest(roots: list[Path], node: str) -> Path | None:
    """`<root>/<node>/node.json`, or any node.json there whose id is `node`, read as it is: a
    manifest that is not pinned yet does not pass the check."""
    for root in roots:
        direct = root / node / "node.json"
        if direct.is_file():
            return direct
    for root in roots:
        for path in sorted(root.glob("*/node.json")):
            try:
                if json.loads(path.read_text(encoding="utf-8")).get("id") == node:
                    return path
            except OSError, ValueError, AttributeError:
                continue
    return None


def pin(
    path: Path,
    store: Store,
    endpoint: str,
    stop: threading.Event,
    say: Emit,
    transfer: dict[str, Any] | None = None,
) -> Report:
    """Pin every file of the manifest at `path`, through `store`, and write the manifest back. The
    caller holds the store's lock."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = raw.get("files") or []
    report = Report(str(raw.get("id", path.parent.name)), path)
    options = dict(transfer or {})
    connector = Connector(
        stop, options.get("policy"), **{k: v for k, v in options.items() if k in ("context", "proxy")}
    )
    endpoint = endpoint.rstrip("/")
    resolved: dict[tuple[str, str], tuple[str, str, Any]] = {}
    described: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("hf"), str):
            continue
        key = (row["hf"].lower(), str(row.get("revision") or "main"))
        if key in resolved:
            continue
        revision = urllib.parse.quote(key[1], safe="")
        info = connector.get_json(f"{endpoint}/api/models/{row['hf']}/revision/{revision}")
        resolved[key] = (str(info["id"]), str(info["sha"]), info.get("gated") or False)
        report.licences[str(info["id"])] = licence(info)
        say(
            {
                "event": "pin.resolved",
                "repo": row["hf"],
                "revision": key[1],
                "id": info["id"],
                "commit": info["sha"],
            }
        )
    for (repo_lower, revision), (canonical, commit, _gated) in resolved.items():
        paths = [
            str(r.get("path"))
            for r in rows
            if isinstance(r, dict)
            and isinstance(r.get("hf"), str)
            and "folder" not in r
            and (r["hf"].lower(), str(r.get("revision") or "main")) == (repo_lower, revision)
        ]
        entries = (
            connector.get_json(f"{endpoint}/api/models/{canonical}/paths-info/{commit}", {"paths": paths})
            if paths
            else []
        )
        # Merged: two revisions given (a commit, and a branch now at it) resolve to one commit.
        described.setdefault((canonical, commit), {}).update(
            {str(e["path"]): e for e in entries if isinstance(e, dict)}
        )

    try:
        for row in rows:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name"))
            try:
                if "folder" in row and isinstance(row.get("hf"), str):
                    report.files.extend(
                        _pin_folder(
                            row, name, endpoint, resolved, connector, store, stop, say, options, report
                        )
                    )
                    continue
                outcome = _pin_one(
                    row, name, endpoint, resolved, described, store, stop, say, options, report
                )
            except Failure as exc:  # a download refused, or the store refusing one file: the rest go on
                report.failed.append({"name": name, **exc.to_json()})
                say({"event": "pin.file_failed", "file": name, **exc.to_json()})
                continue
            report.files.append(outcome)
    finally:
        # What was pinned is written even when a Stop ends the pin: the next pin starts from it.
        write_text(path, json.dumps(raw, indent=2, ensure_ascii=False) + "\n")
    try:
        load(path)
    except ManifestError as exc:
        report.problems = exc.problems
    return report


def _pin_one(
    row: dict[str, Any],
    name: str,
    endpoint: str,
    resolved: dict[tuple[str, str], tuple[str, str, Any]],
    described: dict[tuple[str, str], dict[str, dict[str, Any]]],
    store: Store,
    stop: threading.Event,
    say: Emit,
    options: dict[str, Any],
    report: Report,
) -> dict[str, Any]:
    recorded_sha, recorded_size = row.get("sha256"), row.get("size")
    size_hint: int | None = None
    sha_hint: str | None = None
    if isinstance(row.get("hf"), str):
        given = str(row.get("revision") or "main")
        canonical, commit, gated = resolved[(row["hf"].lower(), given)]
        unchanged = given == commit and recorded_sha is not None
        entry = described[(canonical, commit)].get(str(row.get("path")))
        if entry is None:
            raise DownloadFailed(f"{canonical} has no {row.get('path')} at {commit}.", "not_found")
        size_hint = int(entry["size"])
        lfs = entry.get("lfs")
        sha_hint = str(lfs["oid"]) if isinstance(lfs, dict) and lfs.get("oid") else None
        source = f"{endpoint}/{canonical}/resolve/{commit}/{urllib.parse.quote(str(row['path']))}"
        # Known before any byte: kept even when the download is refused (a gated file, say).
        row.update(hf=canonical, gated=f"{endpoint}/{canonical}" if gated else False)
        new = {"revision": commit}
    else:
        source = str(row.get("url"))
        unchanged = recorded_sha is not None
        new = {}
    if unchanged and sha_hint is not None and sha_hint != recorded_sha:
        return _drifted(report, say, name, recorded_sha, sha_hint, recorded_size, size_hint)
    if sha_hint is not None and store.presence(sha_hint, size_hint or 0).status == "present":
        sha, size = sha_hint, int(size_hint or 0)
    else:
        sha, size = _fetch(source, sha_hint, size_hint, store, stop, say, name, options)
    if unchanged and sha != recorded_sha:
        return _drifted(report, say, name, recorded_sha, sha, recorded_size, size)
    kind = sniff(store.blob(sha))
    if recorded_sha is not None and recorded_sha != sha:
        report.changed.append({"name": name, "old": recorded_sha, "new": sha})
    row.update(new)
    row.update(size=size, sha256=sha, format=kind)
    say({"event": "pin.file", "file": name, "sha256": sha, "size": size, "format": kind})
    return {"name": name, "sha256": sha, "size": size, "format": kind, "outcome": "pinned"}


def _pin_folder(
    row: dict[str, Any],
    name: str,
    endpoint: str,
    resolved: dict[tuple[str, str], tuple[str, str, Any]],
    connector: Connector,
    store: Store,
    stop: threading.Event,
    say: Emit,
    options: dict[str, Any],
    report: Report,
) -> list[dict[str, Any]]:
    """A repository folder expanded into a pin per file (spec 027), its `.py` files listed under
    `code`. Refused whole, with nothing of it pinned, for a gated repository or one that cannot be
    laid out as files; the rows it writes once every file is pinned."""
    given = str(row.get("revision") or "main")
    canonical, commit, gated = resolved[(row["hf"].lower(), given)]
    row.update(hf=canonical, gated=f"{endpoint}/{canonical}" if gated else False)
    if gated:
        raise DownloadFailed(
            f"{canonical} is a gated repository: files.{name} {GATED_FOLDER}. Nothing of it was pinned.",
            "gated",
            0,
            "Use a repository that is not gated, or wait for the spec that brings hub tokens.",
        )
    folder = str(row.get("folder") or "")
    tree = f"{endpoint}/api/models/{canonical}/tree/{commit}"
    if folder:
        tree += "/" + urllib.parse.quote(folder)
    entries = {
        str(e["path"]): e
        for e in connector.get_json_pages(f"{tree}?recursive=true")
        if isinstance(e, dict) and e.get("type") == "file" and isinstance(e.get("path"), str)
    }
    _refuse_what_cannot_be_laid_out(canonical, name, sorted(entries))
    if not entries:
        raise DownloadFailed(f"{canonical} has no files in {folder or 'its root'} at {commit}.", "not_found")
    unchanged = given == commit and bool(row.get("files"))
    before = {
        str(e["path"]): e
        for e in row.get("files") or []
        if isinstance(e, dict) and isinstance(e.get("path"), str)
    }
    pinned: list[dict[str, Any]] = []
    outcomes: list[dict[str, Any]] = []
    for path, entry in sorted(entries.items()):
        label, old = f"{name}/{path}", before.get(path) or {}
        recorded, recorded_size = old.get("sha256"), old.get("size")
        size = int(entry["size"])
        lfs = entry.get("lfs")
        sha_hint = str(lfs["oid"]) if isinstance(lfs, dict) and lfs.get("oid") else None
        held = (
            unchanged
            and isinstance(recorded, str)
            and sha_hint in (None, recorded)
            and recorded_size == size
            and store.presence(recorded, size).status == "present"
        )
        if held:
            sha_hint = str(recorded)  # a file at an unchanged commit, already held: nothing to fetch
        if unchanged and recorded is not None and sha_hint is not None and sha_hint != recorded:
            outcomes.append(_drifted(report, say, label, recorded, sha_hint, recorded_size, size))
            pinned.append(dict(old))
            continue
        if sha_hint is not None and store.presence(sha_hint, size).status == "present":
            sha = sha_hint
        else:
            source = f"{endpoint}/{canonical}/resolve/{commit}/{urllib.parse.quote(path)}"
            sha, size = _fetch(source, sha_hint, size, store, stop, say, label, options)
        if unchanged and recorded is not None and sha != recorded:
            outcomes.append(_drifted(report, say, label, recorded, sha, recorded_size, size))
            pinned.append(dict(old))
            continue
        kind = sniff(store.blob(sha))
        if recorded is not None and recorded != sha:
            report.changed.append({"name": label, "old": recorded, "new": sha})
        pinned.append({"path": path, "size": size, "sha256": sha, "format": kind, "gated": False})
        say({"event": "pin.file", "file": label, "sha256": sha, "size": size, "format": kind})
        outcomes.append({"name": label, "sha256": sha, "size": size, "format": kind, "outcome": "pinned"})
    for path in sorted(set(before) - set(entries)):  # gone with the new commit
        old_sha = before[path].get("sha256")
        report.changed.append({"name": f"{name}/{path}", "old": old_sha, "new": None})
    code = [path for path in sorted(entries) if path.endswith(".py")]
    row.update(revision=commit, files=pinned, code=code)
    shown = report.licences.get(canonical)
    report.code.append({"name": name, "repo": canonical, "commit": commit, "files": code, "licence": shown})
    say(
        {
            "event": "pin.code",
            "file": name,
            "repo": canonical,
            "commit": commit,
            "code": code,
            "licence": shown,
        }
    )
    return outcomes


def _refuse_what_cannot_be_laid_out(repo: str, name: str, paths: list[str]) -> None:
    """A folder whose paths cannot all be files on every system (spec 027's risk): an unsafe path,
    or two that differ only in case, which Windows and macOS cannot keep apart. Names them."""
    why = [f"{path!r} {reason}" for path in paths if (reason := unsafe_path(path)) is not None]
    seen: dict[str, str] = {}
    for path in paths:
        other = seen.setdefault(path.lower(), path)
        if other != path:
            why.append(f"{other!r} and {path!r} differ only in case")
    if why:
        raise DownloadFailed(
            f"files.{name}: {repo} cannot be laid out as files on every system, so nothing of it was "
            f"pinned: {'; '.join(why)}.",
            None,
            0,
            "Name a folder of the repository that leaves these paths out.",
        )


def _drifted(
    report: Report, say: Emit, name: str, recorded: Any, found: str, recorded_size: Any, size: Any
) -> dict[str, Any]:
    row = {"name": name, "recorded": recorded, "found": found, "recorded_size": recorded_size, "size": size}
    report.drifted.append(row)
    say({"event": "pin.drifted", "file": name, **row})
    return {"name": name, "sha256": recorded, "size": recorded_size, "outcome": "left"}


def _fetch(
    source: str,
    sha_hint: str | None,
    size_hint: int | None,
    store: Store,
    stop: threading.Event,
    say: Emit,
    name: str,
    options: dict[str, Any],
) -> tuple[str, int]:
    """Download through the store: the file is placed under its sha256 (or found there already),
    and its partial, keyed by sha256 when the hub names it and by the URL when not, is gone.

    Only a partial whose sha256 is known is resumed. One keyed by its URL starts again: nothing
    could tell bytes fetched before the source changed from bytes after, and a pin of the two
    spliced together would name a file that exists nowhere."""
    if sha_hint is not None:
        partial = store.partial(sha_hint)
    else:
        partial = store.url_partial(source)
        store.drop_partial(partial)
    transfer = Transfer(
        source,
        partial,
        size_hint if sha_hint is not None else None,
        sha_hint,
        stop,
        phase=lambda phase, detail: say({"event": "pin.phase", "file": name, "phase": phase, **detail}),
        free_bytes=store.free_bytes,
        space_at=store.layout.models,
        **options,
    )
    sha, size = transfer.run()
    if store.presence(sha, size).status == "present":
        store.drop_partial(partial)
    else:
        store.place(partial, sha)
    return sha, size
