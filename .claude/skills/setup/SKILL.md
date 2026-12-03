---
name: setup
description: First-run setup. Creates the database, asks the user's name, writes trk.config.json, optionally loads demo data, and starts the local UI. Use in a fresh clone, when no tracker.db exists, or when the user says "set up", "get started" or "install".
allowed-tools: Bash(./bin/trk:*), Bash(trk:*), Bash(python3 --version), Bash(make demo), Read, Edit(./trk.config.json)
---

# Setup

In a clone without trk on the PATH, use ./bin/trk.

1. Check Python: `python3 --version` must be 3.9 or newer. Nothing else is needed (no packages, no accounts).
2. Check for an existing database: `ls tracker.db trk.config.json` (or `$TRK_DB` / `$TRK_CONFIG` if set). If one exists, do not overwrite it: run `trk stats` and ask what the user wants.
3. Create it: `trk init`.
4. Ask the user two things in one message: their name (used as "me" for the `needs_me` view and as the default owner), and optionally their own category names (default: Product, Engineering, Operations, People, Admin).
5. Write `trk.config.json` next to the database, valid JSON, only keys the user changed plus `me`:
   `{"me": "<name>", "product_name": "Orchestrator"}` (add `"categories": [...]` if given).
6. Ask once: load the demo board (synthetic sample data) to look around? If yes: `trk demo` (use `--force` only if the user confirms replacing existing rows). If no, offer to add their first workstream: `trk add ws "<title>" category=<one of the categories>`.
7. Start the UI in the background: `trk ui --port 7317` and tell the user to open the sign-in link it prints on its first stdout line (`http://127.0.0.1:7317/?t=...`; `trk ui --url` prints it again). If the port is busy, use `--port 0` and read the first stdout line.
8. Show the five commands to remember: `trk ls`, `trk q needs_me`, `trk add ws`, `trk event`, `trk ui`. Mention the `status`, `sweep` and `draft` skills, and that connectors are optional (see `integrations/README.md`).

9. Optional, ask first: link Claude Code sessions to items. Run `trk hook --install` and show the user the JSON it prints and what the hook does (it reads one hook event, stores the session id, folder, branch and any item key, never the prompt text, and always exits 0). The snippet can hold absolute local paths, so never put it in the tracked `.claude/settings.json`. Only if the user says yes, merge that JSON into `.claude/settings.local.json` (this project, not committed) or `~/.claude/settings.json` (every project), keeping any existing keys and hooks. The plugin (`/plugin install trk@trk`) is the path-free way. If they say no or do not answer, skip it. See `docs/SESSIONS.md`.

Never put credentials in `trk.config.json`. The UI binds to 127.0.0.1 only.
