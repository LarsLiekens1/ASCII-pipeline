# ascii_convert.py — CLI: photo / video / text -> ASCII video (1080x1920 or another format, 30 fps, no sound)
# examples:
#   python ascii_convert.py photo input\photo\cat.jpg --effect plain
#   python ascii_convert.py video input\video\wave.mp4 --color matrix
#   python ascii_convert.py text "MERRY|XMAS" --style fire
#   python ascii_convert.py batch
#   python ascii_convert.py piece ..\ascii\ascii-art-repo\pieces\001_donut.py
#   python ascii_convert.py check            (brightness of every video in output\)
#   python ascii_convert.py preview          (output\index.html with all videos + captions)
#   add --code to photo / video / text / batch to show the source code at the bottom
#   add --format square (or portrait / landscape / original) for another shape than 9:16
import argparse
import time
from pathlib import Path

import ascii_check
import ascii_engine as ae
import ascii_photo
import ascii_text
import ascii_video
import captions
import preview
import render_piece

INPUT, OUTPUT = Path("input"), Path("output")
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv", ".webm"}


def out_path(name, suffix, fmt="vertical"):
    # output\<name>_<suffix>[_<format>].mp4 — the original is never overwritten
    return OUTPUT / f"{name}_{suffix}{'' if fmt == 'vertical' else '_' + fmt}.mp4"


def finish(out, kind, name, extra):
    # after every render: brightness check, then captions for the videos that passed
    out = ascii_check.check_and_reject(out)
    if "rejected" not in out.parts:
        print(f"captions: {captions.write_captions(out, kind, name, extra)}")
    return out


# ---------------------------------------------------------------- one job per input type
def run_photo(path, effect, seconds, color, seed=None, out=None, code=False, fmt="vertical"):
    out = Path(out or out_path(Path(path).stem, effect, fmt))
    ascii_photo.photo_to_video(path, out, effect, seconds, color, seed, code, fmt)
    return finish(out, "photo", Path(path).stem, effect)


def run_video(path, color, max_seconds=None, out=None, code=False, fmt="vertical"):
    out = Path(out or out_path(Path(path).stem, "ascii", fmt))
    ascii_video.video_to_video(path, out, color, max_seconds, code, fmt)
    return finish(out, "video", Path(path).stem, color)


def run_text(text, style, seconds, seed=None, out=None, code=False, fmt="vertical"):
    out = Path(out or out_path("text_" + ascii_text.slug(text), style, fmt))
    ascii_text.text_to_video(text, out, style, seconds, seed, code, fmt)
    return finish(out, "text", text.replace("|", " "), style)


def run_piece(path, seconds=None, out=None):
    out = render_piece.render_piece(path, out, seconds)
    title = Path(path).read_text(encoding="utf-8").splitlines()[0]
    name = title.lstrip("# ").partition(" — ")[0].split("·")[-1].strip()   # "001 · donut — ..." -> "donut"
    return finish(out, "piece", name, "")


# ---------------------------------------------------------------- batch: everything in input\
def batch(args):
    for folder in (INPUT / "photo", INPUT / "video"):
        folder.mkdir(parents=True, exist_ok=True)               # create the folders the first time
    jobs = []                                                   # (description, expected output, function)
    for p in sorted((INPUT / "photo").iterdir()):
        if p.suffix.lower() in PHOTO_EXT:
            o = out_path(p.stem, args.effect, args.format)
            jobs.append((f"photo {p.name}", o, lambda p=p, o=o: run_photo(
                p, args.effect, args.seconds, args.color, out=o, code=args.code, fmt=args.format)))
    for p in sorted((INPUT / "video").iterdir()):
        if p.suffix.lower() in VIDEO_EXT:
            o = out_path(p.stem, "ascii", args.format)
            jobs.append((f"video {p.name}", o, lambda p=p, o=o: run_video(
                p, args.color, args.max_seconds, out=o, code=args.code, fmt=args.format)))
    text_file = INPUT / "text.txt"
    if text_file.exists():
        # utf-8-sig: also removes the invisible BOM that Notepad puts at the start of a file
        for line in text_file.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):              # skip empty lines and comments
                o = out_path("text_" + ascii_text.slug(line), args.style, args.format)
                jobs.append((f"text '{line}'", o, lambda s=line, o=o: run_text(
                    s, args.style, 8, out=o, code=args.code, fmt=args.format)))

    if not jobs:
        print("Nothing to do: put photos in input\\photo, videos in input\\video or lines in input\\text.txt")
        return
    done, skipped, failed = [], [], []
    t0 = time.perf_counter()
    for i, (desc, o, job) in enumerate(jobs, 1):
        already = o.exists() or (o.parent / "rejected" / o.name).exists()
        if already and not args.force:                          # already made -> skip (use --force to redo)
            skipped.append(desc)
            continue
        print(f"\n[{i}/{len(jobs)}] {desc} -> {o}")
        try:
            job()
            done.append(desc)
        except Exception as e:                                  # one bad file must not stop the whole batch
            print(f"\n  error: {e}")
            failed.append(f"{desc} ({e})")
    print(f"\nbatch finished in {time.perf_counter() - t0:.0f}s: "
          f"{len(done)} made, {len(skipped)} skipped (already exist), {len(failed)} failed")
    for desc in failed:
        print(f"  FAILED: {desc}")
    preview.build(open_browser=False)


