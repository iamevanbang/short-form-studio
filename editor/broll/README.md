# ✨ Animated B-roll: how it's drawn, and how to add a template

An animation is stored in the edit as data (`edit.visuals`), never as code: which template, which words, and its
parameters. The same definition is used by the dialog, the AI, the live draft, the preview and the export.

| File | What it does |
| --- | --- |
| `scripts/broll.py` | `CATALOG` (every template and its parameters), the checks, the timing from words, the clip cache and drawing jobs |
| `editor/broll/scenes.js` | Draws the templates: `prepare(entry, output)` → `{ drawFrame(i), dispose() }` |
| `editor/broll/kit.js` | Text fitting, icons, easing, seeded randomness |
| `editor/broll/phone3d.js` | The 3D phone (Three.js), with one shared WebGL renderer |
| `scripts/visuals.py` | The `custom` template: scenes the AI lays out itself, drawn in Python |

**Render.** `cut.animations()` lists the clips a render needs, using the cut points that render will use. The page draws
each missing one at full size and posts raw RGBA frames in order, one batch at a time (`/api/broll/start`, `/frames`,
`/finish`, `/cancel`). The server only accepts clips it asked for. FFmpeg packs them losslessly (FFV1, with transparency
for overlays) into `data/cuts/broll/<key>.mkv`; the file gets its name only when every frame is in. `cut.py` lays
them over the picture by frame number, under effects, captions and titles. A missing clip stops the render with a
message; it's never left out quietly. The key covers everything that changes the drawing, so an unchanged one is reused.
Clips unused for 30 days, or over 8 GB in total, are removed.

## Add a template

1. **`scripts/broll.py`, `CATALOG`:** add an entry with `name`, `about`, `use` (when an AI should pick it), `params`
   (built with `T` text, `N` number, `C` choice, `B` yes/no, `L` list of texts, `R` rows, plus `**LOOK`) and an
   `example`. The dialog's controls, the checks and the AI's instructions come from this.
2. **`scenes.js`:** write `function my_template(S)` returning `{ draw(t) }` and add it to `SCENES`, in the same order
   as the catalog. `S` has `c` (a 2D canvas context), `T` (times: `dur`, `ein`, `emph`), `p` (parameters), `C`
   (colors), `F` (fonts), `A` (the area clear of captions) and `W`. Units: the frame's short side is 1080.
3. Rules: a frame depends only on `t`; use `S.rand` for randomness, set up before `draw`; fit text with `fit`, never cut it
   off; let the main point land at `T.emph`; call `plate` so text stays readable as an overlay; no network, no brands.
4. If you change how something existing is drawn, raise `ENGINE` in `scripts/broll.py` so old clips are drawn again.
5. Run `tests/test_broll.py` and `tests/test_broll_browser.py`. They pick up a new template from the catalog and check its
   defaults, its example, every shape, cutaway and overlay, and that it draws the same frame twice.
