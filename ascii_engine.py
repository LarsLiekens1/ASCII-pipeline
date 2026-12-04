# ascii_engine.py — shared render engine: image -> grid of characters -> 1080x1920 frame -> mp4
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg

# --- fixed settings ---
W, H, FPS = 1080, 1920, 30                # 9:16, 30 frames per second
CELL_W, CELL_H = 9, 18                    # one cell = 9x18 px (characters are 2x taller than wide)
COLS = W // CELL_W                        # 120 columns
MAX_ROWS = H // CELL_H                    # 106 rows
RAMP = " .:-=+*#%@"                       # dark -> bright
GLITCH = "#@%&$*+=?!/\\<>"                # random characters for glitch effects
BG = np.array([6, 8, 12], np.float32)     # near-black background
COLOR_MODES = ["original", "matrix", "white"]

FONT_PATHS = [
    "C:/Windows/Fonts/consola.ttf",                          # Consolas (Windows)
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",   # fallback (Linux)
    "DejaVuSansMono.ttf",                                    # fallback: let Pillow search
]


# ---------------------------------------------------------------- glyph atlas
def _load_font():
    # first font that works, at the largest size where a character fits in 9 px
    for path in FONT_PATHS:
        try:
            ImageFont.truetype(path, 10)
        except OSError:
            continue
        size = 10
        while ImageFont.truetype(path, size + 1).getlength("M") <= CELL_W:
            size += 1
        return ImageFont.truetype(path, size)
    raise RuntimeError("No monospace font found (Consolas or DejaVu Sans Mono)")


def _build_atlas():
    # draw every ASCII character 32..126 ONCE as a greyscale mask (0..1) of 9x18 px
    font = _load_font()
    atlas = np.zeros((95, CELL_H, CELL_W), np.float32)
    for i in range(95):
        im = Image.new("L", (CELL_W, CELL_H), 0)
        ImageDraw.Draw(im).text((CELL_W / 2, CELL_H / 2), chr(32 + i), font=font, anchor="mm", fill=255)
        atlas[i] = np.asarray(im, np.float32) / 255
    return atlas


ATLAS = _build_atlas()                    # shape (95, 18, 9): index = ord(char) - 32


def char_idx(text):
    # text -> numpy array of atlas indices (unknown characters become a space)
    return np.array([ord(c) - 32 if 32 <= ord(c) <= 126 else 0 for c in text], np.int32)


RAMP_IDX = char_idx(RAMP)                 # the ramp as atlas indices
GLITCH_IDX = char_idx(GLITCH)


# ---------------------------------------------------------------- reading images
def load_image(path):
    # cv2.imread fails on Windows paths with special characters -> read the bytes and decode ourselves
    data = np.fromfile(str(path), np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"Cannot read image: {path}")
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)          # OpenCV reads BGR, we work in RGB


def crop_to_grid(img, cols=COLS, rows=MAX_ROWS):
    # cut out the centre so the aspect ratio matches the grid IN PIXELS (120*9 x 106*18)
    h, w = img.shape[:2]
    target = (cols * CELL_W) / (rows * CELL_H)           # wanted width / height
    if w / h > target:                                   # too wide -> cut left and right
        nw = int(round(h * target))
        x0 = (w - nw) // 2
        return img[:, x0:x0 + nw]
    nh = int(round(w / target))                          # too tall -> cut top and bottom
    y0 = (h - nh) // 2
    return img[y0:y0 + nh, :]


# ---------------------------------------------------------------- image -> grid
def _colors(small, lum, mode):
    # colour per cell (float32, 0..255) for the chosen colour mode
    l = lum[..., None]
    if mode == "matrix":                                 # dark green -> light green
        lo, hi = np.array([0, 110, 40], np.float32), np.array([190, 255, 190], np.float32)
        return lo + (hi - lo) * l
    if mode == "white":                                  # grey -> white
        return np.float32(120) + np.float32(135) * np.repeat(l, 3, axis=2)
    # original: the photo's own colours, made brighter via HSV
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)         # float32 in: H = 0..360, S and V = 0..1
    hsv[..., 1] = np.clip(hsv[..., 1] * 1.6, 0, 1)       # more saturation
    hsv[..., 2] = 0.35 + 0.65 * hsv[..., 2] ** 0.6       # lift dark areas, at least 35% light
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB) * 255


