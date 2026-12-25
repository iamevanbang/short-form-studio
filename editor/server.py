"""Local draft editor server.  Run:  python editor/server.py   then open http://localhost:8765"""
import json
import os
import subprocess
import mimetypes
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

if sys.platform == "win32":
    # Launched hidden from the desktop shortcut: keep ffmpeg/ffprobe from flashing console windows.
    import subprocess
    _popen_init = subprocess.Popen.__init__

    def _quiet_init(self, *a, **kw):
        kw.setdefault("creationflags", subprocess.CREATE_NO_WINDOW)
        _popen_init(self, *a, **kw)
    subprocess.Popen.__init__ = _quiet_init

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import cut  # noqa: E402
import graphics  # noqa: E402
import check_final  # noqa: E402
import importer  # noqa: E402
import cleanup  # noqa: E402
import contentskills  # noqa: E402
import themes  # noqa: E402
import timeline  # noqa: E402
import live_fx  # noqa: E402
import transitions  # noqa: E402
import lab  # noqa: E402
import renders  # noqa: E402
import effects  # noqa: E402
import contact_sheet  # noqa: E402
import operations  # noqa: E402
import assistants  # noqa: E402
import updater  # noqa: E402
import usage  # noqa: E402
import srt  # noqa: E402
import color  # noqa: E402
import media  # noqa: E402
import secrets  # noqa: E402
import shutil  # noqa: E402
import settings  # noqa: E402
from urllib.parse import unquote  # noqa: E402

PORT = int(os.environ.get("SFS_PORT", 8765))  # SFS_PORT: only for testing a second copy
RUNNING = updater.version()   # read once: the file may change under a running server
LOCK = threading.Lock()
JOBS = {}  # name -> {mode, progress, state: running|done|error, message, finished}
IMPORTS = {}  # name -> {stage, progress, state, message}
STYLE_JOBS = {}  # style id -> {state, message}
ROOT = HERE.parent


def project_payload(name):
    words, edit = cut.load(name)
    style = graphics.style_for(edit)
    segs = cut.build_segments(words, edit)
    overlay = graphics.build_events(words, edit, segs, style)
    info = cut.probe(words["video"])
    p = cut.paths(name)
    renders = {m: (p[m].stat().st_mtime if p[m].exists() else None) for m in ("preview", "final")}
    render_segs = {}
    for m in ("preview", "final"):
        f = p[m].with_suffix(".segs.json")
        if renders[m] and f.exists() and f.stat().st_mtime >= renders[m] - 5:   # only if it belongs to this render
            try:
                render_segs[m] = json.loads(f.read_text(encoding="utf-8"))["segments"]
            except (ValueError, KeyError):
                pass
    return {
        "name": name,
        "editPath": str(p["edit"].resolve()),
        "words": words["words"],
        "phrases": words["phrases"],
        "duration": words["duration"],
        "video": info,
        "edit": edit,
        "segments": segs,
        "overlay": overlay,
        "cues": cues_for(words, edit, segs, overlay),
        "visuals": (vis := renders_live(words, edit, segs)),
        "trans": trans_public(tr := trans_live(name, words, edit, segs)),
        "fx": fx_live(name, words, edit, segs, [*tr, *vis]),
        "layouts": [graphics.layout(g, style) for g in edit.get("graphics", [])],
        "style": style_payload(style),
        "renders": renders,
        "previewState": cut.preview_state(name, edit),
        "renderSegs": render_segs,
        "job": JOBS.get(name),
        "check": read_check(name),
    }


def renders_live(words, edit, segs):
    """The renders on the live view, drawn by the page itself."""
    if not edit.get("visuals"):
        return []
    w, h = graphics.FRAMES[graphics.frame_of(edit)]
    return renders.items(edit, segs, cut.probe(words["video"])["fps"], (w // 2, h // 2))


TR_FEEDS = {}   # name -> {key: footage}: the page may only ask for the frames around the edit's own joins


def trans_live(name, words, edit, segs):
    """The transitions on the live view."""
    w, h = cut.size(edit, "preview")
    its = transitions.items(words, edit, segs, cut.probe(words["video"])["fps"], (w, h)) if edit.get("transitions") else []
    known = TR_FEEDS.setdefault(name, {})
    known.update({i["feed"]["key"]: i["feed"] for i in its})
    while len(known) > 2000:
        known.pop(next(iter(known)))
    before = {after: b for _, b, after in transitions.joins(segs)}
    return [{**i, "before": before[i["word"]]} for i in its]


def trans_public(its):
    return [{**{k: i[k] for k in ("word", "before", "f0", "f1", "a", "b", "fps", "w", "h")}, "fkey": i["feed"]["key"]} for i in its]


def trans_join(name, word):
    """The footage around one join, for the panel's little pictures."""
    words, edit = cut.load(name)
    segs = cut.build_segments(words, edit)
    j = next((j for j, _, after in transitions.joins(segs) if after == word), None)
    got = j is not None and transitions.feed(words, edit, segs, j, .5, cut.probe(words["video"])["fps"], cut.size(edit, "preview"))
    if not got:
        return None
    TR_FEEDS.setdefault(name, {})[got[2]["key"]] = got[2]
    return got[2]["key"]


FX_PLANS = {}   # name -> {key: chunk}: the page may only ask for effect pictures the studio planned


def fx_live(name, words, edit, segs, visuals):
    """Where the live view has effects on it, in chunks the page asks for (scripts/live_fx.py)."""
    chunks = live_fx.plan(words, edit, segs, visuals)
    FX_PLANS[name] = {c["key"]: c for c in chunks}
    return live_fx.public(chunks)


def fx_replan(name):
    words, edit = cut.load(name)
    segs = cut.build_segments(words, edit)
    return fx_live(name, words, edit, segs, [*trans_live(name, words, edit, segs), *renders_live(words, edit, segs)])


def fx_want(name, keys):
    """The page wants these chunks, most wanted first. Says which are there; the rest are drawn in the background."""
    out = {"ok": True, "ready": [], "errors": {}, "animations": False}
    if any(k not in FX_PLANS.get(name, {}) for k in keys):
        out["fx"] = fx_replan(name)     # the studio restarted, or another tab changed the video
        keys = [k for k in keys if k in FX_PLANS[name]]
    todo = []
    if not keys:
        live_fx.DRAWER.wake()
        return out
    for k in keys:
        c = FX_PLANS[name][k]
        if (live_fx.folder() / f"{k}.fx").is_file():
            out["ready"].append(k)
        elif k in live_fx.DRAWER.errors:
            out["errors"][k] = live_fx.DRAWER.errors[k]
        elif any(not (renders.folder() / f"{o['key']}.mkv").is_file() for o in c["over"]):
            out["animations"] = True    # an animation under it isn't drawn yet: the page does that first
        else:
            todo.append(c)
    live_fx.DRAWER.want(todo, paused=any((j or {}).get("state") == "running" for j in [*JOBS.values()]))   # a render comes first
    return out


def cues_for(words, edit, segs, overlay):
    """The sounds of titles, stats and lists (switched off together with 🔊 Sound effects) and of renders (each has its volume)."""
    own = contentskills.sound_cues(overlay, edit.get("graphics", [])) if (edit.get("audio") or {}).get("sfx", True) else []
    return own + renders.cues(renders_live(words, edit, segs))


def style_payload(style):
    """The style plus the font facts the page needs to draw matching drag boxes."""
    out = dict(style)
    out["fontInfo"] = {k: graphics.font_info(style[k]["font"]) for k in ("captions", "hook", "list")}
    out["fontEm"] = {p.name: graphics.font_info(p.name)["em"] for p in sorted(graphics.FONTS.glob("*.ttf"))}   # for the text bar's fonts
    return out


def styles_payload():
    themes.add_starters()   # a new install, or a new projects folder: never an empty list
    default = graphics.settings().get("defaultStyle")
    return {
        "default": default,
        "styles": [{**graphics.load_style(s["id"]), "job": STYLE_JOBS.get(s["id"])} for s in graphics.list_styles()],
        "fonts": sorted(p.name for p in graphics.FONTS.glob("*.ttf")),
    }


def next_style_id():
    ids = {s["id"] for s in graphics.list_styles()}
    n = 1
    while f"ref-{n:02d}" in ids:
        n += 1
    return f"ref-{n:02d}"


def run_style_import(sid, src):
    job = STYLE_JOBS[sid] = {"state": "running", "message": "Making contact sheets…"}
    try:
        sheets = contact_sheet.make(src, DATA / "reference" / f"{sid}-sheet")
        style = graphics.load_style(sid)
        style["sheets"] = [p.relative_to(DATA).as_posix() for p in sheets]
        graphics.save_style(style)
        job.update(state="done", message="")
    except Exception as e:
        job.update(state="error", message=str(e)[-600:])


def render_sample(sid, kind, project=None):
    """One full-size still in this style (in the project's frame), over a frame of your latest video
    (or the reference)."""
    src, edit = None, {}
    if project and project in cut.list_projects():
        words, edit = cut.load(project)
        src, dur = words["video"], words["duration"]
    style = graphics.for_frame(graphics.load_style(sid), graphics.frame_of(edit))
    fw, fh = graphics.dims(style)
    out = DATA / "styles" / f"{sid}-sample.jpg"
    ass = DATA / "styles" / f"{sid}-sample.ass"
    ass.write_text(graphics.sample_ass(style, kind), encoding="utf-8")
    esc = lambda p: p.resolve().as_posix().replace(":", "\\:")
    burn = f"ass=filename='{esc(ass)}':fontsdir='{esc(graphics.FONTS)}'"
    if src:
        info = cut.probe(src)
        dur = dur or float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                           "csv=p=0", src], capture_output=True, text=True).stdout or 2)
        fc = cut.picture({**edit, "cropY": 0.4}, info, 1.0, fw, fh, "[0:v]", "pic", color.clean(edit.get("color"))) + f";[pic]{burn}[o]"
        cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{dur * 0.4:.2f}", "-i", src,
               "-filter_complex", fc, "-map", "[o]", "-frames:v", "1", "-q:v", "3", str(out)]
    else:
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x4a4f57:s={fw}x{fh}",
               "-vf", burn, "-frames:v", "1", "-q:v", "3", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])
    return out.relative_to(DATA).as_posix()


