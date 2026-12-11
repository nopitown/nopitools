"""Icon me: new icons of the author's character, in the style of fixed reference images."""

from pathlib import Path

from langchain_core.tools import tool

from ..config import Settings
from ..core.agent import run_agent
from ..core.images import GenerationFailed, Reference, TemplateError, generate_image, image_files, load_reference

REFERENCES_DIR = "icon-references"

SYSTEM_PROMPT = """You create small website icons of one cartoon character.

The image model always receives reference images of the character, so you never need
to describe its face in detail. You get a numbered list of variations. For each one,
call `generate_icon` exactly once with its index and an image prompt. Each prompt should:
- ask for the same character, colours and drawing style as the reference images
- show the requested variation clearly
- use a simple composition with a clear silhouette and transparent margins

Never call `generate_icon` twice for the same index. When every variation is done
(or has failed), reply with a one-line summary."""


async def run_icon_me(
    text_model,
    image_model,
    references: list[Reference],
    variations: list[str],
    out_dir: Path,
    settings: Settings,
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [out_dir / f"icon-{i + 1}.png" for i in range(len(variations))]
    attempted: set[int] = set()

    @tool
    async def generate_icon(variation_index: int, prompt: str) -> str:
        """Generate the icon for one variation, using the reference illustration."""
        # The tool enforces the budget, not the prompt: only indexes that were
        # paid for, and each one only once.
        if not 0 <= variation_index < len(variations):
            return f"Refused: index must be between 0 and {len(variations) - 1}."
        if variation_index in attempted:
            return f"Refused: variation {variation_index} was already attempted."
        attempted.add(variation_index)
        try:
            png = await generate_image(
                image_model, prompt, references, transparent_aspect_ratio=settings.image_aspect_ratio
            )
        except GenerationFailed as e:
            return f"Failed: {e}"
        paths[variation_index].write_bytes(png)
        return f"Saved icon for variation {variation_index}."

    task = "Variations:\n" + "\n".join(f"{i}. {v}" for i, v in enumerate(variations))
    await run_agent(text_model, [generate_icon], SYSTEM_PROMPT, task, settings)

    missing = [p.name for p in paths if not p.is_file()]
    if missing:
        raise GenerationFailed(f"Not generated: {', '.join(missing)}")
    return paths


def load_icon_references(templates_dir: Path) -> list[Reference]:
    """Every image in templates/icon-references/. Raises TemplateError if there are none."""
    paths = image_files(templates_dir / REFERENCES_DIR)
    if not paths:
        raise TemplateError(f"No images in templates/{REFERENCES_DIR}/")
    note = "Reference image of the character (style and look to match):"
    return [load_reference(p, note) for p in paths]
