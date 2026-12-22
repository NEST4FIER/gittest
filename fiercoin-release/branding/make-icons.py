#!/usr/bin/env python3
"""Makes every FierCoin icon from logo.svg and logo-small.svg, and puts each one where it is used.

    python3 make-icons.py

The rule: logo.svg from 65 px up, logo-small.svg at 64 px and below, counted in the size it is SEEN at
(a 192 px launcher icon is seen at 48, so it gets the small logo).
Needs: node with playwright, and Pillow with numpy.
"""
import os
import subprocess
import tempfile

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SITE = "fiercoin-site"
WEB = "fiercoin-release/explorer/web"
WALLET = WEB + "/wallet"
APP = "fiercoin-release/android-app"
MIPMAPS = [("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192)]
BIG, SMALL = "logo", "logo-small"


def onyx_tile(coin, size, scale=0.82):
    """A solid square, black with a soft gold glow behind the coin. Home-screen icons may not be see-through."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    middle = (size - 1) / 2.0
    r = np.sqrt((x - middle) ** 2 + (y - middle) ** 2) / (size / 2.0)
    glow = (np.clip(1.0 - r / 0.95, 0, 1) ** 1.6 * 0.20)[..., None]
    rgb = np.array([6, 6, 5], np.float32) * (1 - glow) + np.array([242, 193, 78], np.float32) * glow
    tile = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    d = int(round(size * scale))
    tile.alpha_composite(coin.resize((d, d), Image.LANCZOS), ((size - d) // 2, (size - d) // 2))
    return tile.convert("RGB")


def silhouette(coin, size, diameter):
    """White on see-through, for Android's status bar: the gold ring and F stay, the dark middle goes."""
    a = np.asarray(coin.resize((diameter, diameter), Image.LANCZOS)).astype(np.float32)
    light = 0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2]
    out = np.full((diameter, diameter, 4), 255, np.uint8)
    out[..., 3] = np.clip(a[..., 3] * np.clip((light - 55.0) / 60.0, 0, 1), 0, 255).astype(np.uint8)
    canvas = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    canvas.alpha_composite(Image.fromarray(out, "RGBA"), ((size - diameter) // 2, (size - diameter) // 2))
    return canvas


def main():
    wanted = {(SMALL, px) for _, px in MIPMAPS} | {(SMALL, 32), (SMALL, 336), (SMALL, 768), (BIG, 192), (BIG, 256), (BIG, 512), (BIG, 1024)}
    with tempfile.TemporaryDirectory() as tmp:
        jobs = ["%s:%d" % (os.path.join(HERE, name + ".svg"), px) for name, px in sorted(wanted)]
        subprocess.run(["node", os.path.join(HERE, "render-logo.js"), tmp] + jobs, check=True)
        pic = {(name, px): Image.open(os.path.join(tmp, "%s-%d.png" % (name, px))).convert("RGBA").copy() for name, px in wanted}

    icons = {
        SITE + "/logo-32.png": pic[SMALL, 32],
        SITE + "/logo-192.png": pic[BIG, 192],
        SITE + "/logo.png": pic[BIG, 512],
        WEB + "/logo-32.png": pic[SMALL, 32],
        WEB + "/logo-192.png": pic[BIG, 192],
        WEB + "/logo.png": pic[BIG, 256],
        WALLET + "/logo-32.png": pic[SMALL, 32],
        WALLET + "/coin.png": pic[BIG, 192],
        WALLET + "/icon-180.png": onyx_tile(pic[SMALL, 768], 180),
        WALLET + "/icon-192.png": onyx_tile(pic[SMALL, 768], 192),
        WALLET + "/icon-512.png": onyx_tile(pic[BIG, 1024], 512),
        APP + "/assets/logo.png": pic[BIG, 256],
        APP + "/res/drawable/ic_stat.png": silhouette(pic[SMALL, 336], 96, 84),
    }
    for folder, px in MIPMAPS:
        icons[APP + "/res/mipmap-%s/ic_launcher.png" % folder] = pic[SMALL, px]
    for path, image in icons.items():
        full = os.path.join(REPO, path)
        image.save(full, optimize=True)
        print("%-62s %4d px  %6.1f KB" % (path, image.width, os.path.getsize(full) / 1024))


if __name__ == "__main__":
    main()
