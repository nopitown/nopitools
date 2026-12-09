import pytest
from PIL import Image

from nopitools.assets.cli import AssetError, add_asset, label_asset, main
from nopitools.icon_me.run import load_icon_references
from nopitools.post_me.run import load_infographic
from nopitools.post_me.visuals import load_catalog, parse_label

from .fakes import FakeLabelModel


def write_image(path, size=(1200, 1000), mode="RGBA"):
    color = (200, 100, 50, 0) if mode == "RGBA" else (200, 100, 50)
    img = Image.new(mode, size, color)
    for x in range(0, size[0], 10):  # some detail so it isn't one flat colour
        img.putpixel((x, size[1] // 2), (0, 0, 0, 255) if mode == "RGBA" else (0, 0, 0))
    img.save(path, "PNG")
    return path


def opened(path):
    img = Image.open(path)
    img.load()
    return img


def add_accessories(tmp_path, *names, templates="t"):
    for n in names:
        add_asset(write_image(tmp_path / f"{n}-src.png"), "accessory", tmp_path / templates, name=n, description=n)


def label_of(path):
    """An accessory's label, or the instructions of the template whose image is `path`."""
    md = path.parent / "instructions.md" if path.stem == "reference" else path.with_suffix(".md")
    return parse_label(md.read_text())


# --- optimizing ---

@pytest.mark.parametrize(
    "kind, expected", [("icon", "icon-references/wink.png"), ("accessory", "infographic/accessories/wink.png")]
)
def test_drawings_become_small_png_with_transparency(tmp_path, kind, expected):
    result = add_asset(write_image(tmp_path / "in.png"), kind, tmp_path / "t", name="wink", description="x")
    assert result.path == tmp_path / "t" / expected
    img = opened(result.path)
    assert (img.format, img.size) == ("PNG", (384, 320))  # aspect ratio kept
    assert img.convert("RGBA").getpixel((0, 0))[3] == 0  # transparency kept
    assert result.after < result.before


def test_template_image_becomes_768_webp_in_its_folder(tmp_path):
    src = write_image(tmp_path / "ref.png", size=(1080, 1080), mode="RGB")
    result = add_asset(src, "template", tmp_path / "t", name="plain", description="x")
    assert result.path == tmp_path / "t" / "infographic" / "templates" / "plain" / "reference.webp"
    assert (result.path.parent / "instructions.md").is_file()
    img = opened(result.path)
    assert (img.format, img.size) == ("WEBP", (768, 768))


def test_small_images_are_not_enlarged(tmp_path):
    result = add_asset(write_image(tmp_path / "in.png", size=(100, 80)), "icon", tmp_path / "t", name="tiny")
    assert opened(result.path).size == (100, 80)


def test_replaces_other_formats_of_the_same_name(tmp_path):
    old = tmp_path / "t" / "infographic" / "templates" / "plain" / "reference.png"
    old.parent.mkdir(parents=True)
    write_image(old, size=(50, 50), mode="RGB")
    src = write_image(tmp_path / "r.png", mode="RGB")
    add_asset(src, "template", tmp_path / "t", name="plain", description="x", force=True)
    assert not old.exists()  # otherwise two images would share one label


def test_refuses_to_overwrite_without_force(tmp_path):
    src = write_image(tmp_path / "in.png")
    add_asset(src, "icon", tmp_path / "t", name="wink")
    with pytest.raises(AssetError, match="--force"):
        add_asset(src, "icon", tmp_path / "t", name="wink")
    add_asset(src, "icon", tmp_path / "t", name="wink", force=True)


def test_name_defaults_to_file_name(tmp_path):
    src = write_image(tmp_path / "Eli Happy.png")
    assert add_asset(src, "icon", tmp_path / "t").path.name == "eli-happy.png"


@pytest.mark.parametrize("name", ["../evil", "a/b", ".hidden", ""])
def test_rejects_unsafe_names(tmp_path, name):
    with pytest.raises(AssetError):
        add_asset(write_image(tmp_path / "in.png"), "icon", tmp_path / "t", name=name)


def test_rejects_non_images(tmp_path):
    src = tmp_path / "notes.png"
    src.write_text("hello")
    with pytest.raises(AssetError):
        add_asset(src, "icon", tmp_path / "t", name="x")


# --- labelling ---

def test_description_is_written_as_the_label(tmp_path):
    add_accessories(tmp_path, "pointing")
    result = add_asset(
        write_image(tmp_path / "in.png"), "template", tmp_path / "t", name="with-illustration",
        description="## Layout\n\nCards and a big illustration.", requires=["pointing"], summary="With the illustration.",
    )
    label = label_of(result.path)
    assert (label.description, label.requires, label.summary) == (
        "## Layout\n\nCards and a big illustration.", ("pointing",), "With the illustration."
    )
    assert result.label == "written"


def test_label_drafted_by_the_model_from_the_image(tmp_path):
    model = FakeLabelModel(reply="Small winking face, playful.")
    result = add_asset(write_image(tmp_path / "in.png"), "accessory", tmp_path / "t", name="wink", label_model=model)
    assert label_of(result.path).description == "Small winking face, playful."
    assert result.label == "drafted"
    sent = model.received[0][0].content
    assert any(b.get("type") == "image_url" for b in sent)


def test_no_model_and_no_description_leaves_it_unlabelled(tmp_path):
    result = add_asset(write_image(tmp_path / "in.png"), "accessory", tmp_path / "t", name="wink")
    assert result.label == "missing"
    assert not result.path.with_suffix(".md").exists()


def test_model_failure_still_saves_the_image(tmp_path):
    model = FakeLabelModel(fail=True)
    result = add_asset(write_image(tmp_path / "in.png"), "accessory", tmp_path / "t", name="wink", label_model=model)
    assert result.path.is_file() and result.label == "missing"


def test_icons_have_no_label(tmp_path):
    result = add_asset(write_image(tmp_path / "in.png"), "icon", tmp_path / "t", name="wink", label_model=FakeLabelModel())
    assert result.label == "none" and not result.path.with_suffix(".md").exists()


def test_relabel_an_existing_accessory(tmp_path):
    add_asset(write_image(tmp_path / "in.png"), "accessory", tmp_path / "t", name="wink", description="Old.")
    path = label_asset("accessory", "wink", tmp_path / "t", description="New.")
    assert label_of(path).description == "New."


def test_relabel_keeps_summary_and_requires_unless_given(tmp_path):
    t = tmp_path / "t"
    add_accessories(tmp_path, "pointing", "wink")
    add_asset(write_image(tmp_path / "in.png"), "template", t, name="big", description="Old.",
              requires=["pointing"], summary="Big.")
    path = label_asset("template", "big", t, description="New.")
    assert path == t / "infographic" / "templates" / "big" / "instructions.md"
    label = parse_label(path.read_text())
    assert (label.description, label.requires, label.summary) == ("New.", ("pointing",), "Big.")
    label = parse_label(label_asset("template", "big", t, description="New.", requires=["wink"], summary="S.").read_text())
    assert (label.requires, label.summary) == (("wink",), "S.")


@pytest.mark.parametrize("kw", [{"requires": ["x"]}, {"summary": "x"}])
def test_requires_and_summary_only_for_templates(tmp_path, kw):
    with pytest.raises(AssetError, match="only apply to templates"):
        add_asset(write_image(tmp_path / "in.png"), "accessory", tmp_path / "t", name="wink", **kw)


def test_drafted_template_instructions_use_the_template_prompt(tmp_path):
    model = FakeLabelModel(reply="## Layout\n\nThree cards.")
    result = add_asset(write_image(tmp_path / "in.png", mode="RGB"), "template", tmp_path / "t", name="plain",
                       label_model=model)
    assert result.label == "drafted"
    assert label_of(result.path).description == "## Layout\n\nThree cards."
    prompt = next(b["text"] for b in model.received[0][0].content if b.get("type") == "text")
    assert "instructions" in prompt


def test_force_replacing_a_template_keeps_summary_and_requires(tmp_path):
    t = tmp_path / "t"
    add_accessories(tmp_path, "pointing")
    add_asset(write_image(tmp_path / "a.png"), "template", t, name="big", description="Old.",
              requires=["pointing"], summary="Big.")
    model = FakeLabelModel(reply="Redrafted.")
    result = add_asset(write_image(tmp_path / "b.png"), "template", t, name="big", force=True, label_model=model)
    label = label_of(result.path)
    assert (label.description, label.requires, label.summary) == ("Redrafted.", ("pointing",), "Big.")


@pytest.mark.parametrize("call", ["add", "label"])
def test_unknown_required_accessory_is_refused(tmp_path, call):
    t = tmp_path / "t"
    add_accessories(tmp_path, "pointing")
    add_asset(write_image(tmp_path / "a.png"), "template", t, name="big", description="Old.")
    with pytest.raises(AssetError, match="Unknown accessories: pointng"):
        if call == "add":
            add_asset(write_image(tmp_path / "b.png"), "template", t, name="big", force=True,
                      description="x", requires=["pointing", "pointng"])
        else:
            label_asset("template", "big", t, description="x", requires=["pointng"])
    assert label_of(t / "infographic" / "templates" / "big" / "reference.webp").requires == ()


def test_repeated_required_accessories_are_written_once(tmp_path):
    t = tmp_path / "t"
    add_accessories(tmp_path, "pointing")
    result = add_asset(write_image(tmp_path / "a.png"), "template", t, name="big", description="x",
                       requires=["pointing", "pointing"])
    assert label_of(result.path).requires == ("pointing",)


def test_replaces_an_upper_case_template_image(tmp_path):
    folder = tmp_path / "t" / "infographic" / "templates" / "plain"
    folder.mkdir(parents=True)
    write_image(folder / "reference.PNG", mode="RGB")
    (folder / "instructions.md").write_text("Layout.")
    with pytest.raises(AssetError, match="already exists"):
        add_asset(write_image(tmp_path / "new.png", mode="RGB"), "template", tmp_path / "t", name="plain")
    add_asset(write_image(tmp_path / "new.png", mode="RGB"), "template", tmp_path / "t", name="plain", force=True)
    assert [p.name for p in folder.iterdir() if p.suffix != ".md"] == ["reference.webp"]


def test_relabel_missing_asset_fails(tmp_path):
    with pytest.raises(AssetError):
        label_asset("accessory", "nope", tmp_path / "t", description="x")


def test_results_work_with_the_loaders(tmp_path):
    t = tmp_path / "t"
    add_asset(write_image(tmp_path / "f.png"), "accessory", t, name="happy", description="Happy face.")
    add_asset(write_image(tmp_path / "i.png"), "icon", t, name="happy")
    add_asset(write_image(tmp_path / "r.png", mode="RGB"), "template", t, name="plain", description="Layout.")
    (t / "infographic" / "instructions.md").write_text("Brand.")
    assert load_icon_references(t)
    infographic = load_infographic(t)
    assert list(infographic.accessories) == ["happy"] and list(infographic.templates) == ["plain"]
    assert load_catalog(t / "infographic" / "accessories")["happy"].description == "Happy face."


# --- command line ---

def test_cli(tmp_path, capsys):
    src = write_image(tmp_path / "in.png")
    args = ["accessory", str(src), "--name", "wink", "--description", "Winking face.", "--templates", str(tmp_path / "t")]
    assert main(args) == 0
    out = capsys.readouterr().out
    assert "accessories/wink.png" in out and "KB" in out and "label" in out
    assert main(args) == 1
    assert "--force" in capsys.readouterr().err


def test_cli_label(tmp_path, capsys):
    main(["accessory", str(write_image(tmp_path / "in.png")), "--name", "wink", "--description", "A.",
          "--templates", str(tmp_path / "t")])
    assert main(["label", "accessory", "wink", "--description", "B.", "--templates", str(tmp_path / "t")]) == 0
    assert label_of(tmp_path / "t" / "infographic" / "accessories" / "wink.png").description == "B."


def test_cli_template(tmp_path, capsys):
    t = str(tmp_path / "t")
    add_accessories(tmp_path, "pointing", "logo")
    assert main(["template", str(write_image(tmp_path / "in.png")), "--name", "big", "--description", "A.",
                 "--summary", "Big one.", "--templates", t]) == 0
    assert "templates/big/instructions.md" in capsys.readouterr().out
    assert main(["label", "template", "big", "--description", "B.",
                 "--requires", "pointing", "--requires", "logo", "--templates", t]) == 0
    label = label_of(tmp_path / "t" / "infographic" / "templates" / "big" / "reference.webp")
    assert (label.description, label.requires, label.summary) == ("B.", ("pointing", "logo"), "Big one.")
