"""Where the studio keeps your videos (the projects folder), and the folder the last export was saved in.

The app itself (code, fonts, third_party) stays where it was installed. Everything made from your videos lives in
the projects folder, chosen on first launch and changeable in ⚙ Settings. Stored in studio-settings.json next to the
app (never published: it's in .gitignore)."""
import json
import os
import shutil
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
FILE = Path(os.environ.get("SFS_SETTINGS") or APP / "studio-settings.json")  # SFS_SETTINGS: tests use their own
DATA_DIRS = ("takes", "edits", "cuts", "review", "final", "reference", "styles", "archive", "renders", "media")
KEEP_IN_APP = {("styles", "README.md")}   # part of the app, not your data
_cache = None
_listeners = []


def load():
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _cache = {}
    return _cache


def configured():
    return bool(load().get("dataDir"))


def data_dir():
    """Your choice in ⚙ Settings. Until then: the app folder if videos are already there (older installs), else
    the suggested folder, so nothing has to be asked before you've even seen the studio."""
    d = load().get("dataDir")
    if d:
        return Path(d)
    return APP if existing_projects(APP) else Path(defaults()["dataDir"])


def export_dir():
    """Where the save window opens: the folder used last, else the exports folder chosen in version 1.0.3 and before
    (its setting is left alone, for going back), else Videos."""
    for d in (load().get("lastExportDir"), load().get("exportDir"), defaults()["exportDir"]):
        if d and Path(d).is_dir():
            return Path(d)
    v = videos_folder()
    return v if v.is_dir() else Path.home()


def ensure_dirs():
    for d in DATA_DIRS:
        (data_dir() / d).mkdir(parents=True, exist_ok=True)


def on_change(fn):
    """fn() runs after the folders change, so modules can re-point their paths."""
    _listeners.append(fn)
    fn()


def videos_folder():
    """The user's real Videos folder (Windows can move it, e.g. into OneDrive)."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            class GUID(ctypes.Structure):
                _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]
            fid = GUID(0x18989B1D, 0x99B5, 0x455B, (ctypes.c_ubyte * 8)(0x84, 0x1C, 0xAB, 0x7C, 0x74, 0xE4, 0xDD, 0xFC))
            p = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(fid), 0, None, ctypes.byref(p)) == 0:
                out = Path(p.value)
                ctypes.windll.ole32.CoTaskMemFree(p)
                return out
        except Exception:
            pass
    return Path.home() / "Videos"


def defaults():
    return {"dataDir": str(Path.home() / "Short Form Studio"), "exportDir": str(videos_folder() / "Short Form Studio")}


def synced(p):
    """True for folders a cloud service uploads (big videos would sync, and files can be locked while syncing)."""
    s = str(p).lower()
    return any(k in s for k in ("onedrive", "dropbox", "google drive", "googledrive", "icloud"))


def existing_projects(folder):
    e = Path(folder) / "edits"
    return sorted(p.name[: -len(".words.json")] for p in e.glob("*.words.json")) if e.is_dir() else []


def check_folder(p):
    """None if the studio can use this folder, else a reason."""
    try:
        p = Path(p)
        if not p.is_absolute():
            return "Pick a full folder path."
        if (p / "editor" / "server.py").exists() and p.resolve() != APP.resolve():
            return "That's another copy of the app. Pick an empty folder or a folder of your own."
        p.mkdir(parents=True, exist_ok=True)
        probe = p / ".sfs-write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return None
    except OSError as e:
        return f"Can't write there: {e.strerror or e}"


def move_data(old, new):
    """Move every video, edit and render from one projects folder to another. Returns how many items moved."""
    old, new = Path(old), Path(new)
    if old.resolve() == new.resolve():
        return 0
    n = 0
    for d in DATA_DIRS:
        src = old / d
        if not src.is_dir():
            continue
        (new / d).mkdir(parents=True, exist_ok=True)
        for item in list(src.iterdir()):
            if (d, item.name) in KEEP_IN_APP:
                continue
            dst = new / d / item.name
            if dst.exists():   # never overwrite: keep both
                stem, suf = dst.stem, dst.suffix
                k = 2
                while dst.exists():
                    dst = new / d / f"{stem} ({k}){suf}"
                    k += 1
            shutil.move(str(item), str(dst))
            n += 1
    return n


def save(new_settings):
    global _cache
    s = {**load(), **{k: v for k, v in new_settings.items() if v is not None}}
    tmp = FILE.with_name(FILE.name + ".tmp")
    tmp.write_text(json.dumps(s, indent=1), encoding="utf-8")
    os.replace(tmp, FILE)
    _cache = None
    ensure_dirs()
    for fn in _listeners:
        fn()
    return load()
