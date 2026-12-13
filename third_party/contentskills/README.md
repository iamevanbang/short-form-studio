# Files from ContentSkills by Blotato

Source: https://github.com/blotato/contentskills, commit `9db6bf12369e7d1452f9fd5fd87bb9cc5b2c8382` (2026-12-06).
License: MIT, Copyright (c) 2026 Blotato. The full text is in [`LICENSE`](LICENSE) in this folder.

**Every file in this folder is an unmodified copy** at the same path it has in ContentSkills (so their own imports
keep working). We don't edit them here. Our studio calls them as they are, from `scripts/contentskills.py`, which is
our own glue code. If we ever need to change one, the changed copy will move out of this folder, with a header saying
what changed.

| File | What it does for the studio |
| --- | --- |
| `pipeline/cut.py` | Sound-aware cut points: each cut lands where the voice really starts and stops, the end of a sentence keeps its tail, and pauses hidden inside words become jump cuts |
| `pipeline/cut_scan.py` | Finds coughs, clicks and breaths that have no word of their own (offered by ✨ Clean up) |
| `pipeline/level.py` | Evens out the voice phrase by phrase (quiet sentences up, loud ones down) |
| `pipeline/sounds.py` | Loudness to the level apps expect, optional voice polish, and sound effects mixed under the voice |
| `pipeline/settings.py`, `settings/defaults.json` | The settings `sounds.py` reads (audio levels) |
| `library/_shared/sfx/` | 29 sound effects. ContentSkills synthesizes them with its own code (`generate.py`, `generate_extra.py`), so they're covered by the same MIT license |
| `library/_shared/safe-zone.json` | Where TikTok, Reels and Shorts draw their own buttons and text on a 1080×1920 frame |
| `library/themes/index.json`, `library/themes/<theme>/theme.json` | The 17 built-in themes' palettes and fonts, for "🎨 New style from a theme" (read by `scripts/themes.py`) |
| `library/_shared/effects_engine.py` | The video effects engine (OpenCV) behind "✨ Effect" (called by `scripts/effects.py`) |
| `library/_shared/lighting.py`, `overlay_fx.py`, `signature.py`, `signature_kit.py`, `element_fx.py` | Effects the engine loads on import: lighting setups, camera overlays and more. The studio doesn't offer the element effects or her signature text moments |

The theme fonts are in the studio's `fonts/` folder (unmodified, each with its `<family>-LICENSE.txt` as ContentSkills ships it), because the renderer loads every font from there.

We are not affiliated with Blotato, and this project isn't made, endorsed or supported by them.