def check_videos(paths):
    # only reports, never moves: safe to run on old videos too
    files = [Path(p) for p in paths] or sorted(OUTPUT.rglob("*.mp4"))
    bad = 0
    for f in files:
        ok, hi, light, reason = ascii_check.check(f)
        bad += not ok
        print(f"{'OK  ' if ok else 'DARK'}  highlights {hi:5.1f}  light {light:5.1f}  {f}  {reason}")
    print(f"{len(files) - bad} OK, {bad} too dark "
          f"(limits: highlights >= {ascii_check.MIN_HIGHLIGHTS}, light >= {ascii_check.MIN_LIGHT})")


# ---------------------------------------------------------------- command line
def main():
    p = argparse.ArgumentParser(description="Turn a photo, video or text into an ASCII video.")
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("photo", help="photo -> animated ASCII video")
    f.add_argument("path", help="path to the photo (jpg, png, webp)")
    f.add_argument("--effect", choices=list(ascii_photo.EFFECTS), default="plain")
    f.add_argument("--seconds", type=float, default=12, help="length in seconds (default 12)")
    f.add_argument("--color", choices=ae.COLOR_MODES, default="original")
    f.add_argument("--seed", type=int, help="fixed randomness, for exactly the same video")
    f.add_argument("--out", help="output file (default output\\<name>_<effect>.mp4)")

    v = sub.add_parser("video", help="video -> ASCII video")
    v.add_argument("path", help="path to the video (mp4, mov, avi, mkv, webm)")
    v.add_argument("--color", choices=ae.COLOR_MODES, default="original")
    v.add_argument("--max-seconds", type=float, help="only convert the first N seconds")
    v.add_argument("--out", help="output file (default output\\<name>_ascii.mp4)")

    t = sub.add_parser("text", help="text -> big letters made of ASCII")
    t.add_argument("text", help='the text, "|" = new line (e.g. "MERRY|XMAS")')
    t.add_argument("--style", choices=ascii_text.STYLES, default="rainbow")
    t.add_argument("--seconds", type=float, default=8, help="length in seconds (default 8)")
    t.add_argument("--seed", type=int, help="fixed randomness, for exactly the same video")
    t.add_argument("--out", help="output file (default output\\text_<text>_<style>.mp4)")

    b = sub.add_parser("batch", help="convert everything in input\\photo, input\\video and input\\text.txt")
    b.add_argument("--effect", choices=list(ascii_photo.EFFECTS), default="plain", help="effect for photos")
    b.add_argument("--seconds", type=float, default=12, help="length of photo videos")
    b.add_argument("--color", choices=ae.COLOR_MODES, default="original", help="colour for photos and videos")
    b.add_argument("--style", choices=ascii_text.STYLES, default="rainbow", help="style for texts")
    b.add_argument("--max-seconds", type=float, help="max length for videos")
    b.add_argument("--force", action="store_true", help="also redo videos that already exist")

    for sp in (f, v, t, b):                                     # every input type can show its code
        sp.add_argument("--code", action="store_true", help="show the source code scrolling at the bottom")
        sp.add_argument("--format", choices=list(ae.FORMATS), default="vertical",
                        help="vertical 9:16 (default), portrait 4:5, square 1:1, landscape 16:9, "
                             "original = same shape as the source")

    pc = sub.add_parser("piece", help="render a hand-made piece (pieces\\NNN_name.py) or a folder of pieces")
    pc.add_argument("path", help="a piece .py file or a folder with pieces")
    pc.add_argument("--seconds", type=float, help="length (default: SECONDS of the piece, or 12)")
    pc.add_argument("--out", help="output file (only for a single piece)")

    c = sub.add_parser("check", help="check videos for being too dark (default: everything in output\\)")
    c.add_argument("paths", nargs="*", help="mp4 files to check")

    sub.add_parser("preview", help="build output\\index.html with all videos and open it")

    args = p.parse_args()
    if args.cmd == "photo":
        out = run_photo(args.path, args.effect, args.seconds, args.color, args.seed, args.out, args.code, args.format)
    elif args.cmd == "video":
        out = run_video(args.path, args.color, args.max_seconds, args.out, args.code, args.format)
    elif args.cmd == "text":
        out = run_text(args.text, args.style, args.seconds, args.seed, args.out, args.code, args.format)
    elif args.cmd == "piece":
        path = Path(args.path)
        files = sorted(path.glob("[0-9][0-9][0-9]_*.py")) if path.is_dir() else [path]
        for fp in files:
            print(f"done: {run_piece(fp, args.seconds, args.out if len(files) == 1 else None)}")
        return
    elif args.cmd == "check":
        return check_videos(args.paths)
    elif args.cmd == "preview":
        return preview.build()
    else:
        return batch(args)
    print(f"done: {out}")


if __name__ == "__main__":
    main()
