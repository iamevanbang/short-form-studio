"""A throwaway studio for tests: its own settings file, projects folder and exports folder in a temp directory,
plus one synthetic project ("fixture") made with FFmpeg, so tests never touch a real install's data.

Set the environment BEFORE importing any studio module:  env = fixture.make(); os.environ.update(env)."""
import json
import os
import subprocess
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parent.parent

# 3 phrases, 9 words, over 6 seconds (phrase ids 1..3, word indexes 0..8)
WORDS = [
    ("Imagine", 0.30, 0.70), ("the", 0.72, 0.85), ("greatest", 0.88, 1.40), ("singer.", 1.42, 1.90),
    ("Um,", 2.60, 2.90), ("perfect", 3.00, 3.50), ("pitch.", 3.52, 4.00),
    ("Zero", 4.70, 5.10), ("change.", 5.12, 5.60),
]
PHRASES = [[0, 1, 2, 3], [4, 5, 6], [7, 8]]
DURATION = 6.0


_ENV = None


def env():
    """The one throwaway studio for this test run (made on first use, deleted when the run ends)."""
    global _ENV
    if _ENV is None:
        import atexit, shutil
        _ENV = make()
        os.environ.update(_ENV)
        atexit.register(shutil.rmtree, _ENV["SFS_TEST_ROOT"], True)
    return _ENV


def add_project(name):
    """Another project on the same synthetic take (fresh edit)."""
    data = Path(env()["SFS_TEST_ROOT"]) / "data"
    src = json.loads((data / "edits" / "fixture.words.json").read_text(encoding="utf-8"))
    (data / "edits" / f"{name}.words.json").write_text(json.dumps(src), encoding="utf-8")
    (data / "edits" / f"{name}.edit.json").unlink(missing_ok=True)
    return name


def start_server(port):
    """Run editor/server.py against the throwaway studio. Returns the process; call stop_server(proc) after."""
    import subprocess, sys, time, urllib.request
    root = Path(env()["SFS_TEST_ROOT"])
    log = open(root / f"server-{port}.log", "w")
    proc = subprocess.Popen([sys.executable, str(APP / "editor" / "server.py")], cwd=APP,
                            env={**os.environ, "SFS_PORT": str(port)}, stdout=log, stderr=subprocess.STDOUT)
    proc.log = log
    for _ in range(80):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/projects", timeout=2)
            return proc
        except OSError:
            time.sleep(0.25)
    raise RuntimeError(f"test server did not start; see {root / f'server-{port}.log'}")


def stop_server(proc):
    proc.terminate()
    proc.wait(10)
    proc.log.close()


def make(root=None):
    root = Path(root or tempfile.mkdtemp(prefix="sfs-test-"))
    data, exports = root / "data", root / "exports"
    for d in ("takes", "edits", "cuts", "review", "final", "reference", "styles", "archive"):
        (data / d).mkdir(parents=True, exist_ok=True)
    exports.mkdir(parents=True, exist_ok=True)
    (root / "studio-settings.json").write_text(json.dumps({"dataDir": str(data), "exportDir": str(exports)}),
                                               encoding="utf-8")
    take = data / "takes" / "fixture.mp4"
    if not take.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y",
                        "-f", "lavfi", "-i", f"testsrc2=size=720x1280:rate=30:duration={DURATION}",
                        "-f", "lavfi", "-i", f"sine=frequency=220:duration={DURATION}",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(take)], check=True)
    words = [{"w": w, "start": s, "end": e} for w, s, e in WORDS]
    phrases = [{"id": n + 1, "text": " ".join(WORDS[i][0] for i in idx), "start": WORDS[idx[0]][1],
                "end": WORDS[idx[-1]][2], "words": idx} for n, idx in enumerate(PHRASES)]
    (data / "edits" / "fixture.words.json").write_text(json.dumps(
        {"video": str(take), "duration": DURATION, "language": "en", "words": words, "phrases": phrases}, indent=1),
        encoding="utf-8")
    return {"SFS_SETTINGS": str(root / "studio-settings.json"), "SFS_TEST_ROOT": str(root),
            "USERPROFILE": str(root / "home"), "HF_HUB_OFFLINE": "1"}
