"""Calls the image model (Nano Banana) and pulls the picture out of its reply."""

import base64
import io

from langchain_core.messages import AIMessage, HumanMessage
from PIL import Image


class GenerationFailed(Exception):
    pass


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


def to_png(data: bytes) -> bytes:
    """Re-encode as PNG. Also proves the bytes are a real image."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            buf = io.BytesIO()
            img.save(buf, "PNG")
            return buf.getvalue()
    except Exception as e:
        raise GenerationFailed("Image model returned an unreadable image") from e


async def generate_image(model, prompt: str, reference: bytes, mime: str) -> bytes:
    """Ask the image model for one picture based on `reference`. Returns PNG bytes."""
    data_url = f"data:{mime};base64,{base64.b64encode(reference).decode()}"
    message = HumanMessage(
        content=[
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": data_url}},
        ]
    )
    try:
        reply = await model.ainvoke([message])
    except Exception as e:
        raise GenerationFailed(f"Image model error: {type(e).__name__}") from e
    image = _image_from_reply(reply)
    if image is None:
        raise GenerationFailed("Image model replied without an image")
    return to_png(image)
