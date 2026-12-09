"""Spec 003: the files a node reads, declared in its manifest (AC1). A manifest that breaks any rule
of requirement 1 is refused with every problem named at once.

Spec 027: a repository folder's files, laid out in a runtime's view in the Hugging Face layout, by
hard links, or copies where links are refused (AC1, AC2); and a view removed with its files and
nothing else (AC5)."""

from __future__ import annotations

import copy
import errno
import json
import os
import stat
from pathlib import Path
from typing import Any

import pytest
from conftest import MakeNode
from fixtures import fit_node
from fixtures.store import commit_of, hub_folder, put, sha

from oneframe.manifest import Manifest, ManifestError, parse
from oneframe.models import store as store_module
from oneframe.models.catalog import remove_node
from oneframe.models.schema import FileSpec, unsafe_path
from oneframe.models.store import Snapshot, Store
from oneframe.registry import discover

COMMIT = "0123456789abcdef0123456789abcdef01234567"
SHA = "ab" * 32


def _file(name: str, **fields: Any) -> dict[str, Any]:
    row: dict[str, Any] = {"name": name, "hf": "Ruicheng/moge-3-vitl", "revision": COMMIT, "path": "model.pt"}
    row.update(size=1000, sha256=SHA, format="pickle")
    row.update(fields)
    return {k: v for k, v in row.items() if v is not None}


def _node(tmp_path: Path, **fields: Any) -> dict[str, Any]:
    (tmp_path / "node.py").write_text("def run(ctx):\n    pass\n", encoding="utf-8")
    data: dict[str, Any] = {
        "id": "test.files",
        "version": "1",
        "title": "Reads files",
        "category": "evaluate",
        "outputs": {"depth": "Depth[kind=metric,measure=z]"},
        "params": {
            "checkpoint": {"type": "choice", "choices": ["vitl", "vitg"], "default": "vitl"},
            "chunk": {"type": "choice", "choices": ["small", "big"], "default": "small", "affects": "speed"},
        },
        "run": {"where": "runtime", "runtime": "torch", "entry": "node.py:run"},
    }
    data.update(fields)
    return data


def _problems(tmp_path: Path, data: dict[str, Any]) -> list[str]:
    with pytest.raises(ManifestError) as caught:
        parse(data, tmp_path)
    return caught.value.problems


def test_a_pinned_manifest_gives_each_file_its_source_and_checkpoints(tmp_path: Path) -> None:
    url = "https://ml-site.cdn-apple.com/models/depth-pro/depth_pro.pt"
    data = _node(
        tmp_path,
        files_by="checkpoint",
        files=[
            _file("config", path="sub dir/config.json", format="other"),
            _file("vitl", checkpoints=["vitl"]),
            _file(
                "vitg", hf="Ruicheng/moge-3-vitg", checkpoints=["vitg"], gated="https://huggingface.co/x/y"
            ),
            _file("apple", hf=None, revision=None, path=None, url=url),
        ],
    )
    manifest = parse(data, tmp_path)
    assert manifest.files_by == "checkpoint" and manifest.default_checkpoint == "vitl"
    assert [f.name for f in manifest.files_for("vitl")] == ["config", "vitl", "apple"]
    assert [f.name for f in manifest.files_for("vitg")] == ["config", "vitg", "apple"]
    config, _vitl, vitg, apple = manifest.files
    endpoint = "https://hub.example"
    assert (
        config.source(endpoint) == f"{endpoint}/Ruicheng/moge-3-vitl/resolve/{COMMIT}/sub%20dir/config.json"
    )
    assert (vitg.gated, apple.source(endpoint), apple.repo) == ("https://huggingface.co/x/y", url, None)


