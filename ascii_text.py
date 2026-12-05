# ascii_text.py — text -> ASCII video: big letters made of characters, typewriter, sparkle and rain
# a "|" in the text starts a new line, e.g. "MERRY|XMAS"
import re
import textwrap

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import ascii_engine as ae

STYLES = ["rainbow", "fire", "matrix"]
BOLD_FONTS = [
    "C:/Windows/Fonts/arialbd.ttf",                          # Arial Bold (Windows)
    "C:/Windows/Fonts/consolab.ttf",                         # Consolas Bold (Windows)
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  # fallback (Linux)
    "DejaVuSans-Bold.ttf",
]
LETTER_MIN = 0.08                       # a cell with more coverage than this belongs to a letter


def slug(text):
    # "MERRY|XMAS" -> "merry_xmas" (safe as a file name)
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40] or "text"


def _bold_font(size):
    for path in BOLD_FONTS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    raise RuntimeError("No bold font found")


# ---------------------------------------------------------------- text -> coverage per cell
def text_coverage(text, cols=ae.COLS, rows=ae.MAX_ROWS, margin=6):
    # 1) split into lines: "|" = new line; a long text without "|" is wrapped automatically
    lines = text.split("|") if "|" in text else textwrap.wrap(text, 10) or [text]
    # 2) draw the text big (200 px) in white on black
    font = _bold_font(200)
    line_h = 230
    width = int(max(font.getlength(line) for line in lines)) + 40
    im = Image.new("L", (width, line_h * len(lines) + 40), 0)
    draw = ImageDraw.Draw(im)
    for i, line in enumerate(lines):
        draw.text((width / 2, 20 + line_h * (i + 0.5)), line, font=font, fill=255, anchor="mm")
    bbox = im.getbbox()
    if bbox is None:
        raise ValueError("Text is empty")
    mask = np.asarray(im.crop(bbox), np.float32) / 255
    # 3) how many cells: as wide as possible, but cells are 2x taller than wide
    h, w = mask.shape
    gcols = cols - 2 * margin
    grows = round(h / w * gcols * ae.CELL_W / ae.CELL_H)
    if grows > rows - 2 * margin:                        # too tall -> limit the height instead
        grows = rows - 2 * margin
        gcols = round(w / h * grows * ae.CELL_H / ae.CELL_W)
    # 4) shrink with INTER_AREA: every cell gets the fraction of "ink" inside it (0..1)
    small = cv2.resize(mask, (gcols, grows), interpolation=cv2.INTER_AREA)
    cov = np.zeros((rows, cols), np.float32)
    y0, x0 = (rows - grows) // 2, (cols - gcols) // 2    # centre in the grid
    cov[y0:y0 + grows, x0:x0 + gcols] = small
    return cov


# ---------------------------------------------------------------- colours per style
def color_field(style, t, rows, cols, text_rows, rng):
    # colour (0..255) for every cell at time t (0..1); letters and rain both use it
    yy, xx = np.mgrid[0:rows, 0:cols].astype(np.float32)
    if style == "rainbow":
        # hue shifts over space and time: 2 full turns per video -> seamless loop
        hue = (360 * (0.8 * xx / cols + 0.3 * yy / rows - 2 * t)) % 360
        hsv = np.dstack([hue, np.full_like(hue, 0.9), np.ones_like(hue)]).astype(np.float32)
        return cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB) * 255  # float32 HSV: H 0..360, S and V 0..1
    if style == "fire":
        r0, r1 = text_rows
        heat = np.clip((yy - r0) / max(r1 - r0, 1), 0, 1)                    # 0 at the top, 1 at the bottom
        flicker = 0.18 * np.sin(2 * np.pi * (6 * t + xx / 9 + rng.random((1, cols))))   # per column
        heat = np.clip(0.15 + 0.75 * heat + flicker + 0.12 * rng.random((rows, cols)), 0, 1)
        # red -> orange -> yellow -> almost white
        return np.dstack([np.interp(heat, [0, .35, .7, 1], [150, 255, 255, 255]),
                          np.interp(heat, [0, .35, .7, 1], [10, 70, 180, 245]),
                          np.interp(heat, [0, .35, .7, 1], [0, 0, 20, 150])]).astype(np.float32)
    # matrix: green, a little lighter in a slow diagonal band
    band = 0.5 + 0.5 * np.sin(2 * np.pi * (xx / cols + yy / rows - 2 * t))
    lo, hi = np.array([20, 200, 80], np.float32), np.array([170, 255, 190], np.float32)
    return lo + (hi - lo) * band[..., None].astype(np.float32)