HISTORY = ARCHIVE = DATA = None


def _repoint():  # the projects folder changed (⚙ Settings): everything below follows it
    global DATA, HISTORY, ARCHIVE
    DATA = settings.data_dir()
    settings.ensure_dirs()
    HISTORY = DATA / "edits" / "history"
    ARCHIVE = DATA / "archive"


settings.on_change(_repoint)
HISTORY_KEEP = 80


def snapshot(name, edit, label="", min_gap=60):
    """Save a copy of the edit for the History list (at most one a minute unless labelled)."""
    d = HISTORY / name
    d.mkdir(parents=True, exist_ok=True)
    files = sorted(d.glob("*.json"))
    if not label and files and time.time() - files[-1].stat().st_mtime < min_gap:
        return
    stamp = time.strftime("%Y%m%d-%H%M%S")
    n = 1
    while (d / f"{stamp}.json").exists():  # two snapshots in one second (e.g. before and after an AI plan)
        stamp = f"{time.strftime('%Y%m%d-%H%M%S')}-{n}"
        n += 1
    (d / f"{stamp}.json").write_text(json.dumps({"label": label, "time": time.time(), "edit": edit}), encoding="utf-8")
    for f in sorted(d.glob("*.json"))[:-HISTORY_KEEP]:
        f.unlink()
    return stamp


# ---------------- AI editing: plans, undo, activity, the copied request (scripts/operations.py) ----------------

MAX_PLAN_BYTES = 512 * 1024


def ai_log_path(name):
    return HISTORY / name / "ai-activity.jsonl"


def ai_activity(name, last=50):
    f = ai_log_path(name)
    if not f.exists():
        return []
    rows = []
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    undone = {r["undo"] for r in rows if "undo" in r}
    plans = [{**r, "undone": r["id"] in undone} for r in rows if "undo" not in r]
    return plans[-last:]


def ai_log(name, row):
    f = ai_log_path(name)
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


def plan_lists():
    fx = [i["id"] for g in effects.catalog()["groups"] for i in g["items"]]
    snd = [x["id"] for x in contentskills.sfx_catalog()]
    sty = [x["id"] for x in graphics.list_styles()]
    return fx, snd, sty


def apply_plan(name, plan, dry=False, source="manual"):
    """Check (dry) or apply an editing plan. Returns (http status, reply)."""
    with LOCK:
        words, current = cut.load(name)
        fx, snd, sty = plan_lists()
        new, summary, errors = operations.run_plan(plan, words, current, fx, snd, sty)
        if new:
            try:
                renders.accept(new, current)
            except renders.RenderError as e:
                errors = [str(e)]
        stale = isinstance(plan, dict) and plan.get("base_version") != current["version"]
        if errors:
            return 400, {"ok": False, "errors": errors, "summary": summary, "version": current["version"]}
        if dry:
            return 200, {"ok": True, "dry": True, "summary": summary, "version": current["version"], "stale": stale}
        if stale:
            return 409, {"ok": False, "conflict": True, "version": current["version"],
                         "errors": [f"The video changed since this plan was made (it is at version {current['version']}, "
                                    f"the plan was for {plan.get('base_version')!r}). Read it again and rebuild the plan."]}
        desc = str(plan.get("description") or "AI edit")[:80]
        snap = snapshot(name, current, f"Before AI: {desc}"[:60])
        new["version"] = current["version"] + 1
        cut.save_edit(name, new)
        row = {"id": f"{int(time.time() * 1000)}", "time": time.time(), "source": source, "description": desc,
               "summary": summary, "snapshot": snap, "version": new["version"]}
        ai_log(name, row)
        return 200, {"ok": True, "applied": True, "summary": summary, "version": new["version"], "activity": row}


def ai_undo(name, force=False):
    """Put the edit back to how it was just before the last AI plan that hasn't been undone."""
    with LOCK:
        todo = [r for r in ai_activity(name, last=10 ** 6) if not r["undone"]]
        if not todo:
            return 400, {"ok": False, "errors": ["There's no AI change to undo."]}
        row = todo[-1]
        _, current = cut.load(name)
        if current["version"] != row["version"] and not force:
            return 409, {"ok": False, "conflict": True, "version": current["version"],
                         "errors": ["The video was edited after this AI change. Undoing it also undoes those later edits."]}
        f = HISTORY / name / f"{row['snapshot']}.json"
        if not f.exists():
            return 400, {"ok": False, "errors": ["The snapshot from before that change is gone from History."]}
        before = json.loads(f.read_text(encoding="utf-8"))["edit"]
        snapshot(name, current, "Before undoing an AI change")
        before["version"] = current["version"] + 1
        cut.save_edit(name, {**cut.DEFAULT_EDIT, **before})
        ai_log(name, {"undo": row["id"], "time": time.time()})
        return 200, {"ok": True, "undone": row["description"], "version": before["version"]}


def ai_request(name, instructions=""):
    """The text the person copies into any AI chat (manual mode): transcript with word indexes, what's on the
    video now, the studio's lists, the plan format, and their request. The video itself is never included."""
    words, edit = cut.load(name)
    fx, snd, sty = plan_lists()
    cut_w, cut_p = set(edit["cutWords"]) | timeline.gone(words["words"], edit), set(edit["cutPhrases"])
    out = [f"I'm editing a short video in Short Form Studio. Please reply with ONLY a JSON editing plan (no other "
           f"text) that makes the changes I ask for at the end, using the operations and ids listed here.",
           "",
           "Rules: keep my meaning; never invent words I didn't say; cut whole words only; use effects sparingly "
           "and only from the list; if something is unclear, reply with a plan containing no operations and put "
           "your question in \"description\".",
           "",
           "Animated b-roll and motion graphics are made in the studio's own 🧪 Render Lab, not with a plan: if I ask for one, reply with a plan "
           "containing no operations and tell me in \"description\" to click 🧪 Render Lab and describe it there.",
           "Unless I ask for it, leave my voice, captions, cuts and everything else as they are.",
           "The studio can't make or add filmed or photo footage, realistic people, AI-generated video, stickers, music or voice, and no "
           "transitions. If I ask for something the operations below can't do, don't swap in something else: reply with a plan "
           "containing no operations, and in \"description\" tell me plainly, in one to three short sentences, that the studio "
           "can't do it yet and the closest thing it can do here (for example a title, a list, a zoom or an effect).",
           "",
           f"Video: \"{name}\". Current version: {edit['version']} (use it as base_version).",
           "",
           "TRANSCRIPT. Each phrase is #id (start seconds), then [word index]word. Words marked ~ are already cut; "
           "phrases marked (CUT) are cut.", ""]
    for ph in words["phrases"]:
        ws = " ".join(f"[{i}]{'~' if i in cut_w else ''}{words['words'][i]['w']}" for i in ph["words"])
        out.append(f"#{ph['id']} ({ph['start']:.1f}s){' (CUT)' if ph['id'] in cut_p else ''} {ws}")
    out += ["", "ON THE VIDEO NOW:"]
    out.append("Overlays (by index): " + ("; ".join(f"{k}: {json.dumps(g, ensure_ascii=False)}"
                                                   for k, g in enumerate(edit["graphics"])) or "none"))
    out.append("Effects (by index): " + ("; ".join(f"{k}: {json.dumps(e)}" for k, e in enumerate(edit["effects"])) or "none"))
    fw, fh = graphics.FRAMES[graphics.frame_of(edit)]
    out.append(f"Frame: {graphics.frame_of(edit)} ({ {'16:9': 'wide video', '1:1': 'square video'}.get(graphics.frame_of(edit), 'vertical short')}, {fw}x{fh} pixels)"
               + (f"; the final export also makes {', '.join(extra_frames(edit))}" if extra_frames(edit) else "")
               + ("; a take of another shape is shown whole on blurred sides" if edit.get("fill") == "blur" else "") + ".")
    out.append(f"Captions: {'on' if edit.get('captions', True) else 'off'}. Style: {edit.get('style') or 'default'}.")
    open_notes = [n for n in edit.get("notes", []) if n.get("status") == "open"]
    if open_notes:
        out.append("Open notes from me (resolve each with resolve_note): " +
                   "; ".join(f"{n['id']}: {n.get('text', '')}" for n in open_notes))
    out += ["", "AVAILABLE IDS:", "Effects: " + ", ".join(fx), "Sounds: " + ", ".join(snd),
            "Styles: " + (", ".join(sty) or "none saved"), "",
            "PLAN FORMAT AND OPERATIONS:", json.dumps(operations.schema(), indent=1, ensure_ascii=False), "",
            "Example reply:",
            json.dumps({"schema_version": operations.SCHEMA_VERSION, "base_version": edit["version"],
                        "description": "Cut the filler and add a hook",
                        "operations": [{"op": "remove_filler_words"},
                                       {"op": "add_hook_title", "lines": [{"text": "YOUR HOOK", "word": 0}]}]}),
            "", "MY REQUEST:", instructions.strip() or "(Work through my open notes.)"]
    return "\n".join(out)


