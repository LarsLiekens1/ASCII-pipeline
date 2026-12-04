# ascii_video.py — video -> ASCII video, frame by frame (any source fps is brought to 30 fps)
import cv2

import ascii_engine as ae


def video_grids(cap, src_fps, n_out, rows, color):
    # generator: one (idx, colors) grid per OUTPUT frame
    smooth = {}                                         # contrast levels carried between frames (no flicker)
    i = k = 0                                           # i = source frame, k = output frame
    while k < n_out:
        # time-based resampling: output frame k shows the moment k / 30 s.
        # source frame i covers the time from i / src_fps to (i + 1) / src_fps.
        if k / ae.FPS >= (i + 1) / src_fps:             # no output frame falls in this source frame
            if not cap.grab():                          # -> skip it without converting (60 fps -> 30 fps)
                return
            i += 1
            continue
        ok, bgr = cap.read()
        if not ok:
            return
        i += 1
        rgb = ae.crop_to_grid(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), ae.COLS, rows)
        grid = ae.image_to_grid(rgb, ae.COLS, rows, color, smooth)
        while k < n_out and k / ae.FPS < i / src_fps:   # 24 fps source: sometimes use a frame twice
            yield grid
            k += 1


def video_to_video(path, out, color="original", max_seconds=None, code=False):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError(f"Cannot open video: {path}")
    src_fps = cap.get(cv2.CAP_PROP_FPS) or ae.FPS
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    seconds = total / src_fps if total > 0 else (max_seconds or 0)
    if max_seconds:
        seconds = min(seconds, max_seconds) if seconds else max_seconds
    n_out = int(seconds * ae.FPS) or 10 ** 9            # output frames (unknown length: until the end)
    print(f"source: {src_fps:.1f} fps, {total} frames -> {n_out if n_out < 10 ** 9 else '?'} frames at {ae.FPS} fps")
    rows = ae.grid_rows(code)
    try:
        ae.write_video(out, video_grids(cap, src_fps, n_out, rows, color), n_out, "video",
                       __file__ if code else None)
    finally:
        cap.release()
    return out