# ---------------------------------------------------------------- the animation
def text_frames(text, n, style, rng, rows=ae.MAX_ROWS, cols=ae.COLS):
    cov = text_coverage(text, cols, rows)
    letter = cov > LETTER_MIN
    # character per letter cell: edges (little ink) get lighter characters, never a space
    letter_idx = ae.RAMP_IDX[np.clip(1 + (cov * (len(ae.RAMP) - 1)).astype(int), 1, len(ae.RAMP) - 1)]
    brightness = (0.55 + 0.45 * cov)[..., None]                     # full cells shine the most
    used_rows, used_cols = np.where(letter.any(1))[0], np.where(letter.any(0))[0]
    text_rows = (used_rows.min(), used_rows.max())
    c0, c1 = used_cols.min(), used_cols.max()

    # typewriter: letters appear from left to right, each cell glitches first
    glitch = int(0.25 * ae.FPS)
    type_end = 0.35 * n
    xpos = (np.arange(cols) - c0) / max(c1 - c0, 1)
    appear = glitch + xpos[None, :] * (type_end - glitch) + rng.random((rows, cols)) * 4

    # rain: every column has a falling "head" with a fading tail
    speeds = rng.integers(1, 4, cols)                               # whole cycles per video -> loops
    offsets = rng.random(cols)
    trail = 14                                                      # tail length in rows
    rain_chars = rng.integers(1, 95, (rows, cols))                  # random printable characters
    row_nr = np.arange(rows)[:, None]

    for k in range(n):
        t = k / n
        # --- background rain (weak) ---
        head = (offsets + speeds * t) % 1 * (rows + trail)
        d = head[None, :] - row_nr                                  # how far behind the head
        rain = np.where((d >= 0) & (d < trail), 1 - d / trail, 0).astype(np.float32) * 0.35
        change = rng.random((rows, cols)) < 0.04                    # 4% of the rain changes character
        rain_chars[change] = rng.integers(1, 95, change.sum())
        # --- letters ---
        shown = letter & (k >= appear)
        glitching = letter & (k >= appear - glitch) & ~shown
        sparkle = shown & (rng.random((rows, cols)) < 0.03)         # ±3% of the letters flicker
        rand = ae.GLITCH_IDX[rng.integers(0, len(ae.GLITCH_IDX), (rows, cols))]
        idx = np.where(rain > 0.02, rain_chars, 0)
        idx = np.where(shown, letter_idx, idx)
        idx = np.where(glitching | sparkle, rand, idx)
        # --- colours ---
        field = color_field(style, t, rows, cols, text_rows, rng)
        colors = field * rain[..., None]
        colors = np.where(shown[..., None], field * brightness, colors)
        colors = np.where((glitching | sparkle)[..., None], field * 0.4 + 150, colors)   # whiter flash
        fade_in = min(1, k / (0.3 * ae.FPS))                        # soft start for the rain
        fade_out = min(1, (n - 1 - k) / ae.FPS)                     # last second: fade out -> loops
        yield idx, colors * min(fade_in, fade_out)


def text_to_video(text, out, style="rainbow", seconds=8, seed=None, code=False, fmt="vertical"):
    n = int(round(seconds * ae.FPS))
    rng = np.random.default_rng(seed)
    size = ae.output_size(fmt)                          # text has no "original" shape -> falls back to vertical
    cols, rows = ae.grid_size(size, code)
    grids = text_frames(text, n, style, rng, rows=rows, cols=cols)
    return ae.write_video(out, grids, n, style, __file__ if code else None, size=size)
