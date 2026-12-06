#!/usr/bin/env python3
"""Draw the TabForge icon and its two edition variants (WIN / LINUX corner badge).

Outputs (committed to the repo, so builds don't need fonts):
  src/tabforge/gui/resources/tabforge{,-win,-linux}.png     256 px, used at runtime
  packaging/icons/tabforge-linux-{48,128,256}.png            hicolor theme icons
  packaging/icons/tabforge-win.ico                           16..256 px, for the exe and installer
  packaging/icons/tabforge-256.png                           plain icon
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "src" / "tabforge" / "gui" / "resources"
OUT = ROOT / "packaging" / "icons"
S = 1024  # draw large, downsample for smooth edges

BADGES = {"win": ("WIN", (0, 120, 212)), "linux": ("LINUX", (105, 180, 46))}


def font(size: int) -> ImageFont.ImageFont:
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf",
              "/System/Library/Fonts/Supplemental/Arial Bold.ttf"):
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default(size=size)


def base() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # background: rounded square with a vertical gradient
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / S
        gd.line([(0, y), (S, y)], fill=(int(28 + 20 * t), int(36 + 18 * t), int(66 + 30 * t), 255))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([24, 24, S - 24, S - 24], radius=190, fill=255)
    img.paste(grad, (0, 0), mask)
    # six tab strings
    for i in range(6):
        y = 250 + i * 100
        d.line([(110, y), (S - 110, y)], fill=(200, 210, 230, 255), width=10 + (5 - i) * 2)
    # bar lines
    for x in (110, S - 110):
        d.line([(x, 250), (x, 750)], fill=(200, 210, 230, 255), width=14)
    # fret numbers in orange "picks"
    f = font(150)
    for (x, row, txt) in ((330, 1, "5"), (560, 3, "7"), (760, 0, "8")):
        y = 250 + row * 100
        d.ellipse([x - 85, y - 85, x + 85, y + 85], fill=(245, 140, 35, 255), outline=(255, 210, 150, 255), width=8)
        d.text((x, y + 4), txt, font=f, fill=(30, 30, 40, 255), anchor="mm")
    return img


def badge(img: Image.Image, text: str, color: tuple[int, int, int]) -> Image.Image:
    img = img.copy()
    d = ImageDraw.Draw(img)
    f = font(190 if len(text) <= 3 else 150)
    w = d.textlength(text, font=f)
    x1, y1 = S - 30, S - 30
    x0, y0 = x1 - w - 90, y1 - 260
    d.rounded_rectangle([x0, y0, x1, y1], radius=70, fill=color + (255,), outline=(255, 255, 255, 255), width=22)
    d.text(((x0 + x1) / 2, (y0 + y1) / 2 + 6), text, font=f, fill=(255, 255, 255, 255), anchor="mm")
    return img


def main() -> None:
    RES.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    b = base()
    b.resize((256, 256), Image.LANCZOS).save(RES / "tabforge.png")
    b.resize((256, 256), Image.LANCZOS).save(OUT / "tabforge-256.png")
    for key, (text, color) in BADGES.items():
        im = badge(b, text, color)
        im.resize((256, 256), Image.LANCZOS).save(RES / f"tabforge-{key}.png")
        if key == "linux":
            for size in (48, 128, 256):
                im.resize((size, size), Image.LANCZOS).save(OUT / f"tabforge-linux-{size}.png")
        else:
            im.resize((256, 256), Image.LANCZOS).save(
                OUT / "tabforge-win.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
            im.resize((256, 256), Image.LANCZOS).save(OUT / "tabforge-win-256.png")
    print("icons written to", RES, "and", OUT)


if __name__ == "__main__":
    main()
