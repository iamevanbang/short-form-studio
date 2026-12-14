"""Editing operations and plans (scripts/operations.py, /api/plan, /api/ai-undo, /api/ai-request)."""
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixture  # noqa: E402

ENV = fixture.env()
sys.path.insert(0, str(fixture.APP / "scripts"))
import cut  # noqa: E402
import operations  # noqa: E402

PORT = 8797
BASE = f"http://127.0.0.1:{PORT}"
FX, SND, STY = ["glitch", "vhs"], ["pop", "swish"], ["ref-01"]


def call(path, body=None, method=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else
                                        (b"" if method == "POST" else None))
    req = urllib.request.Request(BASE + path, data=data, method=method or ("POST" if data is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def plan(version, *ops, description="test"):
    return {"schema_version": "1.0", "base_version": version, "description": description, "operations": list(ops)}


class Operations(unittest.TestCase):
    """The rules themselves, without the server."""

    def setUp(self):
        fixture.add_project("ops")
        self.words, self.edit = cut.load("ops")

    def run_plan(self, *ops):
        return operations.run_plan(plan(self.edit["version"], *ops), self.words, self.edit, FX, SND, STY)

    def test_remove_and_restore_words(self):
        new, summary, errors = self.run_plan({"op": "remove_words", "words": [5, 4]})
        self.assertEqual(errors, [])
        self.assertEqual(sorted(new["cutWords"]), [4, 5])
        self.assertIn("perfect", summary[0])
        self.assertEqual(self.edit["cutWords"], [])  # the original is never changed
        new2, _, _ = operations.run_plan(plan(1, {"op": "restore_words", "words": [4]}), self.words, new, FX, SND, STY)
        self.assertEqual(new2["cutWords"], [5])

    def test_quoted_numbers_are_accepted(self):
        """AIs often write ids as strings ("3", "#3") or 3.0: same number."""
        ph = self.words["phrases"][1]["id"]
        new, _, errors = self.run_plan({"op": "remove_words", "words": ["4", 5.0]},
                                       {"op": "set_zoom", "phrase": f"#{ph}", "zoom": "1.15"})
        self.assertEqual(errors, [])
        self.assertEqual(sorted(new["cutWords"]), [4, 5])
        _, _, errors = self.run_plan({"op": "remove_words", "words": ["four"]})
        self.assertTrue(errors)

    def test_filler_cleanup_records_auto_cuts(self):
        new, summary, errors = self.run_plan({"op": "remove_filler_words"})
        self.assertEqual(errors, [])
        self.assertIn(4, new["cutWords"])
        self.assertTrue(any(a["kind"] == "filler" for a in new["autoCuts"]))

    def test_graphics_and_effects(self):
        new, summary, errors = self.run_plan(
            {"op": "add_hook_title", "lines": [{"text": "GREATEST", "word": 0}, {"text": "SINGER", "word": 3}], "until": 3},
            {"op": "add_stat_overlay", "text": "ZERO", "word": 7},
            {"op": "add_list_overlay", "heading": "Two things:", "word": 4, "items": [{"text": "1. Pitch", "word": 6}]},
            {"op": "set_overlay_timing", "overlay": 1, "word": 8},
            {"op": "set_overlay_sound", "overlay": 0, "sound": "swish"},
            {"op": "apply_visual_effect", "effect": "glitch", "word": 7, "amount": 0.5},
            {"op": "apply_style", "style": "ref-01"},
            {"op": "set_zoom", "phrase": 2, "zoom": 1.2},
            {"op": "emphasize_word", "word": 2},
            {"op": "set_captions", "on": False})
        self.assertEqual(errors, [])
        self.assertEqual([g["type"] for g in new["graphics"]], ["hook", "stat", "list"])
        self.assertEqual(new["graphics"][0]["lines"][0]["size"], "xl")
        self.assertEqual(new["graphics"][1]["word"], 8)
        self.assertEqual(new["graphics"][0]["sound"], "swish")
        self.assertEqual(new["effects"], [{"fx": "glitch", "word": 7, "amount": 0.5}])
        self.assertEqual((new["style"], new["zoom"], new["emph"], new["captions"]), ("ref-01", {"2": 1.2}, [2], False))
        self.assertEqual(len(summary), 10)

    def test_rejects_invented_ids_and_bad_fields(self):
        bad = [
            {"op": "remove_words", "words": [99]},
            {"op": "remove_phrase", "phrase": 7},
            {"op": "apply_visual_effect", "effect": "laser_eyes", "word": 1},
            {"op": "set_overlay_sound", "overlay": 0, "sound": "explosion"},
            {"op": "apply_style", "style": "nope"},
            {"op": "set_zoom", "phrase": 1, "zoom": 5},
            {"op": "add_stat_overlay", "text": "X", "word": 1, "color": "red"},
            {"op": "delete_everything"},
            {"op": "fix_caption_word", "word": 1, "text": "two words"},
            {"op": "add_hook_title", "lines": [{"text": "A", "word": 5}], "until": 2},
            "not an object",
        ]
        for op in bad:
            new, _, errors = self.run_plan(op)
            self.assertIsNone(new, op)
            self.assertEqual(len(errors), 1, (op, errors))

    def test_all_or_nothing(self):
        new, summary, errors = self.run_plan({"op": "remove_words", "words": [1]}, {"op": "remove_words", "words": [50]})
        self.assertIsNone(new)
        self.assertIn("Operation 2", errors[0])

    def test_malformed_plans(self):
        for p in (None, [], {}, {"operations": []}, {"operations": "x"}, {"operations": [{}], "extra": 1},
                  {"schema_version": "9", "operations": [{"op": "set_captions", "on": True}]}):
            new, _, errors = operations.run_plan(p, self.words, self.edit, FX, SND, STY)
            self.assertIsNone(new, p)
            self.assertTrue(errors, p)

    def test_notes(self):
        self.edit["notes"] = [{"id": 1, "text": "cut the um", "status": "open", "phrases": [2]}]
        new, _, errors = self.run_plan({"op": "remove_words", "words": [4]},
                                       {"op": "resolve_note", "note": 1, "status": "done", "reply": "Cut it."})
        self.assertEqual(errors, [])
        self.assertEqual((new["notes"][0]["status"], new["notes"][0]["reply"]), ("done", "Cut it."))
        self.assertEqual(self.run_plan({"op": "resolve_note", "note": 9, "status": "done", "reply": "x"})[2][0][:11],
                         "Operation 1")

    def test_schema_lists_every_operation(self):
        s = operations.schema()
        self.assertEqual(set(s["operations"]), set(operations.OPS))
        self.assertTrue(all(o["description"] for o in s["operations"].values()))


class PlanServer(unittest.TestCase):
    """The same plans through the running studio: versions, conflicts, history, undo, limits."""

    @classmethod
    def setUpClass(cls):
        fixture.add_project("srv")
        cls.proc = fixture.start_server(PORT)

    @classmethod
    def tearDownClass(cls):
        fixture.stop_server(cls.proc)

    def version(self):
        return call("/api/status?name=srv")[1]["version"]

    def test_1_dry_run_changes_nothing(self):
        v = self.version()
        code, r = call("/api/plan?name=srv&dry=1", plan(v, {"op": "remove_words", "words": [4]}))
        self.assertEqual((code, r["ok"], r["dry"]), (200, True, True))
        self.assertEqual(self.version(), v)

    def test_2_apply_snapshot_and_activity(self):
        v = self.version()
        code, r = call("/api/plan?name=srv&source=assistant", plan(v, {"op": "remove_words", "words": [4]}, description="Cut um"))
        self.assertEqual((code, r["version"]), (200, v + 1))
        _, p = call("/api/project?name=srv")
        self.assertIn(4, p["edit"]["cutWords"])
        _, hist = call("/api/history?name=srv")
        self.assertTrue(any(h["label"].startswith("Before AI: Cut um") for h in hist))
        _, act = call("/api/ai-activity?name=srv")
        self.assertEqual((act[-1]["source"], act[-1]["undone"]), ("assistant", False))

    def test_3_stale_plan_is_a_conflict(self):
        v = self.version()
        code, r = call("/api/plan?name=srv", plan(v - 1, {"op": "remove_words", "words": [1]}))
        self.assertEqual((code, r.get("conflict")), (409, True))
        self.assertEqual(self.version(), v)

    def test_4_undo(self):
        v = self.version()
        call("/api/plan?name=srv", plan(v, {"op": "add_stat_overlay", "text": "ZERO", "word": 7}))
        code, r = call("/api/ai-undo?name=srv", method="POST")
        self.assertEqual(code, 200)
        _, p = call("/api/project?name=srv")
        self.assertEqual(p["edit"]["graphics"], [])
        self.assertEqual(p["edit"]["version"], v + 2)

    def test_5_undo_after_a_person_edit_needs_force(self):
        v = self.version()
        call("/api/plan?name=srv", plan(v, {"op": "emphasize_word", "word": 2}))
        _, p = call("/api/project?name=srv")
        call("/api/edit?name=srv", {**p["edit"], "cropX": 0.3})  # the person edits afterwards
        self.assertEqual(call("/api/ai-undo?name=srv", method="POST")[0], 409)
        self.assertEqual(call("/api/ai-undo?name=srv&force=1", method="POST")[0], 200)

    def test_6_concurrent_plans_only_one_wins(self):
        v = self.version()
        results = []
        def go(w):
            results.append(call("/api/plan?name=srv", plan(v, {"op": "remove_words", "words": [w]}))[0])
        ts = [threading.Thread(target=go, args=(w,)) for w in (0, 1, 2, 3)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(results), [200, 409, 409, 409])
        self.assertEqual(self.version(), v + 1)

    def test_7_limits_and_garbage(self):
        self.assertEqual(call("/api/plan?name=srv", raw=b"{not json")[0], 400)
        try:  # too big: refused before it's read (the server may close the connection mid-upload)
            code = call("/api/plan?name=srv", raw=b" " * (600 * 1024))[0]
        except ConnectionError:
            code = 400
        self.assertEqual(code, 400)
        self.assertEqual(call("/api/plan?name=..%2F..%2Fwindows", plan(1, {"op": "set_captions", "on": True}))[0], 404)

    def test_8_copied_request(self):
        code, r = call("/api/ai-request?name=srv&text=Add%20a%20hook")
        self.assertEqual(code, 200)
        t = r["text"]
        self.assertIn("[4]", t)
        self.assertIn("glitch", t)
        self.assertIn("remove_filler_words", t)
        self.assertTrue(t.rstrip().endswith("Add a hook"))
        self.assertNotIn(".mp4", t)  # the video file's location isn't in it

    def test_9_schema_route(self):
        code, s = call("/api/plan-schema")
        self.assertEqual(code, 200)
        self.assertIn("add_hook_title", s["operations"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
