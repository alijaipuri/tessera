"""Draw the Tessera mark (four tiles at 45°, the top one solid brass) as app icons for Android and iOS."""
import os
import sys

from PIL import Image, ImageDraw

BRASS = (184, 151, 94, 255)
NAVY = (9, 13, 21, 255)


def mark(size, extent, bg=None, radius=0):
    S = 4                                                   # supersample, then downscale
    im = Image.new("RGBA", (size * S, size * S), (0, 0, 0, 0) if bg is None else bg)
    if bg is not None and radius:
        m = Image.new("L", im.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, im.size[0] - 1, im.size[1] - 1], radius * S, fill=255)
        im.putalpha(m)
    L = int(extent * S / 1.4142)                            # unrotated grid side so the diamond spans `extent`
    g = Image.new("RGBA", (L, L), (0, 0, 0, 0))
    d = ImageDraw.Draw(g)
    gap = int(L * 0.1)
    t = (L - gap) // 2
    w = max(2, int(L * 0.045))
    for i, (x, y) in enumerate([(0, 0), (t + gap, 0), (0, t + gap), (t + gap, t + gap)]):
        if i == 0:
            d.rectangle([x, y, x + t, y + t], fill=BRASS)  # top-left before rotation = top after
        else:
            d.rectangle([x + w // 2, y + w // 2, x + t - w // 2, y + t - w // 2], outline=BRASS, width=w)
    g = g.rotate(-45, resample=Image.BICUBIC, expand=True)
    im.alpha_composite(g, ((im.size[0] - g.size[0]) // 2, (im.size[1] - g.size[1]) // 2))
    return im.resize((size, size), Image.LANCZOS)


def android(res):
    for dpi, px in {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}.items():
        os.makedirs(f"{res}/mipmap-{dpi}", exist_ok=True)
        mark(px, int(px * 0.55), NAVY, radius=int(px * 0.2)).save(f"{res}/mipmap-{dpi}/ic_launcher.png")
        fg = 108 * px // 48
        mark(fg, int(fg * 0.42)).save(f"{res}/mipmap-{dpi}/ic_launcher_foreground.png")


def ios(path):
    mark(1024, 560, NAVY).convert("RGB").save(path)          # iOS: opaque, square; the system rounds it


if __name__ == "__main__":
    android(sys.argv[1]) if sys.argv[2] == "android" else ios(sys.argv[1])
