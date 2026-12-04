# captions.py — writes a ready-to-paste caption file per video, per platform (offline, simple templates)
# output\cat_build.mp4 -> output\cat_build.txt
import zlib
from pathlib import Path

BASE_TAGS = ["#asciiart", "#ascii", "#creativecoding", "#python", "#coding"]
KIND_TAGS = {
    "photo": ["#digitalart", "#photoedit", "#textart"],
    "video": ["#digitalart", "#videoedit", "#vfx"],
    "text": ["#typography", "#textart", "#lettering"],
    "piece": ["#generativeart", "#programming", "#satisfying"],
}
STYLE_TAGS = {"matrix": ["#matrix", "#hacker"], "fire": ["#fire"], "rainbow": ["#rainbow"],
              "build": ["#glitch"], "wave": ["#glitchart"], "zoom": ["#kenburns"]}
EXTRA_TAGS = ["#programmer", "#codinglife", "#pixelart", "#aesthetic", "#art", "#tech", "#developer"]

HOOKS = {
    "photo": ["this photo is now 100% text characters ✨",
              "every pixel of this photo became a character 🔤",
              "my photo, rebuilt one character at a time ⌨️"],
    "video": ["this clip, but every frame is made of text 🎞️",
              "I turned a video into pure ASCII ✨",
              "no pixels, only characters 🔤"],
    "text": ["'{name}' written with thousands of tiny characters ✨",
             "'{name}', typed by code ⌨️",
             "every letter of '{name}' is made of letters 🔤"],
    "piece": ["{name}, drawn with nothing but text ✨",
              "{name}: made of characters only 🔤",
              "this {name} is just text ⌨️"],
}
QUESTIONS = ["what should I turn into ASCII next? 👇", "which colour style is your favourite? 🎨",
             "drop a word and I'll make it out of characters ✍️"]


def _pick(options, key):
    # same video name -> always the same choice (crc32 = a fixed number per text)
    return options[zlib.crc32(key.encode("utf-8")) % len(options)]


def make_captions(kind, name, extra="", key=""):
    # kind: photo / video / text / piece, name: what is shown, extra: effect, style or colour
    key = key or f"{kind}:{name}:{extra}"
    hook = _pick(HOOKS[kind], key).format(name=name)
    tags = BASE_TAGS + KIND_TAGS[kind] + STYLE_TAGS.get(extra, [])
    insta_tags = (tags + EXTRA_TAGS)[:15]                 # Instagram: max ~15 hashtags is enough
    yt_title = f"{hook} #asciiart #shorts"[:100]          # YouTube titles are max 100 characters
    return "\n".join([
        "YOUTUBE SHORTS",
        f"title: {yt_title}",
        f"description: made with Python, every frame is only text characters. {' '.join(tags[:3])}",
        "",
        "TIKTOK",
        f"{hook} every frame is just text, made with Python 🐍",
        " ".join(tags[:5]),                               # TikTok: a few strong hashtags
        "",
        "INSTAGRAM REELS",
        f"{hook}",
        "made with Python, every frame is only text characters.",
        ".",
        " ".join(insta_tags),
        "",
        "PINNED COMMENT",
        _pick(QUESTIONS, key + "?"),
        "",
    ])


def write_captions(video_path, kind, name, extra=""):
    path = Path(video_path).with_suffix(".txt")
    path.write_text(make_captions(kind, name, extra), encoding="utf-8")
    return path
