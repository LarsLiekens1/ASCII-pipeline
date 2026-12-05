# ascii_engine.py — shared render engine: image -> grid of characters -> 1080x1920 frame -> mp4
# used by photo, video, text AND the hand-made pieces (render_piece.py)
import re
import subprocess
import time
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg

# --- fixed settings ---
W, H, FPS = 1080, 1920, 30                # default size: 9:16, 30 frames per second
CELL_W, CELL_H = 9, 18                    # one cell = 9x18 px (characters are 2x taller than wide)
COLS = W // CELL_W                        # 120 columns
MAX_ROWS = H // CELL_H                    # 106 rows
RAMP = " .:-=+*#%@"                       # dark -> bright
GLITCH = "#@%&$*+=?!/\\<>"                # random characters for glitch effects
BG = np.array([6, 8, 12], np.float32)     # near-black background
COLOR_MODES = ["original", "matrix", "white"]
FORMATS = {                               # output size in px (width, height)
    "vertical": (1080, 1920),             # 9:16  TikTok, YouTube Shorts, Instagram Reels
    "portrait": (1080, 1350),             # 4:5   Instagram feed
    "square": (1080, 1080),               # 1:1
    "landscape": (1920, 1080),            # 16:9  YouTube, normal video
    "original": None,                     # same shape as the photo / video (longest side 1920 px)
}

FONT_PATHS = [
    "C:/Windows/Fonts/consola.ttf",                          # Consolas (Windows)
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",   # fallback (Linux)
    "DejaVuSansMono.ttf",                                    # fallback: let Pillow search
]
FONT_BOLD_PATHS = [
    "C:/Windows/Fonts/consolab.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "DejaVuSansMono-Bold.ttf",
]


def font(size, bold=False):
    # first monospace font that exists, in the requested size
    for path in FONT_BOLD_PATHS if bold else FONT_PATHS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    raise RuntimeError("No monospace font found (Consolas or DejaVu Sans Mono)")


# ---------------------------------------------------------------- glyph atlas
@lru_cache(maxsize=None)                  # every cell size is built only once
def get_atlas(cell_w=CELL_W, cell_h=CELL_H):
    # draw every ASCII character 32..126 ONCE as a greyscale mask (0..1) of cell_w x cell_h px
    size = 6
    while font(size + 1).getlength("M") <= cell_w and font(size + 1).size < cell_h:
        size += 1                                        # largest font where a character fits the cell
    f = font(size)
    atlas = np.zeros((95, cell_h, cell_w), np.float32)
    for i in range(95):
        im = Image.new("L", (cell_w, cell_h), 0)
        ImageDraw.Draw(im).text((cell_w / 2, cell_h / 2), chr(32 + i), font=f, anchor="mm", fill=255)
        atlas[i] = np.asarray(im, np.float32) / 255
    return atlas


ATLAS = get_atlas()                       # default: shape (95, 18, 9), index = ord(char) - 32


def char_idx(text):
    # text -> numpy array of atlas indices (characters outside 32..126 become a space)
    codes = np.frombuffer(text.encode("utf-32-le"), np.uint32).astype(np.int32) - 32
    codes[(codes < 0) | (codes > 94)] = 0
    return codes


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
    # cut out the centre so the aspect ratio matches the grid IN PIXELS (cols*9 x rows*18)
    h, w = img.shape[:2]
    target = (cols * CELL_W) / (rows * CELL_H)           # wanted width / height
    if w / h > target:                                   # too wide -> cut left and right
        nw = int(round(h * target))
        x0 = (w - nw) // 2
        return img[:, x0:x0 + nw]
    nh = int(round(w / target))                          # too tall -> cut top and bottom
    y0 = (h - nh) // 2
    return img[y0:y0 + nh, :]


