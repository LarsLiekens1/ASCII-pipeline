# ascii_convert.py — CLI: photo / video / text -> ASCII video (1080x1920, 30 fps, no sound)
# example: python ascii_convert.py photo input\photo\cat.jpg --effect build --seconds 12
import argparse
from pathlib import Path

import ascii_engine as ae
import ascii_photo
import ascii_text
import ascii_video


def default_out(src, suffix):
    # output\<name>_<suffix>.mp4 — the original is never overwritten
    return Path("output") / f"{Path(src).stem}_{suffix}.mp4"


def main():
    p = argparse.ArgumentParser(description="Turn a photo, video or text into an ASCII video.")
    sub = p.add_subparsers(dest="cmd", required=True)

    # --- photo ---
    f = sub.add_parser("photo", help="photo -> animated ASCII video")
    f.add_argument("path", help="path to the photo (jpg, png, webp)")
    f.add_argument("--effect", choices=list(ascii_photo.EFFECTS), default="build")
    f.add_argument("--seconds", type=float, default=12, help="length in seconds (default 12)")
    f.add_argument("--color", choices=ae.COLOR_MODES, default="original")
    f.add_argument("--seed", type=int, help="fixed randomness, for exactly the same video")
    f.add_argument("--out", help="output file (default output\\<name>_<effect>.mp4)")

    # --- video ---
    v = sub.add_parser("video", help="video -> ASCII video")
    v.add_argument("path", help="path to the video (mp4, mov, avi, mkv, webm)")
    v.add_argument("--color", choices=ae.COLOR_MODES, default="original")
    v.add_argument("--max-seconds", type=float, help="only convert the first N seconds")
    v.add_argument("--out", help="output file (default output\\<name>_ascii.mp4)")

    # --- text ---
    t = sub.add_parser("text", help="text -> big letters made of ASCII")
    t.add_argument("text", help='the text, "|" = new line (e.g. "MERRY|XMAS")')
    t.add_argument("--style", choices=ascii_text.STYLES, default="rainbow")
    t.add_argument("--seconds", type=float, default=8, help="length in seconds (default 8)")
    t.add_argument("--seed", type=int, help="fixed randomness, for exactly the same video")
    t.add_argument("--out", help="output file (default output\\text_<text>_<style>.mp4)")

    args = p.parse_args()

    if args.cmd == "photo":
        out = args.out or default_out(args.path, args.effect)
        ascii_photo.photo_to_video(args.path, out, args.effect, args.seconds, args.color, args.seed)
    elif args.cmd == "video":
        out = args.out or default_out(args.path, "ascii")
        ascii_video.video_to_video(args.path, out, args.color, args.max_seconds)
    elif args.cmd == "text":
        out = args.out or Path("output") / f"text_{ascii_text.slug(args.text)}_{args.style}.mp4"
        ascii_text.text_to_video(args.text, out, args.style, args.seconds, args.seed)
    print(f"done: {out}")


if __name__ == "__main__":
    main()