def test_every_broken_rule_is_named_at_once(tmp_path: Path) -> None:
    data = _node(
        tmp_path,
        files_by="chunk",  # affects speed only, so every checkpoint would share one cache key
        files=[
            _file("branch", revision="main"),
            _file("size", size=-1),
            _file("sha", sha256="ABC"),
            _file("plain", hf=None, revision=None, path=None, url="http://example.com/model.pt"),
            _file("absolute", path="/etc/model.pt"),
            _file("parent", path="weights/../../model.pt"),
            _file("device", path="weights/con.pt"),
            _file("dot", path="weights./model.pt"),
            _file("space", path="model.pt "),
            _file("colon", path="weights:model.pt"),
            _file("upper", path="Model.pt"),
            _file("checkpoint", checkpoints=["huge"]),
            _file("twice", path="a.pt"),
            _file("twice", path="b.pt"),
            _file("format", format="pt"),
        ],
    )
    problems = _problems(tmp_path, data)
    expected = [
        "files_by 'chunk' must affect output",
        "files.branch.revision should be a full commit hash, not a branch or a tag",
        "files.size.size should be the file's size in bytes",
        "files.sha.sha256 should be 64 lower-case hex digits",
        "files.plain.url should be an https URL",
        "files.absolute.path '/etc/model.pt' is absolute",
        "files.parent.path 'weights/../../model.pt' steps out of its folder",
        "files.device.path 'weights/con.pt' has 'con.pt', a name Windows keeps for a device",
        "files.dot.path 'weights./model.pt' has 'weights.', which ends with a dot or a space",
        "files.space.path 'model.pt ' has 'model.pt ', which ends with a dot or a space",
        "files.colon.path 'weights:model.pt' holds a ':'",
        "files.upper: 'Model.pt' and 'model.pt' in Ruicheng/moge-3-vitl differ only in case",
        "files.checkpoint.checkpoints: 'huge' is not a choice of chunk",
        "files: two files are named 'twice'",
        "files.format.format should be one of safetensors, pickle, other",
    ]
    for needle in expected:
        assert any(needle in p for p in problems), (needle, problems)
    assert len(problems) == len(expected)


def test_checkpoints_need_files_by_and_files_need_a_runtime(tmp_path: Path) -> None:
    problems = _problems(
        tmp_path,
        _node(
            tmp_path,
            files=[_file("vitl", checkpoints=["vitl"])],
            run={"where": "engine", "entry": "node.py:run"},
        ),
    )
    assert problems == [
        "files: a node that runs in the engine cannot read files; run it in a runtime",
        "files.vitl.checkpoints needs files_by, the choice param they are values of",
    ]


def test_files_by_names_a_choice_with_a_default_and_never_precision(tmp_path: Path) -> None:
    for files_by, needle in [
        ("precision", "files_by cannot be precision"),
        ("missing", "files_by 'missing' should name one of the node's choice params"),
        ("nodefault", "files_by 'nodefault' needs a default"),
    ]:
        data = _node(tmp_path, files_by=files_by, files=[_file("w")])
        data["params"]["nodefault"] = {"type": "choice", "choices": ["a", "b"]}
        assert any(needle in p for p in _problems(tmp_path, data)), files_by


def test_the_memory_models_checkpoint_param_is_the_files_one_and_affects_output(tmp_path: Path) -> None:
    model = copy.deepcopy(fit_node.TEST_MODEL)
    model["weights_by"] = "chunk"
    model["weights"] = {
        "small": {"fp32": 1000, "fp16": 500, "bf16": 500},
        "big": {"fp32": 3000, "fp16": 1500, "bf16": 1500},
        "source": fit_node.SOURCE,
    }
    model["changes"] = model["upgrades"] = []
    params = {**fit_node.PARAMS, **_node(tmp_path)["params"]}
    data = _node(tmp_path, params=params, memory=model, devices=["cuda", "cpu"], files=[_file("w")])
    problems = _problems(tmp_path, data)
    assert problems == [
        "memory.weights_by 'chunk' must affect output: each checkpoint gives other results, so it is part "
        "of the cache key"
    ]
    data["files_by"] = "checkpoint"
    problems = _problems(tmp_path, data)
    assert problems[0] == "files_by 'checkpoint' and memory.weights_by 'chunk' should name the same param"


