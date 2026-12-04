# ascii_video.py — video -> ASCII video, frame by frame (any source fps is brought to 30 fps)
import time

import cv2

import ascii_engine as ae


def video_to_video(path, out, color="original", max_seconds=None):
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

    smooth = {}                                         # contrast levels carried between frames (no flicker)
    t0 = time.perf_counter()
    i = k = 0                                           # i = source frame, k = output frame
    with ae.VideoWriter(out) as vw:
        while k < n_out:
            # time-based resampling: output frame k shows the moment k / 30 s.
            # source frame i covers the time from i / src_fps to (i + 1) / src_fps.
            if k / ae.FPS >= (i + 1) / src_fps:         # no output frame falls in this source frame
                if not cap.grab():                      # -> skip it without converting (60 fps -> 30 fps)
                    break
                i += 1
                continue
            ok, bgr = cap.read()
            if not ok:
                break
            i += 1
            rgb = ae.crop_to_grid(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            idx, colors = ae.image_to_grid(rgb, ae.COLS, ae.MAX_ROWS, color, smooth)
            frame = ae.render_grid(idx, colors)
            while k < n_out and k / ae.FPS < i / src_fps:   # 24 fps source: sometimes write a frame twice
                vw.write(frame)
                ae.progress(k, n_out, t0, "video")
                k += 1
    cap.release()
    if k < n_out:                                       # video was shorter than announced
        print()
    return out