def ai_ask(name, body):
    """Ask the AI assistant chosen in ⚙ Settings (Claude Code or Codex on this PC) for an editing plan.
    Nothing is applied here: the reply goes back to the page, which checks it and shows every change first."""
    st = assistants.status(settings.load().get("aiAssistant", "auto"))
    kind = st["active"]
    if kind == "paste":
        return 400, {"ok": False, "errors": ["No AI assistant is connected. Pick Claude Code or Codex in ⚙ Settings."]}
    text = str(body.get("text") or "").strip()[:4000]
    if not text:
        return 400, {"ok": False, "errors": ["Write what you'd like the AI to do."]}
    words, _ = cut.load(name)
    ids = [p for p in body.get("phrases") or [] if isinstance(p, int)]
    known = {ph["id"]: ph for ph in words["phrases"]}
    ids = [i for i in ids if i in known]
    if ids:
        a, b = known[ids[0]], known[ids[-1]]
        text = (f"(This is about phrase{'s' if len(ids) > 1 else ''} {', '.join('#' + str(i) for i in ids)}, "
                f"{a['start']:.1f}s to {b['end']:.1f}s in the take.)\n{text}")
    images = []
    shot = str(body.get("shot") or "")
    if shot and kind == "codex":   # Codex can look at a picture; Claude Code runs here without file access
        f = (DATA / shot).resolve()
        if (DATA / "review" / "notes").resolve() in f.parents and f.is_file():
            images.append(f)
            text += "\n(A screenshot of the frame I mean is attached.)"
    prompt = ("You are helping inside Short Form Studio. Do not run commands, open files or browse: everything you "
              "need is below. Your whole reply must be the JSON plan itself, with schema_version, base_version, description "
              "and operations at the top level (like the example reply).\n\n" + ai_request(name, text))
    try:
        reply = assistants.ask(name, kind, prompt, images)
    except assistants.SignInNeeded as e:
        return 401, {"ok": False, "errors": [str(e)], "assistant": st["name"], "needsSignIn": kind}
    except RuntimeError as e:
        return 502, {"ok": False, "errors": [str(e)], "assistant": st["name"]}
    return 200, {"ok": True, "reply": reply[:MAX_PLAN_BYTES], "assistant": st["name"], "source": kind}


LAB_JOB = ("render lab",)      # not a video's name, so it never mixes with a request about one
# Render Lab's player: scripts from this one answer only, and no network, pictures, forms, storage or frames of its own
LAB_POLICY = "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline' blob:; worker-src blob:; frame-ancestors 'self'"


def lab_ask(body):
    """Ask the person's own AI for a clip (scripts/lab.py). Only the request, the choices next to it and, for an edit, the clip's own
    code are sent: nothing about the video but its shape, colors and fonts. The page checks the answer before it's kept."""
    st = assistants.status(settings.load().get("aiAssistant", "auto"))
    kind = st["active"]
    if kind == "paste":
        return 400, {"ok": False, "error": "Render Lab needs Claude Code (or Codex) on this computer. Connect it in ⚙ Settings.", "needsAi": True}
    name = body.get("name")
    edit = cut.load(name)[1] if name in cut.list_projects() else cut.DEFAULT_EDIT
    text, base, sheet = lab.prompt(body, graphics.style_for(edit))
    try:
        reply = assistants.ask(LAB_JOB, kind, text, [sheet] if sheet else [], quick=body.get("quick") is True)
    except assistants.SignInNeeded as e:
        return 401, {"ok": False, "error": str(e), "needsSignIn": kind}
    except RuntimeError as e:
        return 502, {"ok": False, "error": str(e).replace("on this video", "on a render")}
    clip, words = lab.parse(reply, base, body.get("sound") is True)
    if not clip:
        return 200, {"ok": True, "answer": words or "It didn't answer.", "assistant": st["name"]}
    try:
        return 200, {"ok": True, "clip": {**clip, **lab.check(clip)}, "assistant": st["name"]}
    except lab.LabError as e:
        return 200, {"ok": True, "problem": {"error": str(e), "code": clip["code"][:lab.MAX_CODE]}, "assistant": st["name"]}


# ---------------- removing a video (🗑 next to "Open a video…") ----------------


def _candidates(name):
    """Files and folders that belong to a video with this name (by how the studio names them)."""
    out = []
    for folder, prefixes in ((DATA / "edits", [f"{name}.words.json", f"{name}.edit.json"]),
                             (DATA / "takes", [f"{name}."]), (DATA / "takes" / "originals", [f"{name}."]),
                             (DATA / "cuts", [f"{name}."]), (DATA / "review", [f"{name}-preview."]),
                             (DATA / "final", [f"{name}."])):
        if folder.is_dir():
            out += [f for f in folder.iterdir() if f.is_file() and any(f.name.startswith(x) for x in prefixes)]
    for d in (HISTORY / name, DATA / "review" / "notes" / re.sub(r'[\\/:*?"<>|]', "_", name)):
        if d.is_dir():
            out.append(d)
    return set(out)


def project_files(name):
    """Everything to archive or delete for one video. A file that would also match another video's name
    (e.g. "talk" vs "talk-2") is left alone."""
    mine = _candidates(name)
    for other in cut.list_projects():
        if other != name:
            mine -= _candidates(other)
    return sorted(mine)


def read_texts(files):
    """The edits among these files and folders, as text."""
    out = []
    for f in files:
        for j in f.rglob("*.json") if f.is_dir() else [f] if f.name.endswith(".edit.json") else []:
            try:
                out.append(j.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
    return out


def drop_media(ids):
    """Delete the studio's copies of these added photos and videos, except any that another video, its history or an archived one uses."""
    if ids:
        media.drop(ids - media.used_in(read_texts([*(DATA / "edits").glob("*.edit.json"), HISTORY, ARCHIVE])))


MEDIA_JOBS = {}     # token -> {state, progress, media | error}: photos and videos being added


def run_media(token, src, title):
    job = MEDIA_JOBS[token]
    try:
        job.update(media=media.add(src, title, lambda f: job.update(progress=f)), state="done", progress=1.0)
    except media.MediaError as e:
        job.update(state="error", error=str(e))
    except Exception as e:
        print("adding a photo or video failed:", repr(e))
        job.update(state="error", error="That file couldn't be added.")


def remove_project(name, mode):
    """mode "archive": move the video's files to archive/<name> <time>/ (same folders inside, so they can be
    moved back). mode "delete": delete them for good."""
    if name not in cut.list_projects():
        raise ValueError("That video isn't in the list.")
    if (JOBS.get(name) or {}).get("state") in ("running", "checking") or (IMPORTS.get(name) or {}).get("state") == "running":
        raise ValueError("That video is rendering or importing. Wait for it to finish, then try again.")
    files = project_files(name)
    mine = media.used_in(read_texts(files)) if mode == "delete" else set()
    dest = None
    if mode == "archive":
        dest = ARCHIVE / f"{name} {time.strftime('%Y-%m-%d %H%M%S')}"
    left = []
    for f in files:
        for attempt in range(10):  # Windows refuses while another program (or the player) has the file open
            try:
                if mode == "archive":
                    to = dest / f.relative_to(DATA)
                    to.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(f), str(to))
                else:
                    shutil.rmtree(f) if f.is_dir() else f.unlink()
                break
            except PermissionError:
                time.sleep(0.3)
        else:
            left.append(f.relative_to(DATA).as_posix())
    JOBS.pop(name, None)
    drop_media(mine)
    return {"removed": [f.relative_to(DATA).as_posix() for f in files if f.relative_to(DATA).as_posix() not in left],
            "left": left, "archive": dest.relative_to(DATA).as_posix() if dest else None}


