# dashboard.py — a local web dashboard for the pipeline: upload, pick options, render, watch, download.
# Only uses Python's built-in web server: no frameworks, nothing online. Runs on http://localhost:8765
# start: python dashboard.py   (or double-click "start dashboard.bat")
import json
import mimetypes
import os
import queue
import re
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import cv2

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)                                              # input\ and output\ are relative to the project

import ascii_convert as cli                                 # noqa: E402  (after chdir on purpose)
import ascii_engine as ae                                   # noqa: E402
import ascii_photo                                          # noqa: E402
import ascii_text                                           # noqa: E402

HOST, PORT = "127.0.0.1", 8765                              # 127.0.0.1 = only reachable from this laptop
INPUT, OUTPUT = cli.INPUT, cli.OUTPUT
PIECES = ROOT.parent / "ascii" / "ascii-art-repo" / "pieces"   # the hand-made pieces (only read)
PAGE = ROOT / "dashboard.html"

# ---------------------------------------------------------------- the render queue
jobs = []                                                   # every job ever added (newest last)
todo = queue.Queue()                                        # jobs waiting for the worker
current = None                                              # the job that is rendering now


def on_progress(done, n, label):
    # called by the engine for every frame
    if current is not None:
        current["done"], current["n"] = done, n


ae.PROGRESS_HOOK = on_progress


def safe_file(folder, name):
    # only accept a plain file name that really exists in that folder (no "..\..\" tricks)
    path = (Path(folder) / str(name)).resolve()
    if path.parent != Path(folder).resolve() or not path.is_file():
        raise ValueError(f"File not found: {name}")
    return path


def pick(value, options, default):
    return value if value in options else default


def number(value, lo, hi, default):
    try:
        return min(hi, max(lo, float(value)))
    except (TypeError, ValueError):
        return default


def make_job(spec):
    # check what the page sent and turn it into a job that the worker can run
    kind = spec.get("kind")
    code = bool(spec.get("code"))
    fmt = pick(spec.get("format"), ae.FORMATS, "vertical")
    if kind == "text" and fmt == "original":                # a text has no original shape
        fmt = "vertical"
    tag = ("_code" if code else "") + ("" if fmt == "vertical" else "_" + fmt)
    shape = "" if fmt == "vertical" else f" · {fmt}"
    if kind == "photo":
        path = safe_file(INPUT / "photo", spec.get("file"))
        effect = pick(spec.get("effect"), ascii_photo.EFFECTS, "plain")
        color = pick(spec.get("color"), ae.COLOR_MODES, "original")
        seconds = number(spec.get("seconds"), 2, 60, 12)
        out = OUTPUT / f"{path.stem}_{effect}_{color}{tag}.mp4"
        title = f"{path.name} · {effect} · {color}{shape}"
        run = lambda: cli.run_photo(path, effect, seconds, color, out=out, code=code, fmt=fmt)
    elif kind == "video":
        path = safe_file(INPUT / "video", spec.get("file"))
        color = pick(spec.get("color"), ae.COLOR_MODES, "original")
        max_s = number(spec.get("max_seconds"), 0, 600, 0) or None          # 0 = the whole video
        out = OUTPUT / f"{path.stem}_ascii_{color}{tag}.mp4"
        title = f"{path.name} · {color}{shape}" + (f" · first {max_s:.0f}s" if max_s else "")
        run = lambda: cli.run_video(path, color, max_s, out=out, code=code, fmt=fmt)
    elif kind == "text":
        text = str(spec.get("text", "")).strip()[:80]
        if not text.replace("|", "").strip():
            raise ValueError("Type a text first")
        style = pick(spec.get("style"), ascii_text.STYLES, "rainbow")
        seconds = number(spec.get("seconds"), 2, 60, 8)
        out = OUTPUT / f"text_{ascii_text.slug(text)}_{style}{tag}.mp4"
        title = f'"{text}" · {style}{shape}'
        run = lambda: cli.run_text(text, style, seconds, out=out, code=code, fmt=fmt)
    elif kind == "piece":
        path = safe_file(PIECES, spec.get("file"))
        seconds = number(spec.get("seconds"), 0, 60, 0) or None              # 0 = the piece's own length
        title = f"piece {path.stem}"
        out = OUTPUT / "pieces" / f"{path.stem}.mp4"
        run = lambda: cli.run_piece(path, seconds)
    else:
        raise ValueError("Unknown kind")
    return {"id": len(jobs) + 1, "title": title, "kind": kind, "status": "queued", "target": out.resolve(),
            "done": 0, "n": 0, "started": 0, "ended": 0, "error": "", "out": "", "run": run}