@pytest.mark.parametrize(
    ("path", "why"),
    [
        ("model.pt", None),
        ("sub/dir/model.safetensors", None),
        ("", "is empty"),
        ("a//b", "has an empty step"),
        ("a\\b", "uses a backslash; paths in a repository use /"),
        ("C:/model.pt", "is absolute"),
        ("NUL", "has 'NUL', a name Windows keeps for a device"),
        ("lpt¹.txt", "has 'lpt¹.txt', a name Windows keeps for a device"),
        ("a?b", "has 'a?b', with a character Windows refuses"),
    ],
)
def test_unsafe_paths(path: str, why: str | None) -> None:
    assert unsafe_path(path) == why


# -- spec 027: the view of repository folders ------------------------------------------------------

REPO = "Org/Tiny-Model"
TINY = {  # three files in two subfolders
    "config.json": b'{"layers": 2}\n',
    "weights/model.safetensors": b"tiny weights " * 300,
    "weights/heads/head.bin": b"a head " * 200,
}


def _folder_specs(tmp_path: Path, rows: list[dict[str, Any]], **fields: Any) -> tuple[FileSpec, ...]:
    folder = tmp_path / "node"
    folder.mkdir(exist_ok=True)
    return parse(_node(folder, files=rows, **fields), folder).files


def _entries(snapshot: Path) -> list[str]:
    return sorted(p.relative_to(snapshot).as_posix() for p in snapshot.rglob("*") if p.is_file())


def _read_only(path: Path) -> bool:
    return not path.stat().st_mode & stat.S_IWRITE


@pytest.mark.parametrize(
    "code",
    [[{}], [["config.json"]], ["missing.py"], "config.json"],
    ids=["an object", "a list", "a path not in the folder", "not a list"],
)
def test_a_folders_code_list_that_is_not_its_files_is_a_problem(tmp_path: Path, code: Any) -> None:
    """A folder row's `code` names its files by path; anything else, an object or a list among them
    included, is a problem named in the manifest, never a crash of the registry."""
    row = hub_folder("tiny", REPO, commit_of("code"), TINY)
    row["code"] = code
    folder = tmp_path / "node"
    folder.mkdir()
    problems = _problems(folder, _node(folder, files=[row]))
    assert problems == ["files.tiny.code should list the folder's code files (npm run models:pin)"], problems


def test_a_view_has_the_hub_layout(tmp_path: Path) -> None:
    """AC1: a runtime's view lays a folder's files out as `snapshots/<commit>/<paths>`, with
    `refs/main` holding the commit, as the hub's own cache does."""
    commit = commit_of("tiny", "1")
    specs = _folder_specs(tmp_path, [hub_folder("tiny", REPO, commit, TINY)])
    data = tmp_path / "data"
    put(data, *TINY.values())
    found = Store(data).lay_out("tiny_rt", specs, set)
    base = data / "models" / "views" / "tiny_rt" / "models--Org--Tiny-Model"
    snapshot = base / "snapshots" / commit
    assert found == {"tiny": Snapshot(snapshot, commit)}
    assert (base / "refs" / "main").read_text(encoding="utf-8") == commit  # as the hub writes it
    assert _entries(snapshot) == sorted(TINY)
    for path, content in TINY.items():
        assert (snapshot / path).read_bytes() == content
    assert sorted(p.name for p in base.iterdir()) == ["refs", "snapshots"]
    assert [p.name for p in (base / "snapshots").iterdir()] == [commit]


