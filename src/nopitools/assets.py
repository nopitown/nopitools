"""Adds an image to templates/, optimized so it costs as little as possible to send,
and labels it so the agent can choose it by its description.

    uv run nopitools-assets icon question.png --name question
    uv run nopitools-assets accessory wink.png --name wink [--description "..."] [--on-request]
    uv run nopitools-assets reference example.png --name plain [--description "..."]
    uv run nopitools-assets label accessory wink [--description "..."] [--on-request]

Drawings (icon references and accessories) become PNGs of at most 384 px with 256
colours and their transparency kept: Gemini charges the minimum for images up to
384×384, and flat cartoon colours survive a 256-colour palette. References become
768 px WEBPs: they're mostly text, so they need more pixels to stay readable, and
768×768 is still a single tile.

Accessories and references get a label next to them (`<name>.md`). Without
`--description`, Gemini drafts it from the image once; edit it afterwards if you like.
"""

import argparse
import asyncio
import io
import logging
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from .images import Reference, image_type
from .visuals import draft_label, write_label

DRAWING_MAX = 384
REFERENCE_MAX = 768
KINDS = ("icon", "accessory", "reference")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
FOLDERS = {"icon": "icon-references", "accessory": "infographic/accessories", "reference": "infographic/references"}

log = logging.getLogger("nopitools")


class AssetError(Exception):
    pass


@dataclass(frozen=True)
class Added:
    path: Path
    before: int  # bytes
    after: int
    label: str  # "written", "drafted", "kept", "missing" or "none" (icons)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _check_name(name: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name):
        raise AssetError(f"Invalid name {name!r}: use lowercase letters, numbers, - and _")
    return name


def _target(kind: str, templates: Path, name: str) -> Path:
    if kind not in KINDS:
        raise AssetError(f"Kind must be one of: {', '.join(KINDS)}")
    suffix = ".webp" if kind == "reference" else ".png"
    return templates / FOLDERS[kind] / f"{_check_name(name)}{suffix}"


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


def _write_label(image: Path, kind: str, description: str | None, on_request: bool, label_model) -> str:
    """Writes `<name>.md` next to the image. Returns "written", "drafted" or "missing"."""
    if description is None:
        if label_model is None:
            return "missing"
        data = image.read_bytes()
        try:
            description = asyncio.run(draft_label(label_model, Reference(data, image_type(data)[0]), kind))
        except Exception as e:
            log.warning("Could not draft a label for %s: %r", image.name, e)
            return "missing"
        if not description:
            return "missing"
        status = "drafted"
    else:
        status = "written"
    write_label(image.with_suffix(".md"), description, only_on_request=on_request)
    return status


def add_asset(
    src: Path,
    kind: str,
    templates: Path,
    name: str | None = None,
    force: bool = False,
    description: str | None = None,
    on_request: bool = False,
    label_model=None,
) -> Added:
    if not src.is_file():
        raise AssetError(f"{src} not found")
    if on_request and kind != "accessory":
        raise AssetError("--on-request only applies to accessories")
    target = _target(kind, templates, name if name is not None else _slug(src.stem))

    # Other formats with the same name would compete for the same label.
    same = [target.with_suffix(s) for s in IMAGE_SUFFIXES if target.with_suffix(s).is_file()]
    if same and not force:
        raise AssetError(f"{target.relative_to(templates)} already exists; use --force to replace it")

    data = _optimize(_open(src), kind)
    target.parent.mkdir(parents=True, exist_ok=True)
    for old in same:
        old.unlink()
    target.write_bytes(data)

    if kind == "icon":
        label = "none"  # icon references are always all sent, so they need no label
    elif target.with_suffix(".md").is_file() and not force and description is None:
        label = "kept"
    else:
        label = _write_label(target, kind, description, on_request, label_model)
    return Added(target, src.stat().st_size, len(data), label)


def label_asset(
    kind: str, name: str, templates: Path, description: str | None = None, on_request: bool = False, label_model=None
) -> Path:
    """(Re)writes the label of an accessory or reference already in templates/."""
    if kind == "icon":
        raise AssetError("Icon references have no labels")
    target = _target(kind, templates, name)
    image = next((target.with_suffix(s) for s in IMAGE_SUFFIXES if target.with_suffix(s).is_file()), None)
    if image is None:
        raise AssetError(f"No {kind} named {name!r} in {target.parent.relative_to(templates)}")
    if _write_label(image, kind, description, on_request, label_model) == "missing":
        raise AssetError("Could not draft a label: pass --description, or check GEMINI_API_KEY and TEXT_MODEL")
    return image.with_suffix(".md")


def _label_model():
    """The Gemini text model from .env, or None if it isn't configured."""
    try:
        from . import models
        from .config import Settings

        settings = Settings()
        if not (settings.gemini_api_key and settings.text_model):
            return None
        return models.text_model(settings)
    except Exception:
        return None


LABEL_MESSAGES = {
    "written": "label saved",
    "drafted": "label drafted by Gemini; check it in",
    "kept": "existing label kept",
    "missing": "NO LABEL: add one with `nopitools-assets label` or --description",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nopitools-assets", description="Add optimized, labelled images to templates/.")
    parser.add_argument("--templates", type=Path, default=Path("templates"), help="templates folder")
    commands = parser.add_subparsers(dest="command", required=True)

    for kind in KINDS:
        p = commands.add_parser(kind, help=f"add {'an' if kind[0] in 'aei' else 'a'} {kind}")
        p.add_argument("file", type=Path)
        p.add_argument("--name", help="defaults to the file's name")
        p.add_argument("--force", action="store_true", help="replace an existing image")
        p.add_argument("--templates", type=Path, default=argparse.SUPPRESS)
        if kind != "icon":
            p.add_argument("--description", help="write the label yourself instead of asking Gemini")
            p.add_argument("--no-label", action="store_true", help="don't ask Gemini for a label")
        if kind == "accessory":
            p.add_argument("--on-request", action="store_true", help="only used when a request asks for it")

    p = commands.add_parser("label", help="rewrite the label of an accessory or reference")
    p.add_argument("kind", choices=("accessory", "reference"))
    p.add_argument("name")
    p.add_argument("--description", help="the new label (otherwise Gemini drafts one)")
    p.add_argument("--on-request", action="store_true", help="accessory only used when a request asks for it")
    p.add_argument("--templates", type=Path, default=argparse.SUPPRESS)

    args = parser.parse_args(argv)
    description = getattr(args, "description", None)
    wants_model = description is None and not getattr(args, "no_label", False) and args.command != "icon"
    label_model = _label_model() if wants_model else None
    try:
        if args.command == "label":
            path = label_asset(args.kind, args.name, args.templates, description, args.on_request, label_model)
            print(f"{path.relative_to(args.templates)}\n{path.read_text().strip()}")
            return 0
        added = add_asset(
            args.file, args.command, args.templates, args.name, args.force,
            description, getattr(args, "on_request", False), label_model,
        )
    except AssetError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    size = Image.open(added.path).size
    print(
        f"{added.path.relative_to(args.templates)}  {size[0]}×{size[1]}  "
        f"{added.before / 1024:.0f} KB → {added.after / 1024:.0f} KB"
    )
    if added.label != "none":
        print(f"  {LABEL_MESSAGES[added.label]}: {added.path.with_suffix('.md').relative_to(args.templates)}")
    return 0
