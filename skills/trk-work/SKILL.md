---
name: trk-work
description: Use the local TRK issue tracker to set up a board, find next actions, record development work and evidence, or review work that needs the user.
---

# Use TRK

Use the terminal on the machine that has the board. If TRK is not installed, use the setup instructions in the user guide. Do not install software or create a board without permission.

1. Run `trk doctor --json`. Confirm the board path with the user if it is not clear.
2. If the board is missing, ask before you run `trk init`.
3. For a status request, run `trk misses`, `trk q checks_due --json`, `trk q needs_me --json` and `trk q due_soon --json`. Read `trk ls --json` for the full board. Report stale or unverified information as such.
4. For a work request, run `trk show ID` with the actual workstream ID. Read `trk facts "PART"` for the relevant part.
5. Use `trk add ws "TITLE"` to add work when requested. Use the returned ID. Use `trk add item ID "TITLE"` to add a task.
6. Record a result with `trk event ID "RESULT"`. Update the status and next step with `trk set ID field=value`. Use `trk show ID` to verify the change.
7. Use `trk attach ID FILE "CAPTION"` to attach evidence when requested.
8. Report the result, the next action and any missing evidence.

Use the CLI for all board changes. Do not edit the database directly. Do not resume parked work without approval. Do not claim a test passed unless you have its result. Record direct source checks with `trk check` and corrections with `trk miss`. Run `trk --help` or `trk` for command details.

Do not send, post, merge, publish or delete without explicit approval of the exact action. Do not expose the board, its token or private data. If the terminal cannot access the board, stop and report the limitation. Do not create a substitute board.

This skill does not require Claude Code, an MCP server or a specific model. It does not link sessions or collect model usage automatically.