def history_list(name):
    out = []
    for f in sorted((HISTORY / name).glob("*.json"), reverse=True):
        try:
            h = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        e = h["edit"]
        out.append({"id": f.stem, "time": h["time"], "label": h.get("label", ""),
                    "summary": f"{len(e.get('cutPhrases', []))} phrases cut · {len(e.get('cutWords', []))} words cut · "
                               f"{len(e.get('graphics', []))} graphics"
                               + (f" · {len(e['cutRanges'])} removed on the timeline" if e.get("cutRanges") else "")})
    return out


def delete_style(sid):
    """Remove a style, its reference video, contact sheets and sample. Videos that used it
    switch to the default style. Refuses to delete the last style."""
    styles = [s["id"] for s in graphics.list_styles()]
    if len(styles) <= 1:
        raise ValueError("This is your only style, so it can't be deleted. Make another style first.")
    s = graphics.settings()
    if s.get("defaultStyle") == sid:
        s["defaultStyle"] = next(x for x in styles if x != sid)
        (graphics.STYLES / "settings.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
    new_default = s["defaultStyle"]
    moved = []
    for name in cut.list_projects():
        words, edit = cut.load(name)
        if edit.get("style") == sid:
            edit["style"] = new_default
            edit["version"] = edit.get("version", 1) + 1
            cut.save_edit(name, edit)
            moved.append(name)
    removed = []
    for f in [graphics.STYLES / f"{sid}.json", *graphics.STYLES.glob(f"{sid}-sample.*"),
              *(DATA / "reference").glob(f"{sid}.*"), *(DATA / "reference").glob(f"{sid}-sheet-*.jpg")]:
        if f.is_file():
            f.unlink()
            removed.append(f.relative_to(DATA).as_posix())
    STYLE_JOBS.pop(sid, None)
    return {"removed": removed, "moved": moved, "default": new_default}


def read_body(handler, limit=None):
    n = int(handler.headers.get("Content-Length", 0))
    if limit and n > limit:
        raise ValueError(f"That's too big ({n // 1024} KB; the limit is {limit // 1024} KB).")
    return json.loads(handler.rfile.read(n) or b"{}")


def save_upload(handler, dest):
    left = int(handler.headers.get("Content-Length", 0))
    with open(dest, "wb") as f:
        while left > 0:
            chunk = handler.rfile.read(min(1 << 20, left))
            if not chunk:
                break
            f.write(chunk)
            left -= len(chunk)
    if left:
        dest.unlink(missing_ok=True)
        return False
    return True


def read_check(name):
    f = cut.paths(name)["final"].with_suffix(".check.json")
    if not f.exists() or not cut.paths(name)["final"].exists():
        return None
    if f.stat().st_mtime < cut.paths(name)["final"].stat().st_mtime:
        return None  # stale: final re-exported since
    return json.loads(f.read_text(encoding="utf-8"))


def run_import(name, src, prompt, keep_timing=False, frame="auto"):
    job = IMPORTS[name] = {"name": name, "stage": "converting", "progress": 0.0, "state": "running", "message": ""}

    def prog(stage, f):
        job.update(stage=stage, progress=f)
    try:
        r = importer.import_video(src, name, prompt, prog, frame)
        if keep_timing:  # an already-edited video: keep its pacing and transitions
            _, edit = cut.load(name)
            edit["keepTiming"] = True
            cut.save_edit(name, edit)
        job.update(state="done", progress=1.0, stage="done", hdr=r["hdr"])
    except Exception as e:
        job.update(state="error", message=str(e)[-600:])
    job["finished"] = time.time()


def settings_payload():
    d = settings.data_dir()
    return {"configured": settings.configured(), "dataDir": str(d),
            "defaults": settings.defaults(), "appDir": str(settings.APP),
            "dataSynced": settings.synced(d),
            "projects": len(settings.existing_projects(d)), "appProjects": len(settings.existing_projects(settings.APP)),
            "ai": assistants.status(settings.load().get("aiAssistant", "auto"))}


def pick_folder(initial, title):
    """The system's own folder picker (tkinter), run as its own process so it can't hang the server."""
    code = ("import sys, tkinter as tk\nfrom tkinter import filedialog\n"
            "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
            "p = filedialog.askdirectory(initialdir=sys.argv[1] or None, title=sys.argv[2], mustexist=False, parent=r)\n"
            "sys.stdout.write(p or '')")
    py = Path(sys.executable)
    py = py.with_name("python.exe") if py.name.lower() == "pythonw.exe" and py.with_name("python.exe").exists() else py
    flags = 0x08000000 if os.name == "nt" else 0   # no console window
    r = subprocess.run([str(py), "-c", code, initial or "", title], capture_output=True, text=True, timeout=900, creationflags=flags)
    return str(Path(r.stdout.strip())) if r.stdout.strip() else None


EXPORT_TO = {}                       # name -> where the person chose to save the next export
SAVE_WINDOW = threading.Lock()      # one save window at a time


def saved_note(name):
    """Remembers where this video's last export was saved (goes with the project when it's archived or deleted)."""
    return cut.paths(name)["final"].with_suffix(".saved.json")


def last_saved(name):
    try:
        return Path(json.loads(saved_note(name).read_text(encoding="utf-8"))["path"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def pick_save(folder, file):
    """The system's own "Save as" window (it asks before replacing a file). None when it's cancelled; OSError when it can't open.
    Answers in plain ASCII JSON, so a folder name in any language comes through."""
    if os.environ.get("SFS_TEST_SAVE"):           # tests: the answer is in this file, no window
        return json.loads(Path(os.environ["SFS_TEST_SAVE"]).read_text(encoding="utf-8"))
    code = ("import sys, json, tkinter as tk\nfrom tkinter import filedialog\n"
            "try:\n import ctypes; ctypes.windll.shcore.SetProcessDpiAwareness(1)\nexcept Exception: pass\n"
            "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True); r.focus_force()\n"
            "p = filedialog.asksaveasfilename(initialdir=sys.argv[1], initialfile=sys.argv[2], title='Save your video', defaultextension='.mp4', "
            "filetypes=[('MP4 video', '*.mp4')], parent=r)\n"
            "print(json.dumps(p or None))")
    py = Path(sys.executable)
    py = py.with_name("python.exe") if py.name.lower() == "pythonw.exe" and py.with_name("python.exe").exists() else py
    r = subprocess.run([str(py), "-c", code, str(folder), file], capture_output=True, text=True, creationflags=0x08000000 if os.name == "nt" else 0)
    try:
        return json.loads(r.stdout)
    except ValueError:
        raise OSError("The save window couldn't open.")


def beside(path, frame):
    """Another shape is saved next to the video: "<its name> (wide).mp4", "(square)", "(vertical)"."""
    return path.with_name(f"{path.stem} ({graphics.FRAME_NAMES[frame]}).mp4")


def choose_export(name, ready_made=False):
    """Ask where to save the next export. ready_made: no window, a free name in the usual folder."""
    was, folder, file = last_saved(name), settings.export_dir(), f"{name}.mp4"
    if was and was.name:
        file = was.name
    if ready_made:
        n = 1
        while (path := folder / (file if n == 1 else f"{Path(file).stem} ({n}).mp4")).exists():
            n += 1
        picked = path
    else:
        got = pick_save(folder, file)
        if not got:
            return {"ok": True, "cancelled": True}
        picked = Path(got)
        path = picked if picked.suffix.lower() == ".mp4" else picked.with_name(picked.name + ".mp4")
    if not path.is_absolute() or not path.parent.is_dir():
        return {"ok": False, "error": "That folder isn't there any more. Pick another one."}
    try:
        probe = path.parent / f".sfs-write-test-{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as e:
        return {"ok": False, "error": f"Can't save in {path.parent}: {e.strerror or e}. Pick another folder."}
    _, edit = cut.load(name)
    also = [beside(path, f) for f in extra_frames(edit)] + ([path.with_suffix(".srt")] if edit.get("srt") else [])
    EXPORT_TO[name] = path
    # the window asked about the video itself; the page asks about anything else that would be replaced
    return {"ok": True, "path": str(path), "replaces": [f.name for f in ([path] if path != picked else []) + also if f.exists()]}


def save_to(src, dst):
    """Copy a finished file to where the person wants it. The old one there is only replaced by a complete copy."""
    if dst.exists() and os.path.samefile(src, dst):
        return str(dst)
    tmp = dst.with_name(f"{dst.name}.{os.getpid()}.part")
    try:
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)
    return str(dst)


def save_failed(path, e):
    why = "it's open in another program" if isinstance(e, PermissionError) else e.strerror or e
    return f"Couldn't save {path.name}: {why}. The export itself worked and is kept: close that program or pick another place, then use Show in folder to copy it."


def extra_frames(edit):
    """The other shapes the final export also makes (edit "alsoExport"), in a fixed order."""
    main = graphics.frame_of(edit)
    want = edit.get("alsoExport") or []
    return [f for f in graphics.FRAMES if f in want and f != main]


def drawn_size():
    """What the studio keeps so it needn't draw it again: animations and live effects."""
    a, b = renders.cache_size(), live_fx.cache_size()
    return {"clips": a["clips"] + b["clips"], "bytes": a["bytes"] + b["bytes"]}


MANIFESTS = {}   # name -> {key: item}: the page may only draw what the studio asked for


def clips_manifest(name, mode, flat=False):
    """Every animation clip a render needs, each with "ready". Also remembered, so a drawing job can only be one of these."""
    words, edit = cut.load(name)
    todo = []
    if mode == "live":      # the ones under an effect on the live view
        fx_replan(name)
        under = {o["key"] for c in FX_PLANS[name].values() for o in c["over"]}
        segs = cut.build_segments(words, edit)
        todo = [i for i in [*trans_live(name, words, edit, segs), *renders_live(words, edit, segs)] if i["key"] in under]
    else:
        for m in ("preview", "final") if mode == "all" else (mode if mode == "final" else "preview",):
            for fr in [None, *(extra_frames(edit) if m == "final" else [])]:
                todo += cut.animations(name, m, fr, flat)
    todo = list({i["key"]: {**i, "ready": not i["browser"] or bool(renders.asset(i))} for i in todo}.values())
    MANIFESTS[name] = {i["key"]: i for i in todo}
    return todo


def run_job(name, mode, flat=False, to=None):
    """to: where the person chose to save a final export (None, e.g. for an AI or a script: it stays in the projects folder)."""
    job = JOBS[name] = {"mode": mode, "progress": 0.0, "state": "running", "message": ""}
    try:
        words, edit = cut.load(name)
        extra = extra_frames(edit) if mode == "final" else []
        captions = srt.build(words, edit, cut.render_segments(name, words, edit)) if mode == "final" and edit.get("srt") else None
        n = 1 + len(extra)   # each shape gets an equal share of the progress bar
        cut.render(name, mode, lambda f: job.__setitem__("progress", f / n), flat=flat)
        if mode == "final":
            mine = cut.paths(name)["final"]
            saved_note(name).unlink(missing_ok=True)
            if captions:
                mine.with_suffix(".srt").write_text(captions, encoding="utf-8")
            else:
                mine.with_suffix(".srt").unlink(missing_ok=True)      # one from an earlier export would be wrong now
            if to:
                try:
                    job["exported"] = save_to(mine, to)
                    saved_note(name).write_text(json.dumps({"path": str(to)}), encoding="utf-8")
                    settings.save({"lastExportDir": str(to.parent)})
                except OSError as e:
                    job["exportError"] = save_failed(to, e)
            if captions == "":
                job["srtNote"] = "No caption file: nobody speaks in this video."
            elif captions and to:
                try:
                    job["srt"] = save_to(mine.with_suffix(".srt"), to.with_suffix(".srt"))
                except OSError as e:
                    job["exportError"] = save_failed(to.with_suffix(".srt"), e)
            job["shapes"] = []
            for i, fr in enumerate(extra, 1):   # the other shapes first, so a word check that can't run stops nothing
                job["message"] = f"Exporting the {graphics.FRAME_NAMES[fr]} version"
                cut.render(name, "final", lambda f, i=i: job.__setitem__("progress", (i + f) / n), fr, flat)
                shape = {"frame": fr, "path": str(cut.shape_path(name, fr))}
                if to:
                    try:
                        shape["exported"] = save_to(cut.shape_path(name, fr), beside(to, fr))
                    except OSError as e:
                        job["exportError"] = save_failed(beside(to, fr), e)
                job["shapes"].append(shape)
            job.update(state="checking", progress=1.0, message="")
            job["check"] = check_final.check(name)
        job.update(state="done", progress=1.0, message=str(cut.paths(name)[mode]))
    except Exception as e:  # report to the page
        job.update(state="error", message=str(e))
    job["finished"] = time.time()


def restart_soon():
    """Hand over to a helper that starts the studio again (and undoes an update that won't start), then quit."""
    updater.restart(PORT)
    threading.Timer(0.5, lambda: os._exit(0)).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def handle_one_request(self):
        self.protocol_version, self.took_body = "HTTP/1.0", False      # one request per connection, unless send_json keeps it
        super().handle_one_request()

    def send_json(self, obj, code=200):
        """Keeps the connection for the page's next request when nothing of this one is left unread. A new connection for
        every request leaves Windows with many just-closed ones, and now and then it turned one away ("Failed to fetch")."""
        if self.request_version == "HTTP/1.1" and self.headers.get("Connection", "").lower() != "close" and (
                self.took_body or (self.headers.get("Content-Length") or "0") == "0" and not self.headers.get("Transfer-Encoding")):
            self.protocol_version, self.close_connection = "HTTP/1.1", False
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def project_name(self, q):
        name = q.get("name", [""])[0]
        if name not in cut.list_projects():
            self.send_json({"error": f"unknown project {name!r}"}, 404)
            return None
        return name

    def send_file(self, path, headers=()):
        size = path.stat().st_size
        ctype = "text/javascript" if path.suffix == ".js" else mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        rng = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        start, end = 0, size - 1
        if rng and (rng.group(1) or rng.group(2)):
            if rng.group(1):
                start = int(rng.group(1))
                end = int(rng.group(2)) if rng.group(2) else size - 1
            else:
                start = size - int(rng.group(2))
            end = min(end, size - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "no-store")
        for h in headers:
            self.send_header(*h)
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            try:
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
                pass

    def local_only(self):
        """Only the studio's own page (or a tool on this PC, which sends no Origin) may change things: a web page
        elsewhere can't make your browser post here, and a renamed host (DNS rebinding) is refused."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        origin = (self.headers.get("Origin") or "").lower()
        ok_hosts = ("127.0.0.1", "localhost", "::1")
        if host not in ok_hosts:
            return False
        if origin and origin not in {f"http://{h}:{PORT}" for h in ("127.0.0.1", "localhost", "[::1]")}:
            return False
        return True

    def lab_post(self, what):
        """🧪 Render Lab: ask for a clip, stop asking, keep one, take one out of My renders. Clip code is only stored here, never run."""
        try:
            body = read_body(self, 1024 * 1024)
            if what == "ask":
                code, out = lab_ask(body)
                return self.send_json(out, code)
            if what == "cancel":
                return self.send_json({"ok": True, "cancelled": assistants.cancel(LAB_JOB)})
            if what == "save":
                c = lab.save(body.get("clip"), body.get("thumb"), body.get("parent"), body.get("by"))
                return self.send_json({"ok": True, "clip": lab.public(c, code=True)})
            if what == "hide":
                lab.hide(body.get("id"), body.get("hidden", True))
                return self.send_json({"ok": True})
        except (ValueError, AttributeError, TypeError) as e:
            return self.send_json({"ok": False, "error": str(e)}, 400)
        except OSError as e:
            return self.send_json({"ok": False, "error": f"Couldn't save it: {e.strerror or e}"}, 500)
        self.send_json({"error": "not found"}, 404)

    def clips_job(self, what, q):
        """Frames for a clip being drawn (raw RGBA, in order), and its end."""
        n = int(self.headers.get("Content-Length") or 0)
        try:
            done = renders.JOBS.get(q.get("job", [""])[0])
            if what == "finish" and done and done.state == "done":
                return self.send_json({"ok": True})
            j = renders.job(q.get("job", [""])[0])
            if what == "cancel":
                j.cancel()
                return self.send_json({"ok": True})
            if what == "finish":
                j.finish()
                renders.tidy()
                return self.send_json({"ok": True})
            if not 0 < n <= renders.MAX_BODY:
                raise renders.RenderError("Too much at once.")
            data = self.rfile.read(n)
            if len(data) != n:
                raise renders.RenderError("The frames were cut off.")
            self.took_body = True
            return self.send_json({"ok": True, "next": j.push(int(q.get("first", ["-1"])[0]), data)})
        except (ValueError, OSError) as e:
            return self.send_json({"ok": False, "error": str(e)}, 400)

    def do_GET(self):
        if not self.local_only():
            return self.send_json({"error": "forbidden"}, 403)
        if urlparse(self.path).path == "/api/settings":
            return self.send_json(settings_payload())
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in ("/", "/index.html"):
            # the only page this one may ever hold in a frame is Render Lab's sealed player, so a clip can't move that frame elsewhere
            return self.send_file(HERE / "index.html", [("Content-Security-Policy", f"frame-src http://{self.headers['Host']}/lab/player.html")])
        if u.path == "/lab/player.html":
            return self.send_file(HERE / "lab" / "player.html", [("Content-Security-Policy", LAB_POLICY)])
        if u.path == "/api/lab/list":
            return self.send_json({"clips": lab.listing(), "styles": lab.styles(), **lab.types()})
        if u.path in ("/api/lab/clip", "/api/lab/thumb"):
            c = lab.load(q.get("id", [""])[0])
            pic = c and lab.folder() / f"{c['id']}.jpg"
            if not c or (u.path == "/api/lab/thumb" and not pic.is_file()):
                return self.send_json({"error": "That render isn't on this computer."}, 404)
            return self.send_file(pic) if u.path == "/api/lab/thumb" else self.send_json(lab.public(c, code=True))
        if u.path in ("/logo.png", "/favicon.ico"):
            return self.send_file(HERE / "logo.png")
        if u.path == "/welcome.mp4" and (HERE / "welcome.mp4").exists():
            return self.send_file(HERE / "welcome.mp4")
        m = re.fullmatch(r"/(vendor/three|lab)/([\w.-]+\.(js|html))", u.path)   # Three.js, Render Lab's player from this PC
        if m and (HERE / m[1] / m[2]).is_file():
            return self.send_file(HERE / m[1] / m[2])
        m = re.fullmatch(r"/lab/styles/([a-z-]+)\.webp", u.path)
        if m and m[1] in lab.STYLES:
            return self.send_file(lab.SHEETS / f"{m[1]}.webp")
        if u.path.startswith("/fonts/"):
            f = HERE.parent / "fonts" / Path(u.path).name
            if f.suffix == ".ttf" and f.exists():
                return self.send_file(f)
            return self.send_json({"error": "not found"}, 404)
        if u.path == "/api/health":   # which version is running (the updater and the page wait for this)
            return self.send_json({"version": RUNNING, "pid": os.getpid()})
        if u.path == "/api/update":
            return self.send_json(updater.check(force=q.get("force", ["0"])[0] == "1"))
        if u.path == "/api/sounds":
            return self.send_json({"sfx": contentskills.sfx_catalog(), "defaults": contentskills.DEFAULT_SFX,
                                   "safeZone": json.loads(contentskills.SAFE_ZONE.read_text(encoding="utf-8"))})
        if u.path.startswith("/sfx/"):
            f = contentskills.SFX / Path(u.path).name
            if f.suffix == ".wav" and f.exists():
                return self.send_file(f)
            return self.send_json({"error": "not found"}, 404)
        if u.path == "/api/effects":
            return self.send_json(effects.catalog())
        if u.path == "/api/fx-preview":
            name, fx = q.get("name", [""])[0], q.get("fx", [""])[0]
            if name not in cut.list_projects() or fx not in effects.KIND:
                return self.send_json({"error": "not found"}, 404)
            try:
                words, edit = cut.load(name)
                fw, fh = graphics.FRAMES[graphics.frame_of(edit)]
                jpg = effects.preview_jpeg(words["video"], float(q.get("t", ["0"])[0]), edit.get("cropX", 0.5), fx,
                                           float(q.get("amount", ["1"])[0]), round(384 * min(1, fw / fh)), round(384 * min(1, fh / fw)))
            except Exception as e:
                return self.send_json({"error": str(e)[-400:]}, 500)
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(jpg)))
            self.send_header("Cache-Control", "max-age=600")
            self.end_headers()
            self.wfile.write(jpg)
            return
        if u.path == "/api/themes":
            return self.send_json(themes.catalog())
        if u.path == "/api/styles":
            return self.send_json(styles_payload())
        if u.path == "/media/file":
            rel = q.get("path", [""])[0]
            f = (DATA / rel).resolve()
            ok_dirs = [(DATA / d).resolve() for d in ("reference", "styles", "review/notes")]
            if any(d in f.parents for d in ok_dirs) and f.is_file():
                return self.send_file(f)
            return self.send_json({"error": "not found"}, 404)
        if u.path == "/api/projects":
            names = sorted(cut.list_projects(), key=lambda n: -cut.paths(n)["words"].stat().st_mtime)
            return self.send_json(names)
        if u.path == "/api/imports":
            return self.send_json([j for j in IMPORTS.values()
                                   if j["state"] != "done" or time.time() - j.get("finished", 0) < 30])
        if u.path == "/api/project":
            name = self.project_name(q)
            if name:
                with LOCK:
                    self.send_json(project_payload(name))
            return
        if u.path == "/api/cleanup":
            name = self.project_name(q)
            if name:
                words, edit = cut.load(name)
                out = cleanup.suggest(words, edit)
                try:  # coughs, clicks, breaths (ContentSkills cut_scan.py); only cut in renders with precise cuts
                    taken = {tuple(x) for x in edit.get("cutSounds") or []}
                    for n in contentskills.scan_noises(name, words):
                        a, b = round(n["from"], 2), round(n["to"], 2)
                        if (a, b) in taken or not edit.get("preciseCuts", True):
                            continue
                        out.append({"id": f"noise-{a}", "kind": "noise", "range": [a, b], "words": [], "at": a,
                                    "label": "a click or cough" if n["kind"] == "burst" else "a breath or noise in a pause",
                                    "reason": "Sound with no word", "phrase": None})
                except Exception as e:
                    print("noise scan failed:", e)
                out.sort(key=lambda s: s["at"])
                self.send_json(out)
            return
        if u.path == "/api/project-files":
            name = self.project_name(q)
            if not name:
                return
            def size(f):
                return sum(x.stat().st_size for x in f.rglob("*") if x.is_file()) if f.is_dir() else f.stat().st_size
            fs = project_files(name)
            return self.send_json({"files": [f.relative_to(DATA).as_posix() + ("/" if f.is_dir() else "") for f in fs],
                                   "bytes": sum(size(f) for f in fs)})
        if u.path == "/api/history":
            name = self.project_name(q)
            if not name:
                return
            hid = q.get("id", [""])[0]
            if hid:
                f = HISTORY / name / f"{Path(hid).name}.json"
                return self.send_json(json.loads(f.read_text(encoding="utf-8")) if f.exists()
                                      else {"error": "not found"}, 200 if f.exists() else 404)
            return self.send_json(history_list(name))
        if u.path == "/api/ai-auth":   # is Claude Code / Codex signed in on this PC? (asks the tool itself)
            kind = q.get("kind", [""])[0]
            if kind not in ("claude", "codex"):
                return self.send_json({"error": "unknown assistant"}, 400)
            ok, detail = assistants.check_sign_in(kind)
            return self.send_json({"kind": kind, "signedIn": ok, "detail": detail, **assistants.sign_in_progress(kind)})
        if u.path == "/api/ai-usage":   # how much of the person's own plan is used (the dial at the top)
            kind = assistants.status(settings.load().get("aiAssistant", "auto"))["active"]
            return self.send_json(usage.read(kind, force=q.get("force", ["0"])[0] == "1"))
        if u.path == "/api/plan-schema":
            return self.send_json(operations.schema())
        if u.path in ("/api/ai-request", "/api/ai-activity"):
            name = self.project_name(q)
            if not name:
                return
            if u.path == "/api/ai-activity":
                return self.send_json(ai_activity(name))
            return self.send_json({"text": ai_request(name, q.get("text", [""])[0][:4000])})
        if u.path == "/api/status":
            name = self.project_name(q)
            if name:
                _, edit = cut.load(name)
                self.send_json({"version": edit["version"], "job": JOBS.get(name)})
            return
        if u.path == "/media/added":
            m = media.load(q.get("id", [""])[0])
            return self.send_file(media.path(m)) if m else self.send_json({"error": "not found"}, 404)
        if u.path == "/api/media":
            m = media.load(q.get("id", [""])[0])
            return self.send_json(m or {"error": "This photo or video isn't on this computer."}, 200 if m else 404)
        if u.path == "/api/media-job":
            return self.send_json(MEDIA_JOBS.get(q.get("job", [""])[0]) or {"state": "error", "error": "The studio restarted. Add the file again."})
        if u.path == "/media/source":
            name = self.project_name(q)
            if name:
                words, _ = cut.load(name)
                self.send_file(Path(words["video"]))
            return
        if u.path == "/transitions.js":
            return self.send_file(HERE / "transitions.js")
        if u.path == "/api/transitions":
            try:
                return self.send_json(transitions.catalog())
            except OSError as e:
                return self.send_json({"error": f"The transitions are missing from the studio's folder: {e}"}, 500)
        if u.path in ("/api/tr/join", "/api/tr/frames"):
            name = self.project_name(q)
            if not name:
                return
            try:
                if u.path == "/api/tr/join":
                    key = trans_join(name, int(q.get("word", ["-1"])[0]))
                    return self.send_json({"fkey": key} if key else {"error": "These clips are too short for a transition."}, 200 if key else 404)
                item = MANIFESTS.get(name, {}).get(q.get("item", [""])[0])
                fd = item.get("feed") if item else TR_FEEDS.get(name, {}).get(q.get("key", [""])[0])
                if not fd:
                    return self.send_json({"error": "The video changed since this was asked for."}, 404)
                data = transitions.pictures(fd, final=bool(item))
            except Exception as e:
                return self.send_json({"error": str(e)[-300:]}, 500)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        if u.path == "/api/clips/cache":
            return self.send_json(drawn_size())
        if u.path == "/api/fx/chunk":       # the pictures of one drawn chunk
            key = q.get("key", [""])[0]
            f = live_fx.folder() / f"{key}.fx"
            if not re.fullmatch(r"[0-9a-f]{24}", key) or not f.is_file():
                return self.send_json({"error": "not drawn yet"}, 404)
            os.utime(f)
            return self.send_file(f)
        if u.path == "/media/render":
            name = self.project_name(q)
            mode = q.get("mode", ["preview"])[0]
            if name and mode in ("preview", "final"):
                p = cut.paths(name)[mode]
                if p.exists():
                    self.send_file(p)
                else:
                    self.send_json({"error": "not rendered yet"}, 404)
            return
        self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        if not self.local_only():
            return self.send_json({"error": "forbidden"}, 403)
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in ("/api/update", "/api/rollback"):   # the newest release, or back to the version before it
            busy = [n for n, j in {**JOBS, **IMPORTS}.items() if (j or {}).get("state") in ("running", "checking")]
            if busy:
                return self.send_json({"ok": False, "message": "Wait until the render or import finishes, then try again."}, 409)
            try:
                if u.path == "/api/update":
                    r = updater.apply()
                else:
                    updater.rollback(reason="you went back")
                    r = {"ok": True, "updated": True, "version": updater.version()}
            except updater.UpdateError as e:
                r = {"ok": False, "message": str(e)}
            except Exception as e:
                return self.send_json({"ok": False, "message": f"That didn't go through: {str(e)[-300:]}"}, 500)
            self.send_json(r)
            if r.get("updated"):
                restart_soon()
            return
        if u.path.startswith("/api/lab/"):
            return self.lab_post(u.path.rsplit("/", 1)[1])
        if u.path == "/api/clips/clear":
            live_fx.tidy(everything=True)
            return self.send_json({"ok": True, "removed": renders.tidy(everything=True), **drawn_size()})
        if u.path in ("/api/clips/frames", "/api/clips/finish", "/api/clips/cancel"):
            return self.clips_job(u.path.rsplit("/", 1)[1], q)
        if u.path == "/api/pick-folder":
            return self.send_json({"path": pick_folder(q.get("initial", [""])[0], q.get("title", ["Choose a folder"])[0])})
        if u.path == "/api/settings":
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            busy = [n for n, j in {**JOBS, **IMPORTS}.items() if (j or {}).get("state") in ("running", "checking")]
            new_data = (body.get("dataDir") or "").strip()
            why = settings.check_folder(new_data) if new_data else "Choose a folder for projects."
            if why:
                return self.send_json({"error": f"Projects folder: {why}"}, 400)
            old = settings.data_dir()
            moving = body.get("move") and Path(new_data).resolve() != old.resolve()
            if moving and busy:
                return self.send_json({"error": "Wait for the render or import to finish, then move your videos."}, 409)
            moved = settings.move_data(old, new_data) if moving else 0
            ai = body.get("aiAssistant")
            settings.save({"dataDir": new_data,
                           "aiAssistant": ai if ai in assistants.CHOICES else None})
            return self.send_json({**settings_payload(), "moved": moved})
        if u.path == "/api/import":
            filename = unquote(q.get("filename", ["take.mp4"])[0])
            ext = Path(filename).suffix.lower()
            if ext not in (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".3gp"):
                return self.send_json({"error": f"{ext or 'That file'} isn't a video type I can import."}, 400)
            name = importer.safe_name(filename)
            importer.INCOMING.mkdir(parents=True, exist_ok=True)
            dest = importer.INCOMING / f"{name}{ext}"
            left = int(self.headers.get("Content-Length", 0))
            with open(dest, "wb") as f:
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            if left:
                dest.unlink(missing_ok=True)
                return self.send_json({"error": "Upload was interrupted."}, 400)
            prompt = q.get("prompt", [""])[0]
            IMPORTS[name] = {"name": name, "stage": "converting", "progress": 0.0, "state": "running"}
            keep = q.get("keepTiming", ["0"])[0] == "1"
            frame = q.get("frame", ["auto"])[0]
            threading.Thread(target=run_import, args=(name, dest, prompt, keep, frame), daemon=True).start()
            return self.send_json({"name": name})
        if u.path == "/api/style-new":
            filename = unquote(q.get("filename", ["reference.mp4"])[0])
            ext = Path(filename).suffix.lower()
            if ext not in (".mp4", ".mov", ".m4v", ".webm", ".mkv"):
                return self.send_json({"error": f"{ext or 'That file'} isn't a video type I can use."}, 400)
            sid = next_style_id()
            (DATA / "reference").mkdir(exist_ok=True)
            dest = DATA / "reference" / f"{sid}{ext}"
            if not save_upload(self, dest):
                return self.send_json({"error": "Upload was interrupted."}, 400)
            base = graphics.load_style(graphics.settings().get("defaultStyle"))
            stem = re.sub(r"[_-]+", " ", Path(filename).stem).strip()[:40] or sid
            style = {**base, "id": sid, "name": f"From {stem}", "reference": dest.relative_to(DATA).as_posix(),
                     "sheets": [], "status": "waiting", "notes": ""}
            graphics.save_style(style)
            threading.Thread(target=run_style_import, args=(sid, dest), daemon=True).start()
            return self.send_json({"id": sid})
        if u.path == "/api/media-add":      # a photo or video for the lane above the main one
            token = secrets.token_hex(8)
            src = media.folder() / f"{token}.upload"
            if shutil.disk_usage(media.folder()).free < int(self.headers.get("Content-Length", 0)) * 2 + 200 * 1024 ** 2:
                self.close_connection = True
                return self.send_json({"error": "Not enough disk space for that file."}, 400)
            if not save_upload(self, src):
                return self.send_json({"error": "Upload was interrupted."}, 400)
            MEDIA_JOBS[token] = {"state": "running", "progress": 0.0}
            threading.Thread(target=run_media, args=(token, src, Path(q.get("filename", ["Untitled"])[0]).stem), daemon=True).start()
            return self.send_json({"job": token})
        if u.path == "/api/style-from-theme":
            tid = q.get("theme", [""])[0]
            if tid not in themes.PICK:
                return self.send_json({"error": "unknown theme"}, 404)
            with LOCK:
                sid = next_style_id()
                graphics.save_style({**themes.style_from(tid), "id": sid})
            return self.send_json({"id": sid, **styles_payload()})
        if u.path in ("/api/style", "/api/style-default", "/api/style-sample", "/api/style-delete"):
            sid = q.get("id", [""])[0]
            if sid not in {s["id"] for s in graphics.list_styles()}:
                return self.send_json({"error": "unknown style"}, 404)
            if u.path == "/api/style":
                body = read_body(self)
                body["id"] = sid
                for k in ("captions", "hook", "list"):
                    if not (graphics.FONTS / body.get(k, {}).get("font", "")).exists():
                        return self.send_json({"error": f"font for {k} not found"}, 400)
                body.pop("fontInfo", None)
                body.pop("job", None)
                graphics.save_style(body)
                return self.send_json(styles_payload())
            if u.path == "/api/style-delete":
                try:
                    with LOCK:
                        r = delete_style(sid)
                except ValueError as e:
                    return self.send_json({"error": str(e)}, 400)
                return self.send_json({**r, **styles_payload()})
            if u.path == "/api/style-default":
                s = graphics.settings()
                s["defaultStyle"] = sid
                (graphics.STYLES / "settings.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
                return self.send_json(styles_payload())
            try:
                path = render_sample(sid, q.get("kind", ["hook"])[0], q.get("project", [None])[0])
                return self.send_json({"path": path, "t": time.time()})
            except Exception as e:
                return self.send_json({"error": str(e)}, 500)
        if u.path == "/api/ai-signin":   # opens a sign-in window on this PC; the studio never sees the login
            kind = q.get("kind", [""])[0]
            if kind not in ("claude", "codex"):
                return self.send_json({"error": "unknown assistant"}, 400)
            try:
                assistants.open_sign_in(kind, visible=q.get("window", ["0"])[0] == "1")
            except (RuntimeError, OSError) as e:
                return self.send_json({"ok": False, "error": str(e)}, 400)
            return self.send_json({"ok": True})
        name = self.project_name(q)
        if not name:
            return
        if u.path == "/api/plan":
            try:
                plan = read_body(self, MAX_PLAN_BYTES)
            except ValueError as e:
                return self.send_json({"ok": False, "errors": [f"Couldn't read the plan: {e}"]}, 400)
            src = q.get("source", ["manual"])[0]
            code, r = apply_plan(name, plan, dry=q.get("dry", ["0"])[0] == "1",
                                 source=src if src in ("manual", "assistant", "notes", "claude", "codex") else "manual")
            return self.send_json(r, code)
        if u.path == "/api/ai-ask":
            try:
                body = read_body(self, 64 * 1024)
            except ValueError as e:
                return self.send_json({"ok": False, "errors": [str(e)]}, 400)
            code, r = ai_ask(name, body)
            return self.send_json(r, code)
        if u.path == "/api/ai-cancel":
            return self.send_json({"ok": assistants.cancel(name)})
        if u.path == "/api/ai-undo":
            code, r = ai_undo(name, force=q.get("force", ["0"])[0] == "1")
            return self.send_json(r, code)
        if u.path == "/api/edit":
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            with LOCK:
                words, current = cut.load(name)
                if body.get("version") != current["version"]:
                    return self.send_json({"conflict": True, "edit": current}, 409)
                body["version"] = current["version"] + 1
                edit = {**cut.DEFAULT_EDIT, **body}
                try:
                    renders.accept(edit, current)
                except renders.RenderError as e:
                    return self.send_json({"error": str(e), "refused": "visuals", "edit": current}, 400)
                cut.save_edit(name, edit)
                snapshot(name, current)
                style = graphics.style_for(edit)
                segs = cut.build_segments(words, edit)
                return self.send_json({"edit": edit, "segments": segs,
                                      "overlay": (ov := graphics.build_events(words, edit, segs, style)),
                                      "cues": cues_for(words, edit, segs, ov),
                                      "visuals": (vis := renders_live(words, edit, segs)),
                                      "trans": trans_public(tr := trans_live(name, words, edit, segs)),
                                      "fx": fx_live(name, words, edit, segs, [*tr, *vis]),
                                      "previewState": cut.preview_state(name, edit),
                                      "layouts": [graphics.layout(g, style) for g in edit.get("graphics", [])],
                                      "style": style_payload(style)})
        if u.path == "/api/project-remove":
            mode = q.get("mode", [""])[0]
            if mode not in ("archive", "delete"):
                return self.send_json({"error": "mode must be archive or delete"}, 400)
            try:
                with LOCK:
                    r = remove_project(name, mode)
            except ValueError as e:
                return self.send_json({"error": str(e)}, 400)
            return self.send_json({**r, "projects": cut.list_projects()})
        if u.path == "/api/note-shot":
            view = q.get("view", ["live"])[0]
            t = float(q.get("t", ["0"])[0])
            rel = Path("review") / "notes" / re.sub(r'[\\/:*?"<>|]', "_", name) / f"{time.strftime('%Y%m%d-%H%M%S')}-{int(t * 10)}.jpg"
            n = int(self.headers.get("Content-Length") or 0)
            drawn = self.rfile.read(n) if 8 < n <= 20 * 1024 * 1024 else None      # the animation as the page shows it
            try:
                cut.frame_shot(name, view, t, DATA / rel, drawn if drawn and drawn[:8] == b"\x89PNG\r\n\x1a\n" else None)
            except Exception as e:
                return self.send_json({"error": f"Couldn't grab that frame: {str(e)[-300:]}"}, 500)
            return self.send_json({"path": rel.as_posix(), "abs": str((DATA / rel).resolve())})
        if u.path == "/api/fx/want":
            try:
                keys = read_body(self, 64 * 1024).get("keys") or []
                return self.send_json(fx_want(name, [k for k in keys if isinstance(k, str)][:200]))
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)[-300:]}, 500)
        if u.path == "/api/clips/start":
            item = MANIFESTS.get(name, {}).get(q.get("key", [""])[0])
            if not item or not item["browser"]:
                return self.send_json({"ok": False, "error": "The video changed since this was asked for. Start again."}, 409)
            if renders.asset(item):
                return self.send_json({"ok": True, "ready": True})
            try:
                j = renders.start_job(item)
            except (renders.RenderError, OSError) as e:
                return self.send_json({"ok": False, "error": str(e)}, 507 if "disk" in str(e) else 409)
            return self.send_json({"ok": True, "job": j.token, "batch": max(1, min(24, renders.MAX_BODY // j.size))})
        if u.path == "/api/clips/manifest":  # what still has to be drawn before a render ("all": the preview and every export shape)
            try:
                todo = clips_manifest(name, q.get("mode", ["preview"])[0], q.get("flat", ["0"])[0] == "1")
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)[-300:]}, 500)
            return self.send_json({"ok": True, "version": cut.load(name)[1]["version"], "items": [{k: v for k, v in i.items() if k != "feed"} for i in todo]})
        if u.path == "/api/snapshot":
            _, edit = cut.load(name)
            snapshot(name, edit, q.get("label", ["Saved"])[0][:60])
            return self.send_json({"ok": True})
        if u.path == "/api/reveal":
            f = cut.paths(name)["final"]
            # where it was saved, or (exported by version 1.0.3 or before) its copy in the exports folder of that time
            old = Path(settings.load().get("exportDir") or settings.defaults()["exportDir"]) / f"{name}.mp4"
            f = next((x for x in (last_saved(name), old if not last_saved(name) else None) if x and x.exists()), f)
            import subprocess
            subprocess.Popen(["explorer", "/select,", str(f)] if f.exists() else ["explorer", str(f.parent)])
            return self.send_json({"ok": True})
        if u.path == "/api/pick-save":     # Export: ask where to save it, before anything is rendered
            if (JOBS.get(name) or {}).get("state") in ("running", "checking"):
                return self.send_json({"ok": False, "error": "This video is already rendering. Wait for it to finish."}, 409)
            if not SAVE_WINDOW.acquire(blocking=False):
                return self.send_json({"ok": False, "error": "A save window is already open. It may be behind this one."}, 409)
            try:
                EXPORT_TO.pop(name, None)
                return self.send_json(choose_export(name, q.get("auto", ["0"])[0] == "1"))
            except OSError as e:
                return self.send_json({"ok": False, "error": str(e), "noWindow": True, "folder": str(settings.export_dir())}, 500)
            finally:
                SAVE_WINDOW.release()
        if u.path == "/api/render":
            mode = q.get("mode", ["preview"])[0]
            job = JOBS.get(name)
            if job and job["state"] in ("running", "checking"):
                return self.send_json({"error": "already rendering"}, 409)
            flat = q.get("flat", ["0"])[0] == "1"
            picked = mode == "final" and q.get("picked", ["0"])[0] == "1"
            if picked and name not in EXPORT_TO:
                return self.send_json({"error": "Click Export again to choose where to save it."}, 409)
            try:
                missing = [i for i in clips_manifest(name, mode, flat) if not i["ready"]]
            except Exception as e:
                return self.send_json({"error": str(e)[-300:]}, 500)
            if missing:      # never leave one out silently: the page draws them first, then asks again
                return self.send_json({"error": str(renders.Missing(missing)), "needsAnimations": len(missing)}, 409)
            if mode == "final":
                snapshot(name, cut.load(name)[1], "Exported final")
            threading.Thread(target=run_job, args=(name, mode, flat, EXPORT_TO.pop(name) if picked else None), daemon=True).start()
            return self.send_json({"started": mode})
        self.send_json({"error": "not found"}, 404)


if __name__ == "__main__":
    try:
        themes.add_starters()
    except OSError:
        pass   # the projects folder's drive isn't there right now
    print(f"Draft editor on http://localhost:{PORT}")
    class Server(ThreadingHTTPServer):
        allow_reuse_address = False   # Windows would otherwise let a second copy share the port and split requests
        request_queue_size = 128      # Python's default is 5, which a busy PC can fill
        def server_bind(self):
            import socket
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()
    Server(("127.0.0.1", PORT), Handler).serve_forever()
