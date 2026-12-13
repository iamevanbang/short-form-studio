# Short Form Studio: notes for Claude

Short Form Studio is a local video editor for talking-head shorts (Reels, TikTok, Shorts). It runs on the person's
own computer: a small Python server (`editor/server.py`, http://127.0.0.1:8765) and a single-page UI
(`editor/index.html`). Nothing is uploaded anywhere. See README.md for what it does and CREDITS.md for where every
piece comes from.

## First run: set the studio up

If you were sent here from the repository link and the studio isn't downloaded yet: put it in
`%USERPROFILE%\short-form-studio` (or the folder the person named), never inside OneDrive, Dropbox or another synced
folder. Use `git clone https://github.com/iamevanbang/short-form-studio.git` if git is installed; otherwise download
https://github.com/iamevanbang/short-form-studio/archive/refs/heads/main.zip with `Invoke-WebRequest`, unzip it with
`Expand-Archive` and move the inner `short-form-studio-main` folder's contents into place. Run the steps below from
that folder.

When someone opens this folder in Claude for the first time (or says "set up", "install", "get started",
"it won't open", or runs `/setup`), set the studio up for them. Don't wait to be asked twice: say up front, in plain
words, that you'll check their computer for everything Short Form Studio needs and install what's missing, with
their OK.

1. **Check.** Run (it changes nothing):
   `powershell -NoProfile -ExecutionPolicy Bypass -File setup\check.ps1`
   Read the readable report and the `SFS_CHECK_JSON` line. Required: windows, python, packages, ffmpeg, disk.
   Optional: model (downloads on first import anyway), shortcut. `winget` is needed only to install Python or FFmpeg.
2. **Tell them what you found**, as a short list: what's already there and what's missing. If everything required
   is there, skip to step 5.
3. **Ask once before installing**, naming each piece, where it comes from and its rough download size:
   - Python 3.12 from python.org, via winget `Python.Python.3.12` (about 30 MB)
   - FFmpeg full build from gyan.dev, via winget `Gyan.FFmpeg` (about 200 MB). It draws captions and cuts video.
   - Python packages from PyPI: faster-whisper, numpy, fonttools, opencv-python (about 250 MB with their
     dependencies)
   - Speech model `small.en` from Hugging Face (about 470 MB), used to transcribe their videos on their own computer
   - A desktop shortcut "Short Form Studio"

   Say that winget accepts each package's license agreement for them, and that nothing else on their system is
   changed or upgraded. Wait for a clear yes. If they say no to a piece, leave it out.
4. **Install** only the approved, missing pieces, with the matching switches:
   `powershell -NoProfile -ExecutionPolicy Bypass -File setup\install.ps1 -Python -FFmpeg -Packages -Model -Shortcut`
   It can take several minutes: run it in the background and tell them what's happening. If Python or FFmpeg was
   just installed, a new terminal may be needed before they're found: run `setup\check.ps1` again in a fresh shell.
   If something fails, read the output, explain it simply, and fix it or tell them the one thing they need to do.
   - No winget: ask them to install "App Installer" from the Microsoft Store, or point them to python.org and
     https://www.gyan.dev/ffmpeg/builds/ (full build) and wait for them.
   - Never use admin rights, change system settings, or delete anything without asking.
5. **Confirm and launch.** Run `setup\check.ps1` again and show that it says Ready. Then start the studio with
   `powershell -NoProfile -ExecutionPolicy Bypass -File editor\launch.ps1` (it opens the browser). The welcome
   video plays the first time; ▶ Intro in the header replays it.
6. Tell them: videos and projects go to `Short Form Studio` in their user folder, finished exports to
   `Videos\Short Form Studio`, and they can change both in ⚙ Settings once they're comfortable.

Windows 10/11 only for now. On macOS or Linux, say it's untested there; they need Python 3.10+, FFmpeg with libass
and `python -m pip install -r requirements.txt`, then `python editor/server.py`.

## Everyday requests

- **Notes from the studio.** The person writes notes on phrases in the studio (✎ Ask Claude) and pastes the copied
  text here. It names the edit file and each note's id. Make each change in that edit file, then set the note's
  `"status"` to `"done"` with a short `"reply"`, or `"question"` with your question in `"reply"`. The open studio
  picks changes up by itself.
- **"Build my style from ref-NN".** Follow `styles/README.md`.
- **Where things are.** Project data lives in the folder chosen in ⚙ Settings (default `~/Short Form Studio`):
  `takes/` (videos), `edits/` (`<name>.edit.json`, the editing decisions), `review/`, `final/`, `styles/`.
  `studio-settings.json` next to the app records the chosen folders. Use `scripts/settings.py` (`data_dir()`,
  `export_dir()`) rather than assuming paths.
- **Restart after Python changes.** The page is read from disk on each request, so `index.html` changes only need a
  browser refresh. Changes to `.py` files need the server restarted: stop the `pythonw ... editor\server.py`
  process, then run `editor\launch.ps1`.

## Rules for working on this code

- Never edit files in `third_party/`. They are unmodified copies of Blotato ContentSkills (MIT). Glue code goes in
  `scripts/contentskills.py`.
- Update `CREDITS.md` whenever anything from another project is copied or adapted. Only add fonts with free, open
  licenses, and keep their license files next to them in `fonts/`.
- Never commit anyone's videos, edits, exports or reference clips. `.gitignore` keeps the data folders out.
- Keep the studio self-serve: prefer an in-app button or tip over a step that only works by chatting with Claude.
