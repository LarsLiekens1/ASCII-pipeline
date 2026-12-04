# ascii_foto.py — foto -> geanimeerde ASCII-video met een effect: opbouw, golf of zoom
import time

import cv2
import numpy as np

import ascii_engine as ae

# werkbeeld: 4x8 px per vakje -> 480x848, zelfde 1:2-verhouding als een vakje van 9x18
WORK_W, WORK_H = ae.COLS * 4, ae.MAX_ROWS * 8


def prepare(path):
    # foto inlezen (origineel blijft onaangeroerd), midden uitsnijden en verkleinen: één keer, buiten de lus
    img = ae.load_image(path)
    img = ae.crop_to_grid(img, ae.COLS, ae.MAX_ROWS)
    return cv2.resize(img, (WORK_W, WORK_H), interpolation=cv2.INTER_AREA)


def fade(k, n, sec_in, sec_out):
    # factor 0..1: in- en uitfaden aan begin en einde (zodat de video mooi loopt)
    f_in = k / (sec_in * ae.FPS) if sec_in else 1
    f_out = (n - 1 - k) / (sec_out * ae.FPS) if sec_out else 1
    return float(np.clip(min(f_in, f_out), 0, 1))


# ---------------------------------------------------------------- effect 1: opbouw
def frames_opbouw(work, n, mode, rng):
    idx, colors = ae.image_to_grid(work, ae.COLS, ae.MAX_ROWS, mode)     # het eindbeeld: één keer
    rows, cols = idx.shape
    glitch = int(0.3 * ae.FPS)                                           # elk vakje glitcht 0,3 s
    build = 0.45 * n                                                     # opbouw duurt 45% van de video
    # moment waarop elk vakje zijn juiste teken krijgt: 55% toeval + 45% "van boven naar onder"
    rowpos = np.arange(rows)[:, None] / rows
    appear = glitch + (0.55 * rng.random((rows, cols)) + 0.45 * rowpos) * (build - glitch)
    glitch_col = colors * 0.5 + 127                                      # glitch-tekens: witter, valt op
    for k in range(n):
        shown = k >= appear                                              # juiste teken staat er al
        glitching = (k >= appear - glitch) & ~shown                      # nog bezig met glitchen
        rand = ae.GLITCH_IDX[rng.integers(0, len(ae.GLITCH_IDX), idx.shape)]   # elk frame nieuwe willekeur
        frame_idx = np.where(glitching, rand, np.where(shown, idx, 0))   # 0 = spatie (nog leeg)
        col = np.where(glitching[..., None], glitch_col, colors)
        yield ae.render_grid(frame_idx, col * fade(k, n, 0, 1.0))        # laatste seconde uitfaden


# ---------------------------------------------------------------- effect 2: golf
def frames_golf(work, n, mode, rng):
    h, w = work.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)                       # coördinaten: één keer
    row_y = ys[:, 0]
    amp = 0.04 * w                                                       # max verschuiving: 4% van de breedte
    waves = 2                                                            # aantal golven over de hoogte
    cycles = 2                                                           # geheel getal -> naadloze loop
    for k in range(n):
        phase = 2 * np.pi * cycles * k / n
        shift = amp * np.sin(2 * np.pi * waves * row_y / h - phase)      # één verschuiving per rij
        map_x = xs + shift[:, None].astype(np.float32)                   # remap wil float32!
        moved = cv2.remap(work, map_x, ys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        idx, colors = ae.image_to_grid(moved, ae.COLS, ae.MAX_ROWS, mode)
        yield ae.render_grid(idx, colors)


# ---------------------------------------------------------------- effect 3: zoom
def frames_zoom(work, n, mode, rng):
    h, w = work.shape[:2]
    cx, cy = w / 2, h / 2
    for k in range(n):
        t = k / max(n - 1, 1)
        e = t * t * (3 - 2 * t)                                          # smoothstep: traag starten en stoppen
        z = 1 + 0.4 * e                                                  # van 1x naar 1,4x
        # affiene matrix: schalen met factor z rond het midden (cx, cy)
        m = np.float32([[z, 0, cx * (1 - z)], [0, z, cy * (1 - z)]])
        zoomed = cv2.warpAffine(work, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        idx, colors = ae.image_to_grid(zoomed, ae.COLS, ae.MAX_ROWS, mode)
        yield ae.render_grid(idx, colors * fade(k, n, 0.5, 0.5))         # in- en uitfaden voor de loop


EFFECTS = {"opbouw": frames_opbouw, "golf": frames_golf, "zoom": frames_zoom}


def foto_to_video(path, out, effect="opbouw", duur=12, kleur="origineel", seed=None):
    work = prepare(path)
    n = int(round(duur * ae.FPS))
    rng = np.random.default_rng(seed)                                    # seed = zelfde video bij herhalen
    t0 = time.perf_counter()
    with ae.VideoWriter(out) as vw:
        for k, frame in enumerate(EFFECTS[effect](work, n, kleur, rng)):
            vw.write(frame)
            ae.progress(k, n, t0, effect)
    return out