def output_size(fmt="vertical", src=None):
    # format name -> (width, height) in px; src = (width, height) of the photo/video, used by "original"
    if fmt != "original" or not src:
        return FORMATS.get(fmt) or FORMATS["vertical"]
    sw, sh = src
    scale = 1920 / max(sw, sh)                           # longest side becomes 1920 px
    w, h = max(360, sw * scale), max(360, sh * scale)    # not too thin for extreme panoramas
    return int(w) // 2 * 2, int(h) // 2 * 2              # H.264 needs even sizes


def code_height(h):
    # the code strip takes about a quarter of the height (500 px in a 1920 px video)
    return int(h * 0.26)


def grid_size(size=(W, H), code=False):
    # how many columns and rows fit: the whole frame, or the part above the code strip
    w, h = size
    return w // CELL_W, (h - (code_height(h) if code else 0)) // CELL_H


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


# ---------------------------------------------------------------- grid -> image
def compose(idx, colors, cell=(CELL_W, CELL_H), glow=0.8, bg=None):
    # grid of characters + colours -> image of (rows*cell_h, cols*cell_w) px, uint8 RGB
    # bg (optional): a background colour per cell, like the pieces use for their glow
    cw, ch = cell
    rows, cols = idx.shape
    ah, aw = rows * ch, cols * cw
    # 1) grey mask: lay all glyphs side by side (rows, cols, ch, cw) -> (rows*ch, cols*cw)
    mask = get_atlas(cw, ch)[idx].transpose(0, 2, 1, 3).reshape(ah, aw)
    mask3 = cv2.merge([mask, mask, mask])
    # 2) colour image: stretch every cell to cw x ch px (NEAREST = blocks, no blur)
    col = cv2.resize(np.asarray(colors, np.float32), (aw, ah), interpolation=cv2.INTER_NEAREST)
    # 3) mask x colour = coloured characters
    art = cv2.multiply(col, mask3)
    if glow > 0:                                                          # glow: add a blurred copy
        art = cv2.scaleAdd(cv2.GaussianBlur(art, (0, 0), 5 * cw / CELL_W), glow, art)
    if bg is not None:                                                    # background only where no ink
        bgi = cv2.resize(np.asarray(bg, np.float32), (aw, ah), interpolation=cv2.INTER_NEAREST)
        art = art + cv2.multiply(bgi, 1 - mask3)
    return cv2.convertScaleAbs(art)                                       # fast to uint8 (clipped at 255)


def render_grid(idx, colors, glow=0.8, area_h=None, size=(W, H)):
    # grid -> full frame of size (w, h); the art is centred in the top area_h pixels
    w, h = size
    area_h = area_h or h
    art = compose(idx, colors, glow=glow)
    ah, aw = art.shape[:2]
    frame = np.empty((h, w, 3), np.uint8)
    frame[:] = BG.astype(np.uint8)
    y0, x0 = (area_h - ah) // 2, (w - aw) // 2                            # centre
    region = frame[y0:y0 + ah, x0:x0 + aw]
    np.maximum(art, region, out=region)                                   # black becomes background colour
    return frame