def test_a_view_costs_no_second_copy_where_links_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC2: each file of the view is a hard link of the store's own (one file, two names: the same
    device and inode), and where the drive refuses links (FAT32, exFAT), a read-only copy."""
    commit = commit_of("tiny", "2")
    specs = _folder_specs(tmp_path, [hub_folder("tiny", REPO, commit, TINY)])
    data = tmp_path / "data"
    put(data, *TINY.values())
    store = Store(data)
    snapshot = store.lay_out("linked", specs, set)["tiny"].path
    for spec in specs:
        entry, blob = snapshot / str(spec.path), store.blob(spec.sha256)
        one, two = entry.stat(), blob.stat()
        assert (one.st_dev, one.st_ino) == (two.st_dev, two.st_ino), spec.path
        assert two.st_nlink == 2 and _read_only(entry)
    # Laid out again, nothing changes: each link is already the store's file.
    assert store.lay_out("linked", specs, set)["tiny"].path == snapshot
    assert all(store.blob(s.sha256).stat().st_nlink == 2 for s in specs)

    def refused(source: Path, target: Path) -> None:
        raise OSError(errno.EXDEV, "the drive cannot link these", str(target))

    monkeypatch.setattr(store_module, "hard_link", refused)
    copied = store.lay_out("copied", specs, set)["tiny"].path
    for spec in specs:
        entry, blob = copied / str(spec.path), store.blob(spec.sha256)
        assert not entry.samefile(blob), spec.path
        assert entry.read_bytes() == blob.read_bytes() and _read_only(entry)
        assert blob.stat().st_nlink == 2, "the copy made no link"
    assert _entries(copied) == sorted(TINY)
    assert (copied.parent.parent / "refs" / "main").read_text(encoding="utf-8") == commit


def _checkpointed(make_node: MakeNode, node_id: str, rows: list[dict[str, Any]]) -> None:
    make_node(
        {
            "id": node_id,
            "version": "1",
            "title": "Reads repository folders",
            "category": "evaluate",
            "outputs": {"text": "Text"},
            "params": {"checkpoint": {"type": "choice", "choices": ["small", "large"], "default": "small"}},
            "run": {"where": "runtime", "runtime": "tiny", "entry": "node.py:run"},
            "files_by": "checkpoint",
            "files": rows,
        }
    )


def test_removing_a_checkpoint_removes_its_view_only(
    tmp_path: Path, make_node: MakeNode, node_root: Path
) -> None:
    """AC5: removing a checkpoint deletes its files and its view's links and folders; the other
    checkpoint's view, another node's view of a file both pin, and the person's own files stay."""
    small = {"config.json": b'{"size": "small"}', "weights/model.bin": b"small " * 500}
    large = {"config.json": b'{"size": "large"}', "weights/model.bin": b"large " * 900}
    shared = {"tokenizer/vocab.txt": b"a b c\n"}  # in both checkpoints' repositories
    c_small, c_large = commit_of("small"), commit_of("large")
    _checkpointed(
        make_node,
        "test.folders",
        [
            hub_folder("small", "Org/Small", c_small, {**small, **shared}, checkpoints=["small"]),
            hub_folder("large", "Org/Large", c_large, {**large, **shared}, checkpoints=["large"]),
        ],
    )
    data = tmp_path / "data"
    put(data, *small.values(), *large.values(), *shared.values())
    registry = discover([node_root])
    manifest: Manifest = registry.get("test.folders")
    store = Store(data)
    store.lay_out("tiny", manifest.files, set)
    other = store.lay_out("other_rt", manifest.files_for("small"), set)["small"].path  # a second runtime's
    views = data / "models" / "views"
    mine = {data / "graphs" / "mine.json": b'{"version": 1}', data / "inputs" / "photo.png": b"\x89PNG"}
    for path, content in mine.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    done = remove_node(store, registry, [node_root], manifest, "small", None)
    assert sorted(r["name"] for r in done["removed"]) == ["small/config.json", "small/weights/model.bin"]
    assert [k["name"] for k in done["kept"]] == ["small/tokenizer/vocab.txt"]  # the large one pins it too
    # Its view is gone, in every runtime: links, snapshot, refs and the repository's folder.
    assert not (views / "tiny" / "models--Org--Small").exists()
    assert _entries(other) == [], "a file kept for another checkpoint is not this view's to keep"
    assert not (views / "other_rt").exists(), "a runtime's view with nothing left goes too"
    # The other checkpoint's view is whole, still the store's own files, which stay read-only.
    snapshot = views / "tiny" / "models--Org--Large" / "snapshots" / c_large
    assert _entries(snapshot) == sorted({**large, **shared})
    assert (snapshot.parent.parent / "refs" / "main").read_text(encoding="utf-8") == c_large
    for path, content in {**large, **shared}.items():
        blob = store.blob(sha(content))
        assert (snapshot / path).samefile(blob) and _read_only(blob), path
    for content in small.values():
        assert not store.blob(sha(content)).exists()
    # The person's own files, untouched.
    assert {path: path.read_bytes() for path in mine} == mine
    assert json.loads((data / "graphs" / "mine.json").read_text(encoding="utf-8")) == {"version": 1}


