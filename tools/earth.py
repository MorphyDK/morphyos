"""Paints the little map that is wrapped around the globe. Coastlines: Natural Earth (public domain), from the npm package world-atlas.
    python3 earth.py land.geojson out.webp"""
import json, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
W, H = 2048, 1024
g = json.load(open(sys.argv[1])); im = Image.new("L", (W, H)); d = ImageDraw.Draw(im)
for f in g.get("features", [g]):
    G = f.get("geometry", f)
    for poly in (G["coordinates"] if G["type"] == "MultiPolygon" else [G["coordinates"]]):
        for i, ring in enumerate(poly): d.polygon([((x + 180) / 360 * W, (90 - y) / 180 * H) for x, y in ring], fill=0 if i else 255)
rng = np.random.default_rng(5)
def noise(cells, oct=5):
    out = np.zeros((H, W)); amp = 1; tot = 0
    for _ in range(oct):
        a = rng.random((cells, cells * 2)); a = np.concatenate([a[:, -2:], a, a[:, :2]], 1); k = W // (cells * 2)
        b = np.asarray(Image.fromarray((a * 255).astype("uint8")).resize(((cells * 2 + 4) * k, H), Image.BICUBIC), float) / 255
        out += amp * b[:, 2 * k:2 * k + W]; tot += amp; amp *= .55; cells *= 2
    return out / tot
land = np.asarray(im.filter(ImageFilter.GaussianBlur(1)), float)[..., None] / 255
shore = np.asarray(im.filter(ImageFilter.GaussianBlur(14)), float)[..., None] / 255
lat = np.linspace(90, -90, H)[:, None] * np.ones((1, W)); n = noise(8); n2 = noise(16)
C = lambda *c: np.array(c, float)
sea = C(8, 40, 92) + (C(30, 120, 160) - C(8, 40, 92)) * np.clip(shore * 1.5, 0, 1)
dry = np.clip(1 - abs(abs(lat) - 23) / 14 + (n - .5) * 2.2, 0, 1)[..., None]; cold = np.clip((abs(lat) - 56 + (n2 - .5) * 26) / 16, 0, 1)[..., None]
ground = C(58, 140, 70) * (1 - dry) + C(196, 164, 104) * dry; ground = ground * (.8 + .45 * n2[..., None]); ground = ground * (1 - cold) + C(226, 236, 240) * cold
img = sea * (1 - land) + ground * land
ice = np.clip((abs(lat) - 74 + (n - .5) * 12) / 5, 0, 1)[..., None]; img = img * (1 - ice) + C(238, 246, 250) * ice
cl = noise(4, 6); band = .5 + .1 * np.cos(np.radians(lat) * 6); cloud = np.clip((cl * .62 + noise(16, 4) * .38 - 1.13 + band) * 6 + .1, 0, .8)[..., None]
img = img * (1 - cloud) + C(248, 251, 255) * cloud
Image.fromarray(np.clip(img, 0, 255).astype("uint8")).resize((512, 256), Image.LANCZOS).save(sys.argv[2], quality=80, method=6)
