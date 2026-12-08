"""Adds an image to templates/, optimized so it costs as little as possible to send.

    uv run nopitools-assets face wink.png --name wink
    uv run nopitools-assets icon question.png --name question
    uv run nopitools-assets illustration me-pointing.png
    uv run nopitools-assets reference infographic.png [--with-illustration]

Drawings (faces, icon references, the illustration) become PNGs of at most 384 px
with 256 colours and their transparency kept. Gemini charges the minimum for
images up to 384×384, and flat cartoon colours survive 256-colour palettes.
The infographic reference becomes a 768 px WEBP: it's mostly text, so it needs
more pixels to stay readable, and 768×768 is still a single tile.
"""

import argparse
import io
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

DRAWING_MAX = 384
REFERENCE_MAX = 768
KINDS = ("face", "icon", "illustration", "reference")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")


class AssetError(Exception):
    pass


@dataclass(frozen=True)
class Added:
    path: Path
    before: int  # bytes
    after: int


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _check_name(name: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name):
        raise AssetError(f"Invalid name {name!r}: use lowercase letters, numbers, - and _")
    return name


def _target(kind: str, templates: Path, name: str | None, with_illustration: bool) -> Path:
    if kind in ("face", "icon"):
        folder = templates / ("infographic/faces" if kind == "face" else "icon-references")
        return folder / f"{_check_name(name or '')}.png"
    if name is not None:
        raise AssetError(f"--name only applies to faces and icons, not to {kind}")
    if kind == "illustration":
        return templates / "infographic" / "illustration.png"
    stem = "reference-illustration" if with_illustration else "reference"
    return templates / "infographic" / f"{stem}.webp"


def _read_svg(src: Path) -> bytes:
    """Converts an SVG with macOS Quick Look (it fills transparency with white)."""
    if sys.platform != "darwin":
        raise AssetError("SVG needs macOS to convert; export it as PNG instead")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["qlmanage", "-t", "-s", str(REFERENCE_MAX), "-o", tmp, str(src)],
            check=False, capture_output=True, timeout=60,
        )
        out = Path(tmp) / f"{src.name}.png"
        if not out.is_file():
            raise AssetError(f"Could not convert {src.name}; export it as PNG instead")
        return out.read_bytes()


def _open(src: Path) -> Image.Image:
    data = _read_svg(src) if src.suffix.lower() == ".svg" else src.read_bytes()
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as e:
        raise AssetError(f"{src.name} is not a readable image") from e
    return img


def _optimize(img: Image.Image, kind: str) -> bytes:
    buf = io.BytesIO()
    if kind == "reference":
        img = img.convert("RGB")
        img.thumbnail((REFERENCE_MAX, REFERENCE_MAX), Image.LANCZOS)
        img.save(buf, "WEBP", quality=90, method=6)
    else:
        img = img.convert("RGBA")
        img.thumbnail((DRAWING_MAX, DRAWING_MAX), Image.LANCZOS)
        img.quantize(256, method=Image.Quantize.FASTOCTREE).save(buf, "PNG", optimize=True)
    return buf.getvalue()


def add_asset(
    src: Path,
    kind: str,
    templates: Path,
    name: str | None = None,
    with_illustration: bool = False,
    force: bool = False,
) -> Added:
    if kind not in KINDS:
        raise AssetError(f"Kind must be one of: {', '.join(KINDS)}")
    if not src.is_file():
        raise AssetError(f"{src} not found")
    if kind in ("face", "icon") and name is None:
        name = _slug(src.stem)
    target = _target(kind, templates, name, with_illustration)

    # Other formats of the same file would compete with the new one.
    same = [target.with_suffix(s) for s in IMAGE_SUFFIXES if target.with_suffix(s).is_file()]
    if (target.is_file() or same) and not force:
        raise AssetError(f"{target.relative_to(templates)} already exists; use --force to replace it")

    data = _optimize(_open(src), kind)
    target.parent.mkdir(parents=True, exist_ok=True)
    for old in same:
        old.unlink()
    target.write_bytes(data)
    return Added(target, src.stat().st_size, len(data))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nopitools-assets", description="Add an optimized image to templates/.")
    parser.add_argument("kind", choices=KINDS)
    parser.add_argument("file", type=Path)
    parser.add_argument("--name", help="file name for faces and icons (defaults to the source file's name)")
    parser.add_argument("--with-illustration", action="store_true", help="reference: the version with the illustration")
    parser.add_argument("--force", action="store_true", help="replace an existing file")
    parser.add_argument("--templates", type=Path, default=Path("templates"), help="templates folder")
    args = parser.parse_args(argv)
    try:
        added = add_asset(args.file, args.kind, args.templates, args.name, args.with_illustration, args.force)
    except AssetError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    size = Image.open(added.path).size
    print(
        f"{added.path.relative_to(args.templates)}  {size[0]}×{size[1]}  "
        f"{added.before / 1024:.0f} KB → {added.after / 1024:.0f} KB"
    )
    return 0
