"""Spec 005, AC1: the model nodes' memory models, fitted on a range of machines.

Each model node in `nodes/` is fitted at its defaults on every machine of `fixtures/machines.py`, and
on each of them with 50 GB of system memory free, for the card its runtime's plan picks. What the
fit should do is worked out from the node's own estimates and each device's budget, never from a
card: so the test holds the rule, not the figures, which a local session fits again (spec 005).

Spec 025: the segmenter (segment.sam2) as a person meets it: its ports and its offer to download,
clicks off the photo or made on another photo refused before anything loads, no clicks giving an
empty collection, empty and tiny masks saying so, and the objects clicks make. Its runs are in this
process, with SAM 2's two modules faked, so they need neither its runtime nor its weights."""

from __future__ import annotations

import ast
import dataclasses
import json
import re
import shutil
import sys
import types
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from conftest import Events, HostRuntimes, MakeNode
from fixtures import machines
from fixtures.store import commit_of, hub_folder, put, sha, url_file
from PIL import Image

from oneframe import BUILTIN_NODES_DIR
from oneframe.cache import Cache
from oneframe.executors import EngineExecutor, Executor
from oneframe.graph import Graph, fits
from oneframe.inputs import import_file
from oneframe.layout import Layout
from oneframe.manifest import Manifest
from oneframe.memory.estimate import Device, Learned, Target, estimate
from oneframe.memory.fit import Fit, fit
from oneframe.memory.settings import Settings
from oneframe.models.catalog import listing
from oneframe.models.store import Store
from oneframe.registry import discover
from oneframe.runtimes import definition
from oneframe.runtimes.manager import Runtimes
from oneframe.runtimes.plan import plan, planned_card
from oneframe.scheduler import Scheduler, for_root

PHOTO = {"width": 1536, "height": 691}  # engine/tests/models/photo-1536.jpg
FREE = 50000  # MB of system memory free in each machine's roomy twin


def profiles() -> dict[str, dict[str, Any]]:
    found = dict(machines.MACHINES)
    for name, profile in machines.MACHINES.items():
        total = max(profile["system"]["total_mb"], FREE + 4000)
        found[f"{name}, 50 GB free"] = machines.with_system(profile, FREE, total)
    return found


def target(manifest: Manifest, profile: dict[str, Any]) -> Target:
    """The card the node's runtime is planned for, as the runtime manager gives it (device_target)."""
    runtime = definition.discover().runtimes[str(manifest.run.runtime)]
    build = runtime.build(str(plan(runtime, profile).build))
    card = planned_card(profile)
    if build is None or build.vendor != "nvidia" or card is None:
        return Target()
    return Target(card=int(card["index"]))


def defaults(manifest: Manifest) -> dict[str, Any]:
    return {name: param.default for name, param in manifest.params.items()}


def inputs(manifest: Manifest) -> dict[str, dict[str, Any] | None]:
    return {port: None if spec.optional else dict(PHOTO) for port, spec in manifest.inputs.items()}


def fitted(manifest: Manifest, profile: dict[str, Any]) -> Fit:
    return fit(
        manifest.memory,
        defaults(manifest),
        set(),
        inputs(manifest),
        profile,
        target(manifest, profile),
        Learned(),
        Settings(),
        manifest.devices,
    )


class Budgets:
    """Whether the node's estimate at some values fits each device the fit measured."""

    def __init__(self, manifest: Manifest, found: Fit):
        self.manifest = manifest
        self.rows = found.to_json()["devices"]

    def need(self, kind: str, values: dict[str, Any]) -> tuple[float, float]:
        assert self.manifest.memory is not None
        device = Device(kind, kind, None, None, None, 0)
        got = estimate(self.manifest.memory, values, inputs(self.manifest), device, Learned())
        assert got.device is not None and got.system is not None, got.why
        return got.device, got.system

    def fits(self, kind: str, **over: Any) -> bool:
        row = self.rows.get(kind)
        if row is None:
            return False
        need, system = self.need(kind, {**defaults(self.manifest), **over})
        if need > row["budget"]:
            return False
        return kind == "cpu" or system <= self.rows["cpu"]["budget"]


def offered(found: Fit) -> tuple[str, dict[str, Any]] | None:
    """The faster way the slow warning offers: its device and what it sets."""
    alternative = (found.warning or {}).get("alternative")
    return None if alternative is None else (alternative["device"], alternative["set"])


def depth_pro(found: Fit, budgets: Budgets) -> str:
    """fp32 on a card its fp32 estimate fits, else on the processor, offering fp16 on the card where
    fp16 fits; with neither, fp16 on the card where that fits; else nothing."""
    if budgets.fits("cuda"):
        assert (found.outcome, found.device, found.values["precision"]) == ("fits", "cuda", "fp32")
        assert found.warning is None and not found.reduced
        return "the card at fp32"
    if budgets.fits("cpu"):
        assert (found.outcome, found.device, found.values["precision"]) == ("fits", "cpu", "fp32")
        fp16 = budgets.fits("cuda", precision="fp16")
        assert offered(found) == (("cuda", {"precision": "fp16"}) if fp16 else None)
        return "the processor, offering fp16 on the card" if fp16 else "the processor"
    if budgets.fits("cuda", precision="fp16"):
        assert (found.outcome, found.device, found.values["precision"]) == ("fits", "cuda", "fp16")
        assert found.reduced
        return "the card at fp16"
    assert found.outcome == "memory", found.to_json()
    return "nowhere"


