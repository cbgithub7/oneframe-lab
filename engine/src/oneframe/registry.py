"""Every node the engine can run, found by looking in folders, never by a list in code.

A broken manifest does not hide the others: it is kept as a problem the app can show next to the
node catalogue, so a person adding a node sees what is wrong with it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from oneframe import BUILTIN_NODES_DIR, reading
from oneframe.manifest import Manifest, load


@dataclass
class Registry:
    nodes: dict[str, Manifest] = field(default_factory=dict)
    problems: dict[str, list[str]] = field(default_factory=dict)

    def get(self, node_id: str) -> Manifest:
        try:
            return self.nodes[node_id]
        except KeyError:
            raise KeyError(f"No node called {node_id!r} is installed.") from None

    def converters(self) -> list[Manifest]:
        """Nodes the graph may insert on its own between two ports that differ only in facets: a
        convert node with exactly one input and one output, and no parameter without a default."""
        out = []
        for m in self.nodes.values():
            if m.category != "convert" or len(m.inputs) != 1 or len(m.outputs) != 1:
                continue
            if any(p.default is None for p in m.params.values()):
                continue
            out.append(m)
        return sorted(out, key=lambda m: m.id)


def discover(roots: Iterable[Path] | None = None) -> Registry:
    """Every node under the roots (default: the repo's nodes/), found by looking."""
    roots = roots if roots is not None else [BUILTIN_NODES_DIR]
    nodes, problems = reading.discover(roots, "node.json", load)
    for node_id, why in _commits_apart(nodes).items():
        manifest = nodes.pop(node_id)
        problems.setdefault(str(manifest.folder / "node.json"), []).extend(why)
    return Registry(nodes, problems)


def _commits_apart(nodes: dict[str, Manifest]) -> dict[str, list[str]]:
    """The per-runtime commit rule (spec 027): a runtime's view of the store holds one commit of a
    repository, which its `refs/main` names, so every node in one runtime that reads a folder of a
    repository pins it at one commit. Each node that breaks it, with why, naming the others."""
    pinned: dict[tuple[str, str], dict[str, set[str]]] = {}  # (runtime, repo) -> commit -> nodes
    for manifest in nodes.values():
        for spec in manifest.files:
            if spec.folder is not None and spec.repo is not None and spec.revision is not None:
                key = (str(manifest.run.runtime), spec.repo.lower())
                pinned.setdefault(key, {}).setdefault(spec.revision, set()).add(manifest.id)
    found: dict[str, list[str]] = {}
    for (runtime, repo), commits in sorted(pinned.items()):
        if len(commits) < 2:
            continue
        for commit, ids in commits.items():
            others = sorted({i for c, held in commits.items() if c != commit for i in held})
            for node_id in sorted(ids):
                found.setdefault(node_id, []).append(
                    f"files: {repo} is pinned at {commit[:12]} here and at another commit by "
                    f"{', '.join(others)}, in the same runtime {runtime}; the nodes of one runtime pin "
                    "a repository's folders at one commit (npm run models:pin)"
                )
    return found
