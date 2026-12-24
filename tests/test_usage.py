"""The plan usage dial: reading what Claude Code and Codex say, and showing it in the real page (with stand-in tools, so
no test ever asks a real one). The page part is skipped when neither Edge nor Chrome is installed."""
import datetime
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import browser
import fixture

ENV = fixture.env()
sys.path.insert(0, str(fixture.APP / "scripts"))
import usage  # noqa: E402

CLAUDE = ("You are currently using your subscription to power your Claude Code usage\n\nCurrent session: {a}% used · 1h 6m of 5h · resets Dec 24, 7:50am (America/Los_Angeles)\n"
          "Current week (all models): {b}% used · day 7 of 7 · resets Dec 24, 4am (America/Los_Angeles)\n\nWhat's contributing to your usage?\n  69%  Start fresh when you switch tasks\n")
CODEX = {"id": 2, "result": {"rateLimits": {"primary": {"usedPercent": 1, "windowDurationMins": 300, "resetsAt": 1798130201},
                                            "secondary": {"usedPercent": 12, "windowDurationMins": 10080, "resetsAt": 1798524952}, "planType": "plus"}}}
NOW = datetime.datetime(2026, 12, 24, 3, 0)


class Reading(unittest.TestCase):
    def test_claude(self):
        five, week = usage.parse_claude(CLAUDE.format(a=7, b=51), NOW)
        self.assertEqual((five["id"], five["used"], week["id"], week["used"]), ("5h", 7, "week", 51))
        self.assertEqual(datetime.datetime.fromtimestamp(five["resets"]), datetime.datetime(2026, 12, 24, 7, 50))
        self.assertEqual(datetime.datetime.fromtimestamp(week["resets"]), datetime.datetime(2026, 12, 24, 4, 0))

    def test_claude_limit_for_one_model(self):
        w = usage.parse_claude("Current session: 0% used\nCurrent week (all models): 3% used · resets Jan 2, 12pm\nCurrent week (Sonnet only): 95% used", NOW)
        self.assertEqual([(x["id"], x["used"]) for x in w], [("5h", 0), ("week", 3), ("model", 95)])
        self.assertEqual(datetime.datetime.fromtimestamp(w[1]["resets"]), datetime.datetime(2027, 1, 2, 12, 0))
        self.assertIsNone(w[0]["resets"])

    def test_claude_changed_its_wording(self):
        for text in ("You are using your subscription. Session: seven percent", "Current session: 7 of 100 credits"):
            with self.assertRaises(usage.Unreadable):
                usage.parse_claude(text)

    def test_claude_without_a_plan(self):
        for text in ("Not logged in · Please run /login", "Total cost: $0.00", ""):
            with self.assertRaises(usage.NoPlan):
                usage.parse_claude(text)

    def test_reset_times(self):
        for said, want in (("7:50am", (24, 7, 50)), ("2am", (25, 2, 0)), ("12am", (25, 0, 0)), ("Dec 28 at 5pm", (28, 17, 0))):
            self.assertEqual(datetime.datetime.fromtimestamp(usage._when(said, NOW)), datetime.datetime(2026, 12, *want))
        for said in ("in 3 hours", "Feb 30, 4am", "", "99pm"):
            self.assertIsNone(usage._when(said, NOW))

    def test_codex(self):
        self.assertEqual([(w["id"], w["used"], w["resets"]) for w in usage.parse_codex(CODEX)], [("5h", 1, 1798130201), ("week", 12, 1798524952)])
        only = usage.parse_codex({"result": {"rateLimits": {"primary": {"usedPercent": 40, "windowDurationMins": 43200}, "secondary": None}}})
        self.assertEqual((only[0]["id"], only[0]["label"]), ("other", "30-day limit"))

    def test_codex_without_a_plan(self):
        for m in ({"error": {"message": "chatgpt authentication required to read rate limits"}}, {"result": {"rateLimits": {"primary": None, "secondary": None}}}):
            with self.assertRaises(usage.NoPlan):
                usage.parse_codex(m)
        with self.assertRaises(usage.Unreadable):
            usage.parse_codex({"error": {"message": "failed to fetch"}})


