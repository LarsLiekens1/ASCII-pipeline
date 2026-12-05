# ascii_video.py — video -> ASCII video, frame by frame (any source fps is brought to 30 fps)
import cv2

import ascii_engine as ae


def video_grids(cap, src_fps, n_out, cols, rows, color):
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
        rgb = ae.crop_to_grid(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), cols, rows)
        grid = ae.image_to_grid(rgb, cols, rows, color, smooth)
        while k < n_out and k / ae.FPS < i / src_fps:   # 24 fps source: sometimes use a frame twice
            yield grid
            k += 1


def video_to_video(path, out, color="original", max_seconds=None, code=False, fmt="vertical"):
    cap = cv2.VideoCapture(str(path))
    ok, first = cap.read()                              # the first frame tells the real (rotated) size
    if not ok:
        raise ValueError(f"Cannot open video: {path}")
    cap.release()
    size = ae.output_size(fmt, (first.shape[1], first.shape[0]))
    cols, rows = ae.grid_size(size, code)
    cap = cv2.VideoCapture(str(path))                   # open again to start from frame 0
    src_fps = cap.get(cv2.CAP_PROP_FPS) or ae.FPS
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    seconds = total / src_fps if total > 0 else (max_seconds or 0)
    if max_seconds:
        seconds = min(seconds, max_seconds) if seconds else max_seconds
    n_out = int(seconds * ae.FPS) or 10 ** 9            # output frames (unknown length: until the end)
    print(f"source: {first.shape[1]}x{first.shape[0]}, {src_fps:.1f} fps, {total} frames -> "
          f"{size[0]}x{size[1]}, {n_out if n_out < 10 ** 9 else '?'} frames at {ae.FPS} fps")
    try:
        ae.write_video(out, video_grids(cap, src_fps, n_out, cols, rows, color), n_out, "video",
                       __file__ if code else None, size=size)
    finally:
        cap.release()
    return out
