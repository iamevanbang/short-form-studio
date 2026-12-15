"""Updates (scripts/updater.py) and the server's local-only guard. No network: GitHub is never called here."""
import json
import subprocess
import sys
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixture  # noqa: E402

ENV = fixture.env()
sys.path.insert(0, str(fixture.APP / "scripts"))
import updater  # noqa: E402

PORT = 8793


class BlobHash(unittest.TestCase):
    def test_matches_git(self):
        root = Path(ENV["SFS_TEST_ROOT"])
        text, binary = root / "t.txt", root / "b.bin"
        text.write_bytes(b"line one\nline two\n")
        binary.write_bytes(b"\x00\x01\r\n\x02")
        for f in (text, binary):
            want = subprocess.run(["git", "hash-object", "--no-filters", str(f)], capture_output=True, text=True).stdout.strip()
            self.assertEqual(updater.blob_sha(f), want)
        # a Windows (CRLF) copy of the text file still counts as the same file
        text.write_bytes(b"line one\r\nline two\r\n")
        self.assertEqual(updater.blob_sha(text), subprocess.run(
            ["git", "hash-object", "--stdin"], input=b"line one\nline two\n", capture_output=True).stdout.decode().strip())


class LocalOnly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = fixture.start_server(PORT)

    @classmethod
    def tearDownClass(cls):
        fixture.stop_server(cls.proc)

    def post(self, path, headers):
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=b"{}", method="POST", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status
        except urllib.error.HTTPError as e:
            e.close()
            return e.code

    def test_other_sites_are_refused(self):
        self.assertEqual(self.post("/api/snapshot?name=fixture", {"Origin": "https://example.com"}), 403)
        self.assertEqual(self.post("/api/snapshot?name=fixture", {"Host": "evil.example:8793"}), 403)

    def test_the_studio_and_local_tools_are_allowed(self):
        self.assertEqual(self.post("/api/snapshot?name=fixture", {"Origin": f"http://127.0.0.1:{PORT}"}), 200)
        self.assertEqual(self.post("/api/snapshot?name=fixture", {}), 200)   # curl / Python on this PC


if __name__ == "__main__":
    unittest.main()
