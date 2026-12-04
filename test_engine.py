# test_engine.py — test de engine: één frame per kleurmodus als PNG + een korte mp4
# gebruik: python test_engine.py [pad\naar\foto.jpg]
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

import ascii_engine as ae


def test_image():
    # eigen testbeeld als er geen foto is: kleurverloop + een paar heldere cirkels
    h, w = 1200, 900
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.stack([x / w, y / h, 1 - x / w], axis=2) * 160          # zacht kleurverloop
    for cx, cy, r, col in [(450, 350, 220, (255, 80, 60)), (300, 800, 150, (60, 220, 255)),
                           (650, 850, 120, (255, 230, 60))]:
        cv2.circle(img, (cx, cy), r, col, -1)
    return img.astype(np.uint8)


Path("output").mkdir(exist_ok=True)              # map voor de resultaten
img = ae.load_image(sys.argv[1]) if len(sys.argv) > 1 else test_image()
print(f"bron: {img.shape[1]}x{img.shape[0]} px")

img = ae.crop_to_grid(img)                       # midden uitsnijden naar de rooster-verhouding
rows = ae.rows_for(img)
print(f"rooster: {ae.COLS} kolommen x {rows} rijen")

for mode in ["origineel", "matrix", "wit"]:
    t0 = time.perf_counter()
    idx, colors = ae.image_to_grid(img, ae.COLS, rows, mode)
    frame = ae.render_grid(idx, colors)
    ms = (time.perf_counter() - t0) * 1000
    Image.fromarray(frame).save(f"output/test_{mode}.png")           # Pillow verwacht RGB: klopt
    print(f"{mode:10s} {ms:6.1f} ms/frame   gemiddelde helderheid {frame.mean():5.1f}/255")

# korte video (2 s) om de ffmpeg-pipe te testen: het beeld wordt langzaam helderder
with ae.VideoWriter("output/test.mp4") as vw:
    idx, colors = ae.image_to_grid(img, ae.COLS, rows, "origineel")   # buiten de lus: verandert niet
    for k in range(2 * ae.FPS):
        vw.write(ae.render_grid(idx, colors * (0.5 + 0.5 * k / (2 * ae.FPS))))
print(f"video: output/test.mp4 ({vw.count} frames)")
