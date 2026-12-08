"""Draws the placeholder images in examples/templates/.

They only show which files go where. Replace them with your own artwork.
Run: uv run python examples/make_example_images.py
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).parent / "templates"
TEAL, ORANGE, WHITE, GREY = "#0F2A2E", "#F28C38", "#FFFFFF", "#9FB3B6"
CARD, TILE = "#173A40", "#21474E"
SKIN, HAIR, LINE = "#F6CDB5", "#3B3B58", "#222222"


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.load_default(size=size)


def face(expression: str, side: int = 384) -> Image.Image:
    """A simple round cartoon face on a transparent background."""
    img = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = side / 384
    w = int(8 * s)
    d.ellipse([60 * s, 70 * s, 324 * s, 334 * s], fill=SKIN, outline=LINE, width=w)  # head
    d.chord([60 * s, 60 * s, 324 * s, 250 * s], 180, 360, fill=HAIR, outline=LINE, width=w)  # hair
    # eyes
    for x in (150, 234):
        if expression == "happy":
            d.arc([(x - 22) * s, 190 * s, (x + 22) * s, 230 * s], 200, 340, fill=LINE, width=w)
        else:
            d.ellipse([(x - 10) * s, 195 * s, (x + 10) * s, 220 * s], fill=LINE)
    # mouth
    if expression == "happy":
        d.arc([150 * s, 230 * s, 234 * s, 290 * s], 20, 160, fill=LINE, width=w)
    else:  # thinking
        d.line([165 * s, 272 * s, 220 * s, 262 * s], fill=LINE, width=w)
        d.ellipse([300 * s, 70 * s, 330 * s, 100 * s], fill=ORANGE)
        d.ellipse([330 * s, 40 * s, 350 * s, 60 * s], fill=ORANGE)
    return img


def reference(side: int = 768) -> Image.Image:
    """An example infographic laid out as examples/templates/infographic/template.md describes."""
    img = Image.new("RGB", (side, side), TEAL)
    d = ImageDraw.Draw(img)
    m = 46
    d.text((side - m, m), "alexwrites", font=font(26), fill=WHITE, anchor="ra")
    d.text((m, 70), "WHAT I LEARNED -", font=font(20), fill=GREY)
    d.text((m, 105), "Caching cut our", font=font(46), fill=WHITE)
    d.text((m, 160), "API bill in half", font=font(46), fill=ORANGE)
    small = face("happy", 56)
    end = m + int(d.textlength("API bill in half", font=font(46)))
    img.paste(small, (end + 10, 160), small)
    cards = [
        ("Cache the slow 5%", "Three endpoints made most of the cost."),
        ("Short TTLs are enough", "60 seconds removed 80% of repeat calls."),
        ("Measure before and after", "The bill dropped from $900 to $430."),
    ]
    y = 250
    for title, line in cards:
        d.rounded_rectangle([m, y, side - m, y + 120], radius=14, fill=CARD)
        d.rectangle([m, y, m + 6, y + 120], fill=ORANGE)
        d.rounded_rectangle([m + 28, y + 30, m + 88, y + 90], radius=12, fill=TILE)
        d.ellipse([m + 46, y + 48, m + 70, y + 72], outline=ORANGE, width=4)
        d.text((m + 110, y + 28), title, font=font(28), fill=WHITE)
        d.text((m + 110, y + 70), line, font=font(22), fill=GREY)
        y += 140
    d.text((side // 2, side - 50), "Read more at alexwrites.dev", font=font(22), fill=GREY, anchor="mm")
    return img


def main() -> None:
    (ROOT / "infographic" / "faces").mkdir(parents=True, exist_ok=True)
    (ROOT / "icon-references").mkdir(parents=True, exist_ok=True)
    reference().save(ROOT / "infographic" / "reference.png", optimize=True)
    for expression in ("happy", "thinking"):
        img = face(expression).quantize(256, method=Image.Quantize.FASTOCTREE)
        img.save(ROOT / "infographic" / "faces" / f"{expression}.png", optimize=True)
        img.save(ROOT / "icon-references" / f"{expression}.png", optimize=True)


if __name__ == "__main__":
    main()
