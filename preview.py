# preview.py — builds output\index.html: one offline page with every video and its captions
import html
import webbrowser
from pathlib import Path

OUTPUT = Path("output")

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ASCII art — preview</title>
<style>
  body {{ margin: 0; background: #06080c; color: #c8d2dc; font: 15px/1.5 Consolas, "DejaVu Sans Mono", monospace; }}
  header {{ padding: 24px 32px; border-bottom: 1px solid #1c2630; }}
  h1 {{ margin: 0; color: #78ffc8; font-size: 26px; }}
  h2 {{ margin: 32px 32px 12px; color: #78ffc8; font-size: 18px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 20px; padding: 0 32px 32px; }}
  .card {{ background: #0e1218; border: 1px solid #1c2630; border-radius: 14px; overflow: hidden; }}
  .card.rejected {{ border-color: #ff5f57; }}
  video {{ width: 100%; max-height: 480px; object-fit: contain; display: block; background: #000; }}
  .info {{ padding: 10px 12px; }}
  .name {{ color: #fff; word-break: break-all; }}
  .meta {{ color: #6e7d8c; font-size: 13px; }}
  .bad {{ color: #ff5f57; font-size: 13px; }}
  details {{ margin-top: 8px; }}
  summary {{ cursor: pointer; color: #78ffc8; }}
  pre {{ white-space: pre-wrap; font-size: 12px; background: #06080c; padding: 8px; border-radius: 8px; }}
  button {{ background: #1c2630; color: #c8d2dc; border: 1px solid #2c3a48; border-radius: 6px; padding: 4px 10px; cursor: pointer; font: inherit; }}
  button:hover {{ border-color: #78ffc8; }}
</style></head>
<body>
<header><h1>ASCII art — preview</h1>
<div class="meta">{count} videos · hover a video to play it · built by preview.py</div></header>
{sections}
<script>
  // play on hover, pause when the mouse leaves
  document.querySelectorAll("video").forEach(v => {{
    v.addEventListener("mouseenter", () => v.play());
    v.addEventListener("mouseleave", () => v.pause());
  }});
  // copy captions to the clipboard
  document.querySelectorAll("button[data-copy]").forEach(b => b.addEventListener("click", () => {{
    navigator.clipboard.writeText(document.getElementById(b.dataset.copy).textContent);
    b.textContent = "copied!"; setTimeout(() => b.textContent = "copy captions", 1200);
  }}));
</script>
</body></html>
"""


def card(video, n):
    rel = video.relative_to(OUTPUT).as_posix()
    rejected = "rejected" in video.parts
    size = video.stat().st_size / 1e6
    caption = video.with_suffix(".txt")
    parts = [f'<div class="card{" rejected" if rejected else ""}">',
             f'<video src="{html.escape(rel)}" muted loop playsinline preload="metadata"></video>',
             f'<div class="info"><div class="name">{html.escape(video.name)}</div>',
             f'<div class="meta">{size:.1f} MB</div>']
    if rejected:
        parts.append('<div class="bad">rejected: too dark</div>')
    if caption.exists():
        parts.append(f'<details><summary>captions</summary><pre id="c{n}">'
                     f'{html.escape(caption.read_text(encoding="utf-8"))}</pre>'
                     f'<button data-copy="c{n}">copy captions</button></details>')
    parts.append("</div></div>")
    return "".join(parts)


def build(open_browser=True):
    videos = sorted(OUTPUT.rglob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)   # newest first
    groups = {"videos": [], "pieces": [], "rejected (too dark)": []}
    for v in videos:
        if "rejected" in v.parts:
            groups["rejected (too dark)"].append(v)
        elif "pieces" in v.parts:
            groups["pieces"].append(v)
        else:
            groups["videos"].append(v)
    n = 0
    sections = []
    for title, items in groups.items():
        if not items:
            continue
        cards = []
        for v in items:
            cards.append(card(v, n))
            n += 1
        sections.append(f"<h2>{title} ({len(items)})</h2><div class=\"grid\">{''.join(cards)}</div>")
    OUTPUT.mkdir(exist_ok=True)
    page = OUTPUT / "index.html"
    page.write_text(PAGE.format(count=len(videos), sections="\n".join(sections)), encoding="utf-8")
    print(f"preview: {page} ({len(videos)} videos)")
    if open_browser:
        webbrowser.open(page.resolve().as_uri())
    return page


if __name__ == "__main__":
    build()
