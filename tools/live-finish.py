"""Makes the pictures for the living landscape from what wallpaper.c has measured.

  gcc -O3 -ffast-math -fopenmp tools/wallpaper.c -o w -lm
  ./w 2560 1600 3 2 live 0 > day.raw          (light: 2 night, 1 low sun, 3 day, 4 overcast. Season: 0 winter, 1 spring, 2 summer, 3 autumn)
  python3 tools/live-finish.py 2560 1600 day.raw out/day.jpg 3 [out/map.webp]
"""
import sys
import cv2
import numpy as np
W, H, raw, out, mode = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5]
q = np.fromfile(raw, np.float32).reshape(H, W, 6)
a, none = q[..., :3].copy(), q[..., 0] < 0
# where there is no land, the nearest land goes on a little: then no edge gets a wrong colour
a[none] = 0
w = (~none).astype(np.float32)
fill, seen = a.copy(), w.copy()
for k in (3, 9, 27, 81, 243, 511):
    n = cv2.blur(w, (k, k)); c = cv2.blur(a, (k, k)) / np.maximum(n, 1e-6)[..., None]
    m = (seen == 0) & (n > 1e-4); fill[m] = c[m]; seen[m] = 1
a = fill * {"1": 1.05, "2": 2.0, "3": .92, "4": .95}[mode]
s = W / 1920
b = np.clip(a - .75, 0, 3)
a = a * .96 + sum(cv2.GaussianBlur(b, (0, 0), k * s) for k in (4, 14)) * .2
a = np.clip((a * (2.51 * a + .03)) / (a * (2.43 * a + .59) + .14), 0, 1) ** (1 / 2.2)
l = a.mean(2, keepdims=True)
a = np.clip(l + (a - l) * 1.10, 0, 1)
cv2.imwrite(out, (a[..., ::-1] * 255 + .5).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 84, cv2.IMWRITE_JPEG_PROGRESSIVE, 1])
if len(sys.argv) > 6:
    cv2.imwrite(sys.argv[6], (np.clip(q[..., 5:2:-1], 0, 1) * 255 + .5).astype(np.uint8), [cv2.IMWRITE_WEBP_QUALITY, 101])
