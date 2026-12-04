# ascii_check.py — rejects videos that are too dark
# Two simple measurements on ~24 frames spread over the video (V = brightest RGB channel, 0..255):
#   highlights = how bright the brightest characters get (95th percentile of the lit pixels)
#   light      = average V over the whole frame (ASCII on black is mostly black, so this is low)
# Calibrated on the channel's videos: good ones have light 18..24 and highlights 220+,
# the two that were too dark (014_sharks, 015_creation) had light 7.8 and 10.8.
import shutil
from pathlib import Path

import cv2
import numpy as np

MIN_HIGHLIGHTS = 180
MIN_LIGHT = 14
LIT = 40                                   # a pixel with V above this counts as "lit"


def measure(path, samples=24):
    # read a few frames spread over the video; the median ignores dark fade-in / fade-out frames
    cap = cv2.VideoCapture(str(path))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    highlights, light = [], []
    for i in np.linspace(0, max(n - 1, 0), samples).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, frame = cap.read()
        if not ok:
            continue
        v = frame.max(axis=2).astype(np.float32)          # max over B, G, R = HSV "value"
        light.append(v.mean())
        lit = v[v > LIT]
        highlights.append(np.percentile(lit, 95) if lit.size > 100 else 0)
    cap.release()
    if not light:
        raise ValueError(f"Cannot read video: {path}")
    return float(np.median(highlights)), float(np.median(light))


def check(path):
    # -> (ok, highlights, light, reason)
    hi, light = measure(path)
    reasons = []
    if hi < MIN_HIGHLIGHTS:
        reasons.append(f"brightest characters too dim ({hi:.0f} < {MIN_HIGHLIGHTS})")
    if light < MIN_LIGHT:
        reasons.append(f"too little light overall ({light:.1f} < {MIN_LIGHT})")
    return not reasons, hi, light, "; ".join(reasons)


def check_and_reject(path):
    # check a fresh render; a dark video is moved to output\rejected\ so it is not uploaded by accident
    ok, hi, light, reason = check(path)
    path = Path(path)
    if ok:
        print(f"brightness OK: highlights {hi:.0f}, light {light:.1f}")
        return path
    target = path.parent / "rejected" / path.name
    target.parent.mkdir(exist_ok=True)
    shutil.move(str(path), target)
    print(f"REJECTED (too dark): {reason} -> moved to {target}")
    return target
