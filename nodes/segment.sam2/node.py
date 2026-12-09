"""Meta's SAM 2.1: one mask per object a person marks on a photo, with boxes and clicks (spec 025).

What makes an object: each box is one, and the clicks inside it refine it (the first box that holds
a click takes it); the clicks outside every box together make one more, after the boxes. A positive
click adds to its object, a negative one cuts something out. The masks come in that order.

`run` checks the clicks against the photo before anything loads: clicks made for another photo's
size, and a click or a box corner off this photo, are refused in words a person acts on. Only then
does `load` build the model, at the run's `size`, from the runtime's pinned code and the store's
checkpoint. A Clicks value with nothing in it never reaches the node: the manifest's `when_empty`
has the engine say the hint instead. A mask with fewer than TINY marked pixels says so in its meta's
`note`; the model's own score is its `score`.

Points and boxes are numbered apart, each from 1 in the order the Clicks value lists them. A click
is a pixel, so x = width is off the photo; a box corner is an edge, so it may lie on the photo's.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from oneframe.node import Context, LoadContext

# What a person reads: clicks, boxes, objects and masks, never the model's own words.
OTHER_PHOTO = (
    "These clicks were made for a {cw}×{ch} photo, but this photo is {w}×{h}. Place the clicks on this photo."
)
CLICK_OFF = "Click {n} is at ({x}, {y}); the photo is {w}×{h}. Move that click onto the photo."
BOX_OFF = "Box {n} reaches ({x}, {y}); the photo is {w}×{h}. Move that box onto the photo."
EMPTY = "The mask for this object is empty. Try another spot, or a negative click to cut something out."
TINY_TEXT = EMPTY.replace("empty", "only a few pixels")
TINY = 32  # fewer marked pixels than this is a tiny mask; 32 is not tiny
# The config upstream's build_sam.py names for each SAM 2.1 checkpoint, in its pinned source.
CONFIGS = {
    "tiny": "configs/sam2.1/sam2.1_hiera_t.yaml",
    "small": "configs/sam2.1/sam2.1_hiera_s.yaml",
    "base_plus": "configs/sam2.1/sam2.1_hiera_b+.yaml",
    "large": "configs/sam2.1/sam2.1_hiera_l.yaml",
}


def number(value: float) -> str:
    """A position as the person placed it: whole pixels without a decimal point."""
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


def refusal(clicks: dict[str, Any], width: int, height: int) -> str | None:
    """Why these clicks cannot be used on a photo of this size, or None: made for another photo,
    then the first click, then the first box corner, that is off it."""
    if (clicks["width"], clicks["height"]) != (width, height):
        return OTHER_PHOTO.format(cw=clicks["width"], ch=clicks["height"], w=width, h=height)
    for n, point in enumerate(clicks["points"], start=1):
        if not (0 <= point["x"] < width and 0 <= point["y"] < height):
            return CLICK_OFF.format(n=n, x=number(point["x"]), y=number(point["y"]), w=width, h=height)
    for n, box in enumerate(clicks["boxes"], start=1):
        for x, y in ((box["x0"], box["y0"]), (box["x1"], box["y1"])):
            if not (0 <= x <= width and 0 <= y <= height):
                return BOX_OFF.format(n=n, x=number(x), y=number(y), w=width, h=height)
    return None


def corners(box: dict[str, Any]) -> tuple[float, float, float, float]:
    """A box's left, top, right and bottom, whichever way it was drawn."""
    return (
        min(box["x0"], box["x1"]),
        min(box["y0"], box["y1"]),
        max(box["x0"], box["x1"]),
        max(box["y0"], box["y1"]),
    )


def objects(clicks: dict[str, Any]) -> list[dict[str, Any]]:
    """The objects these clicks mark, in order: each box with the clicks inside it, then the clicks
    outside every box, if there are any, as one more."""
    found: list[dict[str, Any]] = [{"box": corners(box), "points": []} for box in clicks["boxes"]]
    stray: list[dict[str, Any]] = []
    for point in clicks["points"]:
        holder = next(
            (
                o
                for o in found
                if o["box"][0] <= point["x"] <= o["box"][2] and o["box"][1] <= point["y"] <= o["box"][3]
            ),
            None,
        )
        (holder["points"] if holder is not None else stray).append(point)
    if stray:
        found.append({"box": None, "points": stray})
    return found