# ---------------------------------------------------------------- code strip
class CodePanel:
    # a window with source code that scrolls exactly once per video (like the channel's videos)
    KEYWORDS = r"\b(def|for|in|if|elif|else|return|import|from|while|and|or|not|lambda|range|True|False|None|with|as|yield|class)\b"

    def __init__(self, source_path, box=None, size=(W, H)):
        w, h = size
        self.box = box or (40, h - code_height(h) + 10, w - 40, h - 50)  # (x0, y0, x1, y1)
        x0, y0, x1, y1 = self.box
        self.pw, self.ph = x1 - x0 - 40, y1 - y0 - 70                     # visible code area
        src = Path(source_path).read_text(encoding="utf-8")
        self.code = self._draw_code(src)
        self.code2 = np.concatenate([self.code, self.code])               # doubled: seamless wrap-around
        # static part: rounded window, three dots, file name
        panel = Image.new("RGB", (w, h), (0, 0, 0))
        d = ImageDraw.Draw(panel)
        d.rounded_rectangle(self.box, 22, fill=(14, 18, 24), outline=(40, 60, 70), width=2)
        for k, c in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]):
            d.ellipse((x0 + 24 + k * 28, y0 + 22, x0 + 40 + k * 28, y0 + 38), fill=c)
        d.text((x0 + 130, y0 + 30), Path(source_path).name, font=font(22), fill=(140, 150, 165), anchor="lm")
        self.static = np.asarray(panel)[y0 - 2:y1 + 3]                    # only the strip itself
        self.sy = y0 - 2

    def _draw_code(self, src):
        # render the whole source ONCE as a tall image, with simple syntax colours
        f, lh = font(21), 28
        lines = src.splitlines() + ["", ""]
        im = Image.new("RGB", (self.pw, lh * len(lines)), (14, 18, 24))
        d = ImageDraw.Draw(im)
        for n, line in enumerate(lines):
            y = n * lh
            d.text((0, y), f"{n + 1:>3}", font=f, fill=(60, 70, 85))    # line numbers
            x = 52
            q, cut = None, len(line)                                     # find a '#' outside a string
            for i, c in enumerate(line):
                if c in "\"'" and q in (None, c):
                    q = None if q else c
                elif c == "#" and not q:
                    cut = i
                    break
            body, comment = line[:cut], line[cut:]
            for tok in re.split(r'("[^"]*"|\s+|[()\[\],:=+\-*/<>.])', body):
                if not tok:
                    continue
                c = (200, 210, 220)
                if re.fullmatch(self.KEYWORDS, tok):
                    c = (120, 255, 200)
                elif re.fullmatch(r"\d+(\.\d+)?", tok):
                    c = (255, 190, 110)
                elif tok.startswith('"'):
                    c = (230, 160, 255)
                d.text((x, y), tok, font=f, fill=c)
                x += f.getlength(tok)
            if comment:
                d.text((x, y), comment, font=f, fill=(90, 120, 150))
        return np.asarray(im)

    def apply(self, frame, t):
        # draw the panel on the frame; t = 0..1 -> scroll position
        frame[self.sy:self.sy + len(self.static)] = self.static
        off = int(t * len(self.code)) % len(self.code)
        x0, y0 = self.box[0] + 20, self.box[1] + 58
        frame[y0:y0 + self.ph, x0:x0 + self.pw] = self.code2[off:off + self.ph]
        return frame


# ---------------------------------------------------------------- progress
PROGRESS_HOOK = None                                       # optional function(done, n, label), used by the dashboard


def progress(k, n, t0, label=""):
    # one line in the terminal that overwrites itself (\r = back to the start of the line)
    done = k + 1
    if PROGRESS_HOOK:
        PROGRESS_HOOK(done, n, label)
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
    def __init__(self, path, fps=FPS, size=(W, H)):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        w, h = size
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
               "-an",                                     # no sound
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        self.count = 0

    def write(self, frame):
        self.proc.stdin.write(frame.tobytes())            # frame = uint8 (h, w, 3) RGB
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


def write_video(out, grids, n, label="", code_file=None, glow=0.8, size=(W, H)):
    # shared render loop: grids = generator of (idx, colors) -> frames -> mp4 of size (w, h)
    # code_file: show this source file in a scrolling code strip at the bottom
    panel = CodePanel(code_file, size=size) if code_file else None
    area_h = size[1] - code_height(size[1]) if panel else size[1]
    t0 = time.perf_counter()
    prev = None                                            # (idx, colors, frame) of the last render
    with VideoWriter(out, size=size) as vw:
        for k, (idx, colors) in enumerate(grids):
            if prev and idx is prev[0] and colors is prev[1]:
                frame = prev[2]                            # same grid as last frame: reuse, don't render again
            else:
                frame = render_grid(idx, colors, glow, area_h, size)
                prev = (idx, colors, frame)
            if panel:
                frame = panel.apply(frame.copy(), k / n)   # the code scrolls, so draw on a copy
            vw.write(frame)
            progress(k, n, t0, label)
    return out
