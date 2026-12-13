# Universal AI support: implementation plan

Branch: `universal-support`. Nothing is merged into `main` or released until the maintainer approves.

**Decision (maintainer, 2026-12-13): MCP is deferred.** Any AI chat is covered by the copy/import plan workflow, and
assistants that run on the computer (Claude Code, Codex) call the plan API directly (`AI_GUIDE.md`). The rows below
marked Phase 3 to 5 (MCP server, connection scripts, ChatGPT tunnel) are not being built now; `scripts/operations.py`
is the place to generate MCP tool definitions from if they are added later.

## Audit (Phase 1)

- **Architecture:** `editor/server.py` (ThreadingHTTPServer on 127.0.0.1:8765, one in-process `LOCK`) serves
  `editor/index.html` (a single-page app) and a JSON API. Editing decisions live in `<data>/edits/<name>.edit.json`;
  the transcript in `<name>.words.json` (`words[i] = {w, start, end}`, `phrases[] = {id, text, start, end, words[]}`).
  Words are addressed by **index**, phrases by **id**. Graphics, effects and captions are anchored to word indexes,
  so they follow cuts.
- **Today's write path:** the page POSTs the whole edit to `/api/edit` with its `version`; a stale version gets 409.
  Claude, today, edits the JSON file directly (notes workflow) and the page's poller reloads it. That direct write
  skips the version check and history: it is replaced by validated operations below.
- **History:** `snapshot()` keeps up to `HISTORY_KEEP` copies in `<data>/edits/history/<name>/`. Undo/redo in the page
  is client-side; History restores a snapshot as a new version.
- **Claude-specific references:** 26 strings in `editor/index.html` (Ask Claude, Copy notes for Claude, waiting for
  Claude, Claude asks, "tell Claude: build my style from…"), plus `CLAUDE.md`, `.claude/commands/setup.md`,
  `README.md`, `styles/README.md`, `setup/check.ps1` (comment).
- **Not yet existing features from the directive's tool list:** generic `add_text_overlay` (graphics are hook, stat
  and list only), `set_cut_range` by time, `create_style` without a reference video or theme, a separate export
  status/verify step (export is a render with `mode=final` plus `check_final.py`). These are listed as "needs new
  work" and are not registered as tools until they exist.

## Files

| File | Phase | Change |
|---|---|---|
| `AI_GUIDE.md` | 1 | New. Shared rules for every assistant: architecture, project files, editing rules (directive §16), the operations, approvals, security. |
| `AGENTS.md` | 1 | New. Codex entry point: points to `AI_GUIDE.md`, plus setup and test commands. |
| `CLAUDE.md` | 1 | Keep the setup workflow; move shared knowledge to `AI_GUIDE.md` and point to it. |
| `editor/index.html` | 1, 2 | Neutral wording (Ask AI, AI Editing Notes). Phase 2: Copy AI Editing Request, Import AI Editing Plan with a review-and-approve dialog, AI activity panel with Undo. |
| `scripts/operations.py` | 2 | New. The one validated mutation layer: each operation checks its inputs against the transcript, effects, sounds and styles, then changes a copy of the edit. Plans run all operations or none. |
| `editor/server.py` | 2 | New routes: `POST /api/plan` (validate, dry-run or apply with `base_version`; snapshot before, activity log after), `GET /api/ai-request`, `GET /api/ai-activity`, `POST /api/ai-undo`. Request size limits. |
| `tests/test_operations.py` | 2 | Operations, plan validation, dry run, conflicts, atomic apply, undo, malformed plans. |
| `requirements-mcp.txt` | 3 | `mcp` (official Python SDK), optional. **Needs approval to install.** |
| `integrations/studio_client.py` | 3 | Talks to the running studio over HTTP (127.0.0.1 only). The MCP server never writes project files. |
| `integrations/tool_registry.py`, `schemas.py`, `permissions.py` | 3 | Tool definitions with input/output schemas and read-only/destructive annotations, generated from `operations.py` so the page, the plan format and MCP share one definition. Per-project access and approval rules. |
| `integrations/mcp_server.py` | 3 | STDIO and Streamable HTTP (localhost, token, Origin/Host checks). |
| `setup/connect-claude.ps1`, `connect-codex.ps1` | 4 | Inspect existing config, show the change, ask, then add only our server entry. Disconnect option. |
| `setup/connect-chatgpt.ps1`, `docs/CHATGPT-SETUP.md` | 5 | From OpenAI's current docs: eligibility checks, tunnel client (with approval), verification, revocation. Blockers documented. |
| `setup/check.ps1`, `install.ps1`, `editor/launch.ps1` | 6 | Optional AI parts, uninstall/disconnect, optional virtual environment. |
| `docs/*.md`, `README.md`, `CREDITS.md` | 6 | Universal README, per-assistant setup, MCP tool list, security, troubleshooting. |

## The editing plan format (Phase 2)

```json
{
  "schema_version": "1.0",
  "project": "my video",
  "base_version": 12,
  "description": "Tighten the opening and add a hook",
  "operations": [
    {"op": "remove_words", "words": [4, 5]},
    {"op": "add_hook_title", "lines": [{"text": "STOP DOING THIS", "word": 0}], "until": 6},
    {"op": "apply_visual_effect", "effect": "glitch", "word": 12, "amount": 0.6}
  ]
}
```

Words by index and phrases by id, exactly as in `<name>.words.json`; effect, sound and style ids only from the
lists the studio gives. Unknown operations, ids or fields reject the whole plan with a reason for each problem.
`base_version` must match the current edit, or the plan is refused as a conflict.
