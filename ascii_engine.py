# ascii_engine.py — gedeelde render-engine: beeld -> rooster van tekens -> 1080x1920 frame -> mp4
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg

# --- vaste instellingen ---
W, H, FPS = 1080, 1920, 30                # 9:16, 30 beelden per seconde
CELL_W, CELL_H = 9, 18                    # één vakje = 9x18 px (tekens zijn 2x zo hoog als breed)
COLS = W // CELL_W                        # 120 kolommen
MAX_ROWS = H // CELL_H                    # 106 rijen
RAMP = " .:-=+*#%@"                       # van donker naar licht
GLITCH = "#@%&$*+=?!/\\<>"                # willekeurige tekens voor glitch-effecten
BG = np.array([6, 8, 12], np.float32)     # bijna zwarte achtergrond
KLEURMODI = ["origineel", "matrix", "wit"]

FONT_PATHS = [
    "C:/Windows/Fonts/consola.ttf",                          # Consolas (Windows)
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",   # fallback (Linux)
    "DejaVuSansMono.ttf",                                    # fallback: Pillow zoekt zelf
]


# ---------------------------------------------------------------- glyph-atlas
def _load_font():
    # neem het eerste lettertype dat werkt, en de grootste maat waarbij een teken in 9 px past
    for path in FONT_PATHS:
        try:
            ImageFont.truetype(path, 10)
        except OSError:
            continue
        size = 10
        while ImageFont.truetype(path, size + 1).getlength("M") <= CELL_W:
            size += 1
        return ImageFont.truetype(path, size)
    raise RuntimeError("Geen monospace-lettertype gevonden (Consolas of DejaVu Sans Mono)")


def _build_atlas():
    # teken alle ASCII-tekens 32..126 EÉN keer als grijswaarde-masker (0..1) van 9x18 px
    font = _load_font()
    atlas = np.zeros((95, CELL_H, CELL_W), np.float32)
    for i in range(95):
        im = Image.new("L", (CELL_W, CELL_H), 0)
        ImageDraw.Draw(im).text((CELL_W / 2, CELL_H / 2), chr(32 + i), font=font, anchor="mm", fill=255)
        atlas[i] = np.asarray(im, np.float32) / 255
    return atlas


ATLAS = _build_atlas()                    # vorm (95, 18, 9): index = ord(teken) - 32


def char_idx(text):
    # tekst -> numpy-array met atlas-indexen (onbekende tekens worden een spatie)
    return np.array([ord(c) - 32 if 32 <= ord(c) <= 126 else 0 for c in text], np.int32)


RAMP_IDX = char_idx(RAMP)                 # handig: ramp als atlas-indexen
GLITCH_IDX = char_idx(GLITCH)


# ---------------------------------------------------------------- beeld inlezen
def load_image(path):
    # cv2.imread faalt bij paden met speciale tekens op Windows -> lees bytes en decodeer zelf
    data = np.fromfile(str(path), np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"Kan afbeelding niet lezen: {path}")
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)          # OpenCV leest BGR, wij werken in RGB


def crop_to_grid(img, cols=COLS, rows=MAX_ROWS):
    # snij het midden uit zodat de verhouding past bij het rooster IN PIXELS (120*9 x 106*18)
    h, w = img.shape[:2]
    target = (cols * CELL_W) / (rows * CELL_H)           # gewenste breedte/hoogte
    if w / h > target:                                   # te breed -> links en rechts wegsnijden
        nw = int(round(h * target))
        x0 = (w - nw) // 2
        return img[:, x0:x0 + nw]
    nh = int(round(w / target))                          # te hoog -> boven en onder wegsnijden
    y0 = (h - nh) // 2
    return img[y0:y0 + nh, :]


def rows_for(img, cols=COLS):
    # hoeveel rijen nodig zijn om het hele beeld te tonen (max 106), rekening houdend met 9x18-vakjes
    h, w = img.shape[:2]
    return int(min(MAX_ROWS, round(h / w * cols * CELL_W / CELL_H)))


