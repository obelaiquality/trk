---
name: sweep
description: Optional connector sweep. Finds which configured sources are connected in this session (limited to `sources_enabled` when that key is set), reads each one for new information and to-dos, tests every live row against the evidence (the row check), and applies one ingest file to the tracker. Works with any tools: sources are described by role in the config, never named here. Read-only; never sends anything. Use when the user asks for a sweep, a check-in, or "what is new".
allowed-tools: Bash(./bin/trk:*), Bash(trk:*), Read, Edit(./.sweep/**), Agent
---

# Sweep

In a clone without trk on the PATH, use ./bin/trk.

Connectors are optional. With none connected, trk still works: the row check runs on what the board holds, and the user can paste states (`trk add ref`, `trk set ref:<id> state=<s>`) or point the sweep at a folder of notes. Never send, post, reply, label or delete during a sweep.

## Roles

This skill names no tool. A source fills one or more roles, set in `trk.config.json` under `sources` (examples for common tools: `docs/CONNECTORS.md`). `trk doctor` lists each role and the sources that fill it.

| Role | What it answers | Ref kind |
|---|---|---|
| `outbound` | What the user sent or published (sent mail, own chat messages, shared docs) | `message` |
| `work_items` | Tickets, issues and tasks, with their state | `work_item` |
| `changes` | Code changes and their review state | `change` |
| `docs` | Documents and pages | `doc` |
| `calendar` | Meetings and series | `meeting` |

A source entry may also give `ref_patterns` (a regex, or a host name that matches URLs on that host) to find its refs in row text, and a `state_map` from its own states to the normalised ref states: `open`, `in_review`, `blocked`, `done`, `cancelled`, `unknown`.

## Steps

1. **Snapshot the board.** `trk misses` first: it lists the known blind spots (claims the user corrected before), so check those sources and kinds of claim first. Then `trk ls --json` (so findings map to workstream ids), `trk q needs_me --json`, `trk q review_rows --json` and `trk q checks_due --json` (refs whose last saved check is too old, oldest and never-checked first: read those first). Also run `trk spec --json` (read only) when any workstream has a local repo with `openspec/`, and report changes that are ready to archive.
2. **Choose the sources.** Read `trk.config.json` (next to the database, or `$TRK_CONFIG`). If it has `sources_enabled`, read ONLY those; list every other connected source as "not enabled". An empty list means read nothing: say so and stop. To choose sources, use the `connect` skill.
3. **Map roles to connected tools.** For each role, take the sources that fill it (`trk doctor --json`, key `roles`) and find each one among the tools in this session (match the source name against the server and tool names `/mcp` shows). The **Gaps** line separates two cases:
   - not configured: no `sources` entry has the role ("work_items: not configured; add roles to a sources entry");
   - not connected: a source has the role, but its tools are not in this session ("work_items: tracker_a not connected").
   An enabled, connected source with no source object (a plain name, no roles) is still read: ask its reader for `outbound` evidence and for the states of refs it finds in row text. Do not error for a missing one.
4. **Read (parallel, one message).** One `sweep-reader` subagent per connected source. Give each: the source and its roles, the time window (default: since the board's most recent `last_activity`, at most 7 days), the board JSON, the source's `ref_patterns` and `state_map`, and only that source's read and search tools. Ask for:
   - new facts and to-dos, as ingest JSON;
   - row-check evidence for its roles: for `outbound`, what the user sent or published since each row's `last_activity` (search with the row's keywords and its stakeholders); for the other roles, the current state of each ref the row names (find refs in the title, `next_step`, `status_text` and `details` with the source's `ref_patterns`).
   Evidence comes back in the ingest key `evidence`: `{"ws": <id>, "role": "<role>", "source": "<source name>", "ref": "<ref, if any>", "url": "...", "summary": "<one line>", "proposed_state": "<the tool's state for a ref; done or closed for a row>", "via": "<optional: the one call that fetched this ref>"}`.
   Add `via` to an entry only when the reader fetched that exact ref itself (a get by id or key), and say how in `via`, for example `tracker_a get ABC-12`. A summary, an inference or a keyword search result is not a check: leave `via` out and the entry stays a proposal. Ingest saves a check only for an entry that has `via`, a `ref` and a `proposed_state`.
   Give each reader the exact `source` value to use in its entries: a name already in the config `sources` list. Ingest rejects any other name, and one bad entry rejects the whole file. If a source's read tool is not allowed to the subagent, read that source yourself. The orchestrator coordinates and delegates: see "Coordinate, do not do" in `CLAUDE.md`.
5. **Merge** the results into one file in the scratchpad or `./.sweep/ingest.json` (keys allowed: events, items, workstreams, messages, sessions, runs, deploys, evidence). Drop duplicates of items already on the board. Drop anything about a parked workstream except an event.
6. **Apply.** Show the user a summary of what will change (counts and the top items). Then run `trk ingest <file.json>`. On a validation error, fix the field and rerun; do not hand-edit the database. Ingest maps each ref's state through the source's `state_map` and records when it was checked. Evidence never changes a workstream's status.
7. **Row check.** Run `trk q review_rows --json` again: it now reflects the new ref states. Check those rows and every row a reader reported on; in a full sweep, check every live row. Ask the six questions in "Row check" below. Apply the clear cases; list the rest under "Proposed close".
8. **Tidy next steps** (see "Next step and dates" below).
9. List unlinked sessions with their suggestions (`trk sessions --unlinked`). Never link on a guess; a person links with `trk link`.
10. Once a week, run `trk learn --json`. If it lists a proposal, mention it once in the status (the sentence and the question). Never accept or dismiss it for the user; the Portfolio page has the buttons.
11. Output the status table (use the `status` skill), then the **Gaps** line, then the "Proposed close" list.
12. For each plain source that returned evidence, propose a source object once: its name, the roles it filled and a `state_map` built from the states the reader saw (`trk show` prints a ref's own word next to `unknown`). The user adds it to `trk.config.json`; never write the config yourself.

## Save every check

A check is a direct read of a source: a CLI command, an API call or a message read that you made yourself. Right after each one, save it:

`trk check <ws> <ref> state="<the tool's own word>" via="<how you read it>" [source=..] [kind=..]`

For a ref already on the row, `source` and `kind` come from the stored row; for a new ref give both. `via` is required: without it `trk check` refuses. The command prints `old -> new (verdict)`. A verdict of `reopened` means a done or cancelled ref moved back to open: say so in the status. A subagent's summary or a keyword search is not a check: do not run `trk check` for it, and do not pass `via` for it in the ingest file. A ref that was never saved by a check shows in `trk q checks_due`.

When the user corrects a claim you made, record it at once: `trk miss <ws> "<the wrong claim>" truth="<what was true>" type=<already_done|missed_reply|stale_state|wrong_person|wrong_fact|other> source=<where it would have shown> [since=YYYY-MM-DD]`. Do not change any rule or limit because of a miss: `trk misses` only counts.

Facts: before you work on a part, read `trk facts "<part>"`. When someone decides, a test proves something, or something was tried and dropped, save one fact with `trk fact add` (see `docs/FACTS.md`); a briefing or a log is not a fact.

## Row check

The core rules are deterministic and use only the normalised ref states (`trk q review_rows` shows them as reasons): every ref done or cancelled while the row is live (`refs all closed`) is a close candidate; some refs closed and some not (`refs partly closed`) means `next_step` must name the open ones (`open_refs`); a ref not checked for more than 7 days (`ref not checked`) is stale evidence; a row idle for more than 7 days, or with every item closed, needs a look.

The questions that need judgement, for each live row:

1. **Did the user already do it?** Search the `outbound` role in the row's window, with the row's keywords and stakeholders. A write-up already shared or a reply already sent means the next step is done. Log it with its source, then move the row on to its next step, or to `done`.
2. **Do the refs agree?** Every ref the row names must agree with the row state. A closed work item with a dependent change still open is not done: name the open part in `next_step`.
3. **Did another team take it over?** Then the row is `closed`, with `status_reason` such as "Taken over by the platform team". It is not `done`.
4. **Is the next step stale?** A `next_step` older than 7 days, or from an earlier cycle (sprint, release, week), is suspect. Replace it from the evidence, or ask.
5. **Series or one-off?** A recurring series (a weekly meeting, a monthly report) stays open as the parent row. A single occurrence that needs work gets its own item or row. One occurrence that ends does not close the series.
6. **Is it a checklist?** A row with several parts is reported part by part (one item per part, each with its own state), not as one line.

End states:

- `done`: the work was delivered. It counts in return on attention (`trk roa`, `trk learn`).
- `closed`: superseded, dropped or taken over. Put the reason in `status_reason`. It does not count as delivered. `trk set` warns when a row is closed without a reason.

Apply or propose:

- In a sweep the user started, apply a clear case: the refs all agree (`refs all closed`), or one source states it outright and no other source disagrees. Log the event with its source, then set the status and the reason with `trk set`.
- Everything else goes under **Proposed close**: one line per row with the id, the proposed end state (`done` or `closed`), the reason and the evidence with its source. The user decides.

## Next step and dates

- `next_step` holds only the next action, its owner and its due date, for example "Priya: review the draft by Thu 4 Dec". It is never a history log.
- What happened goes into events, one event per fact, each starting with its date: `trk event <id> "Tue 2 Dec: draft shared with the team (source: <source>)"`.
- A `next_step` with more than one dated clause holds history. Move each old clause into its own event (with its date), then keep only the current action: `trk set <id> next_step="..."`.
- Dates in text: "Thu 4 Dec". Add a time with its zone only when the time matters: "Thu 4 Dec 14:00 SAST". Date fields (`due`, `target_date`, `next_review`) take ISO dates: `2026-12-04`.

Rules: each fact must carry its source (put it in the event text, the evidence or the item `source`). If two sources disagree, record both and ask. Never turn a sweep finding into a sent message; replies go through the `draft` skill and need approval. Before you propose an ask to another person, check it yourself first ("Check before you ask" in the `draft` skill): an ask that is already done, or that read-only access can answer, is not raised.
