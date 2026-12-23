"""The AI assistant setting: which tool is used, and that nothing runs when none is connected.
Run: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import assistants  # noqa: E402


class Status(unittest.TestCase):
    def found(self, claude, codex, signed=("claude", "codex")):
        f = mock.patch.object(assistants, "find", lambda k: {"claude": claude, "codex": codex}[k])
        s = mock.patch.object(assistants, "signed_in", lambda k: k in signed)
        class Both:
            def __enter__(self):
                f.__enter__(); s.__enter__()
            def __exit__(self, *a):
                s.__exit__(*a); f.__exit__(*a)
        return Both()

    def test_auto_prefers_a_signed_in_tool(self):
        with self.found("c.exe", "x.cmd", signed=("codex",)):
            self.assertEqual(assistants.status("auto")["active"], "codex")
        with self.found("c.exe", None, signed=()):
            self.assertEqual(assistants.status("auto")["active"], "claude")

    def test_auto_prefers_claude_then_codex_then_paste(self):
        with self.found("c.exe", "x.cmd"):
            self.assertEqual(assistants.status("auto")["active"], "claude")
        with self.found(None, "x.cmd"):
            self.assertEqual(assistants.status("auto")["active"], "codex")
        with self.found(None, None):
            s = assistants.status("auto")
            self.assertEqual((s["active"], s["ready"]), ("paste", True))

    def test_explicit_choice_not_installed_is_not_ready(self):
        with self.found(None, "x.cmd"):
            s = assistants.status("claude")
            self.assertEqual((s["active"], s["ready"]), ("claude", False))

    def test_unknown_choice_means_auto(self):
        with self.found(None, None):
            self.assertEqual(assistants.status("gemini")["choice"], "auto")

    def test_missing_tool_raises_plain_message(self):
        with self.found(None, None):
            with self.assertRaisesRegex(RuntimeError, "isn't installed"):
                assistants.ask("p", "codex", "hi")

    def test_commands_give_the_ai_no_write_or_shell_access(self):
        codex = assistants._command("codex", "codex", Path("w"), Path("o"), [])
        self.assertIn("read-only", codex)
        self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", codex)
        claude = assistants._command("claude", "claude", Path("w"), Path("o"), [])
        blocked = claude[claude.index("--disallowedTools") + 1].split()
        for tool in ("Bash", "Edit", "Write", "WebFetch", "Read"):
            self.assertIn(tool, blocked)
        quick = assistants._command("claude", "claude", Path("w"), Path("o"), [], True)
        self.assertEqual(quick[quick.index("--model") + 1], "sonnet")
        self.assertEqual([x for x in quick if x not in ("--model", "sonnet")], claude)

    def test_running_out_of_usage_is_an_error_not_an_answer(self):
        proc = mock.Mock(returncode=0, cancelled=False)
        proc.communicate.return_value = (b"API Error: Usage credits ran out before the response was finished.", b"")
        with self.found("claude", None), mock.patch.object(assistants.subprocess, "Popen", return_value=proc):
            with self.assertRaisesRegex(RuntimeError, "usage has run out"):
                assistants.ask("p", "claude", "hi")


if __name__ == "__main__":
    unittest.main()
