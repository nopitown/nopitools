"""Calls the image model (Nano Banana) and pulls the picture out of its reply."""

import base64
import io
import logging
from dataclasses import dataclass
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage
from PIL import Image


log = logging.getLogger("nopitools")

IMAGE_TYPES = {"PNG": ("image/png", ".png"), "JPEG": ("image/jpeg", ".jpg"), "WEBP": ("image/webp", ".webp")}


class GenerationFailed(Exception):
    pass


class TemplateError(Exception):
    """A template or reference image is missing or broken: a setup problem."""


@dataclass(frozen=True)
class Reference:
    """An image sent to the image model, with a note on how to use it."""

    data: bytes
    mime: str
    note: str = ""


def load_reference(path: Path, note: str = "") -> Reference:
    try:
        data = path.read_bytes()
        mime, _ = image_type(data)
    except (OSError, ValueError) as e:
        raise TemplateError(f"{path.name} is missing or not a PNG, JPEG or WEBP image") from e
    return Reference(data, mime, note)


def image_files(folder: Path) -> list[Path]:
    """Image files in `folder`, by name. Hidden files are skipped."""
    if not folder.is_dir():
        return []
    return sorted(
        p for p in folder.iterdir()
        if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    )


def image_type(data: bytes) -> tuple[str, str]:
    """(mime type, extension) of a PNG, JPEG or WEBP image, judged by its
    content, not its name. Raises ValueError for anything else."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = img.format
            img.verify()
    except Exception as e:
        raise ValueError("not a readable image") from e
    if fmt not in IMAGE_TYPES:
        raise ValueError(f"unsupported image type {fmt}")
    return IMAGE_TYPES[fmt]


def _image_from_reply(reply: AIMessage) -> bytes | None:
    """Gemini returns images as `image_url` blocks holding a base64 data URL.
    Standard `image` blocks with `base64` are accepted too."""
    blocks = reply.content if isinstance(reply.content, list) else []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "image_url":
            url = block["image_url"]["url"] if isinstance(block["image_url"], dict) else block["image_url"]
            if url.startswith("data:image/"):
                return base64.b64decode(url.split(",", 1)[1])
        if block.get("type") == "image" and block.get("base64"):
            return base64.b64decode(block["base64"])
    return None


def to_png(data: bytes, *, transparent: bool = False) -> bytes:
    """Re-encode as PNG. Also proves the bytes are a real image."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            if transparent:
                img = img.convert("RGBA")
                min_alpha, max_alpha = img.getchannel("A").getextrema()
                if min_alpha >= 16 or max_alpha < 16:
                    raise GenerationFailed("Image model returned no visible icon on a transparent background")
            buf = io.BytesIO()
            img.save(buf, "PNG")
            return buf.getvalue()
    except GenerationFailed:
        raise
    except Exception as e:
        raise GenerationFailed("Image model returned an unreadable image") from e


async def generate_image(
    model, prompt: str, references: list[Reference], *, transparent_aspect_ratio: str | None = None
) -> bytes:
    """Ask the image model for one picture, guided by `references`. Returns PNG bytes.

    Each reference is preceded by its note, so the model knows what it's for."""
    content: list[dict] = [{"type": "text", "text": prompt}]
    for ref in references:
        if ref.note:
            content.append({"type": "text", "text": ref.note})
        data_url = f"data:{ref.mime};base64,{base64.b64encode(ref.data).decode()}"
        content.append({"type": "image_url", "image_url": {"url": data_url}})
    message = HumanMessage(content=content)
    image_options = {}
    if transparent_aspect_ratio is not None:
        image_options["image_config"] = {
            "aspect_ratio": transparent_aspect_ratio,
            "background": "TRANSPARENT",
        }
    try:
        reply = await model.ainvoke([message], **image_options)
    except Exception as e:
        log.warning("Image model call failed: %r", e)
        raise GenerationFailed(f"Image model error: {type(e).__name__}") from e
    image = _image_from_reply(reply)
    if image is None:
        text = reply.text if isinstance(reply.text, str) else ""
        log.warning("Image model replied without an image: %s", text[:300])
        raise GenerationFailed("Image model replied without an image")
    return to_png(image, transparent=transparent_aspect_ratio is not None)