class Asking(unittest.TestCase):
    def setUp(self):
        usage._cache.clear(); usage._costly.clear()
        for name, value in (("find", lambda k: k), ("signed_in", lambda k: True)):
            p = mock.patch.object(usage.assistants, name, value); p.start(); self.addCleanup(p.stop)

    def test_answers_are_reused_for_a_moment(self):
        with mock.patch.object(usage, "_claude", return_value=[]) as ask:
            usage.read("claude"); usage.read("claude"); usage.read("claude", force=True)
            self.assertEqual(ask.call_count, 1)
            usage._cache["claude"]["checked"] -= 10
            usage.read("claude"); self.assertEqual(ask.call_count, 1)
            usage.read("claude", force=True); self.assertEqual(ask.call_count, 2)

    def test_a_version_that_would_cost_usage_is_never_asked_twice(self):
        proc = mock.Mock(); proc.communicate.return_value = (json.dumps({"num_turns": 1, "total_cost_usd": 0.02, "result": CLAUDE.format(a=1, b=1)}).encode(), None)
        with mock.patch.object(usage.subprocess, "Popen", return_value=proc) as run:
            self.assertEqual(usage.read("claude")["state"], "error")
            usage._cache.clear()
            self.assertEqual(usage.read("claude")["state"], "error")
            self.assertEqual(run.call_count, 1)

    def test_anything_unexpected_is_unavailable_not_a_number(self):
        for out in (b"", b"error: unknown option", b"[]", b"null"):
            usage._cache.clear()
            proc = mock.Mock(); proc.communicate.return_value = (out, None)
            with mock.patch.object(usage.subprocess, "Popen", return_value=proc):
                r = usage.read("claude")
            self.assertEqual((r["state"], r["windows"]), ("error", []))

    def test_paste_and_not_signed_in_show_nothing(self):
        self.assertEqual(usage.read("paste")["state"], "none")
        with mock.patch.object(usage.assistants, "signed_in", lambda k: False), mock.patch.object(usage.assistants, "check_sign_in", lambda k: (False, "")):
            self.assertEqual(usage.read("codex")["state"], "none")


FAKE = r'''
import json, os, sys
from pathlib import Path
here = Path(__file__).parent
kind, args = sys.argv[1], sys.argv[2:]
say = json.loads((here / "say.json").read_text("utf-8"))
with open(here / "asked.txt", "a") as f: f.write(kind + " " + " ".join(args[:2]) + "\n")
if "status" in args: print(json.dumps({"loggedIn": True}) if kind == "claude" else "Logged in"); sys.exit(0)
if kind == "claude":
    if "/usage" in args: sys.stdout.buffer.write(json.dumps({"num_turns": 0, "total_cost_usd": 0, "result": say["claude"]}, ensure_ascii=False).encode()); sys.exit(0)
    sys.stdin.read(); print("I can't do that one."); sys.exit(0)
for line in sys.stdin:
    m = json.loads(line)
    if m.get("id"): print(json.dumps({"id": 1, "result": {}} if m["id"] == 1 else say["codex"]), flush=True)
'''