def image_to_grid(img, cols=COLS, rows=MAX_ROWS, mode="original", smooth=None):
    # RGB image (uint8) -> (atlas indices [rows, cols], colours [rows, cols, 3])
    # smooth: a dict kept between video frames, so the contrast levels change slowly (no flicker)
    small = cv2.resize(img, (cols, rows), interpolation=cv2.INTER_AREA)   # average per cell
    small = small.astype(np.float32) / 255
    lum = small @ np.array([0.299, 0.587, 0.114], np.float32)             # brightness per cell
    lo, hi = np.percentile(lum, 2), np.percentile(lum, 98)                # stretch the contrast
    if smooth is not None:
        if smooth:                                                        # not the first frame
            lo = 0.85 * smooth["lo"] + 0.15 * lo
            hi = 0.85 * smooth["hi"] + 0.15 * hi
        smooth.update(lo=lo, hi=hi)
    lum = np.clip((lum - lo) / max(hi - lo, 1e-3), 0, 1) ** 0.8           # ** 0.8 = lift dark a bit
    idx = RAMP_IDX[np.minimum((lum * len(RAMP)).astype(np.int32), len(RAMP) - 1)]
    return idx, _colors(small, lum, mode).astype(np.float32)


# ---------------------------------------------------------------- grid -> frame
def render_grid(idx, colors, glow=0.8):
    # grid of characters + colours -> full 1080x1920 frame (uint8 RGB)
    rows, cols = idx.shape
    ah, aw = rows * CELL_H, cols * CELL_W
    # 1) grey mask: lay all glyphs side by side (rows, cols, 18, 9) -> (rows*18, cols*9)
    mask = ATLAS[idx].transpose(0, 2, 1, 3).reshape(ah, aw)
    # 2) colour image: stretch every cell to 9x18 px (NEAREST = blocks, no blur)
    col = cv2.resize(colors.astype(np.float32), (aw, ah), interpolation=cv2.INTER_NEAREST)
    # 3) mask x colour = coloured characters
    art = cv2.multiply(col, cv2.merge([mask, mask, mask]))
    if glow > 0:                                                          # glow: add a blurred copy
        art = cv2.scaleAdd(cv2.GaussianBlur(art, (0, 0), 5), glow, art)  # art + glow * blur
    art = cv2.convertScaleAbs(art)                                        # fast to uint8 (clipped at 255)
    frame = np.empty((H, W, 3), np.uint8)
    frame[:] = BG.astype(np.uint8)
    y0, x0 = (H - ah) // 2, (W - aw) // 2                                 # centre vertically
    region = frame[y0:y0 + ah, x0:x0 + aw]
    np.maximum(art, region, out=region)                                   # black becomes background colour
    return frame


# ---------------------------------------------------------------- progress
def progress(k, n, t0, label=""):
    # one line in the terminal that overwrites itself (\r = back to the start of the line)
    done = k + 1
    if done % 5 and done != n:                             # only every 5 frames: less terminal noise
        return
    sec = time.perf_counter() - t0
    eta = sec / done * (n - done)                          # estimated time left
    bar = "#" * int(30 * done / n)
    print(f"\r{label} [{bar:<30}] {done}/{n}  {sec:5.1f}s  ~{eta:4.0f}s left ", end="", flush=True)
    if done == n:
        print()                                            # new line at the end


# ---------------------------------------------------------------- writing video
class VideoWriter:
    # frames as raw bytes through a pipe to ffmpeg -> mp4 (H.264, 30 fps, no sound)
    def __init__(self, path, fps=FPS):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
               "-an",                                     # no sound
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        self.count = 0

    def write(self, frame):
        self.proc.stdin.write(frame.tobytes())            # frame = uint8 (1920, 1080, 3) RGB
        self.count += 1

    def close(self):
        self.proc.stdin.close()
        if self.proc.wait() != 0:
            raise RuntimeError("ffmpeg reported an error")

    # so you can write 'with VideoWriter(...) as vw:'
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
