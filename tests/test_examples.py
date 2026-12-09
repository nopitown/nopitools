"""The example templates must keep working with the code, since new readers start from them."""

from pathlib import Path

from nopitools.icon_me.run import load_icon_references
from nopitools.post_me.run import LINKEDIN_TEMPLATE, load_infographic

EXAMPLES = Path(__file__).parent.parent / "examples" / "templates"


def test_example_icon_references_load():
    assert len(load_icon_references(EXAMPLES)) >= 1


def test_example_infographic_loads():
    infographic = load_infographic(EXAMPLES)
    assert infographic.templates and infographic.accessories and infographic.instructions.strip()


def test_example_linkedin_guide_exists():
    assert (EXAMPLES / LINKEDIN_TEMPLATE).read_text().strip()