@unittest.skipUnless(browser.find() and os.name == "nt", "needs Edge or Chrome on Windows")
class Page(unittest.TestCase):
    PORT = 8787

    def setUp(self):
        root, home = Path(ENV["SFS_TEST_ROOT"]), Path(ENV["USERPROFILE"])
        self.bin = root / "fake-ai"; self.bin.mkdir(exist_ok=True)
        (self.bin / "fake.py").write_text(FAKE, encoding="utf-8"); (self.bin / "asked.txt").write_text("")
        for k in ("claude", "codex"):
            (self.bin / f"{k}.cmd").write_text(f'@"{sys.executable}" "%~dp0fake.py" {k} %*\n')
        for f in (home / ".claude" / ".credentials.json", home / ".codex" / "auth.json"):
            f.parent.mkdir(parents=True, exist_ok=True); f.write_text("{}"); self.addCleanup(f.unlink)
        p = mock.patch.dict(os.environ, {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}); p.start(); self.addCleanup(p.stop)
        self.say(7, 51)
        self.server = fixture.start_server(self.PORT); self.addCleanup(fixture.stop_server, self.server)
        self.b = browser.Browser(f"http://127.0.0.1:{self.PORT}/"); self.addCleanup(self.b.close)
        self.b.js("localStorage.tourOff = '1'; localStorage.welcomeSeen = '1'"); self.open()

    def say(self, a, b, claude=None):
        (self.bin / "say.json").write_text(json.dumps({"claude": CLAUDE.format(a=a, b=b) if claude is None else claude, "codex": CODEX}), encoding="utf-8")

    def open(self):
        self.b.go(f"http://127.0.0.1:{self.PORT}/")
        self.b.js("""window.ERR = []; addEventListener('error', e => ERR.push(e.message)); document.querySelectorAll('.modal.show').forEach(m => m.classList.remove('show'));
            window.until = async f => { for (let i = 0; i < 400; i++) { if (await f()) return true; await new Promise(r => setTimeout(r, 50)); } throw new Error('waited too long for ' + f); }; await until(() => USE); 0""")

    def refresh(self):
        self.b.js("await new Promise(r => setTimeout(r, 5200)); await useCheck(true); 0")

    def text(self, sel):
        return self.b.js(f"$('{sel}').innerText")

    def test_dial(self):
        self.assertEqual(self.text("#useBtn").strip(), "5h 7%")
        self.b.js("$('#useBtn').click(); 0")
        box = self.text("#useBox")
        for part in ("Claude plan usage", "5-hour limit", "7% used", "Weekly limit", "51% used", "Resets", "Checked"):
            self.assertIn(part, box)
        self.assertEqual(self.b.js("[$('#labUse').textContent, $('#useBox').getBoundingClientRect().right <= innerWidth]"), ["", True])
        if os.environ.get("SFS_SMOKE_OUT"):
            self.b.picture(Path(os.environ["SFS_SMOKE_OUT"]) / "usage.png")

        self.say(80, 51); self.refresh()          # amber, then the week runs out first, in red, with the Render Lab note
        self.assertTrue(self.b.js("!!$('#useBtn .arc.warn')"))
        self.say(20, 93); self.refresh()
        self.assertEqual(self.text("#useBtn").strip(), "Week 93%")
        self.assertTrue(self.b.js("!!$('#useBtn .arc.high')"))
        self.assertIn("weekly limit is 93% used", self.b.js("$('#labUse').textContent"))
        self.assertFalse(self.b.js("$('#labGo').disabled"))

        self.say(0, 0, "Your subscription usage is fine"); self.refresh()          # wording nobody knows
        self.assertEqual(self.text("#useBtn").strip(), "Usage unavailable")
        self.assertEqual(self.b.js("$('#labUse').textContent"), "")
        self.say(0, 0, "Not logged in"); self.refresh()
        self.assertTrue(self.b.js("$('#useWrap').hidden"))
        self.assertEqual(self.b.js("ERR"), [])

    def test_when_it_asks(self):
        asked = lambda: (self.bin / "asked.txt").read_text().count("claude -p /usage")
        self.assertEqual(asked(), 1)
        self.say(33, 51)                           # after an AI request (a stand-in answer)
        self.b.js("await new Promise(r => setTimeout(r, 5200)); $('#labOpen').click(); await until(() => labType !== undefined && document.querySelector('#labTypes input')); $('#labAsk').value = 'x'; $('#labGo').click(); await until(() => LB.busy); 0")
        self.b.js("await until(() => !LB.busy && !useBusy && USE.windows[0].used === 33); 0")
        self.assertEqual(asked(), 2)
        self.b.js("AI = { ...AI, active: 'paste' }; applyAiMode(); 0")
        self.assertTrue(self.b.js("$('#useWrap').hidden"))
        # Codex, picked in Settings
        self.b.js("window.pick = async k => { const s = (await api('/api/settings')).data; return api('/api/settings', { method: 'POST', body: JSON.stringify({ dataDir: s.dataDir, exportDir: s.exportDir, aiAssistant: k }) }); }; 0")
        self.b.js("await pick('codex'); USE = null; await loadAi(); await until(() => USE); 0")
        self.assertEqual(self.text("#useBtn").strip(), "5h 1%")
        self.b.js("await pick('auto'); 0")

    def test_every_30_minutes(self):
        self.b.js("window.N = 0; useCheck = () => { N++; useAt = Date.now(); }; useAt = Date.now() - 29 * 60000; useTick(); 0")
        self.assertEqual(self.b.js("N"), 0)
        self.b.js("useAt = Date.now() - 30 * 60000; useTick(); useTick(); 0")
        self.assertEqual(self.b.js("N"), 1)


if __name__ == "__main__":
    unittest.main()
