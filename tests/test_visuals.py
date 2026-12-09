import pytest

from nopitools.core.images import TemplateError
from nopitools.post_me.visuals import load_catalog, load_templates, parse_label, write_label

from .fakes import png_bytes


def test_parse_label_with_header():
    label = parse_label("---\nrequires: [pointing, logo]\n---\nLayout with the big illustration.\n")
    assert label.description == "Layout with the big illustration."
    assert label.requires == ("pointing", "logo")


def test_retired_only_on_request_is_a_setup_error(tmp_path):
    # It used to keep an accessory out of ordinary posts; ignoring it would undo that silently.
    make(tmp_path / "acc", "pointing", label="---\nonly_on_request: true\n---\nBig.")
    with pytest.raises(TemplateError, match="acc/pointing.md: only_on_request is no longer supported"):
        load_catalog(tmp_path / "acc")


def test_requires_as_a_yaml_list():
    label = parse_label("---\nsummary: S.\nrequires:\n  - pointing\n  - 'logo'\n---\nBody.")
    assert (label.requires, label.summary, label.description) == (("pointing", "logo"), "S.", "Body.")


def test_repeated_requires_are_dropped():
    assert parse_label("---\nrequires: [pointing, logo, pointing]\n---\nx").requires == ("pointing", "logo")


def test_dashes_inside_the_front_matter_or_body_are_kept(tmp_path):
    path = tmp_path / "x.md"
    write_label(path, "## Layout\n\n---\n\nFooter.", summary="Plain --- no illustration")
    label = parse_label(path.read_text())
    assert (label.summary, label.description) == ("Plain --- no illustration", "## Layout\n\n---\n\nFooter.")


def test_description_starting_with_a_rule_round_trips(tmp_path):
    path = tmp_path / "x.md"
    write_label(path, "---\n\nTop rule.\n\n---\n\nBelow.")
    assert parse_label(path.read_text()).description == "---\n\nTop rule.\n\n---\n\nBelow."


def test_parse_label_without_header():
    label = parse_label("Small winking face.")
    assert (label.description, label.requires) == ("Small winking face.", ())


def test_write_then_parse_round_trips(tmp_path):
    path = tmp_path / "x.md"
    write_label(path, "With the illustration.", requires=["pointing"])
    label = parse_label(path.read_text())
    assert (label.description, label.requires) == ("With the illustration.", ("pointing",))


def test_summary_round_trips(tmp_path):
    path = tmp_path / "x.md"
    write_label(path, "## Layout\n\nThree cards.", requires=["pointing"], summary="Cards plus\na big illustration.")
    label = parse_label(path.read_text())
    assert (label.summary, label.requires, label.description) == (
        "Cards plus a big illustration.", ("pointing",), "## Layout\n\nThree cards."
    )


def test_label_without_requires_has_no_header(tmp_path):
    path = tmp_path / "x.md"
    write_label(path, "Winking face.")
    assert path.read_text() == "Winking face.\n"


def make(folder, name, label="A thing.", data=None):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.png").write_bytes(data if data is not None else png_bytes())
    if label is not None:
        (folder / f"{name}.md").write_text(label)


def test_catalog_lists_labelled_images(tmp_path):
    make(tmp_path, "wink", "Winking face.")
    make(tmp_path, "pointing", "---\nrequires: [wink]\n---\nPointing down.")
    catalog = load_catalog(tmp_path)
    assert sorted(catalog) == ["pointing", "wink"]
    assert catalog["wink"].description == "Winking face."
    assert catalog["pointing"].requires == ("wink",)
    assert catalog["wink"].mime == "image/png"


def test_missing_folder_is_an_empty_catalog(tmp_path):
    assert load_catalog(tmp_path / "nope") == {}


def test_image_without_label_is_a_setup_error(tmp_path):
    make(tmp_path, "wink", label=None)
    with pytest.raises(TemplateError, match="wink"):
        load_catalog(tmp_path)


def test_empty_label_is_a_setup_error(tmp_path):
    make(tmp_path, "wink", label="---\nrequires: [x]\n---\n   ")
    with pytest.raises(TemplateError, match="wink"):
        load_catalog(tmp_path)


def test_broken_image_is_a_setup_error(tmp_path):
    make(tmp_path, "wink", data=b"nope")
    with pytest.raises(TemplateError, match="wink"):
        load_catalog(tmp_path)


def test_image_bytes_are_read_only_when_asked(tmp_path):
    make(tmp_path, "wink")
    visual = load_catalog(tmp_path)["wink"]
    assert visual.reference("note").data == png_bytes()


def make_template(root, name, instructions="## Layout\n\nCards.", image="reference.png"):
    folder = root / name
    folder.mkdir(parents=True)
    if image:
        (folder / image).write_bytes(png_bytes())
    if instructions is not None:
        (folder / "instructions.md").write_text(instructions)


def test_templates_are_folders(tmp_path):
    make_template(tmp_path, "plain")
    make_template(tmp_path, "big", "---\nsummary: With the illustration.\nrequires: [pointing]\n---\nInstructions.")
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "stray.png").write_bytes(png_bytes())  # files next to the folders are ignored
    templates = load_templates(tmp_path)
    assert sorted(templates) == ["big", "plain"]
    big = templates["big"]
    assert (big.summary, big.requires, big.description) == ("With the illustration.", ("pointing",), "Instructions.")
    assert big.path.name == "reference.png" and big.mime == "image/png"


@pytest.mark.parametrize(
    "kw, error",
    [({"image": None}, "no example image"), ({"image": "other.png"}, "no example image"),
     ({"instructions": None}, "no instructions.md"), ({"instructions": "---\nsummary: x\n---\n "}, "empty")],
)
def test_incomplete_template_is_a_setup_error(tmp_path, kw, error):
    make_template(tmp_path, "plain", **kw)
    with pytest.raises(TemplateError, match=error):
        load_templates(tmp_path)


def test_missing_templates_folder_is_empty(tmp_path):
    assert load_templates(tmp_path / "nope") == {}
