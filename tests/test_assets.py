import io

import pytest
from PIL import Image

from nopitools.assets import AssetError, add_asset, main
from nopitools.icon_me import load_icon_references
from nopitools.post_me import load_infographic_template


def write_image(path, size=(1200, 1000), mode="RGBA", fmt="PNG"):
    color = (200, 100, 50, 0) if mode == "RGBA" else (200, 100, 50)
    img = Image.new(mode, size, color)
    # some detail so it isn't a single flat colour
    for x in range(0, size[0], 10):
        img.putpixel((x, size[1] // 2), (0, 0, 0, 255) if mode == "RGBA" else (0, 0, 0))
    img.save(path, fmt)
    return path


def opened(path):
    img = Image.open(path)
    img.load()
    return img


@pytest.mark.parametrize(
    "kind, name, expected",
    [
        ("face", "wink", "infographic/faces/wink.png"),
        ("icon", "wink", "icon-references/wink.png"),
        ("illustration", None, "infographic/illustration.png"),
    ],
)
def test_drawings_become_small_png_with_transparency(tmp_path, kind, name, expected):
    src = write_image(tmp_path / "in.png")
    result = add_asset(src, kind, tmp_path / "templates", name=name)
    assert result.path == tmp_path / "templates" / expected
    img = opened(result.path)
    assert img.format == "PNG"
    assert max(img.size) == 384
    assert img.size == (384, 320)  # aspect ratio kept
    assert img.convert("RGBA").getpixel((0, 0))[3] == 0  # transparency kept
    assert result.after < result.before


def test_reference_becomes_768_webp(tmp_path):
    src = write_image(tmp_path / "ref.png", size=(1080, 1080), mode="RGB")
    result = add_asset(src, "reference", tmp_path / "templates")
    assert result.path == tmp_path / "templates" / "infographic" / "reference.webp"
    img = opened(result.path)
    assert (img.format, img.size) == ("WEBP", (768, 768))


def test_reference_with_illustration(tmp_path):
    src = write_image(tmp_path / "ref.png", size=(1080, 1080), mode="RGB")
    result = add_asset(src, "reference", tmp_path / "templates", with_illustration=True)
    assert result.path.name == "reference-illustration.webp"


def test_small_images_are_not_enlarged(tmp_path):
    src = write_image(tmp_path / "in.png", size=(100, 80))
    result = add_asset(src, "face", tmp_path / "templates", name="tiny")
    assert opened(result.path).size == (100, 80)


def test_replaces_other_reference_formats(tmp_path):
    templates = tmp_path / "templates"
    old = templates / "infographic" / "reference.png"
    old.parent.mkdir(parents=True)
    write_image(old, size=(50, 50), mode="RGB")
    add_asset(write_image(tmp_path / "r.png", mode="RGB"), "reference", templates, force=True)
    assert not old.exists()  # otherwise two references would compete


def test_refuses_to_overwrite_without_force(tmp_path):
    src = write_image(tmp_path / "in.png")
    add_asset(src, "face", tmp_path / "templates", name="wink")
    with pytest.raises(AssetError, match="--force"):
        add_asset(src, "face", tmp_path / "templates", name="wink")
    add_asset(src, "face", tmp_path / "templates", name="wink", force=True)


def test_name_defaults_to_file_name(tmp_path):
    src = write_image(tmp_path / "Eli Happy.png")
    assert add_asset(src, "face", tmp_path / "templates").path.name == "eli-happy.png"


@pytest.mark.parametrize("name", ["../evil", "a/b", ".hidden", ""])
def test_rejects_unsafe_names(tmp_path, name):
    src = write_image(tmp_path / "in.png")
    with pytest.raises(AssetError):
        add_asset(src, "face", tmp_path / "templates", name=name)


def test_rejects_non_images(tmp_path):
    src = tmp_path / "notes.png"
    src.write_text("hello")
    with pytest.raises(AssetError):
        add_asset(src, "face", tmp_path / "templates", name="x")


def test_name_needed_only_for_faces_and_icons(tmp_path):
    src = write_image(tmp_path / "in.png")
    with pytest.raises(AssetError):
        add_asset(src, "illustration", tmp_path / "templates", name="custom")


def test_results_work_with_the_loaders(tmp_path):
    templates = tmp_path / "templates"
    add_asset(write_image(tmp_path / "f.png"), "face", templates, name="happy")
    add_asset(write_image(tmp_path / "i.png"), "icon", templates, name="happy")
    add_asset(write_image(tmp_path / "r.png", mode="RGB"), "reference", templates)
    (templates / "infographic" / "template.md").write_text("layout")
    assert load_icon_references(templates)
    assert load_infographic_template(templates, with_illustration=False).faces


def test_cli(tmp_path, capsys):
    src = write_image(tmp_path / "in.png")
    code = main(["face", str(src), "--name", "wink", "--templates", str(tmp_path / "t")])
    assert code == 0
    out = capsys.readouterr().out
    assert "faces/wink.png" in out and "KB" in out
    assert main(["face", str(src), "--name", "wink", "--templates", str(tmp_path / "t")]) == 1
    assert "--force" in capsys.readouterr().err
