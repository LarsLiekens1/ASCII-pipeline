# test_engine.py — test the engine: one frame per colour mode as PNG + a short mp4
# usage: python test_engine.py [path\to\photo.jpg]
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

import ascii_engine as ae


def test_image():
    # our own test image when there is no photo: colour gradient + a few bright circles
    h, w = 1200, 900
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.stack([x / w, y / h, 1 - x / w], axis=2) * 160          # soft gradient
    for cx, cy, r, col in [(450, 350, 220, (255, 80, 60)), (300, 800, 150, (60, 220, 255)),
                           (650, 850, 120, (255, 230, 60))]:
        cv2.circle(img, (cx, cy), r, col, -1)
    return img.astype(np.uint8)


Path("output").mkdir(exist_ok=True)                                 # folder for the results
img = ae.load_image(sys.argv[1]) if len(sys.argv) > 1 else test_image()
print(f"source: {img.shape[1]}x{img.shape[0]} px")

img = ae.crop_to_grid(img)                       # cut the centre to the grid's aspect ratio
rows = ae.MAX_ROWS
print(f"grid: {ae.COLS} columns x {rows} rows")

for mode in ae.COLOR_MODES:
    t0 = time.perf_counter()
    idx, colors = ae.image_to_grid(img, ae.COLS, rows, mode)
    frame = ae.render_grid(idx, colors)
    ms = (time.perf_counter() - t0) * 1000
    Image.fromarray(frame).save(f"output/test_{mode}.png")           # Pillow expects RGB: correct
    print(f"{mode:10s} {ms:6.1f} ms/frame   mean brightness {frame.mean():5.1f}/255")

# short video (2 s) to test the ffmpeg pipe: the image slowly gets brighter
with ae.VideoWriter("output/test.mp4") as vw:
    idx, colors = ae.image_to_grid(img, ae.COLS, rows, "original")    # outside the loop: never changes
    for k in range(2 * ae.FPS):
        vw.write(ae.render_grid(idx, colors * (0.5 + 0.5 * k / (2 * ae.FPS))))
print(f"video: output/test.mp4 ({vw.count} frames)")