def worker():
    # renders the jobs one after the other, in the background
    global current
    while True:
        job = todo.get()
        current = job
        job["status"], job["started"] = "running", time.time()
        print(f"\n>> {job['title']}")
        try:
            out = Path(job["run"]())
            job["out"] = out.relative_to(OUTPUT).as_posix()
            job["status"] = "rejected" if "rejected" in out.parts else "done"
        except Exception as e:                              # a broken file must not stop the dashboard
            traceback.print_exc()
            job["status"], job["error"] = "failed", str(e)
        job["ended"] = time.time()
        current = None


# ---------------------------------------------------------------- what the page asks for
def state():
    inputs = {
        "photo": sorted(p.name for p in (INPUT / "photo").glob("*") if p.suffix.lower() in cli.PHOTO_EXT),
        "video": sorted(p.name for p in (INPUT / "video").glob("*") if p.suffix.lower() in cli.VIDEO_EXT),
    }
    pieces = sorted(p.name for p in PIECES.glob("[0-9][0-9][0-9]_*.py")) if PIECES.exists() else []
    outputs = []
    busy = current["target"] if current else None          # the video that is being written right now
    for v in sorted(OUTPUT.rglob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True):
        if v.resolve() == busy:                             # not finished yet: show it when it is done
            continue
        st = v.stat()
        cap = v.with_suffix(".txt")
        vw, vh = video_size(v)
        outputs.append({"path": v.relative_to(OUTPUT).as_posix(), "name": v.name, "size": st.st_size,
                        "w": vw, "h": vh,
                        "time": st.st_mtime, "rejected": "rejected" in v.parts, "piece": "pieces" in v.parts,
                        "captions": cap.read_text(encoding="utf-8") if cap.exists() else ""})
    now = time.time()
    job_list = [{k: j[k] for k in ("id", "title", "kind", "status", "done", "n", "error", "out")}
                | {"elapsed": ((j["ended"] or now) - j["started"]) if j["started"] else 0}
                for j in jobs[-25:]]
    return {"inputs": inputs, "pieces": pieces, "outputs": outputs, "jobs": job_list,
            "options": {"effects": list(ascii_photo.EFFECTS), "colors": ae.COLOR_MODES, "styles": ascii_text.STYLES,
                        "formats": list(ae.FORMATS)}}


thumbs = {}                                                 # (path, modified time) -> jpg bytes
sizes = {}                                                  # (path, modified time) -> (width, height)


def video_size(path):
    # width and height of a video, read once and remembered
    key = (path, path.stat().st_mtime)
    if key not in sizes:
        cap = cv2.VideoCapture(str(path))
        sizes[key] = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 9, int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 16)
        cap.release()
    return sizes[key]


def thumbnail(path):
    # a still from 40% into the video, as a small jpg (kept in memory, never written to disk)
    key = (path, path.stat().st_mtime)
    if key not in thumbs:
        cap = cv2.VideoCapture(str(path))
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) * 0.4))
        ok, frame = cap.read()
        cap.release()
        if not ok:
            return None
        h, w = frame.shape[:2]
        frame = cv2.resize(frame, (360, max(1, round(360 * h / w))), interpolation=cv2.INTER_AREA)   # keep the shape
        thumbs[key] = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()
    return thumbs[key]


