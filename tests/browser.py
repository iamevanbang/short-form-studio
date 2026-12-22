"""Drives a hidden Edge or Chrome that's already on this PC, for the browser smoke test. It uses its own temporary profile
(never yours) and Python's standard library only."""
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path


def find():
    dirs = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData")]
    for d in filter(None, dirs):
        for p in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            if (Path(d) / p).is_file():
                return str(Path(d) / p)
    return next(filter(None, map(shutil.which, ("google-chrome", "chromium", "microsoft-edge"))), None)


class Browser:
    def __init__(self, url, *flags):
        self.dir = tempfile.mkdtemp(prefix="sfs-browser-")
        self.proc = subprocess.Popen([find(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.dir}", "--no-first-run", "--no-default-browser-check", "--mute-audio",
                                      "--disable-extensions", "--disable-sync", "--window-size=1400,900", *flags, "about:blank"],
                                     env={**os.environ, "USERPROFILE": os.environ.get("SFS_REAL_HOME") or os.environ.get("USERPROFILE", "")}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        port = Path(self.dir) / "DevToolsActivePort"
        for _ in range(120):
            if port.is_file() and port.read_text().strip():
                break
            time.sleep(0.25)
        self.port = int(port.read_text().split()[0])
        page = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json", timeout=10)) if t["type"] == "page")
        self.s = socket.create_connection(("127.0.0.1", self.port), timeout=300)
        path = page["webSocketDebuggerUrl"].split(str(self.port), 1)[1]
        self.s.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while not head.endswith(b"\r\n\r\n"):
            head += self.s.recv(1)
        self.n = 0
        self.call("Page.enable")
        self.go(url)

    def _read(self, n):
        out = bytearray()
        while len(out) < n:
            b = self.s.recv(min(65536, n - len(out)))
            if not b:
                raise ConnectionError("the browser closed")
            out += b
        return bytes(out)

    def _message(self):
        data = b""
        while True:
            a, b = self._read(2)
            n = b & 127
            n = struct.unpack(">H", self._read(2))[0] if n == 126 else struct.unpack(">Q", self._read(8))[0] if n == 127 else n
            data += self._read(n)
            if a & 128:
                return json.loads(data) if (a & 15) < 3 else {}

    def call(self, method, **params):
        self.n += 1
        raw, mask = json.dumps({"id": self.n, "method": method, "params": params}).encode(), os.urandom(4)
        size = bytes([128 | len(raw)]) if len(raw) < 126 else bytes([254]) + struct.pack(">H", len(raw)) if len(raw) < 65536 else bytes([255]) + struct.pack(">Q", len(raw))
        self.s.sendall(b"\x81" + size + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(raw)))
        while True:
            m = self._message()
            if m.get("method") == "Page.javascriptDialogOpening":      # a question from the page: say OK, and remember it
                self.asked = m["params"]["message"]
                self.n += 1
                raw2 = json.dumps({"id": self.n, "method": "Page.handleJavaScriptDialog", "params": {"accept": True}}).encode()
                self.s.sendall(b"\x81" + bytes([128 | len(raw2)]) + b"\0\0\0\0" + raw2)
                continue
            if m.get("id") == json.loads(raw)["id"]:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m["result"]

    def go(self, url):
        self.call("Page.navigate", url=url)
        for _ in range(120):
            time.sleep(0.25)
            if self.js("document.readyState === 'complete' && typeof loadProject === 'function'"):
                return

    def js(self, code):
        """Run it in the page (await works) and return the value of the last expression, or raise the page's error."""
        r = self.call("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True, replMode=True, userGesture=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"].get("exception", {}).get("description") or r["exceptionDetails"]["text"])
        return r["result"].get("value")

    def picture(self, file):
        Path(file).write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))

    def close(self):
        try:
            self.call("Browser.close")
        except (OSError, ConnectionError, RuntimeError):
            pass
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.s.close()
        shutil.rmtree(self.dir, ignore_errors=True)
