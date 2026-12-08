"""The example templates must keep working with the code, since new readers start from them."""

from pathlib import Path

from nopitools.icon_me import load_icon_references
from nopitools.post_me import LINKEDIN_TEMPLATE, load_infographic_template

EXAMPLES = Path(__file__).parent.parent / "examples" / "templates"


def test_example_icon_references_load():
    assert len(load_icon_references(EXAMPLES)) >= 1


def test_example_infographic_template_loads():
    template = load_infographic_template(EXAMPLES)
    assert template.references and template.accessories and template.description.strip()


def test_example_linkedin_guide_exists():
    assert (EXAMPLES / LINKEDIN_TEMPLATE).read_text().strip()
