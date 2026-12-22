# Styles

Each `<id>.json` here is one look (fonts, colors, sizes, positions) used to draw captions,
hook titles, stats and lists. A video uses the style named in its edit file (`"style"`),
otherwise `settings.json` -> `defaultStyle`.

A studio with no styles yet starts with copies of the six in the app's `presets/styles` (`ref-01` to `ref-06`, default
`ref-06`), five of them made from Blotato ContentSkills themes. From then on they're the person's own: updates never
change them. A new style gets the next free number, `ref-07` and up.

## The reference-video step (pipeline step 1)
1. In the studio, **Style -> ＋ New style from a reference video**. The video is saved to
   `reference/<id>.<ext>`, contact sheets go to `reference/<id>-sheet-N.jpg` (a frame every
   0.5 s, timestamped), and `<id>.json` is created as a copy of the default with
   `"status": "waiting"`.
2. The user tells their AI assistant: **"build my style from <id>"**. The assistant then:
   - reads the contact sheets (and pulls full-size frames with ffmpeg where detail matters),
   - fills in `<id>.json`: `name`, `notes` (what the look is), and the `captions`, `hook`,
     `stat`, `list` blocks (fonts, sizes in 1080x1920 px, colors, outline, positions),
   - adds any font the reference needs to `fonts/` (free/open-licensed only, e.g. Google Fonts),
   - renders a sample (`POST /api/style-sample?id=<id>&kind=hook`) and a short test to compare
     against the reference, then sets `"status": "ready"`.
   The open studio picks the change up by itself within a few seconds.
3. The user fine-tunes with **Quick tweaks** (saved straight into the style).

**Wide (16:9) and square (1:1) projects.** A style is written for the vertical 1080x1920 frame. For a wide 1920x1080 project the
studio converts it (`graphics.for_frame`): sizes, outlines and heights scale with the frame height (×0.5625),
captions get longer lines and sit in the lower third (`y` 0.84), and list items keep their share of the width.
To fine-tune, add a `"wide"` block with the values to use instead, in 1920x1080 pixels, for example
`"wide": {"captions": {"size": 64, "y": 0.86}, "hook": {"y": 260}}`. Only the fields given are replaced.
A square 1080x1080 project is converted the same way, except running text shrinks less (×0.8: the frame is as wide as
a phone's) and caption lines stay as long; captions sit at `y` 0.8. Fine-tune it with a `"square"` block.

Sizes are libass font sizes: on screen a font draws at about `size * em` pixels tall, where
`em = unitsPerEm / (winAscent + winDescent)` from the font file (0.5675 for Poppins).