def moge(found: Fit, budgets: Budgets) -> str:
    """Its defaults on a card that holds them, else on the processor; its precision never changed."""
    assert found.values["precision"] == "fp32"
    if budgets.fits("cuda"):
        assert (found.outcome, found.device, found.values) == ("fits", "cuda", defaults(budgets.manifest))
        return "the card at its defaults"
    assert (found.device, found.values) != ("cuda", defaults(budgets.manifest))
    if budgets.fits("cpu"):
        assert (found.outcome, found.device, found.values) == ("fits", "cpu", defaults(budgets.manifest))
        return "the processor at its defaults"
    return "reduced" if found.outcome == "fits" and found.reduced else found.outcome


RULES = {"depth.depth_pro": depth_pro, "depth.moge3": moge, "depth.moge2": moge}


def test_the_model_nodes_fit_a_range_of_machines() -> None:
    registry = discover()
    seen: dict[str, set[str]] = {}
    for node, rule in RULES.items():
        manifest = registry.get(node)
        for name, profile in profiles().items():
            found = fitted(manifest, profile)
            assert found.to_json() == fitted(manifest, machines.renamed(profile)).to_json(), (node, name)
            try:
                seen.setdefault(node, set()).add(rule(found, Budgets(manifest, found)))
            except AssertionError as exc:
                raise AssertionError(f"{node} on {name}: {exc}") from exc
    # The range reaches every branch of each rule, so none of them holds vacuously.
    assert seen["depth.depth_pro"] >= {
        "the card at fp32",
        "the processor, offering fp16 on the card",
        "the processor",
        "the card at fp16",
        "nowhere",
    }
    for node in ("depth.moge3", "depth.moge2"):
        assert seen[node] >= {"the card at its defaults", "the processor at its defaults"}, node


# -- spec 025: the segmenter ------------------------------------------------------------------------

SEGMENTER = "segment.sam2"
SOURCES = ("source.image", "source.clicks")
HINT = "No clicks yet, so nothing was segmented. Click the object on the photo."
EMPTY = "The mask for this object is empty. Try another spot, or a negative click to cut something out."
TINY = (
    "The mask for this object is only a few pixels. "
    "Try another spot, or a negative click to cut something out."
)
OFF_PHOTO = "Click 2 is at (5200, 40); the photo is 4000×3000. Move that click onto the photo."
OTHER_PHOTO = (
    "These clicks were made for a 4000×3000 photo, but this photo is 1920×1080. "
    "Place the clicks on this photo."
)
MODEL_WORDS = re.compile(r"\b(logits?|prompts?|tokens?)\b", re.IGNORECASE)


def point(x: float, y: float, positive: bool = True) -> dict[str, Any]:
    return {"x": x, "y": y, "positive": positive}


def box(x0: float, y0: float, x1: float, y1: float) -> dict[str, float]:
    return {"x0": x0, "y0": y0, "x1": x1, "y1": y1}


def clicks(width: int, height: int, points: list[Any] = (), boxes: list[Any] = ()) -> dict[str, Any]:  # type: ignore[assignment]
    return {"width": width, "height": height, "points": list(points), "boxes": list(boxes)}


# One click asks for three readings. They differ, and the best score is not the first, so taking
# index 0 instead of the best is a different mask.
BEST_OF_THREE = ((40, 0.2), (80, 0.95), (20, 0.4))
ONE_SCORE = 0.5  # one reading's score; 1/2, so rounding it cannot drift


