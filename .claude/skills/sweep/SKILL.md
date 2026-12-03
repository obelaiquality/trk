---
name: sweep
description: Optional connector sweep. Detects which connectors (Slack, Microsoft 365, Gmail, Google Calendar and Drive, Notion, Linear, Jira and Confluence, GitHub, GitLab, Azure DevOps, Asana, ClickUp, Monday.com, Zoom), limited to `sources_enabled` when that key is set, are available in this session, reads each one that exists for new information and to-dos, and applies one ingest file to the tracker. Read-only; never sends anything. Use when the user asks for a sweep, a check-in, or "what is new".
allowed-tools: Bash(./bin/trk:*), Bash(trk:*), Read, Edit(./.sweep/**), Agent
---

# Sweep

In a clone without trk on the PATH, use ./bin/trk.

Connectors are optional. With none connected, trk still works; say so and stop. Never send, post, reply, label or delete during a sweep.

1. Snapshot the board: `trk ls --json` (so findings can map to workstream ids) and `trk q needs_me --json`. Also run `trk spec --json` (read only) when any workstream has a local repo with `openspec/`, and report changes that are ready to archive.
2. Read `trk.config.json` (next to the database, or `$TRK_CONFIG`). If it has the key `sources_enabled` (a list), read ONLY those sources: `slack`, `microsoft365`, `gmail`, `google_calendar`, `google_drive`, `notion`, `linear`, `atlassian`, `github`, `gitlab`, `azure_devops`, `asana`, `clickup`, `monday`, `zoom`. List every other connected source as "not enabled" and skip it. An empty list means read nothing: say so and stop. If the key is missing, read every connector found. To choose sources, use the `connect` skill (details in `docs/CONNECTORS.md`).
3. Detect connectors from the tools available in this session (within the enabled list). Look for tool names containing: slack; outlook, teams, sharepoint (Microsoft 365); gmail; calendar and drive (Google); notion; linear; jira, confluence or atlassian; github (or the `gh` CLI if signed in); gitlab; azure devops (wit, repo, pipelines); asana; clickup; monday; zoom. Server and tool names vary, so match on what `/mcp` shows. Make a list of what exists and what does not. Do not error for a missing one; list it as "skipped".
4. For each connector that exists, start one `sweep-reader` subagent in parallel (one message). Give each: the source, the time window (default: since the board's most recent `last_activity`, at most 7 days), the board JSON, and only the read and search tools of that connector. Ask for one ingest JSON, nothing else. If a connector's read tool is not allowed to the subagent, read that source yourself instead. The orchestrator coordinates and delegates: see "Coordinate, do not do" in `CLAUDE.md`.
5. Merge the results into one file in the scratchpad or `./.sweep/ingest.json` (keys allowed: events, items, workstreams, messages, sessions, runs, deploys). Drop duplicates of items already on the board. Drop anything about a parked workstream except an event.
6. Show the user a summary of what will change (counts and the top items). Then apply: `trk ingest <file.json>`. On a validation error, fix the offending field and rerun; do not hand-edit the database.
7. List unlinked sessions with their suggestions (`trk sessions --unlinked`). Never link on a guess; a person links with `trk link`.
8. Once a week, run `trk learn --json`. If it lists a proposal, mention it once in the status (the sentence and the question). Never accept or dismiss it for the user; the Portfolio page has the buttons.
9. Output the status table (use the `status` skill).

Rules: each fact must carry its source (put it in the event text or the item `source`). If two sources disagree, record both and ask. Never turn a sweep finding into a sent message; replies go through the `draft` skill and need approval.
