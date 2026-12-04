# Integrations (all optional)

trk works with none of these. The database, CLI, local UI and the `status`, `draft` and `setup` skills need only Python 3.9+. There is no dependency on any hosted service, issue tracker or account.

Connectors only help the `sweep` skill collect new information so you do not copy it in by hand. If a connector is not present in your Claude Code session, the sweep skips it without error.

**How to connect each source, with verified URLs, what the sweep reads and the read-only tool names to allow: see [docs/CONNECTORS.md](../docs/CONNECTORS.md).** Quick start: ask Claude Code to run the `connect` skill, or copy `.mcp.json.example` to `.mcp.json` and run `/mcp`.

Rules for every connector:
- The sweep reads only. It never sends, posts, replies, labels, moves or deletes.
- Anything that goes out to another person is a draft first (see the `draft` skill) and needs your approval of the exact text.
- Data is stored only in your local database. Nothing is sent anywhere by trk.
- To limit what a subagent can read, list its read tools in the `tools:` line of `.claude/agents/sweep-reader.md`.
- `sources_enabled` in `trk.config.json` limits which sources the sweep and autopilot read.
- Do not put tokens or passwords in `trk.config.json` or in the database.

## OpenSpec

A workstream whose `repo` is a local path with an `openspec/` folder shows its spec progress in `trk spec`, the Spec section of the panel and the `spec_ready` suggestion. Setup, a config template and safety notes: [openspec/README.md](openspec/README.md). Details: [docs/OPENSPEC.md](../docs/OPENSPEC.md).

## Ingest JSON

Any tool, script or agent can feed the board with `trk ingest <file.json>`. It runs in one transaction. An unknown key or field fails the whole file, so nothing is half applied.

Top-level keys (all optional): `events`, `items`, `workstreams`, `messages`, `sessions`, `runs`, `deploys`, `evidence` (row-check findings; see the user guide, "Ingest file").

Matching: items update by `id`, or by the same workstream and title, otherwise insert. Messages match on `id` or (body_path, subject). Workstreams are updated through `set`; an id that does not exist is created only if `set` has a `title`.

Values: priority `P1`, `P2`, `P3`; dates `YYYY-MM-DD`; `source` from your configured sources; `category` from your configured categories.

Example:

```json
{
  "events": [
    {"ws_id": 3, "actor": "sweep", "kind": "note",
     "text": "Priya confirmed the API spec in chat (chat)"}
  ],
  "items": [
    {"ws_id": 3, "title": "Review pricing page copy", "priority": "P2",
     "due": "2026-12-04", "source": "email"}
  ],
  "workstreams": [
    {"id": 3, "set": {"health": "amber", "waiting_on": "Priya",
                      "next_step": "Send revised estimate"}},
    {"id": 20, "set": {"title": "Mobile app v2 beta", "category": "Product",
                       "priority": "P2"}}
  ],
  "messages": [
    {"ws_id": 3, "to": "Priya", "channel": "chat",
     "subject": "Estimate follow-up", "body_path": "drafts/3-estimate.md"}
  ]
}
```

Apply it: `./bin/trk ingest sweep.json`. Then `./bin/trk q needs_me`.
