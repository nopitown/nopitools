"""Labelled images an infographic can use: references (example layouts) and accessories.

Each image sits next to a Markdown label with the same name:

    wink.png
    wink.md      ---
                 only_on_request: false
                 ---
                 Small winking face. Next to the headline, for playful posts.

The agent chooses from the labels (text only); image bytes are read only for
the visuals it picked.
"""

import base64
from dataclasses import dataclass
from pathlib import Path

from langchain_core.messages import HumanMessage

from .images import Reference, TemplateError, image_files, image_type


@dataclass(frozen=True)
class Label:
    description: str
    only_on_request: bool = False


@dataclass(frozen=True)
class Visual:
    name: str
    path: Path
    mime: str
    description: str
    only_on_request: bool

    def reference(self, note: str) -> Reference:
        """Reads the image, ready to send to the image model."""
        return Reference(self.path.read_bytes(), self.mime, note)


def parse_label(text: str) -> Label:
    only_on_request = False
    body = text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            for line in parts[1].splitlines():
                key, _, value = line.partition(":")
                if key.strip() == "only_on_request":
                    only_on_request = value.strip().lower() in ("true", "yes", "1")
            body = parts[2]
    return Label(body.strip(), only_on_request)


def write_label(path: Path, description: str, only_on_request: bool = False) -> None:
    header = f"---\nonly_on_request: {'true' if only_on_request else 'false'}\n---\n"
    path.write_text(header + description.strip() + "\n")


def load_catalog(folder: Path) -> dict[str, Visual]:
    """Every labelled image in `folder`, by name. Raises TemplateError for an
    image that is broken or has no label."""
    catalog = {}
    for path in image_files(folder):
        label_path = path.with_suffix(".md")
        where = f"{folder.name}/{path.name}"
        if not label_path.is_file():
            raise TemplateError(f"{where} has no label: run `nopitools-assets label` or add {path.stem}.md")
        label = parse_label(label_path.read_text())
        if not label.description:
            raise TemplateError(f"{where} has an empty label in {path.stem}.md")
        try:
            mime, _ = image_type(path.read_bytes())
        except ValueError:
            raise TemplateError(f"{where} is not a PNG, JPEG or WEBP image") from None
        catalog[path.stem] = Visual(path.stem, path, mime, label.description, label.only_on_request)
    return catalog


LABEL_PROMPTS = {
    "accessory": (
        "This image is an accessory that may be added to an infographic, such as a face, "
        "mascot, logo or illustration. In one or two short sentences, say what it shows "
        "(including any expression or mood) and when it would fit an infographic. "
        "Reply with only those sentences."
    ),
    "reference": (
        "This image is an example infographic used as a layout reference. In one or two "
        "short sentences, describe its layout and what makes it distinct (for example, "
        "whether it includes a large illustration), so someone can choose between "
        "several references. Reply with only those sentences."
    ),
}


async def draft_label(model, image: Reference, kind: str) -> str:
    """Asks a vision-capable text model to describe the image for the catalog."""
    data_url = f"data:{image.mime};base64,{base64.b64encode(image.data).decode()}"
    reply = await model.ainvoke(
        [HumanMessage(content=[
            {"type": "text", "text": LABEL_PROMPTS[kind]},
            {"type": "image_url", "image_url": {"url": data_url}},
        ])]
    )
    text = reply.text if isinstance(reply.text, str) else str(reply.content)
    return text.strip()
