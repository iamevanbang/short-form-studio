# Short Form Studio: notes for Claude

Short Form Studio is a local video editor for talking-head shorts. The shared guide for every AI assistant is
`AI_GUIDE.md`; this file adds the Claude-specific setup.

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
   Read the readable report and the `SFS_CHECK_JSON` line. Required: windows, python, packages, ffmpeg, contentskills,
   styles, disk. Recommended: model (without it, the first import downloads it and looks stuck). Optional: shortcut. `winget`
   is needed only to install Python or FFmpeg.
   Always run this check before starting the studio on a computer for the first time, even if they only asked to
   download or open it.
2. **Tell them what you found**, as a short list: what's already there and what's missing. Always name these three,
   because the studio can't work without them: **FFmpeg** (cuts video, draws captions), **faster-whisper** (turns
   speech into text, in `packages`) and **Blotato ContentSkills** (themes, effects and sounds; most of the ready-made
   styles are made from it). ContentSkills comes
   with the studio in `third_party/contentskills`, so there's nothing to install: say it's included. If the check says
   its files are missing, download the studio again; don't fetch ContentSkills separately. If everything required and
   the speech model are there, skip to step 5.
3. **Ask before installing. Never skip this question when something is missing**, and don't start the studio with a
   required piece missing. Ask once, naming each missing piece, where it comes from and its rough download size:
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
   Then make sure they have what every new user starts with: `Invoke-RestMethod http://127.0.0.1:8765/api/styles`
   should list six styles (Bold Poppins, Glass, Historical, Tech, Psychedelic, Futuristic) with `default` = `ref-06`
   (Futuristic). The studio copies them from `presets/styles` by itself when there are no styles yet. If they already
   had styles of their own, leave those alone; that's not a problem to fix.
6. Tell them what they start with: six ready-made styles (Futuristic is the default), 17 ContentSkills themes to make
   more from, effects, sounds and all the fonts. Give them the first steps: pick a style, **＋ Import** a clip (.MOV or
   .MP4; a long 4K phone clip can take longer than the clip itself to import), cut words, add a hook title, preview,
   export. Also: videos and projects go to `Short Form Studio` in their user folder (they can
   change that in ⚙ Settings once they're comfortable), and each export asks where to save the finished video. If `check.ps1`
   found Claude Code or Codex, tell them ✨ Ask in the studio uses it with their own account (⚙ Settings → AI
   assistant); otherwise copy & paste to any AI chat works. Never install either one for them unasked.

If something goes wrong later, start with `setup\check.ps1` and the "If something isn't right" table in `README.md`.

Windows 10/11 only for now. On macOS or Linux, say it's untested there; they need Python 3.10+, FFmpeg with libass
and `python -m pip install -r requirements.txt`, then `python editor/server.py`.

## Everything else

Read `AI_GUIDE.md`: the shared guide for every assistant (project files, editing operations and plans, notes,
styles, editing rules, security, working on the code). Change videos through the studio's editing operations
(`/api/plan`), not by writing edit files directly.