def test_removing_one_checkpoint_keeps_a_folder_another_reads(
    tmp_path: Path, make_node: MakeNode, node_root: Path
) -> None:
    """A folder both checkpoints read stays whole in the view when one of them is removed; and a
    view a run lists as read is left whole by a remove, which checks it under the views lock."""
    both = {"config.json": b'{"shared": true}', "weights/model.bin": b"shared " * 300}
    small = {"weights/model.bin": b"small only " * 200}
    c_both, c_small = commit_of("both"), commit_of("small only")
    _checkpointed(
        make_node,
        "test.folders",
        [
            hub_folder("both", "Org/Both", c_both, both, checkpoints=["small", "large"]),
            hub_folder("small", "Org/Small", c_small, small, checkpoints=["small"]),
        ],
    )
    data = tmp_path / "data"
    put(data, *both.values(), *small.values())
    registry = discover([node_root])
    manifest: Manifest = registry.get("test.folders")
    store = Store(data)
    snapshot = store.lay_out("tiny", manifest.files, set)["both"].path
    done = remove_node(store, registry, [node_root], manifest, "small", None)
    assert done["failed"] == [], done["failed"]
    assert sorted(k["name"] for k in done["kept"]) == ["both/config.json", "both/weights/model.bin"]
    assert _entries(snapshot) == sorted(both), "the large checkpoint still reads it"
    assert not (data / "models" / "views" / "tiny" / "models--Org--Small").exists()

    # A run lists the view as read: a remove leaves it whole; once it is not, the paths go.
    read = {store_module.view_id("tiny", "Org/Both", c_both)}
    store.unview("Org/Both", c_both, sorted(both), lambda: read)
    assert _entries(snapshot) == sorted(both)
    store.unview("Org/Both", c_both, sorted(both), set)
    assert not snapshot.exists()


def test_removing_a_node_takes_its_runtimes_view_of_a_folder_another_runtime_reads(
    tmp_path: Path, make_node: MakeNode, node_root: Path
) -> None:
    """Views are per runtime: removing a node whose folder a node in another runtime also reads keeps
    the files (that node pins them) and that runtime's view, and takes the removed node's own."""
    files = {"config.json": b'{"layers": 2}', "weights/model.bin": b"shared " * 300}
    commit = commit_of("two runtimes")
    for node_id, runtime in (("test.one", "rt_one"), ("test.two", "rt_two")):
        make_node(
            {
                "id": node_id,
                "version": "1",
                "title": "Reads a repository folder",
                "category": "evaluate",
                "outputs": {"text": "Text"},
                "run": {"where": "runtime", "runtime": runtime, "entry": "node.py:run"},
                "files": [hub_folder("tiny", REPO, commit, files)],
            }
        )
    data = tmp_path / "data"
    put(data, *files.values())
    registry = discover([node_root])
    store = Store(data)
    one = store.lay_out("rt_one", registry.get("test.one").files, set)["tiny"].path
    two = store.lay_out("rt_two", registry.get("test.two").files, set)["tiny"].path
    done = remove_node(store, registry, [node_root], registry.get("test.one"), None, None)
    assert done["failed"] == [] and done["removed"] == [], done
    assert sorted(k["name"] for k in done["kept"]) == ["tiny/config.json", "tiny/weights/model.bin"]
    assert not one.exists() and not (data / "models" / "views" / "rt_one").exists()
    assert _entries(two) == sorted(files), "the other runtime's node still reads its view"