class FakeSam:
    """SAM 2's two modules as node.py imports them. `built` lists each build (so a test knows
    whether anything loaded), `asked` each object the predictor was asked for, as box, points,
    labels and whether it asked for three readings. One reading marks `marked[i]` pixels (else 100).
    Three readings are BEST_OF_THREE, different masks and scores. `mask_shape` is (height, width)
    when a reading should not be the photo's size. The stand-in records the config and the checkpoint
    bytes; it does not load a model."""

    def __init__(self, marked: list[int] | None = None, mask_shape: tuple[int, int] | None = None) -> None:
        self.built: list[dict[str, Any]] = []
        self.asked: list[dict[str, Any]] = []
        self.marked = list(marked or [])
        self.mask_shape = mask_shape

    def install(self, monkeypatch: pytest.MonkeyPatch) -> FakeSam:
        fake = self

        def build_sam2(config: str, ckpt_path: str | None = None, device: str = "cuda") -> str:
            fake.built.append(
                {"config": config, "weights": Path(str(ckpt_path)).read_bytes(), "device": device}
            )
            return "a model"

        class SAM2ImagePredictor:
            def __init__(self, model: str) -> None:
                self.shape: tuple[int, int] = (0, 0)

            def set_image(self, rgb: Any) -> None:
                self.shape = rgb.shape[:2]

            def predict(
                self,
                point_coords: Any = None,
                point_labels: Any = None,
                box: Any = None,
                multimask_output: bool = True,
            ) -> tuple[Any, Any, Any]:
                count = fake.marked[len(fake.asked)] if len(fake.asked) < len(fake.marked) else 100
                fake.asked.append(
                    {
                        "box": None if box is None else box.tolist(),
                        "points": None if point_coords is None else point_coords.tolist(),
                        "labels": None if point_labels is None else point_labels.tolist(),
                        "several": multimask_output,
                    }
                )
                height, width = fake.mask_shape or self.shape
                readings = 3 if multimask_output else 1
                if readings == 1:
                    flat = np.zeros(height * width, dtype=bool)
                    flat[:count] = True
                    masks = flat.reshape(1, height, width).astype(np.float32)
                    scores = np.array([ONE_SCORE])
                else:
                    masks = np.zeros((readings, height, width), dtype=np.float32)
                    for index, (pixels, _score) in enumerate(BEST_OF_THREE):
                        masks[index].reshape(-1)[:pixels] = 1
                    scores = np.array([score for _pixels, score in BEST_OF_THREE])
                return masks, scores, None

        modules = {
            "sam2": types.ModuleType("sam2"),
            "sam2.build_sam": types.ModuleType("sam2.build_sam"),
            "sam2.sam2_image_predictor": types.ModuleType("sam2.sam2_image_predictor"),
        }
        modules["sam2.build_sam"].build_sam2 = build_sam2  # type: ignore[attr-defined]
        modules["sam2.sam2_image_predictor"].SAM2ImagePredictor = SAM2ImagePredictor  # type: ignore[attr-defined]
        for name, module in modules.items():
            monkeypatch.setitem(sys.modules, name, module)
        return self


class InThisProcess:
    """Every node runs in this process (as an engine node does), so node.py imports the faked
    modules: no runtime, and no runtime check."""

    def executor(self, manifest: Manifest, device: str) -> Executor:
        return EngineExecutor()


def weights(size: str) -> bytes:
    return f"stand-in weights for SAM 2.1 {size}".encode() * 50


class Segmenting:
    """A data root and the segmenter with the two sources that feed it. With `faked`, a copy whose
    checkpoints are small stand-ins, all in the store; else the node as it ships, nothing stored."""

    def __init__(self, tmp_path: Path, faked: bool = True) -> None:
        self.tmp = tmp_path
        self.data = tmp_path / "data"
        root = BUILTIN_NODES_DIR
        if faked:
            root = tmp_path / "nodes"
            for node in (*SOURCES, SEGMENTER):
                shutil.copytree(BUILTIN_NODES_DIR / node, root / node)
            path = root / SEGMENTER / "node.json"
            manifest = json.loads(path.read_text(encoding="utf-8"))
            sizes = manifest["params"]["size"]["choices"]
            manifest["files"] = [url_file(s, weights(s), format="pickle", checkpoints=[s]) for s in sizes]
            path.write_text(json.dumps(manifest), encoding="utf-8")
            put(self.data, *(weights(s) for s in sizes))
        self.registry = discover([root])
        assert not self.registry.problems, self.registry.problems

    def photo(self, width: int, height: int) -> str:
        path = self.tmp / f"photo-{width}x{height}.png"
        Image.new("RGB", (width, height), (120, 130, 140)).save(path)
        return import_file(Layout(self.data), path)[0]

    def run(self, photo: str, given: dict[str, Any], events: Events, **params: Any) -> Any:
        graph = Graph.from_json(
            {
                "version": 1,
                "nodes": {
                    "photo": {"node": "source.image", "params": {"path": photo}},
                    "clicks": {"node": "source.clicks", "params": {"clicks": given}},
                    "seg": {"node": SEGMENTER, "params": params},
                },
                "edges": [
                    {"from": "photo.image", "to": "seg.image"},
                    {"from": "clicks.clicks", "to": "seg.clicks"},
                ],
            }
        )
        scheduler = Scheduler(
            self.registry,
            Cache(self.data / "cache" / "objects", self.data / "cache" / "tmp"),
            runtimes=HostRuntimes(),
            executors=InThisProcess(),
            store=Store(self.data),
            machine=lambda _cards: machines.get("no GPU, 32 GB"),
            imports=Layout(self.data).inputs,
        )
        return scheduler.run(graph, events.append)


def of_step(events: Events, kind: str, step: str = "seg") -> list[dict[str, Any]]:
    return [e for e in events.of(kind) if e.get("step") == step]


def the_failure(events: Events, step: str = "seg") -> dict[str, Any]:
    """The step's one failure; that it failed, and once, is the test's to say."""
    failures = of_step(events, "node.failed", step)
    assert len(failures) == 1, f"the step should fail once, and it ended {[e['event'] for e in events]}"
    return failures[0]


def strings_of(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for k, v in value.items() if not str(k).startswith("_") for s in strings_of(v)]
    if isinstance(value, list):
        return [s for v in value for s in strings_of(v)]
    return []


