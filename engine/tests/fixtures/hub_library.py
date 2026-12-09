"""A tiny hub-layout library (spec 027, AC7): what a library such as huggingface_hub does with its
cache, in a few lines and with no dependency, so a test can run it in a real runtime child.

Online, it asks the hub first, which in a run is a connection the child's guard refuses. Offline
(HF_HUB_OFFLINE), it reads `refs/<revision>` under `HF_HUB_CACHE`'s `models--<owner>--<name>` and
loads from `snapshots/<commit>`, as the real library does. A test copies it into a node's folder,
where the node imports it as a helper."""

import json
import os
import re
import socket
from pathlib import Path

HUB = ("203.0.113.9", 443)  # a documentation address: never a real host
COMMIT = re.compile(r"[0-9a-f]{40}")


def offline() -> bool:
    return os.environ.get("HF_HUB_OFFLINE", "").upper() in ("1", "ON", "YES", "TRUE")


def snapshot_download(repo_id: str, revision: str = "main") -> Path:
    """The snapshot folder of `repo_id` at `revision` (a branch or a commit), from the cache."""
    if not offline():
        socket.create_connection(HUB, timeout=2).close()  # online, the hub is asked first
    folder = Path(os.environ["HF_HUB_CACHE"]) / ("models--" + repo_id.replace("/", "--"))
    if COMMIT.fullmatch(revision):
        commit = revision
    else:
        commit = (folder / "refs" / revision).read_text(encoding="utf-8")
    snapshot = folder / "snapshots" / commit
    if not snapshot.is_dir():
        raise FileNotFoundError(f"{repo_id} has no snapshot {commit} in the cache")
    return snapshot


def from_pretrained(repo_id: str, revision: str = "main") -> dict:
    """The model's config, and the weights it names, read from the snapshot."""
    snapshot = snapshot_download(repo_id, revision)
    config = json.loads((snapshot / "config.json").read_text(encoding="utf-8"))
    return {
        "snapshot": str(snapshot),
        "config": config,
        "weights": (snapshot / config["weights"]).read_bytes(),
    }
