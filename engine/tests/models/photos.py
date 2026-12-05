"""The photos spec 005's CI and benches read, made from the owner's original.

    uv run --project engine --frozen python engine/tests/models/photos.py <original>

It writes `photo-full.jpg`, `photo-1536.jpg`, `photo-768.jpg` and `photo-512.jpg` beside this file:
upright (the EXIF orientation applied), RGB, the long side at that size (the full one as taken, and
none made larger), and with no metadata, since a phone's photo records where it was taken. The
original is only read. The files are committed; nothing else reads the original.

    ... photos.py <original> --megapixels 16 24 --out <folder>

writes `photo-16mp.jpg` and `photo-24mp.jpg` into that folder instead, and none of the sizes above:
the same photo at that many megapixels, in its own proportions, by the same filter, which enlarges
a photo that is smaller (spec 024's bench). They are made on the machine that measures and never
committed (`.gitignore`): anyone with the original can make them again.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

from PIL import Image, ImageOps

from oneframe import files

HERE = Path(__file__).resolve().parent
SIZES: dict[str, int | None] = {"full": None, "1536": 1536, "768": 768, "512": 512}
QUALITY = 92  # JPEG: a full-size PNG would be tens of MB in git


def upright_pixels(original: Path) -> Image.Image:
    """The photo as it is seen, as a new image holding its pixels alone: no EXIF, ICC profile, XMP
    or comment comes along."""
    with Image.open(original) as image:
        seen = ImageOps.exif_transpose(image).convert("RGB")
    clean = Image.new("RGB", seen.size)
    clean.paste(seen)
    return clean


def sized(image: Image.Image, side: int | None) -> Image.Image:
    """The image with its long side at `side`, or as it is when that would enlarge it."""
    if side is None or max(image.size) <= side:
        return image
    scale = side / max(image.size)
    width, height = (max(1, round(n * scale)) for n in image.size)
    return image.resize((width, height), Image.Resampling.LANCZOS)


def at_megapixels(image: Image.Image, megapixels: float) -> Image.Image:
    """The image at that many megapixels (10^6 pixels), in its own proportions, larger or smaller."""
    scale = math.sqrt(megapixels * 1_000_000 / (image.width * image.height))
    width, height = (max(1, round(n * scale)) for n in image.size)
    return image.resize((width, height), Image.Resampling.LANCZOS)


def save(image: Image.Image, path: Path) -> Path:
    """Write `image` at `path` as a JPEG, in one step."""
    temporary = files.temporary_for(path)
    try:
        image.save(temporary, "JPEG", quality=QUALITY, optimize=True)
        files.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def write(original: Path, out_dir: Path = HERE) -> list[Path]:
    """Write every committed size of `original` into `out_dir`; return the paths."""
    image = upright_pixels(original)
    out_dir.mkdir(parents=True, exist_ok=True)
    return [save(sized(image, side), out_dir / f"photo-{name}.jpg") for name, side in SIZES.items()]


def write_megapixels(original: Path, megapixels: list[float], out_dir: Path = HERE) -> list[Path]:
    """Write `original` at each of `megapixels` into `out_dir`, as `photo-<n>mp.jpg`, and none of
    the committed sizes; return the paths."""
    image = upright_pixels(original)
    out_dir.mkdir(parents=True, exist_ok=True)
    return [save(at_megapixels(image, n), out_dir / f"photo-{n:g}mp.jpg") for n in megapixels]


def _megapixels(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not (math.isfinite(value) and value > 0):
        raise argparse.ArgumentTypeError(f"{text!r} is not a size in megapixels")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="photos.py", description="Make the test photos from an original.")
    parser.add_argument("original", type=Path, help="the photo to read; it is never changed")
    parser.add_argument(
        "--megapixels",
        type=_megapixels,
        nargs="+",
        metavar="N",
        help="after the original: write photo-<N>mp.jpg at each of these sizes, not the committed sizes",
    )
    parser.add_argument(
        "--out", type=Path, default=HERE, metavar="FOLDER", help="where to write (default: beside this file)"
    )
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    original: Path = args.original
    if not original.is_file():
        print(f"no such file: {original}", file=sys.stderr)
        return 1
    written = (
        write_megapixels(original, args.megapixels, args.out)
        if args.megapixels
        else write(original, args.out)
    )
    for path in written:
        with Image.open(path) as image:
            print(f"{path.name}: {image.width} x {image.height}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