def test_the_segmenter_declares_clicks_in_and_masks_out(tmp_path: Path, events: Events) -> None:
    """Spec 025, AC1: its ports, its offer to download each size, and its words."""
    registry = discover()
    manifest = registry.get(SEGMENTER)
    graph = Graph.from_json(
        {
            "version": 1,
            "nodes": {
                "photo": {"node": "source.image"},
                "clicks": {"node": "source.clicks"},
                "seg": {"node": SEGMENTER},
            },
            "edges": [],
        }
    )
    offered = {
        port: {(r["step"], r["port"]): r["how"] for r in fits(graph, f"seg.{port}", registry)["graph"]}
        for port in ("clicks", "image")
    }
    assert offered["clicks"][("clicks", "clicks")] == "direct"
    assert offered["image"][("photo", "image")] == "direct"
    assert offered["clicks"].get(("photo", "image"), "no") == "no"
    masks = manifest.outputs["masks"]
    assert (masks.type, masks.many, masks.trust) == ("Mask", True, "predicted")
    assert masks.text() == "Mask[kind=binary, marks=object]*"
    size = manifest.params["size"]
    assert (size.choices, size.default, manifest.files_by) == (
        ("tiny", "small", "base_plus", "large"),
        "small",
        "size",
    )
    # The card's offer: each size needs downloading, at its pinned size.
    (row,) = [n for n in listing(Store(tmp_path / "data"), registry)["nodes"] if n["node"] == SEGMENTER]
    pinned = {f.checkpoints[0]: f.size for f in manifest.files}
    assert {g["checkpoint"]: (g["status"], g["size"], g["to_fetch"]) for g in row["groups"]} == {
        s: ("not_downloaded", pinned[s], pinned[s]) for s in size.choices
    }
    assert all(pinned[s] > 100_000_000 for s in size.choices)  # real checkpoints, never stand-ins
    assert [g["checkpoint"] for g in row["groups"] if g["default"]] == ["small"]
    # Its words: click, object and mask, never the model's.
    folder = BUILTIN_NODES_DIR / SEGMENTER
    tree = ast.parse((folder / "node.py").read_text(encoding="utf-8"))
    code = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    said = code + strings_of(json.loads((folder / "node.json").read_text(encoding="utf-8")))
    assert [s for s in said if MODEL_WORDS.search(s)] == []
    words = " ".join(said).lower()
    assert all(word in words for word in ("click", "object", "mask"))