# ---------------------------------------------------------------- beeld -> rooster
def _colors(small, lum, mode):
    # kleur per vakje (float32, 0..255) volgens de kleurmodus
    l = lum[..., None]
    if mode == "matrix":                                 # donkergroen -> lichtgroen
        lo, hi = np.array([0, 110, 40], np.float32), np.array([190, 255, 190], np.float32)
        return lo + (hi - lo) * l
    if mode == "wit":                                    # grijs -> wit
        return np.float32(120) + np.float32(135) * np.repeat(l, 3, axis=2)
    # origineel: kleuren van de foto, maar feller via HSV
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)         # float32 in: H = 0..360, S en V = 0..1
    hsv[..., 1] = np.clip(hsv[..., 1] * 1.6, 0, 1)       # meer verzadiging
    hsv[..., 2] = 0.35 + 0.65 * hsv[..., 2] ** 0.6       # donkere delen ophalen, min. 35% licht
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB) * 255


def image_to_grid(img, cols=COLS, rows=MAX_ROWS, mode="origineel"):
    # RGB-beeld (uint8) -> (atlas-indexen [rows, cols], kleuren [rows, cols, 3])
    small = cv2.resize(img, (cols, rows), interpolation=cv2.INTER_AREA)   # gemiddelde per vakje
    small = small.astype(np.float32) / 255
    lum = small @ np.array([0.299, 0.587, 0.114], np.float32)             # helderheid per vakje
    lo, hi = np.percentile(lum, 2), np.percentile(lum, 98)                # contrast uitrekken
    lum = np.clip((lum - lo) / max(hi - lo, 1e-3), 0, 1) ** 0.8           # ** 0.8 = donker iets ophalen
    idx = RAMP_IDX[np.minimum((lum * len(RAMP)).astype(np.int32), len(RAMP) - 1)]
    return idx, _colors(small, lum, mode).astype(np.float32)


# ---------------------------------------------------------------- rooster -> frame
def render_grid(idx, colors, glow=0.8):
    # rooster van tekens + kleuren -> volledig frame 1080x1920 (uint8 RGB)
    rows, cols = idx.shape
    ah, aw = rows * CELL_H, cols * CELL_W
    # 1) grijs masker: alle glyphs naast elkaar leggen (rows, cols, 18, 9) -> (rows*18, cols*9)
    mask = ATLAS[idx].transpose(0, 2, 1, 3).reshape(ah, aw)
    # 2) kleurbeeld: elk vakje uitrekken tot 9x18 px (NEAREST = blokjes, geen vervaging)
    col = cv2.resize(colors.astype(np.float32), (aw, ah), interpolation=cv2.INTER_NEAREST)
    # 3) masker x kleur = gekleurde tekens
    art = cv2.multiply(col, cv2.merge([mask, mask, mask]))
    if glow > 0:                                                          # gloed: wazige kopie erbij
        art = cv2.scaleAdd(cv2.GaussianBlur(art, (0, 0), 5), glow, art)  # art + glow * blur
    art = cv2.convertScaleAbs(art)                                        # snel naar uint8 (afgekapt op 255)
    frame = np.empty((H, W, 3), np.uint8)
    frame[:] = BG.astype(np.uint8)
    y0, x0 = (H - rows * CELL_H) // 2, (W - cols * CELL_W) // 2          # verticaal centreren
    region = frame[y0:y0 + rows * CELL_H, x0:x0 + cols * CELL_W]
    np.maximum(art, region, out=region)                                   # zwart wordt achtergrondkleur
    return frame


# ---------------------------------------------------------------- voortgang
def progress(k, n, t0, label=""):
    # één regel in de terminal die zichzelf overschrijft (\r = terug naar begin van de regel)
    done = k + 1
    sec = time.perf_counter() - t0
    eta = sec / done * (n - done)                          # geschatte resterende tijd
    bar = "#" * int(30 * done / n)
    print(f"\r{label} [{bar:<30}] {done}/{n}  {sec:5.1f}s  nog ~{eta:4.0f}s ", end="", flush=True)
    if done == n:
        print()                                            # nieuwe regel op het einde


# ---------------------------------------------------------------- video wegschrijven
class VideoWriter:
    # frames als ruwe bytes via een pipe naar ffmpeg -> mp4 (H.264, 30 fps, geen geluid)
    def __init__(self, path, fps=FPS):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
               "-an",                                     # geen geluid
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
            raise RuntimeError("ffmpeg gaf een fout")

    # zodat je 'with VideoWriter(...) as vw:' kan gebruiken
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
