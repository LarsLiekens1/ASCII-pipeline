# ASCII pipeline

Turn a **photo**, a **video** or a **text** into a vertical ASCII-art video, ready for TikTok, YouTube Shorts and Instagram Reels.

- 1080×1920 (9:16) by default, or square, 4:5, 16:9 or the **original shape** of your photo or video
- 30 fps, H.264 mp4, **no sound** (add your music while uploading)
- bright, saturated colours with a glow around the characters
- 100% free and offline: plain Python, no paid APIs, no GPU, runs on a normal Windows laptop
- your original files are never changed

| photo (`zoom`) | text (`fire`) | video (`matrix` + `--code`) | hand-made piece |
|:---:|:---:|:---:|:---:|
| ![photo](docs/photo.png) | ![text](docs/text.png) | ![video with code strip](docs/video_code.png) | ![piece](docs/piece.png) |

---

## The easiest way: the dashboard

Double-click **`start dashboard.bat`** (or run `python dashboard.py`). Your browser opens **ASCII Studio** on `http://localhost:8765`, a calm, simple page with everything in one place.

1. pick a tab: **photo**, **video**, **text** or **piece**
2. drop your files on the dashed box, or click it to choose them
3. click the photos or videos you want (more than one is fine), then pick the effect, colour, format and length
4. press **Render**: the job goes into a queue and you see the progress and the time left
5. the result appears under **Results**: hover to play, **download**, **copy captions** or **delete**

It runs only on your own laptop (`127.0.0.1`) and uses Python's built-in web server, so there are no extra packages and it works offline. Close the black window to stop it.

## Contents