def test_clicks_outside_the_photo_are_refused_before_loading(
    tmp_path: Path, events: Events, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 025, AC2: a click past the photo's edge ends the step in kind `node`, in words that name
    the click, where it is and the photo's size; clicks made for another photo's size get their own
    sentence; nothing loads, and the clicks are as they were given. NaN and either infinity are off
    the photo too, in the same sentence."""
    sam = FakeSam().install(monkeypatch)
    world = Segmenting(tmp_path)
    large = world.photo(4000, 3000)
    given = clicks(
        4000, 3000, [point(100, 100), point(5200, 40), point(300, 200, False)], [box(10, 10, 900, 800)]
    )
    result = world.run(large, given, events)
    assert result.status == "failed"
    failed = the_failure(events)
    assert (failed["kind"], failed["message"]) == ("node", OFF_PHOTO)
    assert sam.built == [] and of_step(events, "node.start") != []  # it started, and loaded nothing
    kept = result.outputs["clicks"]["clicks"]
    assert json.loads(Path(kept.path).read_text(encoding="utf-8")) == given  # the clicks stay as given
    # Made for another photo: its own sentence, never the click-outside one.
    events.clear()
    result = world.run(
        world.photo(1920, 1080), clicks(4000, 3000, [point(100, 100), point(3000, 2000)]), events
    )
    failed = the_failure(events)
    assert (failed["kind"], failed["message"]) == ("node", OTHER_PHOTO)
    assert sam.built == []
    # The edges: a click is a pixel, so x = width is off; a box corner is an edge, so it may lie on it.
    small = world.photo(64, 48)
    onto_click = "Move that click onto the photo."
    onto_box = "Move that box onto the photo."
    for given_here, refused in (
        (clicks(64, 48, [point(64, 10)]), f"Click 1 is at (64, 10); the photo is 64×48. {onto_click}"),
        (clicks(64, 48, [point(5, -0.5)]), f"Click 1 is at (5, -0.5); the photo is 64×48. {onto_click}"),
        (
            clicks(64, 48, [point(float("nan"), 2)]),
            f"Click 1 is at (nan, 2); the photo is 64×48. {onto_click}",
        ),
        (
            clicks(64, 48, [point(3, float("inf"))]),
            f"Click 1 is at (3, inf); the photo is 64×48. {onto_click}",
        ),
        (
            clicks(64, 48, [point(float("-inf"), 4)]),
            f"Click 1 is at (-inf, 4); the photo is 64×48. {onto_click}",
        ),
        (
            clicks(64, 48, [], [box(0, 0, 64, 48), box(2, 2, 65, 20)]),
            f"Box 2 reaches (65, 20); the photo is 64×48. {onto_box}",
        ),
    ):
        events.clear()
        world.run(small, given_here, events)
        failed = the_failure(events)
        assert (failed["kind"], failed["message"]) == ("node", refused), failed
    assert sam.built == []
    events.clear()
    on_edges = clicks(64, 48, [point(63, 47), point(0, 0)], [box(0, 0, 64, 48)])
    assert world.run(small, on_edges, events).status == "done"
    assert [(b["config"].rsplit("/", 1)[-1], b["weights"], b["device"]) for b in sam.built] == [
        ("sam2.1_hiera_s.yaml", weights("small"), "cpu")
    ]


def test_no_clicks_gives_an_empty_collection(tmp_path: Path, events: Events) -> None:
    """Spec 025, AC3 (and the Product Lead's decision 1): no clicks ends `done` with no masks and
    the hint, with nothing fitted, started or downloaded, even with no weights in the store; one
    click, with none, is fitted and offered the download (kind `files`), saying the drive has room."""
    world = Segmenting(tmp_path, faked=False)
    photo = world.photo(320, 240)
    result = world.run(photo, clicks(320, 240), events)
    assert result.status == "done", result.error
    assert result.collections["seg"]["masks"] == []
    assert result.records["seg"]["hint"] == HINT
    assert of_step(events, "node.fit") == [] and of_step(events, "node.start") == []
    (done,) = of_step(events, "node.done")
    assert (
        done["outputs"] == {"masks": {"type": "Mask", "items": []}} and of_step(events, "node.failed") == []
    )
    events.clear()
    result = world.run(photo, clicks(320, 240, [point(10, 10)]), events)
    assert result.status == "failed" and len(of_step(events, "node.fit")) == 1
    failed = the_failure(events)
    small = next(f for f in world.registry.get(SEGMENTER).files if f.name == "small")
    # Kind first: a memory failure carries no reason, and reading it first would be a KeyError.
    assert failed["kind"] == "files", failed
    assert (failed.get("reason"), failed.get("bytes_left")) == ("not_downloaded", small.size)
    assert re.fullmatch(
        re.escape(
            "segment.sam2 at size small reads files that are not ready: small (not downloaded, "
            f"{small.size / 1e6:.1f} MB to fetch). The drive has room for it ("
        )
        + r"[\d.]+ [GMK]B free\)\.",
        failed["message"],
    ), failed["message"]
    assert failed["next"] == "npm run models:download -- segment.sam2"


def test_an_empty_or_tiny_mask_says_so(
    tmp_path: Path, events: Events, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 025, AC5: a mask of 0 marked pixels says it is empty, one of 31 that it is only a few
    pixels, each with what to try next; 32 is not tiny and says neither. Each is still given."""
    FakeSam(marked=[0, 31, 32]).install(monkeypatch)
    world = Segmenting(tmp_path)
    given = clicks(64, 48, [], [box(0, 0, 10, 10), box(20, 20, 30, 30), box(40, 0, 64, 48)])
    result = world.run(world.photo(64, 48), given, events)
    assert result.status == "done", result.error
    masks = result.collections["seg"]["masks"]
    assert [(m.meta["object"], m.meta["marked"], m.meta.get("note"), m.meta.get("score")) for m in masks] == [
        (1, 0, EMPTY, ONE_SCORE),
        (2, 31, TINY, ONE_SCORE),
        (3, 32, None, ONE_SCORE),
    ]
    for mask in masks:
        with Image.open(mask.path) as image:
            pixels = np.asarray(image)
        assert pixels.shape == (48, 64) and set(np.unique(pixels).tolist()) <= {0, 255}
        assert int((pixels > 0).sum()) == mask.meta["marked"]
    assert result.records["seg"]["stats"] == {
        "objects": 3,
        "notes": [f"Object 1: {EMPTY}", f"Object 2: {TINY}"],
    }


def test_two_boxes_and_a_stray_click_give_three_objects_in_order(
    tmp_path: Path, events: Events, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 025, requirement 2 and AC6 without weights: each box is an object, in the order drawn,
    with the clicks inside it (the first box that holds a click takes it); the clicks outside every
    box together make one more, last. One click alone asks for the model's three readings, and the
    mask given is the best-scoring of the three, which is not the first."""
    sam = FakeSam().install(monkeypatch)
    world = Segmenting(tmp_path)
    photo = world.photo(100, 80)
    given = clicks(
        100,
        80,
        [point(25, 25), point(5, 70), point(50, 50), point(90, 10, False)],
        [box(30, 30, 10, 10), box(20, 20, 60, 60)],  # the first drawn from its far corner
    )
    result = world.run(photo, given, events)
    assert result.status == "done", result.error
    assert sam.asked == [
        {"box": [10, 10, 30, 30], "points": [[25, 25]], "labels": [1], "several": False},
        {"box": [20, 20, 60, 60], "points": [[50, 50]], "labels": [1], "several": False},
        {"box": None, "points": [[5, 70], [90, 10]], "labels": [1, 0], "several": False},
    ]
    masks = result.collections["seg"]["masks"]
    assert [(m.meta["object"], m.meta.get("score")) for m in masks] == [
        (1, ONE_SCORE),
        (2, ONE_SCORE),
        (3, ONE_SCORE),
    ]
    sam.asked.clear()
    events.clear()
    alone = world.run(photo, clicks(100, 80, [point(5, 70)]), events)
    assert alone.status == "done", alone.error
    assert sam.asked == [{"box": None, "points": [[5, 70]], "labels": [1], "several": True}]
    (chosen,) = alone.collections["seg"]["masks"]
    best_pixels, best_score = max(BEST_OF_THREE, key=lambda pair: pair[1])
    assert (chosen.meta.get("marked"), chosen.meta.get("score")) == (best_pixels, best_score)
    assert best_pixels != BEST_OF_THREE[0][0]  # the best is not index 0, so argmax -> 0 fails here


def test_a_mask_of_the_wrong_size_is_refused(
    tmp_path: Path, events: Events, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A mask that is not the photo's size is refused, in words that name both sizes. The check is
    what refuses it: without the check the run would keep the mask."""
    FakeSam(mask_shape=(10, 12)).install(monkeypatch)
    world = Segmenting(tmp_path)
    result = world.run(world.photo(64, 48), clicks(64, 48, [], [box(0, 0, 20, 20)]), events)
    assert result.status == "failed", result.error
    failed = the_failure(events)
    assert (failed["kind"], failed["message"]) == (
        "node",
        "SAM 2.1 gave a 12×10 mask for a 64×48 photo.",
    ), failed


SAM21 = {
    "tiny": "configs/sam2.1/sam2.1_hiera_t.yaml",
    "small": "configs/sam2.1/sam2.1_hiera_s.yaml",
    "base_plus": "configs/sam2.1/sam2.1_hiera_b+.yaml",
    "large": "configs/sam2.1/sam2.1_hiera_l.yaml",
}


@pytest.mark.parametrize("size", list(SAM21))
def test_each_size_is_built_from_its_sam21_config(
    tmp_path: Path, events: Events, monkeypatch: pytest.MonkeyPatch, size: str
) -> None:
    """Each size is built from the SAM 2.1 config upstream names for it. The stand-in records that
    path and does not load the weights."""
    sam = FakeSam().install(monkeypatch)
    world = Segmenting(tmp_path)
    result = world.run(world.photo(32, 24), clicks(32, 24, [point(1, 1)]), events, size=size)
    assert result.status == "done", result.error
    assert [built["config"] for built in sam.built] == [SAM21[size]]


def test_a_run_that_cannot_fit_is_a_memory_failure(tmp_path: Path, events: Events) -> None:
    """Small's fp32 weights and the working memory, both 30000 MB, cannot fit the test machine.
    The step fails kind memory, and that failure has no reason: the kind declares none, and the
    other memory failures carry none either. The kind is read first, so a missing reason is an
    assertion, not a KeyError."""
    world = Segmenting(tmp_path)
    path = world.tmp / "nodes" / SEGMENTER / "node.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["memory"]["weights"]["small"]["fp32"] = 30000
    manifest["memory"]["working"]["mb"] = 30000
    path.write_text(json.dumps(manifest), encoding="utf-8")
    world.registry = discover([world.tmp / "nodes"])
    assert not world.registry.problems, world.registry.problems
    result = world.run(world.photo(64, 48), clicks(64, 48, [point(1, 1)]), events)
    assert result.status == "failed", result.error
    failed = the_failure(events)
    assert failed["kind"] == "memory", failed
    assert "reason" not in failed
    assert of_step(events, "node.fit") != [] and of_step(events, "node.start") == []


SNAPSHOT_READER = """
import json, os
from pathlib import Path

def _seen(ctx):
    folder = ctx.snapshot("tiny")
    try:
        ctx.snapshot("other")
        refused = None
    except Exception as error:
        refused = str(error)
    return {
        "snapshot": str(folder),
        "revision": ctx.revision("tiny"),
        "config": (folder / "config.json").read_text(encoding="utf-8"),
        "head": (folder / "heads" / "head.bin").read_bytes().decode(),
        "hub": os.environ.get("HF_HUB_CACHE"),
        "refused": refused,
    }

def load(ctx):
    return _seen(ctx)

def run(ctx, state=None):
    out = ctx.path("seen.json")
    out.write_text(json.dumps({"load": state, "run": _seen(ctx)}), encoding="utf-8")
    ctx.output("text", out)
"""


def test_snapshot_and_revision_reach_a_node(tmp_path: Path, make_node: MakeNode, node_root: Path) -> None:
    """Spec 027, AC3: a node's load and run both get its folder's snapshot, at the view's
    `models--<owner>--<name>/snapshots/<commit>`, and its revision; the child is told the view is the
    hub's cache; and a name the node does not read as a folder is refused by name."""
    data = tmp_path / "data"
    commit = commit_of("snapshot")
    files = {"config.json": b'{"layers": 3}', "heads/head.bin": b"a head"}
    make_node(
        {
            "id": "test.snapshot_reader",
            "version": "1",
            "title": "Reads its snapshot",
            "category": "evaluate",
            "outputs": {"text": "Text"},
            "run": {"where": "runtime", "runtime": "test", "entry": "node.py:run", "load": "node.py:load"},
            "devices": ["cpu"],
            "files": [hub_folder("tiny", "Org/Tiny-Model", commit, files)],
        },
        SNAPSHOT_READER,
    )
    put(data, *files.values())
    registry = discover([node_root])
    assert not registry.problems, registry.problems
    found = for_root(
        data,
        registry,
        HostRuntimes(),
        Cache(Layout(data).objects, Layout(data).tmp),
        machine=lambda _cards: machines.get("no GPU, 32 GB"),
        tmp_root=Layout(data).tmp / "0",
    )
    graph = Graph.from_json({"version": 1, "nodes": {"r": {"node": "test.snapshot_reader"}}, "edges": []})
    result = found.run(graph, lambda _event: None)
    assert result.status == "done", result.error
    seen = json.loads(result.outputs["r"]["text"].path.read_text(encoding="utf-8"))
    view = Layout(data).views / "test"
    for stage in ("load", "run"):
        got = seen[stage]
        assert Path(got["snapshot"]) == view / "models--Org--Tiny-Model" / "snapshots" / commit, got
        assert (got["revision"], got["config"], got["head"]) == (commit, '{"layers": 3}', "a head"), got
        assert got["hub"] is not None and Path(got["hub"]) == view, got
        assert got["refused"] is not None and "other" in got["refused"], got
        assert "is not a repository folder this run reads" in got["refused"], got


HUB_LIBRARY = Path(__file__).parent / "fixtures" / "hub_library.py"

# Loads its model with the tiny hub library, as a node would with transformers: by repository id,
# never a path; then, told it is online, asks the hub, which the run refuses.
OFFLINE_LOADER = """
import hashlib, json, os
from . import hublite

def run(ctx):
    model = hublite.from_pretrained("Org/Tiny-Model")
    seen = {
        "offline": os.environ.get("HF_HUB_OFFLINE"),
        "snapshot": model["snapshot"],
        "expected": str(ctx.snapshot("tiny")),
        "revision": ctx.revision("tiny"),
        "config": model["config"],
        "weights": hashlib.sha256(model["weights"]).hexdigest(),
    }
    os.environ["HF_HUB_OFFLINE"] = "0"
    try:
        hublite.snapshot_download("Org/Tiny-Model")
        seen["online"] = None
    except BaseException as error:
        seen["online"] = type(error).__name__ + ": " + str(error)
    out = ctx.path("seen.json")
    out.write_text(json.dumps(seen), encoding="utf-8")
    ctx.output("text", out)
"""


def test_an_offline_library_loads_from_the_view(
    tmp_path: Path, make_node: MakeNode, node_root: Path, tiny: Path, uv_exe: str, uv_home: Path
) -> None:
    """Spec 027, AC7: in a real runtime child, with no network and HF_HUB_OFFLINE set, a tiny
    hub-layout library given only the repository's id finds its config and weights through the
    view's `refs/main` and snapshot, the one `ctx.snapshot` names; asked online, it is refused."""
    data = tmp_path / "data"
    commit = commit_of("offline")
    weights = b"tiny weights " * 64
    files = {"config.json": b'{"weights": "weights/model.bin", "layers": 2}', "weights/model.bin": weights}
    folder = make_node(
        {
            "id": "test.offline_loader",
            "version": "1",
            "title": "Loads by repository id",
            "category": "evaluate",
            "outputs": {"text": "Text"},
            "run": {"where": "runtime", "runtime": "tiny", "entry": "node.py:run"},
            "devices": ["cpu"],
            "files": [hub_folder("tiny", "Org/Tiny-Model", commit, files)],
        },
        OFFLINE_LOADER,
    )
    shutil.copyfile(HUB_LIBRARY, folder / "hublite.py")
    put(data, *files.values())
    manager = Runtimes(
        data, [tiny.parent], uv=uv_exe, profile=lambda: machines.get("no GPU, 32 GB"), uv_home=uv_home
    )
    assert manager.install("tiny") is not None
    found = for_root(data, discover([node_root]), manager, Cache(Layout(data).objects, Layout(data).tmp))
    graph = Graph.from_json({"version": 1, "nodes": {"r": {"node": "test.offline_loader"}}, "edges": []})
    result = found.run(graph, lambda _event: None)
    assert result.status == "done", result.error
    seen = json.loads(result.outputs["r"]["text"].path.read_text(encoding="utf-8"))
    snapshot = Layout(data).views / "tiny" / "models--Org--Tiny-Model" / "snapshots" / commit
    assert seen["offline"] == "1"
    assert Path(seen["snapshot"]) == Path(seen["expected"]) == snapshot, seen
    assert seen["revision"] == commit
    assert seen["config"] == {"weights": "weights/model.bin", "layers": 2}
    assert seen["weights"] == sha(weights)
    assert seen["online"] is not None and "203.0.113.9" in seen["online"], seen


def test_the_coverage_bar_is_20_percent_covered_and_10_percent_outside(tmp_path: Path) -> None:
    """Spec 025, AC5: masks_check fails a box at 19% covered and at 11% of its pixels outside it,
    and passes 20% covered and 10% outside. Those are COVERED and OUTSIDE."""
    from models import run_on_cpu

    size = (200, 100)
    want = run_on_cpu.Case("bar", clicks(200, 100), [{"box": [0, 0, 100, 100]}])

    def painted(name: str, inside: int, spilled: int) -> Any:
        pixels = np.zeros((100, 200), dtype=np.uint8)
        pixels[:, :100].flat[:inside] = 255
        pixels[:, 100:].flat[:spilled] = 255
        Image.fromarray(pixels).save(tmp_path / name)
        return types.SimpleNamespace(path=tmp_path / name)

    masks = [
        painted("covered-19.png", 1900, 0),
        painted("covered-20.png", 2000, 0),
        painted("outside-10.png", 9000, 1000),
        painted("outside-11.png", 8900, 1100),
    ]
    got = [run_on_cpu.masks_check([mask], want, size)[0] is None for mask in masks]
    assert got == [False, True, True, False], [run_on_cpu.masks_check([m], want, size)[0] for m in masks]


def test_run_on_cpu_feeds_a_node_that_needs_clicks(tmp_path: Path) -> None:
    """Spec 025, AC7: run_on_cpu finds the node that brings clicks in by its ports, wires it to a
    node that takes them with each case of the photo's sidecar, says why a sidecar cannot be used,
    still feeds a depth node only the photo, checks masks against each case, and names no node or
    runtime in its code."""
    from models import run_on_cpu
    from test_rules import _findings, _repo_ids

    registry = discover()
    source = run_on_cpu.photo_source(registry)
    clicker = run_on_cpu.source_of(registry, "Clicks")
    assert (source.id, clicker and clicker.id) == ("source.image", "source.clicks")
    cases = run_on_cpu.read_cases()
    assert isinstance(cases, list) and len(cases) >= 2
    segmenter = registry.get(SEGMENTER)
    runs = run_on_cpu.runs_for(source, clicker, segmenter, "abc", cases)
    assert [name for name, _case, _graph in runs] == [f"{SEGMENTER}, {c.name}" for c in cases]
    _name, case, graph = runs[1]
    assert isinstance(graph, Graph) and case is not None and case is cases[1]
    assert graph.nodes["clicks"].node == "source.clicks"
    assert graph.nodes["clicks"].params == {"clicks": case.clicks}
    assert graph.nodes["photo"].params == {"path": "abc"}
    assert sorted((e.src, e.src_port, e.dst, e.dst_port) for e in graph.edges) == [
        ("clicks", "clicks", "step", "clicks"),
        ("photo", "image", "step", "image"),
    ]
    # A depth node still gets the photo alone.
    (depth,) = run_on_cpu.runs_for(source, clicker, registry.get("depth.moge2"), "abc", cases)
    assert isinstance(depth[2], Graph) and set(depth[2].nodes) == {"photo", "step"}
    # A sidecar that cannot be used is named, and the node's run fails saying so.
    for text, why in (
        (None, "is missing"),
        ("{", "cannot be read"),
        ('{"cases": []}', "has no cases"),
        ('{"cases": [{"clicks": {}}]}', "has no name"),
        ('{"cases": [{"name": "n", "clicks": {"width": 1}}]}', "cases[0]: "),
        (json.dumps({"cases": [{"name": "n", "clicks": clicks(4, 4), "masks": [{"box": [1]}]}]}), "as a box"),
    ):
        sidecar = tmp_path / "photo.box.json"
        sidecar.unlink(missing_ok=True)
        if text is not None:
            sidecar.write_text(text, encoding="utf-8")
        found = run_on_cpu.read_cases(sidecar)
        assert isinstance(found, str) and why in found, (text, found)
        ((_n, _c, refused),) = run_on_cpu.runs_for(source, clicker, segmenter, "abc", found)
        assert refused == f"it takes clicks, and {found}"
    # The masks are held to the case, in its order.
    size = (100, 80)

    def mask(name: str, x0: int, y0: int, x1: int, y1: int) -> Any:
        pixels = np.zeros((80, 100), dtype=np.uint8)
        pixels[y0:y1, x0:x1] = 255
        Image.fromarray(pixels).save(tmp_path / name)
        return types.SimpleNamespace(path=tmp_path / name)

    want = run_on_cpu.Case("c", clicks(100, 80), [{"box": [0, 0, 50, 40]}, {"point": [90, 70]}])
    boxed, clicked = mask("a.png", 0, 0, 50, 40), mask("b.png", 80, 60, 100, 80)
    assert run_on_cpu.masks_check([boxed, clicked], want, size)[0] is None
    assert "2 masks" in str(
        run_on_cpu.masks_check([boxed, clicked], dataclasses.replace(want, masks=want.masks * 2), size)[0]
    )
    assert "does not hold the click" in str(run_on_cpu.masks_check([boxed, boxed], want, size)[0])
    assert "covers" in str(run_on_cpu.masks_check([clicked, clicked], want, size)[0])  # in the wrong order
    assert "not the photo's" in str(run_on_cpu.masks_check([boxed, clicked], want, (80, 100))[0])
    # It names no node or runtime.
    module = Path(run_on_cpu.__file__)
    found, _used = _findings({module.name: module.read_text(encoding="utf-8")}, _repo_ids())
    assert found == [], found
