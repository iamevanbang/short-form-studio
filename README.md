# Short Form Studio

**Edit your talking-head shorts by editing words.**

Drop in the take you just filmed. Short Form Studio writes out everything you said, and you cut the video by editing
the text. Then add hook titles, stats, lists, captions and effects, preview, and export a vertical 1080×1920 video
ready for Reels, TikTok and Shorts, a wide 1920×1080 one for YouTube and websites, or a square 1080×1080 one for
feed posts. One edit can export all three.

Everything runs on your own computer. Your videos are never uploaded anywhere.

> Vibe coded with Claude. We didn't invent the ideas here. We tied great existing work together and built a cleaner,
> guided interface on top. See [CREDITS.md](CREDITS.md) for everyone whose work this builds on.

## Install it with Claude

Open **Claude Code** (the **Code** tab in the Claude desktop app, or `claude` in a terminal) and paste this:

```
Install Short Form Studio from https://github.com/iamevanbang/short-form-studio into a folder named short-form-studio in my user folder (not in OneDrive). Then follow the "First run" steps in its CLAUDE.md to check my computer, install what's missing, and open the studio.
```

Claude downloads the studio, checks your computer, tells you what's missing and asks before installing anything.
(A regular Claude chat can't install software: it has to be Claude Code.) Windows 10/11.

---

## What it does

| Step | What you do |
|---|---|
| **1 · Style** | Pick the look of your captions and titles. Six styles are ready to use. Make more from 17 [ContentSkills](https://github.com/blotato/contentskills) themes, or build one from a video you like. Set it once and reuse it for every video. |
| **2 · Import** | Bring in your take (.MOV, .MP4, HDR or not). Every word is transcribed automatically, on your computer. Choose a vertical short, a wide or a square video (it matches your clip unless you pick), and switch any time with **Shape** under the video. A tall phone clip in a wide video can show whole, on **blurred sides**. |
| **3 · Words** | Your video becomes text. Untick a phrase or click a word to cut it. **✨ Clean up** removes ums, stutters and restarted lines in one click. |
| **4 · Text** | Add hook titles, big stats and lists right as you say them. Captions are added for you. Add effects like glitch, VHS or a flash (60 to choose from): click a clip, click an effect, and it plays. |
| **5 · Preview** | Press Play and watch it through: cuts, text, effects and renders are all live, with nothing to render. **🔊 Hear the final sound** is optional: it mixes in the voice cleanup and loudness. |
| **6 · Export** | Full-quality export (1080×1920, 1920×1080 wide or 1080×1080 square), checked automatically by re-transcribing it, so no word gets clipped. You choose the name and folder each time. Tick **Also export** to get the same video in other shapes too, or a **caption file (.srt)** for YouTube and LinkedIn. |

You also get:
- **A timeline like a video editor.** Drag the playhead to scrub. Drag a block's front or back handle to make it shorter or longer, or drag the whole block to move it. Caption handles choose which words of a phrase get captions; sound effects can be dragged earlier or later.
- **Slice, select and remove on the timeline.** **✂ Slice** above the timeline (or `S`) cuts what's at the playhead in two: the clip, or a text, effect or render, which carries on across the cut. Drag a box around blocks and press `Delete` to remove them; the space stays open (black and silent) until you click **⇤ Close gap**, which moves everything after it left. To drop a stretch in one go, drag the red **[ ]** beside the playhead around it and click **✂ Remove selected area**. Text, effects, captions and sounds stay in sync.
- **Effects you see right away.** Click a clip on the timeline, click **✨ Effect**, and click one: it's on the clip and plays by itself in a few seconds. Click another to swap it, and drag its block to move or stretch it. The studio draws the real effect in the background, only where it plays; heavy ones on a long stretch take longer the first time.
- **⧓ Transitions between clips.** Point between two clips on the timeline, click the square that appears, and click a transition: cross dissolve, fade to or from black or white, whip pan, zoom blur, paper tear, glitch, film burn and more (35 in all). It plays right away, you can set its duration, and your voice and captions stay put. All but the four fades come from the open [GL Transitions](https://github.com/gl-transitions/gl-transitions) collection; see [CREDITS.md](CREDITS.md) for each author.
- **＋ Photo or video.** Put your own photo, screenshot, logo or second video on a lane above your video while your voice keeps playing. Fill the frame, show all of it, or tuck it in a corner, then drag, resize, trim or slice it. An added video starts muted, with its own volume slider. The studio works on a copy; your file isn't changed.
- **🎨 Color.** Sliders for brightness, contrast, saturation and warmth, shown right away. Click a video clip, photo, video or render on the timeline and it lights up: the sliders change only that one. With nothing selected they change the whole video. **Reset** puts it back. Captions and titles keep their own colors.
- **🧪 Render Lab.** Pick what you want (a big title, name tag, checklist, countdown, big stat and more, or describe anything else), a style (Particle Energy, The Throwback, Neo Brutalism, Cinematic Metallic, Holographic HUD, Liquid Glass, or your video's own look), a color and an animation, 3, 5 or 7 seconds, with or without sound, and your own AI writes it for you in 3D, on your computer. Watch it, then click **＋ Insert on new video lane** or **✎ Edit render**. It sits above your video, so your own sound keeps playing. See [Render Lab](#render-lab).
- **Text you edit right on the video.** Captions and titles follow the playhead as you scrub or play. Click one to change its font, size and colors under the video, drag it to move it, or double-click it to retype it. Change one caption, a few selected phrases, or all of them. Text is only added to the file when you export, so it's never stuck in a preview.
- **Undo, redo and a full history.** Go back to any saved version of an edit.
- **Guidance for first-timers.** A two-minute welcome video and tip bubbles on each step. Tick *"don't pop up tips anymore"* once you're comfortable; **？ Tour** brings them back.
- **Edit with AI (optional).** Works with any AI assistant, or none. See [Edit with AI](#edit-with-ai).

---

## Edit with AI

The studio works fine without any AI. When you want help, use the AI you already pay for: there's no extra
subscription and no API key. Every change goes through the same checks: it's validated against your transcript,
you see it before it's applied, and **↶ Undo last AI change** puts things back.

**Ask from inside the studio (Claude Code or Codex on your PC).** If you have
[Claude Code](https://claude.com/claude-code) (with a Claude plan) or [Codex](https://github.com/openai/codex)
(with a ChatGPT plan) installed and signed in, the studio finds it. Pick it in **⚙ Settings → AI assistant**
(Automatic picks whichever is installed). Then click **✎ Ask AI**, select phrases if it's about part of the video,
type what you want ("add motion graphics throughout: a hook title in the first 3 seconds and a stat whenever I say
a number") and click **✨ Ask**. A minute later you see the list of changes; click **Apply changes**. The AI gets
your transcript and request only: no access to your files, commands or the internet.

**How much of your plan is left.** With Claude Code or Codex connected, a small dial at the top shows how much of your
plan's 5-hour limit is used, or your weekly limit when that one is running out first. It turns amber at 75% and red at 90%. Click it for every limit and
when it resets. It updates when the studio opens, every 30 minutes and after each AI request. It counts your whole plan,
not just the studio, and checking uses none of it. It says **Usage unavailable** if the tool can't be read, and isn't
shown with copy & paste or an API key.

**Any AI chat (ChatGPT, Claude, Gemini…), copy & paste.** Pick **Any AI chat** in Settings (it's also what you get
when neither tool is installed). Type what you want and click **📋 Copy AI Editing Request**, paste it into the
chat, then copy the chat's reply, click **📥 Import AI Editing Plan**, paste it and click **Apply changes**.

**Working on the studio itself in Claude Code or Codex.** Open the studio's folder in it and ask in plain words.
It reads [AI_GUIDE.md](AI_GUIDE.md) and makes changes through the studio, which updates by itself.

Either way, the assistant sees your transcript and notes, so they go to that AI provider under its terms. Your video
stays on your computer.

---

## Render Lab

Nothing in it is ready-made: every clip is written for you by your own AI assistant, so it needs Claude Code or Codex
connected in ⚙ Settings.

1. Click **🧪 Render Lab** on the left and pick what to make: Big Title, Title Bar, Name Tag, Checklist, Quote Card, Big Stat, Countdown,
   Progress Bar, Star Rating, Status Badge, Notification, Button or Callout, then type its words. Or pick **Anything else** and describe it.
2. Pick a style, one of its colors and one of its animations. The small sketch shows them together. Then a length (3, 5 or 7 seconds), a full or see-through background, and whether it has sound effects.
3. Click **Create render**. It usually takes one to four minutes (with Claude Code, **⚡ Faster** uses its lighter model and took about half as long in our tests); you can close Render Lab and keep editing meanwhile. The
   studio checks that the clip draws in every video shape, and sends it back to be fixed if it doesn't.
4. Watch it. **✎ Edit render** makes a new version from what you say should change and keeps the old one.
   **＋ Insert on new video lane** puts it above your video at the playhead.
5. On the timeline, drag it to move it, drag an end to trim it, or slice it. Select it to move and size it on the video and
   to set its volume. Renders that overlap get a lane each.
6. Export as usual. The studio first draws the clips at full size (**✨ Prepare renders** in the Export step does that ahead
   of time), so keep the tab open until the render itself starts. One edit gives all three shapes.

Clips are kept in `renders` in your projects folder and can go on any of your videos. **✕** in **My renders** only takes one
out of the list; videos that use it keep it.

**What leaves your computer.** Your description, the choices you made, your style's colors and fonts and the studio's notes and
sample picture for the style you picked go to your AI provider (when editing, the clip's code too), and it counts toward your
plan's usage. Your video, sound and transcript aren't sent. Playing, placing and exporting a clip works offline and never
asks the AI again.

**Is it safe to run?** A clip is a small program, so it runs in a sealed frame with no access to the studio, your files or the
internet, and one that hangs is stopped.

**What it isn't.** These are drawings. The studio doesn't make realistic footage of people or places and has no stock
library; film those yourself. A person scrolling becomes, say, a phone that scrolls.

## Install (Windows)

### The easy way: let Claude set it up

Paste the message from [Install it with Claude](#install-it-with-claude) into Claude Code. Or step by step:

1. Download the [latest release](https://github.com/iamevanbang/short-form-studio/releases/latest): **Source code (zip)**, then unzip it somewhere outside OneDrive
   (for example a `short-form-studio` folder in your user folder). Or `git clone` it.
2. Open that folder in Claude Code (the Claude desktop app's **Code** tab, or `claude` in a terminal there).
3. Say **"set up Short Form Studio"**, or type `/setup`.

Claude checks your computer for everything the studio needs and tells you what's already there and what's missing.
It asks before installing anything, then installs only what you approve, checks again, adds a desktop shortcut
and opens the studio.

What it may install (all free):

| What | Why | Size |
|---|---|---|
| Python 3.12 (winget `Python.Python.3.12`) | runs the studio | ~30 MB |
| FFmpeg full build (winget `Gyan.FFmpeg`) | cuts video, draws captions | ~200 MB |
| faster-whisper, numpy, fonttools, opencv-python (pip) | transcription, fonts, effects | ~250 MB |
| Speech model `small.en` (Hugging Face) | turns your speech into text, on your computer | ~470 MB |

[Blotato ContentSkills](https://github.com/blotato/contentskills) (themes, effects and sounds) comes with the studio, so
there's nothing extra to install for it.

### What you start with

Every new install starts with the same setup:

- **Six ready-made styles**, with **Futuristic** as the default for new videos. Switch any time in the **Style** step.

  | Style | Look | From |
  |---|---|---|
  | Bold Poppins, yellow word | big white titles, the spoken word in yellow | made for this studio |
  | Glass | dark text on a white box, blue highlight | ContentSkills theme, adjusted |
  | Historical | book lettering on a paper-colored box, red highlight | ContentSkills theme |
  | Tech | heavy white captions, light blue highlight | ContentSkills theme, adjusted |
  | Psychedelic | white and neon yellow on deep blue | ContentSkills theme |
  | Futuristic (default) | sci-fi lettering, cyan highlight | ContentSkills theme |

- **All 17 ContentSkills themes** under **🎨 New style from a theme**, about 60 effects and 29 sound effects.
- **Every font** the styles use. Nothing to install in Windows.
- **A welcome video and tips** on each step.

If you already have styles of your own, updates never change or add to them.

### Your first video

1. Open the studio and pick a look in **Style** (or keep Futuristic).
2. Click **＋ Import** and choose a clip: .MOV or .MP4, HDR or not. A short clip takes a minute or two. A long 4K phone
   clip can take longer than the clip itself, mostly to convert it. The window shows roughly how long is left.
3. In **Words**, untick what you don't want, or click **✨ Clean up**.
4. In **Text**, add a hook title to your first sentence. Captions are already on.
5. **Preview**, then **Export**. Choose a name and folder, and the finished video is saved there.

### If something isn't right

| What you see | What to do |
|---|---|
| The browser says it can't reach the page | Run `setup\check.ps1` and install whatever it marks `[NEED]`, then start the studio again. |
| The first import says "Downloading the speech model" | That's about 470 MB and happens once. Keep the PC online until it's done. |
| A photo won't open (HEIC) | Most browsers can't open HEIC photos. Save it as a JPG first, then add that. |
| Render Lab says it needs the graphics card | The browser can't use it right now. Close other tabs or turn on hardware acceleration in the browser's settings and restart it. |
| "… isn't drawn yet" | Open the project in the studio and click **✨ Prepare renders** in the Export step, then render again. This happens when rendering from a terminal. |
| Drawing renders stops with "Not enough disk space" | Full-size clips are large while they're kept (about 100 MB for five seconds). Free some space, or click **Clear drawn renders and effects** in ⚙ Settings; they're drawn again when needed. |
| An import takes very long | Look at which step it's on. Making the editable copy is slow for long 4K or HDR clips; filming in 1080p is much faster. |
| The Style step is empty, or has no **🎨 New style from a theme** button | That was a fault in version 1.0.0. Click **⬆ Update**, then reload the page. |
| Captions are missing from the exported video | FFmpeg is a build without libass. Install the full build (`setup\install.ps1 -FFmpeg`). |

Still stuck? Open the studio's folder in Claude Code and describe the problem.

### Doing it yourself

The same two scripts work without Claude:

```
powershell -ExecutionPolicy Bypass -File setup\check.ps1
```
lists what's installed and what's missing (it changes nothing), and

```
powershell -ExecutionPolicy Bypass -File setup\install.ps1 -Python -FFmpeg -Packages -Model -Shortcut
```
installs the parts you name (leave out any you already have). Or install by hand: Python 3.10+ from
https://www.python.org/downloads/ (tick *"Add python.exe to PATH"*), FFmpeg's full build from
https://www.gyan.dev/ffmpeg/builds/, then `python -m pip install -r requirements.txt`.

Start the studio with the desktop shortcut, or:

```
powershell -ExecutionPolicy Bypass -File editor\launch.ps1
```

It opens at http://127.0.0.1:8765. The first time, the welcome video plays and the tips walk you through your first
video (▶ **Intro** at the top replays it). Your videos go to suggested folders until you choose your own in
**⚙ Settings**. If the speech model isn't downloaded yet, your first import downloads it once; after that it works
offline.

Mac and Linux: untested. You'd need Python 3.10+, FFmpeg with libass, `python -m pip install -r requirements.txt`,
then `python editor/server.py` and http://127.0.0.1:8765.

---

## Where your files go

The app folder only holds the app. Your videos live in **your projects folder**
(to start: `Short Form Studio` in your user folder). Change it any time in **⚙ Settings**, which can also move your
existing videos for you. Each time you export, the studio asks where to save the finished video, starting in the
folder you used last.

Tip: avoid OneDrive, Dropbox or Google Drive for the projects folder. Big video files upload constantly, and syncing
can lock files while the studio is working on them. The studio warns you if you pick one.

Inside your projects folder:

| Folder | What's in it |
|---|---|
| `takes/` | Videos you import |
| `edits/` | Transcripts, your edits and their history |
| `review/` | Preview renders |
| `final/` | Exported videos |
| `styles/` | Your styles (a new install starts with six) |
| `media/` | The studio's copies of photos and videos you add on top |
| `archive/` | Videos you removed from the list (🗑 → *Remove from list*) |

Your choices are saved in `studio-settings.json` next to the app. That file, and the folders above if you
keep them inside the app folder, are in `.gitignore`, so your own videos never end up in a repository.

## Updates

When a new release is on GitHub, an **⬆ Update** button appears at the top of the studio. Click it to see what's new
and update. Only the app's own files change: your videos, projects, styles, exports and settings are kept. To check by
hand, or to turn the reminder off, open **⚙ Settings**. The check sends nothing about you or your videos.

- **It's tried out first.** The new version is started once in a temporary folder. If it doesn't run on your PC,
  nothing is changed.
- **You can go back.** The version you had is backed up. If the new one doesn't start, it's put back by itself;
  to go back by choice, use **⚙ Settings → Go back**. If the studio won't open at all, run
  `python scripts/updater.py --rollback` in its folder.
- **Your own changes to app files.** With a downloaded ZIP, your edited copies are kept in
  `.sfs-backup/your-changes`. With `git clone`, the update waits until you've committed or undone them: ask your AI
  assistant to update instead.

---

## Credits

Built on **[ContentSkills](https://github.com/blotato/contentskills)** by Sabrina Ramonov / Blotato (MIT): themes and the
effects engine come from it unmodified, in `third_party/`. The workflow follows the **"Short-form edit system"** rules by
**[Nate Ryan](https://nateryan.co)**. Transcription by [faster-whisper](https://github.com/SYSTRAN/faster-whisper),
rendering by [ffmpeg](https://ffmpeg.org) and libass, fonts from Google Fonts (OFL / Apache 2.0).
Full details, licenses and what's ours are in **[CREDITS.md](CREDITS.md)**.

## License

MIT License, Copyright (c) 2026 [Evan Bang](https://www.evanbang.com). See [LICENSE](LICENSE).

The parts that come from other projects keep their own licenses: Blotato ContentSkills (MIT) in `third_party/`, and
the fonts in `fonts/` (SIL Open Font License or Apache 2.0, each with its license file). [CREDITS.md](CREDITS.md)
lists every one.