def test_a_view_entry_the_system_will_not_delete_is_refused_and_the_file_stays_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Removing a stored file whose view entry another program holds is refused `os_refused`,
    keeping the file and its record; the read-only mark the delete cleared on the shared file is
    set again, even though the delete failed."""
    commit = commit_of("held")
    specs = _folder_specs(tmp_path, [hub_folder("tiny", REPO, commit, TINY)])
    data = tmp_path / "data"
    put(data, *TINY.values())
    store = Store(data)
    store.lay_out("tiny_rt", specs, set)
    views = data / "models" / "views"
    unlink = Path.unlink

    def held(self: Path, missing_ok: bool = False) -> None:
        if views in self.parents:
            raise PermissionError(errno.EACCES, "held by another program", str(self))
        unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", held)
    target = sha(TINY["config.json"])
    with pytest.raises(store_module.StoreRefused) as refused:
        store.drop(target)
    assert refused.value.reason == "os_refused", refused.value.to_json()
    blob = store.blob(target)
    assert blob.is_file() and _read_only(blob), "the stored file stays read-only"
    assert store.record_path(target).is_file()


def test_removing_a_file_leaves_a_copy_of_another_of_its_size_and_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where views are copies, two stored files of one size can share a modification time (FAT32
    keeps it to 2 s): removing one deletes its own copies and never the other's."""
    files = {"a.bin": b"A" * 4096, "b.bin": b"B" * 4096}
    commit = commit_of("same size")
    specs = _folder_specs(tmp_path, [hub_folder("tiny", REPO, commit, files)])
    data = tmp_path / "data"
    put(data, *files.values())

    def refused(source: Path, target: Path) -> None:
        raise OSError(errno.EXDEV, "the drive cannot link these", str(target))

    monkeypatch.setattr(store_module, "hard_link", refused)
    store = Store(data)
    snapshot = store.lay_out("copied", specs, set)["tiny"].path
    a, b = store.blob(sha(files["a.bin"])), store.blob(sha(files["b.bin"]))
    copy_of_b = snapshot / "b.bin"
    copy_of_b.chmod(stat.S_IREAD | stat.S_IWRITE)
    os.utime(copy_of_b, ns=(a.stat().st_atime_ns, a.stat().st_mtime_ns))  # A's time, as FAT32 may give
    copy_of_b.chmod(stat.S_IREAD)
    store.drop(sha(files["a.bin"]))
    assert not a.exists() and not (snapshot / "a.bin").exists()
    assert copy_of_b.read_bytes() == files["b.bin"] and b.is_file()


def test_dropping_a_stored_file_that_changed_takes_its_copies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where views are copies, a stored file that changed on disk (what verify drops) has a new
    size or time, not its copies': dropping it still takes them, known by their bytes."""
    files = {"a.bin": b"A" * 4096, "b.bin": b"B" * 4096}
    commit = commit_of("changed")
    specs = _folder_specs(tmp_path, [hub_folder("tiny", REPO, commit, files)])
    data = tmp_path / "data"
    put(data, *files.values())

    def refused(source: Path, target: Path) -> None:
        raise OSError(errno.EXDEV, "the drive cannot link these", str(target))

    monkeypatch.setattr(store_module, "hard_link", refused)
    store = Store(data)
    snapshot = store.lay_out("copied", specs, set)["tiny"].path
    for name, changed in (("a.bin", b"changed" * 100), ("b.bin", b"C" * 4096)):  # a new size; one size
        blob = store.blob(sha(files[name]))
        blob.chmod(stat.S_IREAD | stat.S_IWRITE)
        blob.write_bytes(changed)
        os.utime(blob, ns=(blob.stat().st_atime_ns, blob.stat().st_mtime_ns + 5 * 10**9))
        blob.chmod(stat.S_IREAD)
        store.drop(sha(files[name]))
        assert not blob.exists() and not (snapshot / name).exists(), name
    assert not (data / "models" / "views" / "copied").exists()
