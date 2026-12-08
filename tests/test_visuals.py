import pytest

from nopitools.images import TemplateError
from nopitools.visuals import load_catalog, parse_label, write_label

from .fakes import png_bytes


def test_parse_label_with_header():
    label = parse_label("---\nonly_on_request: true\n---\nBig illustration.\n")
    assert label.description == "Big illustration."
    assert label.only_on_request is True


def test_parse_label_without_header():
    label = parse_label("Small winking face.")
    assert (label.description, label.only_on_request) == ("Small winking face.", False)


def test_write_then_parse_round_trips(tmp_path):
    path = tmp_path / "x.md"
    write_label(path, "Logo, top right.", only_on_request=True)
    label = parse_label(path.read_text())
    assert (label.description, label.only_on_request) == ("Logo, top right.", True)


def make(folder, name, label="A thing.", data=None):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.png").write_bytes(data if data is not None else png_bytes())
    if label is not None:
        (folder / f"{name}.md").write_text(label)


def test_catalog_lists_labelled_images(tmp_path):
    make(tmp_path, "wink", "Winking face.")
    make(tmp_path, "pointing", "---\nonly_on_request: true\n---\nPointing down.")
    catalog = load_catalog(tmp_path)
    assert sorted(catalog) == ["pointing", "wink"]
    assert catalog["wink"].description == "Winking face."
    assert catalog["pointing"].only_on_request
    assert catalog["wink"].mime == "image/png"


def test_missing_folder_is_an_empty_catalog(tmp_path):
    assert load_catalog(tmp_path / "nope") == {}


def test_image_without_label_is_a_setup_error(tmp_path):
    make(tmp_path, "wink", label=None)
    with pytest.raises(TemplateError, match="wink"):
        load_catalog(tmp_path)


def test_empty_label_is_a_setup_error(tmp_path):
    make(tmp_path, "wink", label="---\nonly_on_request: false\n---\n   ")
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
