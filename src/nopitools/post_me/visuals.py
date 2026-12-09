"""Labelled images an infographic can use: templates and accessories.

An accessory is an image with a Markdown label of the same name:

    accessories/wink.png
    accessories/wink.md      Small winking face. Next to the headline, for playful posts.

A template is a folder with an example image and its own instructions. The front
matter can give a one-line summary and the accessories it can't do without, which
are always sent with it:

    templates/with-illustration/reference.webp
    templates/with-illustration/instructions.md
        ---
        summary: Plain layout plus a big illustration top right.
        requires: [pointing]
        ---
        ## Layout, top to bottom
        ...

The agent chooses extra accessories from the labels (text only); image bytes
are read only for the visuals that are used.
"""

import base64
import re
from dataclasses import dataclass
from pathlib import Path

from langchain_core.messages import HumanMessage

from ..core.images import Reference, TemplateError, image_files, image_type


@dataclass(frozen=True)
class Label:
    description: str
    requires: tuple[str, ...] = ()
    summary: str = ""


@dataclass(frozen=True)
class Visual:
    name: str
    path: Path
    mime: str
    description: str  # an accessory's label, or a template's instructions
    requires: tuple[str, ...] = ()
    summary: str = ""

    def reference(self, note: str) -> Reference:
        """Reads the image, ready to send to the image model."""
        return Reference(self.path.read_bytes(), self.mime, note)

    def data_url(self) -> str:
        """The image as a data URL, ready for an <img src>."""
        return f"data:{self.mime};base64,{base64.b64encode(self.path.read_bytes()).decode()}"


FRONT_MATTER = re.compile(r"\A---[ \t]*\n(.*?)^---[ \t]*(?:\n|\Z)", re.DOTALL | re.MULTILINE)
RETIRED_KEYS = {
    "only_on_request": "only_on_request is no longer supported: remove it and list the accessory "
    "in the `requires` of the templates that need it",
}


def _names(value: str) -> list[str]:
    return [n.strip().strip("'\"") for n in value.strip().strip("[]").split(",") if n.strip().strip("'\"")]


def parse_label(text: str) -> Label:
    """Splits the optional front matter (between two lines that are exactly `---`)
    from the description. `requires` may be inline (`[a, b]`) or a YAML list of
    `- name` lines; repeated names are dropped. Raises TemplateError for a key
    that is no longer supported."""
    requires: list[str] = []
    summary = ""
    body = text
    match = FRONT_MATTER.match(text)
    if match:
        key = None
        for line in match.group(1).splitlines():
            stripped = line.strip()
            if stripped.startswith("- ") and key == "requires":
                requires += _names(stripped[2:])
                continue
            key, _, value = line.partition(":")
            key = key.strip()
            if key in RETIRED_KEYS:
                raise TemplateError(RETIRED_KEYS[key])
            if key == "requires":
                requires += _names(value)
            elif key == "summary":
                summary = value.strip()
        body = text[match.end():]
    return Label(body.strip(), tuple(dict.fromkeys(requires)), summary)


def write_label(
    path: Path, description: str, requires: tuple[str, ...] | list[str] = (), summary: str = ""
) -> None:
    header = ""
    if summary:
        header += f"summary: {' '.join(summary.split())}\n"
    if requires:
        header += f"requires: [{', '.join(dict.fromkeys(requires))}]\n"
    description = description.strip()
    # A description that starts with `---` would be read as front matter, so it gets an (empty) one.
    if header or description.startswith("---"):
        description = f"---\n{header}---\n{description}"
    path.write_text(description + "\n")


def _parse(path: Path, where: str) -> Label:
    try:
        return parse_label(path.read_text())
    except TemplateError as e:
        raise TemplateError(f"{where}: {e}") from None


def load_catalog(folder: Path) -> dict[str, Visual]:
    """Every labelled image in `folder`, by name. Raises TemplateError for an
    image that is broken or has no label."""
    catalog = {}
    for path in image_files(folder):
        label_path = path.with_suffix(".md")
        where = f"{folder.name}/{path.name}"
        if not label_path.is_file():
            raise TemplateError(f"{where} has no label: run `nopitools-assets label` or add {path.stem}.md")
        label = _parse(label_path, f"{folder.name}/{label_path.name}")
        if not label.description:
            raise TemplateError(f"{where} has an empty label in {path.stem}.md")
        try:
            mime, _ = image_type(path.read_bytes())
        except ValueError:
            raise TemplateError(f"{where} is not a PNG, JPEG or WEBP image") from None
        catalog[path.stem] = Visual(path.stem, path, mime, label.description, label.requires, label.summary)
    return catalog


TEMPLATE_IMAGE = "reference"
TEMPLATE_INSTRUCTIONS = "instructions.md"


def template_image(folder: Path) -> Path | None:
    """The template's example image: reference.png, .jpg, .jpeg or .webp."""
    return next((p for p in image_files(folder) if p.stem == TEMPLATE_IMAGE), None)


def load_templates(folder: Path) -> dict[str, Visual]:
    """Every template folder in `folder`, by name. Raises TemplateError for one
    without an image or instructions."""
    templates = {}
    dirs = sorted(d for d in folder.iterdir() if d.is_dir() and not d.name.startswith(".")) if folder.is_dir() else []
    for d in dirs:
        where = f"templates/{d.name}/"
        image = template_image(d)
        if image is None:
            raise TemplateError(f"{where} has no example image ({TEMPLATE_IMAGE}.webp, .png or .jpg)")
        if not (d / TEMPLATE_INSTRUCTIONS).is_file():
            raise TemplateError(
                f"{where} has no {TEMPLATE_INSTRUCTIONS}: run `nopitools-assets label template {d.name}` or write it"
            )
        label = _parse(d / TEMPLATE_INSTRUCTIONS, f"{where}{TEMPLATE_INSTRUCTIONS}")
        if not label.description:
            raise TemplateError(f"{where}{TEMPLATE_INSTRUCTIONS} is empty")
        try:
            mime, _ = image_type(image.read_bytes())
        except ValueError:
            raise TemplateError(f"{where}{image.name} is not a PNG, JPEG or WEBP image") from None
        templates[d.name] = Visual(d.name, image, mime, label.description, label.requires, label.summary)
    return templates


LABEL_PROMPTS = {
    "accessory": (
        "This image is an accessory that may be added to an infographic, such as a face, "
        "mascot, logo or illustration. In one or two short sentences, say what it shows "
        "(including any expression or mood) and when it would fit an infographic. "
        "Reply with only those sentences."
    ),
    "template": (
        "This image is an example infographic, used as a template for new ones. Write the "
        "instructions an image model needs to build a new infographic with this layout: "
        "each part from top to bottom (what it holds and roughly how much text fits), and "
        "where any faces, drawings or illustrations sit and how big they are. Describe "
        "the structure, not this example's words. Use short Markdown sections. Reply "
        "with only the instructions."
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
