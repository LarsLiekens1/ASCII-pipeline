# ascii_photo.py — photo -> ASCII video, plain (no effect) or with an effect: build, wave or zoom
import cv2
import numpy as np

import ascii_engine as ae

PX_W, PX_H = 4, 8                       # working image: 4x8 px per cell (same 1:2 ratio as 9x18)


def prepare(path, rows):
    # read the photo (the original is never touched), crop the centre and shrink: once, outside the loop
    img = ae.load_image(path)
    img = ae.crop_to_grid(img, ae.COLS, rows)
    return cv2.resize(img, (ae.COLS * PX_W, rows * PX_H), interpolation=cv2.INTER_AREA)


def fade(k, n, sec_in, sec_out):
    # factor 0..1: fade in at the start and out at the end (so the video loops nicely)
    f_in = k / (sec_in * ae.FPS) if sec_in else 1
    f_out = (n - 1 - k) / (sec_out * ae.FPS) if sec_out else 1
    return float(np.clip(min(f_in, f_out), 0, 1))


# ---------------------------------------------------------------- effect 0: plain
def frames_plain(work, n, mode, rng, rows):
    # no effect: the photo simply becomes ASCII and stays like that for the whole video
    grid = ae.image_to_grid(work, ae.COLS, rows, mode)                   # computed once
    for _ in range(n):
        yield grid                                                       # same objects -> rendered only once


# ---------------------------------------------------------------- effect 1: build
def frames_build(work, n, mode, rng, rows):
    idx, colors = ae.image_to_grid(work, ae.COLS, rows, mode)            # the final image: once
    glitch = int(0.3 * ae.FPS)                                           # every cell glitches 0.3 s
    build = 0.45 * n                                                     # building takes 45% of the video
    # moment each cell gets its right character: 55% random + 45% "top to bottom"
    rowpos = np.arange(rows)[:, None] / rows
    appear = glitch + (0.55 * rng.random(idx.shape) + 0.45 * rowpos) * (build - glitch)
    glitch_col = colors * 0.5 + 127                                      # glitch characters: whiter, stand out
    for k in range(n):
        shown = k >= appear                                              # right character is already there
        glitching = (k >= appear - glitch) & ~shown                      # still glitching
        rand = ae.GLITCH_IDX[rng.integers(0, len(ae.GLITCH_IDX), idx.shape)]   # new randomness every frame
        frame_idx = np.where(glitching, rand, np.where(shown, idx, 0))   # 0 = space (still empty)
        col = np.where(glitching[..., None], glitch_col, colors)
        yield frame_idx, col * fade(k, n, 0, 1.0)                        # fade out in the last second


# ---------------------------------------------------------------- effect 2: wave
def frames_wave(work, n, mode, rng, rows):
    h, w = work.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)                       # coordinates: once
    row_y = ys[:, 0]
    amp = 0.04 * w                                                       # max shift: 4% of the width
    waves = 2                                                            # number of waves over the height
    cycles = 2                                                           # whole number -> seamless loop
    for k in range(n):
        phase = 2 * np.pi * cycles * k / n
        shift = amp * np.sin(2 * np.pi * waves * row_y / h - phase)      # one shift per row
        map_x = xs + shift[:, None].astype(np.float32)                   # remap wants float32!
        moved = cv2.remap(work, map_x, ys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        yield ae.image_to_grid(moved, ae.COLS, rows, mode)


# ---------------------------------------------------------------- effect 3: zoom
def frames_zoom(work, n, mode, rng, rows):
    h, w = work.shape[:2]
    cx, cy = w / 2, h / 2
    for k in range(n):
        t = k / max(n - 1, 1)
        e = t * t * (3 - 2 * t)                                          # smoothstep: start and stop slowly
        z = 1 + 0.4 * e                                                  # from 1x to 1.4x
        # affine matrix: scale by z around the centre (cx, cy)
        m = np.float32([[z, 0, cx * (1 - z)], [0, z, cy * (1 - z)]])
        zoomed = cv2.warpAffine(work, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        idx, colors = ae.image_to_grid(zoomed, ae.COLS, rows, mode)
        yield idx, colors * fade(k, n, 0.5, 0.5)                         # fade in and out for the loop


EFFECTS = {"plain": frames_plain, "build": frames_build, "wave": frames_wave, "zoom": frames_zoom}


def photo_to_video(path, out, effect="plain", seconds=12, color="original", seed=None, code=False):
    rows = ae.grid_rows(code)                                            # fewer rows when the code strip is on
    work = prepare(path, rows)
    n = int(round(seconds * ae.FPS))
    rng = np.random.default_rng(seed)                                    # seed = same video when repeated
    grids = EFFECTS[effect](work, n, color, rng, rows)
    return ae.write_video(out, grids, n, effect, __file__ if code else None)
