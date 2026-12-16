"""Real updates from start to finish, on throwaway copies of the app and a pretend GitHub on this PC: a ZIP install and
a git clone, good versions and bad ones. Your own copy and the internet are never used."""
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
SKIP = ("tests/", "docs/", "editor/welcome.mp4")   # not needed here, and big
OLD, GOOD, BROKEN, BAD_HERE, NEEDS = "1.0.0", "1.1.0", "1.2.0", "1.3.0", "1.4.0"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                          capture_output=True, text=True, check=True).stdout.strip()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class GitHub(BaseHTTPRequestHandler):
    latest = None   # the tag offered
    repo = None

    def log_message(self, *a):
        pass

    def do_GET(self):
        out, code = b"{}", 200
        if self.path == "/api/releases/latest":
            if self.latest:
                out = json.dumps({"tag_name": self.latest, "body": "## New\n- **Better** things\n- Fixes"}).encode()
            else:
                code = 404
        elif m := re.match(r"/api/git/trees/(v[\d.]+)\?", self.path):
            rows = [r.split(None, 3) for r in git(self.repo, "ls-tree", "-r", m[1]).splitlines()]
            out = json.dumps({"tree": [{"path": r[3], "sha": r[2], "type": r[1]} for r in rows]}).encode()
        elif m := re.match(r"/zip/(v[\d.]+)$", self.path):
            out = subprocess.run(["git", "-C", str(self.repo), "archive", "--format=zip", "--prefix=app/", m[1]],
                                 capture_output=True, check=True).stdout
        else:
            code = 404
        self.send_response(code)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


class UpdateFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="sfs-test-upd-"))
        repo = cls.repo = cls.root / "origin"
        files = subprocess.run(["git", "-C", str(SRC), "ls-files", "-co", "--exclude-standard"], capture_output=True,
                               text=True, check=True).stdout.splitlines()
        for f in files:
            if not f.startswith(SKIP + ("plans/", "launch/", "tools/")) and (SRC / f).is_file():
                (repo / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(SRC / f, repo / f)
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
        server, req = repo / "editor" / "server.py", repo / "requirements.txt"
        code, reqs = server.read_text(encoding="utf-8"), req.read_text(encoding="utf-8")

        def release(v, server_code=code, req_text=reqs):
            (repo / "VERSION").write_text(v + "\n", encoding="utf-8")
            server.write_text(server_code, encoding="utf-8")
            req.write_text(req_text, encoding="utf-8")
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "-m", v)
            git(repo, "tag", "v" + v)
        release(OLD)
        (repo / "scripts" / "brand_new.py").write_text("x = 1\n", encoding="utf-8")
        (repo / "README.md").write_text("new readme\n", encoding="utf-8")
        release(GOOD)
        release(BROKEN, "raise RuntimeError('this version is broken')\n" + code)
        # runs in the trial folder, fails once it's in place
        release(BAD_HERE, code.replace("\nimport json\n", "\nimport json\nif 'sfs-update-' not in __file__:\n"
                                       "    raise RuntimeError('only breaks here')\n", 1))
        release(NEEDS, req_text=reqs + "sfs-no-such-package>=1\n")
        GitHub.repo = repo
        cls.hub = ThreadingHTTPServer(("127.0.0.1", 0), GitHub)
        threading.Thread(target=cls.hub.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.hub.shutdown()
        cls.hub.server_close()
        for _ in range(10):
            for f in cls.root.rglob("*"):   # git makes its files read-only, which stops Windows from deleting them
                try:
                    f.chmod(0o700)
                except OSError:
                    pass
            shutil.rmtree(cls.root, ignore_errors=True)
            if not cls.root.exists():
                break
            time.sleep(0.5)

    # ---- one throwaway install ----
    def install(self, kind):
        home = Path(tempfile.mkdtemp(dir=self.root))
        app = home / "app with space"
        if kind == "git":
            subprocess.run(["git", "clone", "-q", str(self.repo), str(app)], check=True)
            git(app, "reset", "-q", "--hard", "v" + OLD)
        else:
            data = subprocess.run(["git", "-C", str(self.repo), "archive", "--format=zip", "v" + OLD],
                                  capture_output=True, check=True).stdout
            zipfile.ZipFile(io.BytesIO(data)).extractall(app)
        (home / "data" / "edits").mkdir(parents=True)
        (home / "data" / "edits" / "mine.txt").write_text("my edit")
        (app / "takes").mkdir()
        (app / "takes" / "video.mp4").write_text("my video")       # an older install with videos in the app folder
        (home / "settings.json").write_text(json.dumps({"dataDir": str(home / "data"), "exportDir": str(home / "out")}))
        self.app, self.home, self.port = app, home, free_port()
        self.env = {**os.environ, "SFS_SETTINGS": str(home / "settings.json"), "SFS_PORT": str(self.port),
                    "SFS_UPDATE_TEST": f"http://127.0.0.1:{self.hub.server_port}", "SFS_UPDATE_TEST_GIT": str(self.repo)}
        self.addCleanup(self.stop)
        log = open(home / "first.log", "w")
        p = subprocess.Popen([sys.executable, str(app / "editor" / "server.py")], cwd=app, env=self.env, stdout=log,
                             stderr=subprocess.STDOUT)
        self.addCleanup(lambda: (p.poll() is None and p.kill(), p.wait(10), log.close()))
        self.wait_for(OLD)

    def call(self, path, post=False):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=b"" if post else None)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return json.loads(e.read())

    def wait_for(self, version, not_pid=None, seconds=120):
        end, h = time.time() + seconds, None
        while time.time() < end:
            try:
                h = self.call("/api/health")
                if h.get("version") == version and h.get("pid") != not_pid:
                    return h["pid"]
            except OSError:
                pass
            time.sleep(0.3)
        self.fail(f"version {version} never answered (last: {h})")

    def wait_state(self, want):
        f = self.app / ".sfs-backup" / "state.json"
        for _ in range(200):
            try:
                st = json.loads(f.read_text(encoding="utf-8"))
                if st["state"] == want:
                    return st
            except (OSError, ValueError):
                pass
            time.sleep(0.3)
        self.fail(f"the update never reached '{want}'")

    def stop(self):
        try:
            os.kill(self.call("/api/health")["pid"], 9)
        except (OSError, KeyError, ValueError):
            pass

    def yours_is_untouched(self):
        self.assertEqual((self.app / "takes" / "video.mp4").read_text(), "my video")
        self.assertEqual((self.home / "data" / "edits" / "mine.txt").read_text(), "my edit")

    def on_disk(self):
        return (self.app / "VERSION").read_text().strip()

    # ---- the same story for both kinds of install ----
    def good_update_and_back(self, kind):
        GitHub.latest = None
        self.install(kind)
        self.assertFalse(self.call("/api/update?force=1")["available"])      # nothing released: nothing offered
        GitHub.latest = "v" + GOOD
        c = self.call("/api/update?force=1")
        self.assertTrue(c["available"] and c["canUpdate"], c)
        self.assertEqual(c["news"], ["New", "Better things", "Fixes"])
        pid = self.wait_for(OLD)
        r = self.call("/api/update", post=True)
        self.assertTrue(r.get("updated"), r)
        pid = self.wait_for(GOOD, pid)
        self.wait_state("ok")
        self.assertTrue((self.app / "scripts" / "brand_new.py").exists())
        self.yours_is_untouched()
        c = self.call("/api/update?force=1")
        self.assertFalse(c["available"])
        self.assertEqual(c["back"], OLD)
        # and back by choice
        r = self.call("/api/rollback", post=True)
        self.assertTrue(r.get("updated"), r)
        self.wait_for(OLD, pid)
        self.assertEqual(self.on_disk(), OLD)
        self.assertFalse((self.app / "scripts" / "brand_new.py").exists())
        self.assertNotIn("new readme", (self.app / "README.md").read_text(encoding="utf-8"))
        self.yours_is_untouched()
        c = self.call("/api/update?force=1")
        self.assertTrue(c["available"])
        self.assertEqual((c["skip"], c["back"]), (GOOD, None))

    def bad_versions(self, kind):
        self.install(kind)
        pid = self.wait_for(OLD)
        for bad, says in ((BROKEN, "this version is broken"), (NEEDS, "sfs-no-such-package")):
            GitHub.latest = "v" + bad
            r = self.call("/api/update", post=True)
            self.assertFalse(r["ok"])
            self.assertIn(says, r["message"])
            self.assertEqual(self.on_disk(), OLD)          # refused before anything changed
            self.assertEqual(self.wait_for(OLD), pid)      # and the studio never stopped
        GitHub.latest = "v" + BAD_HERE
        self.assertTrue(self.call("/api/update", post=True).get("updated"))
        self.wait_for(OLD, pid)                            # it fails in place: the old one comes back by itself
        st = self.wait_state("back")
        self.assertIn("only breaks here", st["reason"])
        self.assertEqual(self.on_disk(), OLD)
        self.assertEqual(self.call("/api/update?force=1")["skip"], BAD_HERE)
        self.yours_is_untouched()

    def test_zip_good(self):
        self.good_update_and_back("zip")

    def test_git_good(self):
        self.good_update_and_back("git")

    def test_zip_bad(self):
        self.bad_versions("zip")

    def test_git_bad(self):
        self.bad_versions("git")

    def test_zip_keeps_your_changes(self):
        self.install("zip")
        GitHub.latest = "v" + GOOD
        (self.app / "README.md").write_text("my own readme", encoding="utf-8")
        self.assertEqual(self.call("/api/update?force=1")["edited"], ["README.md"])
        self.assertTrue(self.call("/api/update", post=True).get("updated"))
        self.wait_state("ok")
        kept = self.app / ".sfs-backup" / "your-changes" / OLD
        self.assertEqual((kept / "README.md").read_text(encoding="utf-8"), "my own readme")
        self.assertEqual([f for f in kept.rglob("*") if f.is_file()], [kept / "README.md"])

    def test_git_with_changes_waits(self):
        self.install("git")
        GitHub.latest = "v" + GOOD
        (self.app / "README.md").write_text("my own readme", encoding="utf-8")
        self.assertFalse(self.call("/api/update?force=1")["canUpdate"])
        self.assertFalse(self.call("/api/update", post=True)["ok"])
        self.assertEqual((self.app / "README.md").read_text(encoding="utf-8"), "my own readme")

    def test_interrupted_halfway(self):
        """The PC went off while files were being swapped: the helper the launcher runs puts the old version back."""
        self.install("zip")
        self.stop()
        back = self.app / ".sfs-backup"
        (back / "files" / "editor").mkdir(parents=True)
        shutil.copyfile(self.app / "editor" / "server.py", back / "files" / "editor" / "server.py")
        shutil.copyfile(self.app / "scripts" / "updater.py", back / "guard.py")
        (self.app / "editor" / "server.py").write_text("half of a new version")
        (back / "state.json").write_text(json.dumps({"state": "applying", "kind": "zip", "from": OLD, "to": GOOD,
                                                     "files": {"editor/server.py": "x", "VERSION": "y"}, "added": []}))
        subprocess.run([sys.executable, str(back / "guard.py"), "--guard", str(self.app), str(self.port)], env=self.env,
                       timeout=120, check=True)
        self.wait_for(OLD)
        self.wait_state("back")


if __name__ == "__main__":
    unittest.main()
