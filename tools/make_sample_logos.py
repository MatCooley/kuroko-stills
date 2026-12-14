"""Generate made-up placeholder team logos (512x512 PNG with alpha) for the sample data."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / "assets" / "logos"
FONT = r"C:\Windows\Fonts\BarlowCondensed-Bold.ttf"
TEAMS = {
    "T_Logo_HarbourCityHawks": ("HCH", "#0B2A3C", "#E8B04B"),
    "T_Logo_BaysideBreakers": ("BB", "#1E5B3A", "#F2F2F2"),
}


def logo(text, fill, ink, size=512):
    s = size * 4  # draw large, then downsample for clean anti-aliased edges
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((40, 40, s - 40, s - 40), fill=ink)
    d.ellipse((140, 140, s - 140, s - 140), fill=fill)
    font = ImageFont.truetype(FONT, int(s * 0.36))
    d.text((s / 2, s / 2), text, font=font, fill=ink, anchor="mm")
    return im.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (text, fill, ink) in TEAMS.items():
        p = OUT / f"{name}.png"
        logo(text, fill, ink).save(p)
        print(p)
