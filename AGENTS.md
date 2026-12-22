# Short Form Studio: notes for coding agents (Codex and others)

Read `AI_GUIDE.md` first: it is the shared guide for every assistant (architecture, project files, editing
operations, editing rules, security). This file only adds agent-specific setup.

## Setup on a new computer (Windows 10/11)

1. If the studio isn't downloaded yet, put it in `%USERPROFILE%\short-form-studio` (never in OneDrive or another
   synced folder): `git clone https://github.com/iamevanbang/short-form-studio.git`, or download
   https://github.com/iamevanbang/short-form-studio/archive/refs/heads/main.zip and unzip it.
2. Check (changes nothing): `powershell -NoProfile -ExecutionPolicy Bypass -File setup\check.ps1`. Tell the person
   what's there and what's missing, always naming FFmpeg, faster-whisper and Blotato ContentSkills (included in
   `third_party/`, nothing to install; if its files are missing, download the studio again).
3. Never skip this when something is missing: ask once before installing, naming each piece, its source and rough size: Python 3.12 (winget, ~30 MB), FFmpeg
   full build (winget `Gyan.FFmpeg`, ~200 MB), the pip packages in `requirements.txt` (~250 MB), the speech model
   `small.en` (~470 MB), a desktop shortcut. winget accepts each package's license for them; say so.
4. Install only what they approve:
   `powershell -NoProfile -ExecutionPolicy Bypass -File setup\install.ps1 -Python -FFmpeg -Packages -Model -Shortcut`
5. Check again, then start it: `powershell -NoProfile -ExecutionPolicy Bypass -File editor\launch.ps1`.
6. Confirm the starting setup: `GET http://127.0.0.1:8765/api/styles` lists six styles, default `ref-06` (Futuristic).
   The studio copies them from `presets/styles` when there are none; never replace styles the person already has.
7. Tell the person what they start with and the first steps: "What you start with" and "Your first video" in `README.md`.

## Commands

- Start the studio: `editor\launch.ps1` (or `python editor/server.py`).
- Tests: `python -m unittest discover -s tests -v`.
- Never use admin rights, change system settings, or delete user data without asking.