def save_upload(name, length, stream):
    # store an uploaded file in input\photo or input\video, never overwrite an existing one
    name = re.sub(r"[^\w.\- ()]", "_", Path(unquote(name)).name).strip() or "upload"
    ext = Path(name).suffix.lower()
    folder = INPUT / ("photo" if ext in cli.PHOTO_EXT else "video" if ext in cli.VIDEO_EXT else "")
    if folder == INPUT:
        raise ValueError(f"Not a photo or video: {name}")
    folder.mkdir(parents=True, exist_ok=True)
    path, n = folder / name, 2
    while path.exists():                                    # cat.jpg -> cat (2).jpg
        path = folder / f"{Path(name).stem} ({n}){ext}"
        n += 1
    left = length
    with open(path, "wb") as f:
        while left > 0:                                     # in pieces of 1 MB: big videos fit too
            chunk = stream.read(min(left, 1 << 20))
            if not chunk:
                break
            f.write(chunk)
            left -= len(chunk)
    return {"folder": folder.name, "name": path.name}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):                           # keep the terminal clean
        pass

    def send_json(self, data, status=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path):
        # with "Range" support, so you can scrub through a video in the browser
        size = path.stat().st_size
        start, end = 0, size - 1
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))      # "bytes=-500" = the last 500 bytes
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(left, 1 << 20))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            pass                                            # the browser stopped loading: fine

    def serve_from(self, folder, rel):
        path = (folder / unquote(rel)).resolve()
        if folder.resolve() not in path.parents or not path.is_file():
            return self.send_json({"error": "not found"}, 404)
        self.send_file(path)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/":
            self.send_file(PAGE)
        elif url.path == "/api/state":
            self.send_json(state())
        elif url.path.startswith("/output/"):
            self.serve_from(OUTPUT, url.path[len("/output/"):])
        elif url.path.startswith("/input/"):
            self.serve_from(INPUT, url.path[len("/input/"):])
        elif url.path.startswith("/thumb/"):                # /thumb/output/x.mp4 or /thumb/input/video/x.mp4
            rel = unquote(url.path[len("/thumb/"):])
            base = OUTPUT if rel.startswith("output/") else INPUT
            path = (base / rel.split("/", 1)[1]).resolve()
            jpg = thumbnail(path) if base.resolve() in path.parents and path.is_file() else None
            if jpg is None:
                return self.send_json({"error": "no thumbnail"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(jpg)))
            self.end_headers()
            self.wfile.write(jpg)
        else:
            self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        url = urlparse(self.path)
        length = int(self.headers.get("Content-Length", 0))
        try:
            if url.path == "/api/upload":
                name = parse_qs(url.query).get("name", ["upload"])[0]
                return self.send_json(save_upload(name, length, self.rfile))
            data = json.loads(self.rfile.read(length) or b"{}")
            if url.path == "/api/render":
                job = make_job(data)
                jobs.append(job)
                todo.put(job)
                return self.send_json({"id": job["id"]})
            if url.path == "/api/delete":
                path = (OUTPUT / str(data.get("path", ""))).resolve()
                if path.suffix != ".mp4" or OUTPUT.resolve() not in path.parents:
                    raise ValueError("Can only delete videos in output")
                path.unlink(missing_ok=True)
                path.with_suffix(".txt").unlink(missing_ok=True)   # and its captions
                return self.send_json({"ok": True})
            if url.path == "/api/open-folder":
                folder = OUTPUT if data.get("which") != "input" else INPUT
                folder.mkdir(exist_ok=True)
                os.startfile(folder.resolve())                    # opens Windows Explorer
                return self.send_json({"ok": True})
            self.send_json({"error": "not found"}, 404)
        except Exception as e:
            self.send_json({"error": str(e)}, 400)


def main():
    for folder in (INPUT / "photo", INPUT / "video", OUTPUT):
        folder.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=worker, daemon=True).start()
    for port in range(PORT, PORT + 20):                     # port taken? try the next one
        try:
            server = ThreadingHTTPServer((HOST, port), Handler)
            break
        except OSError:
            continue
    else:
        raise SystemExit("No free port found")
    url = f"http://localhost:{port}"
    print(f"ASCII dashboard running on {url}  (close this window or press Ctrl+C to stop)")
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
