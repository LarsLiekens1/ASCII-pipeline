# render_piece.py — render a hand-made piece (pieces/NNN_name.py) with the shared engine:
# title on top, the ASCII art, and the piece's own code scrolling in a window at the bottom.
# usage: python render_piece.py <piece.py or folder with pieces> [--seconds 12] [--out file.mp4]
import argparse
import importlib.util
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import ascii_engine as ae

ART_Y, ART_W = 230, 1000                                       # art area: top y and max width
CODE_BOX = (60, 1240, 1020, 1700)                              # code window (x0, y0, x1, y1), as before
LO, HI = np.array([20, 90, 160]), np.array([120, 255, 200])     # channel palette (blue -> mint)


def load_piece(path):
    # import a piece file as a module (its frame(t) function does the drawing)
    spec = importlib.util.spec_from_file_location("piece", path)
    piece = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(piece)
    return piece


def base_frame(piece, path):
    # the parts that never change: background + title
    base = Image.new("RGB", (ae.W, ae.H), tuple(ae.BG.astype(int)))
    d = ImageDraw.Draw(base)
    title = Path(path).read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip()
    name, _, sub = title.partition(" — ")                       # "001 · donut" + subtitle
    name = name.split("·")[-1].strip()
    if getattr(piece, "SHOW_TITLE", True):                     # a piece can hide its title
        d.text((ae.W / 2, 150), name, font=ae.font(52, bold=True), fill=tuple(HI), anchor="mm")
        d.text((ae.W / 2, 200), sub, font=ae.font(28), fill=(110, 130, 150), anchor="mm")
    return np.asarray(base)


def piece_grids(piece, n):
    # generator: frame(t) of the piece -> (idx, fg, bg) for the engine
    ramp = piece.RAMP
    # simple pieces: colour from COLORS (one per RAMP char) or the channel palette
    ramp_rgb = np.array([piece.COLORS[i] if hasattr(piece, "COLORS") else LO + (HI - LO) * i / (len(ramp) - 1)
                         for i in range(len(ramp))], np.float32)
    lut = np.zeros(95, np.int32)                               # atlas index -> position in the RAMP
    for i, c in enumerate(ramp):
        lut[ae.char_idx(c)[0]] = i
    for k in range(n):
        res = piece.frame(k / n)                               # lines, or (lines, fg[, bg])
        lines, fg, bg = (res, None, None) if isinstance(res, list) else (tuple(res) + (None,))[:3]
        idx = np.array([ae.char_idx(line) for line in lines])
        fg = ramp_rgb[lut[idx]] if fg is None else np.asarray(fg, np.float32)
        fg = 255 * (np.clip(fg, 0, 255) / 255) ** 0.72         # lift dark colours: brighter art
        fg = np.maximum(fg, 45 * (idx > 0)[..., None])         # every visible character stays readable
        yield idx, fg, bg


def render_piece(path, out=None, seconds=None, glow=0.8):
    path = Path(path)
    piece = load_piece(path)
    seconds = seconds or getattr(piece, "SECONDS", 12)          # argument > piece > 12 s
    n = int(round(seconds * ae.FPS))
    out = Path(out or Path("output") / "pieces" / f"{path.stem}.mp4")
    cw = ART_W // piece.COLS                                   # same cell size as the old render.py
    ch = int(cw / 0.6)
    base = base_frame(piece, path)
    panel = ae.CodePanel(path, CODE_BOX)
    ax = (ae.W - piece.COLS * cw) // 2
    t0 = ae.time.perf_counter()
    with ae.VideoWriter(out) as vw:
        for k, (idx, fg, bg) in enumerate(piece_grids(piece, n)):
            art = ae.compose(idx, fg, (cw, ch), glow, bg)       # the shared engine does the drawing
            frame = base.copy()
            region = frame[ART_Y:ART_Y + art.shape[0], ax:ax + art.shape[1]]
            np.maximum(art, region, out=region)
            panel.apply(frame, k / n)
            vw.write(frame)
            ae.progress(k, n, t0, path.stem)
    return out


def main():
    p = argparse.ArgumentParser(description="Render a piece (or a folder of pieces) to a 1080x1920 video.")
    p.add_argument("path", help="a piece .py file or a folder with pieces")
    p.add_argument("--seconds", type=float, help="length (default: SECONDS of the piece, or 12)")
    p.add_argument("--out", help="output file (only for a single piece)")
    p.add_argument("--glow", type=float, default=0.8, help="glow strength, 0 = off")
    args = p.parse_args()
    path = Path(args.path)
    files = sorted(path.glob("[0-9][0-9][0-9]_*.py")) if path.is_dir() else [path]
    for f in files:
        print(f"done: {render_piece(f, args.out if len(files) == 1 else None, args.seconds, args.glow)}")


if __name__ == "__main__":
    main()