def size_name(size: str) -> str:
    """A size as the person reads it ("Base+" for base_plus): its label in this node's manifest,
    the one place the names are kept (spec 028)."""
    manifest = json.loads(Path(__file__).with_name("node.json").read_text(encoding="utf-8"))
    return str(manifest["params"]["size"].get("choice_labels", {}).get(size, size))


def note(marked: int) -> str | None:
    """What a mask with this many marked pixels says, if anything."""
    if marked == 0:
        return EMPTY
    return TINY_TEXT if marked < TINY else None


def load(ctx: LoadContext) -> Any:
    """SAM 2.1's image predictor at the run's size, on the run's device: called by `run` only once
    the clicks are known to fit the photo."""
    from sam2.build_sam import build_sam2
    from sam2.sam2_image_predictor import SAM2ImagePredictor

    size = str(ctx.params["size"])
    ctx.stage("load", f"Loading SAM 2.1 ({size_name(size)})")
    model = build_sam2(CONFIGS[size], ckpt_path=str(ctx.file(size)), device=ctx.device)
    return SAM2ImagePredictor(model)


def predict(predictor: Any, thing: dict[str, Any]) -> tuple[Any, float]:
    """One object's mask, as booleans at the photo's size, and the model's score for it. One click
    alone is ambiguous (a shirt, or the person wearing it), so the best of the model's three
    readings is taken; anything more says which it is."""
    import numpy as np

    points = thing["points"]
    coords = np.array([[p["x"], p["y"]] for p in points], dtype=np.float32) if points else None
    labels = np.array([1 if p["positive"] else 0 for p in points], dtype=np.int32) if points else None
    box = np.array(thing["box"], dtype=np.float32) if thing["box"] is not None else None
    several = box is None and len(points) == 1
    masks, scores, _ = predictor.predict(
        point_coords=coords, point_labels=labels, box=box, multimask_output=several
    )
    best = int(np.argmax(scores))
    return np.asarray(masks[best]) > 0, float(scores[best])


def run(ctx: Context) -> dict[str, Any]:
    import numpy as np
    from PIL import Image

    clicks = json.loads(ctx.inputs["clicks"].path.read_text(encoding="utf-8"))
    with Image.open(ctx.inputs["image"].path) as image:
        width, height = image.size  # read from the file's header: nothing is decoded yet
        why = refusal(clicks, width, height)
        if why is not None:
            ctx.fail(why)
        things = objects(clicks)
        if not things:  # the engine says the hint for no clicks (when_empty); here, nothing to give
            return {"objects": 0}
        rgb = np.asarray(image.convert("RGB"))

    predictor = load(ctx)  # upstream predicts under torch.no_grad()
    ctx.stage("segment", f"Segmenting {len(things)} object{'s' if len(things) != 1 else ''}")
    predictor.set_image(rgb)
    notes: list[str] = []
    for index, thing in enumerate(things, start=1):
        mask, score = predict(predictor, thing)
        if mask.shape != (height, width):
            ctx.fail(f"SAM 2.1 gave a {mask.shape[1]}×{mask.shape[0]} mask for a {width}×{height} photo.")
        marked = int(mask.sum())
        meta: dict[str, Any] = {"width": width, "height": height, "object": index, "score": round(score, 4)}
        said = note(marked)
        if said is not None:
            meta["note"] = said
            notes.append(f"Object {index}: {said}")
        path = ctx.path(f"mask-{index}.png")
        Image.fromarray(mask.astype(np.uint8) * 255).save(path)
        ctx.output_item("masks", path, meta={**meta, "marked": marked})
        ctx.progress(index, len(things), "objects")
    return {"objects": len(things), "notes": notes}
