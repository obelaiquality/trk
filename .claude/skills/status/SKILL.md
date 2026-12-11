---
name: status
description: Build a prioritised status table from the tracker. Use when the user asks for status, a status table, what is outstanding, what needs me, or where things stand.
allowed-tools: Bash(./bin/trk:*), Bash(trk:*), Read
---

# Status

In a clone without trk on the PATH, use ./bin/trk.

Produce a short, exact status from the database. Read only; no sweep unless the user asks (the `sweep` skill does that).

1. Run `trk misses` first. It lists the known blind spots (claims the user corrected before): check those sources and kinds of claim before you report. Run `trk q checks_due --json` too: a ref listed there has no recent saved check, so do not state its state as current without reading it.
   Pull the views as JSON:
   - `trk q needs_me --json`
   - `trk q due_soon --json`
   - `trk q waiting_on_others --json`
   - `trk q drafts_pending --json`
   - Also `trk q approvals_pending --json` and `trk q stale --json` when non-empty.
   - Also `trk spec --json` (read only) when any workstream has a local repo with `openspec/`. Add each change's progress and any `ready` change to the table.
2. If the database is empty or missing, say so and point to the `setup` skill (or `trk demo`).
3. Merge rows by workstream. Sort P1, then P2, then P3, then earliest due date. Drop parked rows (they are listed in one line at the end).
4. Print one table:

| Pri | Workstream | What is needed | Owner | Due | Next step |
|---|---|---|---|---|---|

   Group the table under the headings "Needs me", "Due soon", "Waiting on others", "Drafts to review". A row appears once, under the most urgent heading.
5. Under the table: counts (needs me, due soon, drafts pending, stale), one line of parked topics, and at most three recommended next actions.
6. Quote the board only. Do not claim a message was or was not sent unless the messages table or a connector shows it. Check the drafts table first.

Do not change the database in this skill, with two exceptions that record what happened: after you read a ref directly at its source (a CLI command, an API call, a message read you made yourself), save it with `trk check <ws> <ref> state="<the tool's own word>" via="<how you read it>"`; and when the user corrects a claim in the status, record it with `trk miss <ws> "<the wrong claim>" truth="<what was true>" type=<already_done|missed_reply|stale_state|wrong_person|wrong_fact|other> source=<where it would have shown>`. A subagent's summary or a keyword search is not a check.

For a part you report on, read `trk facts "<part>"` first; do not save a fact in a status (see `docs/FACTS.md`).
