# ascii_convert.py — CLI: foto / video / tekst -> ASCII-video (1080x1920, 30 fps, zonder geluid)
# voorbeeld: python ascii_convert.py foto input\foto\kat.jpg --effect opbouw --duur 12
import argparse
from pathlib import Path

import ascii_engine as ae
import ascii_foto


def default_out(src, suffix):
    # output\<naam>_<suffix>.mp4 — het origineel wordt nooit overschreven
    return Path("output") / f"{Path(src).stem}_{suffix}.mp4"


def main():
    p = argparse.ArgumentParser(description="Zet een foto, video of tekst om naar een ASCII-video.")
    sub = p.add_subparsers(dest="cmd", required=True)

    # --- foto ---
    f = sub.add_parser("foto", help="foto -> geanimeerde ASCII-video")
    f.add_argument("pad", help="pad naar de foto (jpg, png, webp)")
    f.add_argument("--effect", choices=list(ascii_foto.EFFECTS), default="opbouw")
    f.add_argument("--duur", type=float, default=12, help="lengte in seconden (standaard 12)")
    f.add_argument("--kleur", choices=ae.KLEURMODI, default="origineel")
    f.add_argument("--seed", type=int, help="vaste willekeur, voor exact dezelfde video")
    f.add_argument("--out", help="uitvoerbestand (standaard output\\<naam>_<effect>.mp4)")

    args = p.parse_args()

    if args.cmd == "foto":
        out = args.out or default_out(args.pad, args.effect)
        ascii_foto.foto_to_video(args.pad, out, args.effect, args.duur, args.kleur, args.seed)
        print(f"klaar: {out}")


if __name__ == "__main__":
    main()
