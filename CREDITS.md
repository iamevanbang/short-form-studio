# Credits and where everything came from

This project was vibe coded with Claude (Anthropic's AI assistant, via Claude Code). We don't claim to have
invented the ideas here. What we did was tie existing pieces together and build a simpler, guided interface on top
of them. Everything we used, learned from or were inspired by is listed below. If something is missing or credited
wrong, please open an issue and we'll fix it.

## Where it started

**"Short-form edit system"** by **Nate Ryan** (https://nateryan.co): a set of rules he compiled and put together at
our request, shared with us as a claude.ai artifact (https://claude.ai/artifact/2BHyVgTNoJzog94X4mizMn), as a
replacement for Blotato's ContentSkills when editing talking-head short-form videos. It gave us the workflow this
project follows: transcribe the take, choose the words, add captions and text, preview, then export.
- Author: Nate Ryan, https://nateryan.co. Thank you, Nate!
- We did not copy its text or code into this repository. We wrote our own scripts following its workflow.

## Blotato ContentSkills

**ContentSkills by Blotato**: https://github.com/blotato/contentskills (homepage https://www.blotato.com/contentskills).
MIT License, Copyright (c) 2026 Blotato.
Created by **Sabrina Ramonov**, founder of Blotato, who introduces it in her tutorial
"Claude Just Made Content Creation Dangerously Easy": https://www.youtube.com/watch?v=PWAWVL4h5ac
(her video description links the ContentSkills repo as the editing skills used in that tutorial).

- ContentSkills is the original toolkit this project grew out of. Its review-in-a-web-app workflow, with notes for the
  agent and approval before the final render, inspired the same idea in our studio.
- Our **✨ Clean up** follows the same rules as ContentSkills' `pipeline/cut.py`: filler sounds always, "like" and
  "you know" only when set off by commas, a word said twice in a row, and for a restarted line keep the *last* take.
  We wrote ours before reading theirs, but the approach is the same, so credit for it belongs to them too.
- **Files we include from ContentSkills** (commit `9db6bf1`, all **unmodified**, in `third_party/contentskills/`
  with Blotato's `LICENSE`; that folder's `README.md` lists each one). They do the real work behind these studio features:
  - `pipeline/cut.py`: **Precise cuts**. Each cut lands where the voice really starts and stops, and sentence endings keep their tail.
  - `pipeline/cut_scan.py`: **Clean up** finding coughs, clicks and breaths that have no word.
  - `pipeline/level.py`: **Even out voice**, phrase by phrase.
  - `pipeline/sounds.py` (with `pipeline/settings.py` and `settings/defaults.json`): **Loudness for apps**
    (-14 LUFS), **Voice polish**, and mixing **🔊 sound effects** under the voice.
  - `library/_shared/sfx/`: the 29 sound effects. ContentSkills synthesizes them with its own code, so they carry its MIT license.
  - `library/_shared/safe-zone.json`: the exact **safe zones** for TikTok, Reels and Shorts.
  - `library/themes/index.json` and `library/themes/<theme>/theme.json` (17 themes): **🎨 New style from a theme**.
    We take each theme's palette and fonts and put them on our captions, hook titles, stats and lists. Her themes
    also have animated pieces, caption animations and transitions that run on her own renderer. We don't use those,
    only the look. Which of the theme's fonts plays which part is our choice (`scripts/themes.py`).
    Five of the six styles a new studio starts with (`presets/styles`: Glass, Historical, Tech, Psychedelic and
    Futuristic) are made this way; Glass and Tech were then adjusted. The sixth, Bold Poppins, is ours.
  - `library/_shared/effects_engine.py` with `lighting.py`, `overlay_fx.py`, `signature.py`, `signature_kit.py` and
    `element_fx.py` (which the engine loads): **✨ Effects**, about 60 frame effects (flash, glitch, whip, VHS, grain,
    light leaks, film burn, lighting setups, handheld camera…) that you place on words. We leave out her element
    effects, which need a cut-out of the speaker, and her signature moments, which are built around her own text and footage.
- **Fonts from ContentSkills' themes**, copied unmodified into `fonts/`, each with its license file beside it
  (`fonts/<family>-LICENSE.txt`, as ContentSkills ships them). SIL Open Font License 1.1: Anton, Archivo Black,
  Audiowide, Bangers, Barlow Condensed, Bebas Neue, Bowlby One, Comic Neue, DM Serif Display, IBM Plex Mono,
  Instrument Serif, Kalam, Michroma, Old Standard TT, Rajdhani. Apache License 2.0: Permanent Marker, Special Elite.
  Copyright belongs to each font's authors, as named in its license file.
- Our own glue code is `scripts/contentskills.py` (sound, cuts, safe zones), `scripts/themes.py` (themes) and
  `scripts/effects.py` and `scripts/live_fx.py` (effects). It turns our edit into their command-line options, runs their
  scripts unchanged, and turns the results back into our format. If we ever need to change one of their files, the
  changed copy will move out of `third_party/`, with a header saying what changed and a note here.
- Anything else we take from ContentSkills later keeps any separate license ContentSkills lists for it (see its
  `THIRD_PARTY_NOTICES.md`: D3, three.js, lottie-web, YuNet, PP-HumanSeg, fonts and adapted shader transitions each
  keep their own license).
- We will **not** reuse ContentSkills' gallery or example videos. They show its author, and its notices say the code
  license gives no right to use a person's likeness or voice. Product looks in its UI kits belong to their owners.
- "Blotato" and "ContentSkills" are names of their owner. This project isn't made, endorsed or supported by Blotato.

## GL Transitions

**GL Transitions**: https://github.com/gl-transitions/gl-transitions (gallery: https://gl-transitions.com).
MIT License, Copyright (c) 2017-present gl-transitions contributors. An open collection of transitions, written by its
community as small graphics-card programs.

- **⧓ Transitions** in the studio are theirs: 29 files (commit `e3b8076`), all **unmodified**, in
  `third_party/gl-transitions/` with the collection's `LICENSE`. Each file starts with its author and license; all 29 are MIT.
  Some appear twice with different settings (Dip to black and Dip to white, Push left and Push up). Their authors, by the
  name each file gives:
  - **gre** (Gaëtan Renaudeau, who started the collection): BrushWipe, CircleOpen, DirectionalWipe, Fade, FadeColor, FlashFade, InkBleed, LightStreaks, LightWipe, PaperTear, Pixelize, SlashSplit, StretchSlide, VhsTracking, WhipPan, WhipSpin, WhipTilt, WindowSlices
  - **0gust1**: SimpleZoom
  - **Anastasia Dunbar**: FilmBurn
  - **Brandon Anzaldi**: TvStatic
  - **Fernando Kuteken**: ClockWipe
  - **Gaëtan Renaudeau**: Directional
  - **Gunnar Roth**: GlitchMemories
  - **Matt DesLauriers**: GlitchDisplace
  - **rectalogic**: CrossZoom
  - **Sergey Kosarevsky**: DefocusBlur, Swirl
  - **Zeh Fernando**: DreamyZoom
- Ours: Fade to black, Fade from black, Fade to white and Fade from white; which of theirs the studio offers, their labels, lengths and settings, and the code that finds the cuts, reads both
  clips' frames and runs the transitions (`scripts/transitions.py`, `editor/transitions.js`).
- This project isn't made, endorsed or supported by the GL Transitions project.

## Research (ideas only, nothing copied)

- **Captions (captions.ai)**: we read its public help docs to learn which editing features feel friendly
  (one-click filler removal you can undo, tap-a-word menus, caption presets). We built our own versions; no code,
  text or assets were taken. Not affiliated.

## Design references (layout and usability guidance; no content copied)

- **Nielsen Norman Group, "10 Usability Heuristics for User Interface Design"** by Jakob Nielsen:
  https://www.nngroup.com/articles/ten-usability-heuristics/
- **Apple Human Interface Guidelines**: https://developer.apple.com/design/human-interface-guidelines/
- **Material Design 3** (Google): https://m3.material.io/

We checked the studio against these guides and changed it where it fell short. Each guide was used as follows:
- Contrast: small grey text now meets the 4.5:1 minimum that Apple's Accessibility page takes from WCAG AA
  (it was 3.5:1 on selected rows).
- Target sizes and spacing: bigger checkboxes and drag-box buttons, following Apple's minimum control sizes and
  Material's pointer-target and spacing guidance.
- Keyboard: a visible focus ring, steps you can reach with Tab and Enter, and a shortcut sheet (press `?`), following
  Nielsen's "flexibility and efficiency of use" and "help and documentation".
- Minimalist design: the guide panel can no longer push the transcript off screen, and tips fold away after you've
  seen them once. This follows Nielsen's "aesthetic and minimalist design" and Apple's advice against overcrowded toolbars.
- One main button per area: the header Import button is now secondary, following Material's button-emphasis levels
  and Apple's "only one primary action".
- Clear labels: the sound switches are labelled "Sound in the rendered video" and are no longer under "Selected:",
  following Nielsen's "match between system and the real world".
- Reduced motion is respected.

## Software and assets we use

| What | Used for | License | Bundled here? |
| --- | --- | --- | --- |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (SYSTRAN) | Word-by-word transcription | MIT | No, installed with pip |
| [CTranslate2](https://github.com/OpenNMT/CTranslate2) | Runs the Whisper model | MIT | No, installed with pip |
| Whisper `small.en` model (OpenAI; converted by SYSTRAN) | Speech recognition | MIT | No, downloaded on first run |
| [FFmpeg](https://ffmpeg.org) | Cutting, rendering, burning in captions (libass) | LGPL/GPL, depending on the build | No, installed separately |
| [fontTools](https://github.com/fonttools/fonttools) | Measuring text so caption boxes fit words | MIT | No, installed with pip |
| [NumPy](https://numpy.org) | Audio for transcription, effects | BSD-3-Clause | No, installed with pip |
| [OpenCV](https://opencv.org) (`opencv-python`) | Runs the ContentSkills effects engine | Apache 2.0 | No, installed with pip |
| [Three.js](https://threejs.org) 0.170.0, Copyright 2010-2024 Three.js authors | Draws the clips people make in 🧪 Render Lab | MIT | Yes: `editor/vendor/three/`, unmodified, with its `LICENSE` |
| [Poppins](https://github.com/itfoundry/Poppins), Copyright 2020 The Poppins Project Authors (Indian Type Foundry) | Caption and title font | SIL Open Font License 1.1 | Yes: `fonts/`, with `fonts/OFL.txt` |

## What's ours

The glue scripts in `scripts/` and the studio in `editor/` (the guided steps, word menu, Clean up, undo and history,
drag-to-place text, the timeline, 🧪 Render Lab with its player and style notes (`editor/lab/`, `scripts/lab.py`, `scripts/renders.py`), style-from-a-reference-video, final transcript check, and the glue that puts
ContentSkills' themes and effects into it) were written for this project with Claude. The six Render Lab reference sheets (`scripts/lab_styles/`) were supplied by Evan Bang.

The welcome video (`editor/welcome.mp4`) was made the same way: real recordings of the studio, edited with
OpenCV and FFmpeg, captioned with libass in Poppins, with sound effects from ContentSkills. The clip shown in it is the
maintainer's own, and they supplied the narration.

Short Form Studio is put together and maintained by [Evan Bang](https://www.evanbang.com) and released under the
MIT License (see `LICENSE`). The credit for the pieces above belongs to the people named there.

## Your own media

Videos you import, reference videos you upload, transcripts, edits, renders and contact sheets stay on your computer.
They're listed in `.gitignore` so they never end up in the public repository. Only use a reference video to study
its look. Don't publish other people's videos.