1. [Install](#install)
2. [Quick start](#quick-start)
3. [Folder structure](#folder-structure)
4. [How it works: the big picture](#how-it-works-the-big-picture)
5. [The engine, step by step](#the-engine-step-by-step)
6. [Photo → video](#photo--video)
7. [Video → video](#video--video)
8. [Text → video](#text--video)
9. [Code strip and hand-made pieces](#code-strip-and-hand-made-pieces)
10. [Brightness check, captions and preview](#brightness-check-captions-and-preview)
11. [Command reference](#command-reference)
12. [Speed](#speed)
13. [Pitfalls we ran into](#pitfalls-we-ran-into)

---

## Install

You need Python 3.10 or newer. Then:

```bash
pip install -r requirements.txt
```

That installs only four packages:

| package | what for |
|---|---|
| `numpy` | all the maths on the grid of characters |
| `opencv-python` | resizing, colour conversion, blur, warping, reading videos |
| `Pillow` | drawing the characters once (glyph atlas), the big text and the code strip |
| `imageio-ffmpeg` | ships its own `ffmpeg.exe`, so you don't have to install ffmpeg yourself |

Test the engine:

```bash
python test_engine.py
```

This writes `output/test_original.png`, `test_matrix.png`, `test_white.png` and a 2-second `output/test.mp4`.

## Quick start

```bash
# photo -> 12 s ASCII video, no effect: the photo simply turns into ASCII
python ascii_convert.py photo input\photo\cat.jpg

# or with an effect
python ascii_convert.py photo input\photo\cat.jpg --effect build
python ascii_convert.py photo input\photo\cat.jpg --effect wave --color matrix
python ascii_convert.py photo input\photo\cat.jpg --effect zoom --seconds 8

# video -> ASCII video (only the first 15 seconds)
python ascii_convert.py video input\video\beach.mp4 --max-seconds 15

# text -> big letters made of characters ("|" = new line)
python ascii_convert.py text "MERRY|XMAS" --style fire

# everything in input\ at once, then open the preview page
python ascii_convert.py batch
python ascii_convert.py preview
```

Add `--code` to `photo`, `video`, `text` or `batch` to show the source code scrolling at the bottom of the video, like on the channel.

Add `--format` to choose another shape than 9:16:

| format | size | for |
|---|---|---|
| `vertical` (default) | 1080×1920 (9:16) | TikTok, YouTube Shorts, Instagram Reels |
| `portrait` | 1080×1350 (4:5) | Instagram feed |
| `square` | 1080×1080 (1:1) | square posts |
| `landscape` | 1920×1080 (16:9) | YouTube, normal video |
| `original` | same shape as the source, longest side 1920 px | nothing is cropped |

```bash
python ascii_convert.py photo input\photo\cat.jpg --format original
python ascii_convert.py video inputpython ascii_convert.py video input\video\beach.mp4 --format landscape
```

The grid simply grows with the frame: 9×18 px cells, so 1920 px wide = 213 columns. Text has no original shape, so `original` falls back to 9:16 there. Pieces keep their own 9:16 layout.

## Folder structure

```
ASCII-pipelines/
├── ascii_engine.py     shared engine: grid, glyph atlas, colours, glow, code strip, ffmpeg writer
├── ascii_photo.py      photo: plain (no effect), build, wave, zoom
├── ascii_video.py      video -> ASCII, any fps -> 30 fps
├── ascii_text.py       big text: typewriter, sparkle, rain, styles
├── render_piece.py     hand-made pieces (pieces/NNN_name.py) on the same engine
├── ascii_check.py      rejects videos that are too dark
├── captions.py         caption + hashtags per platform
├── preview.py          output/index.html with every video
├── ascii_convert.py    the command line that ties it all together
├── dashboard.py        local web dashboard (built-in http.server + a render queue)
├── dashboard.html      the dashboard page (plain HTML, CSS and JavaScript)
├── start dashboard.bat double-click to start the dashboard
├── test_engine.py      renders one test frame per colour mode
├── requirements.txt
├── docs/               images for this README
├── input/              your photos, videos and text.txt   (not in git)
│   ├── photo/          jpg, jpeg, png, webp
│   ├── video/          mp4, mov, avi, mkv, webm
│   └── text.txt        one text per line, "#" = comment
└── output/             the results                        (not in git)
    ├── <name>_<effect>.mp4 + <name>_<effect>.txt (captions)
    ├── pieces/
    ├── rejected/       videos that were too dark
    └── index.html      the preview page
```

`input/` and `output/` are in `.gitignore`, so your own photos and videos never end up on GitHub.

---

## How it works: the big picture

Every input type does the same thing in the end: it produces a **grid of characters with a colour per cell**, frame after frame. The engine turns each grid into an image and streams it to ffmpeg.

```mermaid
flowchart TD
    subgraph IN["input"]
        P["photo<br/>jpg / png / webp"]
        V["video<br/>mp4 / mov / ..."]
        T["text<br/>'MERRY|XMAS'"]
        PC["hand-made piece<br/>pieces/NNN_name.py"]
    end

    subgraph MAKE["make a grid per frame  (idx + colours)"]
        PE["ascii_photo.py<br/>plain / build / wave / zoom"]
        VE["ascii_video.py<br/>resample to 30 fps"]
        TE["ascii_text.py<br/>typewriter + sparkle + rain"]
        RP["render_piece.py<br/>frame(t) of the piece"]
    end

    subgraph ENGINE["ascii_engine.py"]
        G["image_to_grid()<br/>shrink · brightness · contrast · colour"]
        R["render_grid() / compose()<br/>glyph atlas × colours + glow"]
        CS["CodePanel<br/>scrolling source code (optional)"]
        W["VideoWriter<br/>raw RGB → ffmpeg pipe → H.264"]
    end

    subgraph AFTER["after every render"]
        CH{"ascii_check.py<br/>bright enough?"}
        OK["output/name.mp4<br/>+ captions .txt"]
        RJ["output/rejected/"]
        PV["preview.py<br/>output/index.html"]
    end

    P --> PE --> G
    V --> VE --> G
    T --> TE
    PC --> RP
    G --> R
    TE --> R
    RP --> R
    R --> CS --> W
    R --> W
    W --> CH
    CH -- yes --> OK --> PV
    CH -- no --> RJ --> PV
```

The same flow as one frame, in ASCII:

```
 photo / video frame                       grid 120 x 106                      frame 1080 x 1920
 +------------------+   crop to 9:16   +--------------------+   glyph atlas   +-------------------+
 |                  |   shrink with    | idx:  . : - = # @  |   x colours     | . : - = + * # % @ |
 |   (any size)     | ---------------> | col:  r g b per    | --------------> |  coloured chars   | --> ffmpeg --> mp4
 |                  |   INTER_AREA     |       cell         |   + glow        |  on near-black    |
 +------------------+                  +--------------------+                 +-------------------+
                           ^                                        ^
 text ---> big letters ----+  (coverage per cell)                   |
 piece --> frame(t) ------------------------------------------------+  (own cell size)
```

## The engine, step by step

`ascii_engine.py` is shared by everything. These are its building blocks.

### 1. The grid

| setting | value | why |
|---|---|---|
| cell | 9 × 18 px | characters are about twice as tall as they are wide |
| columns | 1080 / 9 = **120** | |
| rows | 1920 / 18 = **106** (78 with the code strip) | |
| ramp | `" .:-=+*#%@"` | from dark (space) to bright (`@`) |
| glitch characters | `"#@%&$*+=?!/\<>"` | for the build effect, typewriter and sparkle |
| background | `(6, 8, 12)` | almost black, a bit softer than pure black |

### 2. The glyph atlas: why it is fast

Drawing 12,720 characters per frame with Pillow takes far too long. Instead, every ASCII character (32–126) is drawn **once** at startup as a grey mask of 9×18 px, using Consolas, or DejaVu Sans Mono as a fallback:

```
ATLAS[ord("@") - 32]  =  18 x 9 numbers between 0 and 1  (how much "ink" each pixel has)
```

Rendering a frame is then pure numpy:

```
idx      (106, 120)            which character in every cell
ATLAS[idx]  (106, 120, 18, 9)  look up all masks at once
transpose + reshape  ->  (1908, 1080)   one big grey image with all characters side by side
colours  (106, 120, 3)  --resize NEAREST-->  (1908, 1080, 3)   every cell becomes a 9x18 block
mask x colours  =  coloured characters
```

The first version multiplied in 5 dimensions (`masks[idx] * colours`). Laying out the grey masks first and stretching the colours with `INTER_NEAREST` gives exactly the same result twice as fast. Converting to `uint8` as early as possible (`cv2.convertScaleAbs`) saves another 30%. In total it went from 150 ms to about 50 ms per frame.

### 3. Image → grid (`image_to_grid`)

1. **shrink** with `cv2.INTER_AREA` to 120×106. `INTER_AREA` takes the *average* of all pixels in a cell, so a cell is an honest summary and does not flicker.
2. **brightness** per cell: `0.299 R + 0.587 G + 0.114 B`, because the eye is most sensitive to green.
3. **stretch the contrast**: the darkest 2% becomes 0 and the brightest 2% becomes 1, so every photo uses the whole ramp, even a dull phone photo. For videos these levels are smoothed between frames, which avoids flicker.
4. `** 0.8` lifts the dark parts a little.
5. **pick the character** from the ramp and **pick the colour**:

| colour mode | how |
|---|---|
| `original` | the photo's own colours via HSV: saturation × 1.6, value `0.35 + 0.65 · V^0.6` (dark parts lifted, never below 35%) |
| `matrix` | dark green → light green by brightness |
| `white` | grey → white |

### 4. Glow

A blurred copy (`cv2.GaussianBlur`, sigma 5) is added on top of the sharp image (`cv2.scaleAdd`), so every character seems to give off light. This, the lifted darks and the extra saturation fix the "too dark" problem of the earlier videos.

### 5. Writing the video

No temporary PNG files. Every frame goes as raw RGB bytes through a pipe straight into ffmpeg:

```
ffmpeg -f rawvideo -pix_fmt rgb24 -s 1080x1920 -r 30 -i -   -an -c:v libx264 -preset veryfast -crf 18 -pix_fmt yuv420p -movflags +faststart out.mp4
```

- `-an`: no audio track
- `-crf 18`: high quality, so the thin characters stay sharp
- `yuv420p`: plays on every phone and platform
- `+faststart`: the video starts playing before it has fully downloaded

Every effect is a **generator** (`yield`). Frames are made one at a time and written immediately, so there are never 360 frames in memory at the same time.

## Photo → video

```bash
python ascii_convert.py photo <photo> --effect plain|build|wave|zoom [--seconds 12] [--color original|matrix|white] [--seed 1] [--code]
```

The photo is read and cropped to the centre **once**, then shrunk to a working image of 480×848: 4×8 px per cell, the same 1:2 ratio. The effects deform this small image instead of a 12-megapixel photo.

**plain** (the default): no effect. The photo turns into ASCII once and stays exactly like that for the whole video, without fading in or out. Because every frame is the same grid, the engine renders it only once and writes that frame again and again, so a 12 s video takes about 9 s.

**build**: the photo appears cell by cell.

```
appear[row, col] = 55% random + 45% (row / rows)      -> roughly top to bottom
frame k:   k <  appear - 0.3 s   -> empty
           k <  appear           -> random glitch character (whiter)
           k >= appear           -> the right character
last second: fade to black, so the end matches the empty start (loop)
```

There is no loop over cells. Two boolean masks ("visible", "glitching") and `np.where` handle all 12,720 cells at once.

**wave**: every row shifts left and right along a moving sine with `cv2.remap`:

```
map_x = x + 4% · sin(2π · (2 · y/h  −  2 · k/n))
```

The time part makes exactly 2 full cycles per video, so the last frame flows into the first one. `remap` needs `float32` maps.

**zoom**: a slow Ken Burns push to the centre (1× → 1.4×) with `cv2.warpAffine` and the matrix `[[z, 0, cx(1−z)], [0, z, cy(1−z)]]`. Smoothstep (`3t² − 2t³`) makes it start and stop gently. Half a second of fade at both ends hides the jump back when it loops.

`--seed` fixes the randomness, so the same seed gives exactly the same video.

## Video → video

```bash
python ascii_convert.py video <video> [--color ...] [--max-seconds 15] [--code]
```

Every frame goes through `image_to_grid` and nothing else is added: no fade, no effect, just the video in ASCII. The tricky part is the frame rate. The output is always 30 fps, so the conversion is **time-based**: output frame *k* shows the moment *k / 30* s.

```
source 60 fps:  |0|1|2|3|4|5|6|7|      every other frame has no output moment -> cap.grab() skips it
output 30 fps:  |0 . |1 . |2 . |3 . |   (no colour conversion, no rendering: cheap)

source 24 fps:  |0  |1  |2  |3  |      sometimes two output moments fall in one source frame
output 30 fps:  |0 |0 |1 |2 |3 |3 |    -> that grid is written twice
```

One rule handles 60, 50, 30, 25 and 24 fps. The progress bar shows how far it is and an estimate of the time left. Phone videos filmed upright are rotated automatically by OpenCV.

## Text → video

```bash
python ascii_convert.py text "MERRY|XMAS" --style rainbow|fire|matrix [--seconds 8] [--code]
```

1. **Big letters.** The text is drawn once at 200 px in a bold font (Arial Bold, with Consolas Bold or DejaVu Sans Bold as fallback), cropped to the ink, and shrunk to the grid with `INTER_AREA`. Each cell now holds its **coverage**: how much of it is ink (0..1). Cells above 8% belong to a letter. Full cells get `@`, edges get lighter characters like `:` or `=`, so the letters get soft edges. `|` starts a new line, and a long text without `|` is wrapped automatically.
2. **Typewriter.** Letters appear from left to right in the first 35% of the video, and each cell glitches for a moment first.
3. **Sparkle.** Every frame, about 3% of the letter cells flash a random character in a whiter colour.
4. **Rain.** Every column has a falling "head" with a 14-row fading tail of random characters, at 35% brightness. Each column falls a whole number of times per video (1, 2 or 3), so the rain loops seamlessly.
5. **Styles:**

| style | colour |
|---|---|
| `rainbow` | the hue moves over space and turns twice per video (HSV → RGB) |
| `fire` | red at the top → orange → yellow → almost white at the bottom (hottest), flickering per column |
| `matrix` | green with a slow lighter diagonal band |

## Code strip and hand-made pieces

### `--code`

With `--code` the art moves up (78 rows instead of 106) and a code window appears at the bottom. It shows the window dots, the file name and the source of the module that made the video, with syntax colours. The code scrolls exactly once per video. The whole source is drawn **once** as a tall image, and every frame only copies a slice of it, doubled so it wraps around without a seam.

### Pieces (`render_piece.py`)

The hand-made pieces from `ascii-art-repo/pieces/` now run on the same engine:

```bash
python ascii_convert.py piece ..\ascii\ascii-art-repo\pieces\010_black_hole.py
python ascii_convert.py piece ..\ascii\ascii-art-repo\pieces          # every piece in the folder
```

It uses the same layout as the old `render.py`: title and subtitle on top, the art at y = 230 and at most 1000 px wide, the piece's own code in a window at the bottom. What the shared engine adds:

- `get_atlas(cell_w, cell_h)` builds an atlas for **any cell size** (pieces use 64 to 160 columns) and caches it with `lru_cache`.
- `compose(..., bg=...)` supports the per-cell background glow that pieces like the black hole return.
- The new glow on top, and dark colours lifted with `** 0.72`.

The piece format stays the same: `COLS`, `ROWS`, `RAMP`, optional `COLORS`, `SECONDS` and `SHOW_TITLE`, and a `frame(t)` that returns a list of strings or `(lines, fg, bg)`. The original repo is only read, never changed. Sound (`--sound` in the old `render.py`) was dropped on purpose, because music is added while uploading.

## Brightness check, captions and preview

### Too-dark check (`ascii_check.py`)

The average brightness of a frame is a bad measure here: ASCII on black is about 95% black, even in a great video. So the check reads 24 frames spread over the video and measures two things, using V = the brightest RGB channel:

| measure | meaning | limit |
|---|---|---|
| **highlights** | 95th percentile of the lit pixels: do the brightest characters get really bright? | ≥ 180 |
| **light** | average V over the whole frame: is there enough light in total? | ≥ 14 |

The median over the 24 frames ignores the dark fade-in and fade-out frames. The limits are calibrated on the channel's own videos:

| video | highlights | light | result |
|---|---|---|---|
| 001 donut (old) | 238 | 21.3 | OK |
| 010 black hole (old) | 245 | 21.5 | OK |
| 014 sharks (old) | 226 | **7.8** | too dark |
| 015 creation (old) | 241 | **10.8** | too dark |
| 015 creation (new engine) | 241 | 18.6 | OK |

After every render, a video that is too dark is moved to `output/rejected/` so you don't upload it by accident. `python ascii_convert.py check [files]` only reports and never moves anything, so it is safe to run on old videos.

### Captions (`captions.py`)

Next to every approved video comes a `.txt` with ready-to-paste text for **YouTube Shorts** (title of at most 100 characters with `#shorts`, plus a description), **TikTok** (caption and 5 strong hashtags), **Instagram Reels** (caption and up to 15 hashtags) and a pinned comment. Hashtags depend on the type (photo, video, text, piece) and the effect or style. The wording is picked from templates with a fixed choice per video name (`crc32`), so you get variety between videos but the same result when you render again. Everything is offline.

### Preview (`preview.py`)

```bash
python ascii_convert.py preview
```

This builds `output/index.html`, one offline page with every video grouped into videos, pieces and rejected. A video plays when you hover over it, and the captions can be copied with one click. `batch` rebuilds the page automatically at the end.

## Command reference

| command | options | output |
|---|---|---|
| `photo <file>` | `--effect plain\|build\|wave\|zoom` · `--format vertical\|portrait\|square\|landscape\|original` · `--seconds 12` · `--color original\|matrix\|white` · `--seed N` · `--code` · `--out` | `output/<name>_<effect>.mp4` |
| `video <file>` | `--color ...` · `--format ...` · `--max-seconds N` · `--code` · `--out` | `output/<name>_ascii.mp4` |
| `text "<text>"` | `--style rainbow\|fire\|matrix` · `--format ...` · `--seconds 8` · `--seed N` · `--code` · `--out` | `output/text_<text>_<style>.mp4` |
| `batch` | `--effect` · `--format` · `--seconds` · `--color` · `--style` · `--max-seconds` · `--force` · `--code` | everything in `input/`, skips what already exists |
| `piece <file or folder>` | `--seconds` · `--out` | `output/pieces/<piece>.mp4` |
| `check [files]` | | brightness report (default: all of `output/`) |
| `preview` | | `output/index.html`, opened in the browser |

`batch` keeps going when one file fails and lists the failures at the end. Use `--force` to render videos again that already exist.

## Speed

Measured on a normal laptop, without a GPU:

| what | per frame | 12 s video (360 frames) |
|---|---|---|
| render one grid (`render_grid`) | ~50 ms | |
| photo `plain` | rendered once | ~9 s |
| photo `build` / `wave` / `zoom` | ~60 ms | ~22 s |
| video, 30 fps source | ~65 ms | ~25 s |
| text | ~55 ms | |

What stays the same is computed **outside** the frame loop: the cropped and shrunk photo, the coordinate grids for `remap`, the final grid of `build`, the text coverage, the glyph atlas and the code image.

## Pitfalls we ran into

- **`cv2.remap` wants `float32` maps.** numpy quietly turns them into `float64`, and then remap fails.
- **OpenCV reads BGR**, so always `cv2.cvtColor(img, cv2.COLOR_BGR2RGB)` first.
- **`cv2.cvtColor` RGB↔HSV on `float32`** expects RGB in 0..1 and gives **H in 0..360** (not 0..1), with S and V in 0..1.
- **`cv2.imread` returns `None` on Windows paths with special characters** (é, ë, …). `load_image` reads the bytes with `np.fromfile` and decodes them with `cv2.imdecode`.
- **Notepad puts an invisible BOM** (`﻿`) at the start of `text.txt`. Reading with `utf-8-sig` removes it.
- **Average brightness lies for ASCII on black.** See the brightness check above.
- **Loops:** anything that moves over time uses a whole number of cycles per video (wave, rainbow, rain), and the rest fades in and out.
