"""Spec 005: the photo its CI and benches read is made upright, at four sizes, with no metadata.
Spec 024: the same tool enlarges it to a size in megapixels, for the bench's larger photos."""

from __future__ import annotations

from pathlib import Path

import pytest
from models import photos
from PIL import ExifTags, Image

METADATA = ("exif", "icc_profile", "xmp", "XML:com.adobe.xmp", "comment")


def a_phone_photo(path: Path) -> Path:
    """A 2048 x 1536 photo stored on its side (orientation 6: seen turned a quarter clockwise, so
    1536 wide and 2048 high), with a camera model and a place in its EXIF."""
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6
    exif[ExifTags.Base.Model] = "Test phone"
    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    gps[ExifTags.GPS.GPSLatitudeRef] = "N"
    gps[ExifTags.GPS.GPSLatitude] = (52.0, 22.0, 1.0)
    Image.new("RGB", (2048, 1536), (90, 120, 150)).save(path, "JPEG", exif=exif)
    with Image.open(path) as stored:
        assert stored.getexif().get_ifd(ExifTags.IFD.GPSInfo)  # the place is there to be removed
    return path


def test_the_photos_are_upright_sized_and_carry_no_metadata(tmp_path: Path) -> None:
    original = a_phone_photo(tmp_path / "original.jpg")
    written = photos.write(original, tmp_path / "out")
    sizes = {}
    for path in written:
        with Image.open(path) as image:
            sizes[path.name] = image.size
            assert image.mode == "RGB"
            assert not image.getexif(), f"{path.name} carries EXIF"
            assert not [key for key in METADATA if key in image.info], f"{path.name} carries metadata"
    assert sizes == {
        "photo-full.jpg": (1536, 2048),
        "photo-1536.jpg": (1152, 1536),
        "photo-768.jpg": (576, 768),
        "photo-512.jpg": (384, 512),
    }
    assert original.read_bytes()  # only read: still there
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == sorted(sizes)  # no temporaries left


def test_the_photo_tool_enlarges_to_megapixels(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    original = a_phone_photo(tmp_path / "original.jpg")  # 3.1 MP, seen 1536 wide and 2048 high
    out = tmp_path / "out"
    beside = {p.name: p.stat().st_mtime_ns for p in photos.HERE.glob("photo-*")}
    assert photos.main([str(original), "--megapixels", "16", "--out", str(out)]) == 0
    [written] = out.iterdir()  # one photo, none of the committed sizes, and no temporary left
    assert written.name == "photo-16mp.jpg"
    with Image.open(written) as image:
        width, height = image.size
        assert image.mode == "RGB"
        assert not image.getexif() and not [key for key in METADATA if key in image.info]
    assert capsys.readouterr().out == f"photo-16mp.jpg: {width} x {height}\n"
    assert abs(width * height - 16_000_000) <= 160_000  # within 1 %
    assert width / height == pytest.approx(1536 / 2048, rel=0.001)  # the photo's proportions, upright
    assert sorted(p.name for p in tmp_path.iterdir()) == ["original.jpg", "out"]
    assert {
        p.name: p.stat().st_mtime_ns for p in photos.HERE.glob("photo-*")
    } == beside  # nor beside the tool
    # Several sizes in one call, each named by its size; a size that is none is refused.
    several = photos.write_megapixels(original, [0.3, 1], tmp_path / "several")
    assert [p.name for p in several] == ["photo-0.3mp.jpg", "photo-1mp.jpg"]
    with Image.open(several[0]) as image:
        assert abs(image.width * image.height - 300_000) <= 3_000
    for none in ("0", "many"):
        with pytest.raises(SystemExit):
            photos.main([str(original), "--megapixels", none, "--out", str(out)])
        assert f"'{none}' is not a size in megapixels" in capsys.readouterr().err
