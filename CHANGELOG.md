# Changelog

## Unreleased

- Facts, schema 11: a small, clean kind of note that outlives tasks (`docs/FACTS.md`). New table `facts` (one row per fact, no event), new commands `trk fact add|retire|show` and `trk facts ["<part>"] [--all] [--json]`, new config key `parts`. The tool refuses a part that is not in `parts`, a missing proof or kind, a text over 25 words, more than 8 search words, a bad picture, a bad `replaces=`, and a text almost the same as a current fact (`replaces=ID` or `--new`). A replaced or retired fact leaves the search index. New lint rule `crowded_part` (more than 25 current facts in one part). New `GET /api/facts` and `GET /api/facts?part=NAME`. `export --redact` drops the facts. `trk demo` adds three parts and seven invented facts. Run `trk init` once on an existing database (schema 10 to 11); older trk code still opens a v11 file. Tests: `tests/test_facts.py`.
- UI: a Notes page for each part (`#/notes/<part>`): what was decided, how it looked (a strip of pictures), what was learned, tried and dropped, the older facts (closed), and the linked tasks. The sidebar has a Notes group with a count for each part; the search palette finds facts and opens the page at that fact. Tests: `trk/ui/notes-test.mjs`.
- Search, second stage: whole words only (the first stage keeps prefixes), a row with more different question words comes first, and a fact found there stands before an event found by the first stage. New optional config key `part_words` (another words for a part, at most 20 each) makes such a word find that part's facts, at lower weight. No schema change.
- Search: `trk search` (and `GET /api/search`) tries the AND of all the words first, then fills up with any of the content words (stopwords dropped), ranked by bm25. Facts come first and events last. Odd input never raises. New `--limit N`. A plain question now finds rows that the old all-words search missed.
- UI, fix: a page that stays open reloads itself after the server restarts with newer files. `GET /api/stream` sends `event: version` (a short hash over `trk/ui/**`) first on each connection. When it changes, the page reloads once per version (`sessionStorage`), but not while you type, have unsaved text, a dialog or editor is open, or a write is in flight: then a quiet line "This page has a new version" with a Reload button shows, and the page reloads when nothing is open. Tests: `tests/test_page_renews.py`, `trk/ui/renew-test.mjs`.
- CLI, fix: `trk ui --url` prints the port of the page that runs for this tracker. A running page writes `.trk-ui-addr` (owner-only) beside the database and removes it at exit; a stale file is ignored. With no page running it says so on stderr and prints the link for the default port. `--port` still wins. No schema change.

Upgrade: run `trk init` once on an existing database (schema 7 to 11). Until then the commands and the hook refuse to run.

- Pictures and videos: `![caption](NAME/path.png)` alone on a line shows as a picture, from `media/` next to the database or a folder of the new config key `media_dirs`. New command `trk attach`, new `GET /api/media`, new lint rule `missing_media`. The first picture of a row is its cover on the board and in the lists.
- The story of a row first: its Overview starts with an open question that you answer with one click (`PATCH /api/decisions/<id>`), then the problem, the pictures, the long text and the outcome; in the panel the empty properties fold away. A workstream that waits on you with an open decision is in `needs_me` at any priority. Titles and last events are no longer cut off.
- Not clear: a button on a row and the view `trk q unclear`, so that a reader can say what they do not follow.
- Board: the header's group buttons also set the columns (status, category, priority or section).
- New config keys: `hide` (pages and tabs that a project does not use) and `story_required` (lint rules `thin_row` and `no_question`). The lists can group by section.
- Tick, one alert for one date: new config key `due_group_min` (0 = off, the default, or a whole number of at least 2). When that many live workstreams of one category share one target date inside the due window, the tick raises one `due_soon` suggestion ("N rows are due DATE: CATEGORY") instead of one each. The key of the group suggestion is stable, so repeated ticks keep one row; below the number the separate suggestions return and the group expires. `overdue` stays separate. No schema change. Tests: `tests/test_due_group.py`.
- Proof before done: new config key `done_needs_proof` (`true` or `false`, default `false`). When true, a workstream becomes `done` only with a ref whose newest saved check says `done` (and no ref still unsettled), or with a decided decision that has a quote and a question that starts with `Done:`. `closed` and items are not gated. One gate, `require_proof`, sits behind `update_row` and `create_row`, so `trk set`, `trk done`, ingest and the web API all meet it. The refusal names what is missing and the command to run. No schema change. Tests: `tests/test_proof.py`.
- CLI, what is ready: `trk show` has a "Blocked by" section (and `--json` a `blocked_by` list) for the row's open dependencies. A dependency is open until `resolved_on` is set, or, when it names a `blocked_by_ws`, until that workstream is `done` or `closed`. `trk ls` marks such a row `[dep N]` after its title, and `--json` has `blocked_by` on every row. New view `trk q ready [--json]`: live rows with no open dependency and no one named in `waiting_on`, by priority, then `target_date`, then id. New lint rule `dependency_circle` names rows that wait on each other. No schema or config change. Tests: `tests/test_ready.py`.
- CLI, fix: `trk lint` no longer flags `waiting_no_chase` on a waiting row whose `waiting_on` is empty. Such a row waits on no person. A row that names a person is still flagged.
- Saved checks, schema 10: new `checks` table (append-only, one row per check: ref, previous and new state, verdict `first`, `confirmed`, `changed` or `reopened`, `via`, actor, session, time) and new `misses` table. After the upgrade every unsettled ref shows as never checked, because no check was saved before.
- New `trk check <ws> <ref> state=".." via=".." [source=..] [kind=..] [url=..] [title=..]` saves one direct read of a ref through the normal ref write path and prints `old -> new (verdict)`. It refuses without `via`, and needs no network. Ingest `evidence` takes an optional `via`: with it (and a `ref` and `proposed_state`) the entry is saved as a check; without it nothing changes and no check is saved.
- New view `trk q checks_due`: unsettled refs (not `done` or `cancelled`) on live, unparked rows whose last saved check is older than the limit for their kind, never-checked first, then oldest. New config key `check_days` (days per ref kind, plus `default`; default 7). A ref moved from done back to open is saved as `reopened`.
- New `trk miss <ws> "<claim>" truth=".." type=.. source=.. [item=] [since=] [caught_by=user|check]` records a claim the user corrected, and `trk misses [--json]` lists the counts by type, source and week (split by who caught it) with the last claims, as a known blind spots list. Below 5 misses it ranks nothing. Nothing changes a rule by itself.
- `trk stats` and `trk export --json` include `checks` and `misses`; `export --redact` drops `via`, `claim` and `truth`. Their events hold ids and types only, never free text.
- The `sweep`, `status` and `autopilot` skills and the `sweep-reader` agent read `trk misses` and `trk q checks_due` first, save each direct read with `trk check`, and record a corrected claim with `trk miss`. A subagent's summary or a keyword search is not a check.
- New `message` skill: write like a person, tell each reader what you asked the others, and leave visible space between paragraphs. The `draft` skill and the `drafter` agent use it; `docs/COMMS-STYLE.md` has two new rules and an example. No schema or config change.
- Docs: new `docs/COMMS-STYLE.md`, a human comms style for drafts (conversational, short, one ask, no AI tells, a check list, a before and after example). The `draft` skill and the `drafter` agent now read it and run its check list; a user voice sample file overrides it. No config key.
- CLI, `trk doctor` warns when the last tick is more than 1 working day old or never ran. A warning shows as `warn`, is listed in `warnings` in the JSON, and does not change `ok` or the exit code. Tests: `tests/test_today_lint.py`.
- CLI: new `trk today [--json] [--max N]`, your top actions for today (default 7) in five tiers: overdue, due today, blocked on me, ready draft, reply owed. Each object appears once. Read only.
- CLI: new `trk lint [--json] [--draft-days N]`, board hygiene warnings: more than one date in a next step, a target date in the past, a waiting row with no chase date, a draft older than 3 days, open items or unsent messages on a done or closed row. Read only; always exit 0.
- CLI, fix: `trk sessions --unlinked` now means no item and no workstream (it meant no item, so nearly every session counted). The list no longer stops silently at 100: add `--limit N` to cut it, and the text output ends with `showing N of M sessions`. `--json` is still a plain list. `GET /api/sessions` keeps its limit of 100 and its item-only meaning for `unlinked=1`.
- Messages, schema 9: new columns `expects_reply` (default 1), `last_nudge_at` and `next_chase`. New config key `broadcast_channels`: a message on one of those channels starts with `expects_reply=0`.
- New `trk nudge msg:<id> [--date YYYY-MM-DD] [--json]` records a nudge (sends nothing) and moves `next_chase`. Sending a message (set to sent, or created as sent) sets `next_chase` to `wait_days` working days later, and supersedes older sent messages to the same person on the same row.
- Tick: nudges follow `next_chase`; `expects_reply=0` messages get none; old rows without `next_chase` space from `last_nudge_at`. The `sent_no_reply` view leaves out `expects_reply=0` and shows `next_chase`.
- A `reply` event (`trk event --kind reply`, ingest, `POST /api/events`) closes the open sent messages on that row whose recipient it names. The tick skips a message when an earlier reply event on its row names the recipient. Tests: `tests/test_replies.py`.
- UI, Timeline tab (was Log): the row's events newest first, grouped by day with the date format below. Each event shows its reference (`e588`); a click copies it. Field changes are hidden behind a "Show field changes" button that shows their count. Menus filter by actor and by kind.
- UI, event references: `e588` or `#e588` in a next step, a status reason, an item title or a message subject shows as a link. The link opens the row's Timeline tab, scrolls to the event and highlights it; an event on another row opens that row. Words such as `e2e`, colours, paths and addresses are not references.
- UI, one action in the next step: in edit mode, a next step with more than one dated clause shows the hint "Move history to the timeline?". Its button adds the older clauses as notes (through `POST /api/events`, oldest first) and keeps the newest clause; Undo puts the old next step back. The moved notes get the time of the move; their date stays in their text. The hint never blocks a save. Tests: `trk/ui/timeline-test.mjs` (in `make ui-check`) and a Timeline section in `trk/ui/walkthrough.mjs`.
- CLI: new `trk timeline <ws-id> [--all] [--json]`, one line per event, newest first: `e<id>  Thu 3 Dec 19:20  actor  text`. Field changes show only with `--all`. `trk event` now prints `ok e<id>` (it printed `ok`). Tests: `tests/test_timeline.py`.
- UI, dates: one date format everywhere: "Mon 30 Nov", plus the year when it is not this year, and "· 11:14 SAST" for a time. Due dates, snooze dates and the Log day labels use it; hover shows the full date and the relative age.
- UI, Next step view mode: date and time tokens in the text ("30 Nov", "3 Dec 2026", "2026-12-03", "Mon 30 Nov 11:14", "18:51 UTC", "11:14 SAST") show as date chips. A day with no year takes the year nearest to today. Text with two or more dated clauses shows as a dated list, newest first, with the dates in a left column. A click opens the raw text for editing; the stored text never changes. Event notes in the Log show dates as chips too. Tests: `trk/ui/dates-test.mjs` (in `make ui-check`).
- UI, board: drag empty board space with the mouse (a column, its header, the gap between columns) to scroll. Sideways movement scrolls across the columns; up and down movement scrolls the column under the pointer, or the board when the columns are stacked. A drag on a card still moves the card. A pan does not select text, open a card or fold a section. Touch keeps native scrolling; wheel and trackpad are unchanged.
- UI, detail panel: the title field in edit mode is no longer clipped to a thin strip when the panel content is long (the panel parts no longer shrink in the scrolling flex column).
- UI, detail panel: the Next step field shows all of its text and keeps line breaks. Shift+Enter starts a new line; Enter saves. The "Edit next step" picker keeps line breaks too. Rows, cards and the CLI still show the next step on one line.
- Row check, in three layers that name no tool. The `sweep` and `autopilot` skills now test each live row against the evidence, not only read the sources.
  - Core: a new `refs` table (schema 8) holds the outside things a workstream depends on, each with a kind (`work_item`, `change`, `doc`, `message`, `meeting`), one normalised state (`open`, `in_review`, `blocked`, `done`, `cancelled`, `unknown`), the tool's own word (`raw_state`) and `checked_at`. Add one by hand with `trk add ref <ws> ref=.. kind=.. state=..`; `trk set ref:<id> state=..` counts as a check. `trk show` lists them; `export --redact` drops their URLs.
  - Adapters: a config `sources` entry can be an object `{name, roles, ref_patterns, state_map}`. Roles are `outbound`, `work_items`, `changes`, `docs` and `calendar`. Plain names work as before. `trk doctor` lists each role and the sources that fill it (information only). Example source objects for common tools are in `docs/CONNECTORS.md`; none is a default.
  - Judgement: the skills ask six questions (already done by the user, refs agree, taken over, stale next step, series or one-off, checklist). Readers return findings in the new ingest key `evidence`; with a ref, ingest updates the ref through the source's `state_map`; without one, it logs a proposal. Evidence never changes a workstream's status. A sweep the user started applies the clear cases; everything else, and everything in an autopilot pass, is a "Proposed close". A role with no connected source goes in a "Gaps" line.
- New view `trk q review_rows [--json]`: live, unsnoozed workstreams with a `reason`: `idle` (no activity for more than 7 days), `items all closed`, `refs all closed`, `refs partly closed` (with `open_refs`), `ref not checked` (stale evidence), `next step unchanged` (more than 7 days). Command line only for now (not in the app's sidebar). It is not a tick suggestion yet: a new suggestion kind needs labels in the app.
- `next_step` holds only the next action, its owner and its due date ("Thu 4 Dec"); what happened goes into dated events, one per fact. The skills move old dated clauses out of `next_step`. Documented in the user guide.
- `done` and `closed` are documented as different end states: `done` is delivered work; `closed` is superseded, dropped or taken over, with the reason in `status_reason`. `trk set` and `trk add` warn on stderr (exit code 0, the write stands) when a workstream is set to `closed` without a `status_reason` in the same command.
- `trk learn` leaves out done items under a `closed` workstream: closed work is not delivered work. `trk roa` already left out every item under a closed workstream.
- Docs: new "Coordinate, do not do" rule in `CLAUDE.md`. The orchestrator hands tasks of more than a few tool calls to subagents or separate sessions, so its own context stays small. The `sweep` and `autopilot` skills point to it.

## 0.2.0 (2026-12-03)

Upgrade: run `trk init` once on an existing database (schema 3 to 7). Until then the commands and the hook refuse to run.

- Docs and settings review: the user guide lists `spec`, `work`, `sessions`, `link`, `hook`, `doctor`, `roa` and `learn` and the `roa_*` config keys; ARCHITECTURE covers schema 5 to 7, the roa API and the new modules; the hook snippet goes in `.claude/settings.local.json` (now gitignored), never the tracked settings; the autopilot settings deny `trk work` and `trk link`; the README lists every skill and the test badges are current.
- Config keys `channels` (a message's `channel`) and `deploy_methods` (a deploy's `method`), checked at write time like `categories`, `sources` and `approval_types`. The defaults are the old fixed lists. Schema version 7: the two CHECK constraints are removed (the tables are rebuilt with their rows, indexes and triggers): run `trk init` once on an existing database; until then the commands and the hook refuse to run.
- Works out of the box. `trk init` records the board as your default tracker (`$XDG_CONFIG_HOME/trk/default`, else `~/.config/trk/default`; mode 0600; `trk init --default` replaces it). Tracker discovery is now `$TRK_DB`, then the nearest `tracker.db` in the current folder or a parent (stops after the home folder, at the root, or after 25 levels), then that default, then `./tracker.db` as before. New `trk doctor [--json]` (read only; exit 1 when a check fails). Claude Code plugin: `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json` and `hooks/hooks.json`, so `/plugin marketplace add obelaiquality/trk` and `/plugin install trk@trk` add the skills and the session hook. `trk hook --install` prints plain `trk hook` when the default board resolves and `trk` is on the PATH. See `docs/SESSIONS.md`.
- Return on attention: score each open item with three answers (worth, will it work, your hours) and get a call, Fund, Later or Cut, against a weekly hours budget. New `trk roa [--json]` and `trk learn [--json]`, the `over_limit` tick rule (hours used above 1.5 times the estimate, shown in Autopilot), the Portfolio view (`#/view/portfolio`), a Score section on each item, an optional "About how many hours did it take?" at close-out, and `GET /api/roa`, `POST /api/roa/learn`. Config keys `roa_hour_value`, `roa_budget_hours`, `roa_hurdle`. Schema version 6 (`items.roa_*`, `actual_hours`): run `trk init` once on an existing database; until then the commands and the hook refuse to run. See `docs/ROA.md`.
- `trk hook --install` warns on stderr when the database file it names does not exist yet.
- Session links: a Claude Code session is linked to the item it works on by evidence (`trk work <item>`, an item key in the git branch or first prompt, or, for the workstream only, the folder). New commands `trk work`, `trk hook` (opt-in Claude Code hook; `trk hook --install` prints the settings snippet), `trk sessions`, `trk link`; `trk usage-sync` backfills links; `GET /api/sessions?unlinked=1` and `PATCH /api/sessions/<id>`; the panel shows linked sessions and a "Copy start command" button. Schema version 5 (`sessions.item_id`, `cwd`, `branch`, `link_source`): run `trk init` once on an existing database. See `docs/SESSIONS.md`.
- OpenSpec support: `trk spec`, the `spec_ready` tick rule, a `spec` field in `GET /api/ws/<id>` and a Spec section in the panel. Read only. The `spec` skill (status and start-up) and `integrations/openspec/` (an OpenSpec `config.yaml` and a how-to for new projects) come with it. Schema version 4: run `trk init` once on an existing database. See `docs/OPENSPEC.md`.

## 0.1.0

Initial release.

Security (from the pre-release review)

- `trk ui` needs a sign-in link (`?t=<token>`, printed at start and by `trk ui --url`); the API answers 403 without its HttpOnly, SameSite=Strict cookie. Strict Content-Security-Policy and `X-Frame-Options: DENY` on every response; 30 s socket timeout; at most 12 live streams, each ending after 10 minutes.
- `trk ingest` cannot clear `parked`, `comms_rules` or `data_class`, approve or send a message, or write `decision` events; ingested event actors are prefixed `ingest/`.
- An approval is bound to the recipient, subject and draft text; a change sends the message back to draft.
- `trk render --out` writes only `.md` files inside the database folder, through a fresh temp file. Files are created owner-only (umask 077).
- `trk.config.json` is read from next to the database (or `$TRK_CONFIG`), never from the current folder.
- `trk tick` skips a row with a bad date instead of failing; `sent_at`, `reply_at` and `closed_at` must be timestamps; session uuids cannot hold a path.
- CLI output drops terminal control characters; TRACKER.md table cells escape backslashes; `export --redact` drops settings notes, session uuids and run result paths.
- The markdown renderer and the people helpers are linear time on hostile text; a parked message's recipient is escaped in the Parked view.

Tracker and CLI

- SQLite tracker with the `trk` command line tool (Python 3.9+, standard library only, no dependencies).
- Schema version 3, upgraded in place with `trk init`. It includes `suggestions`, the routing columns on `runs` (`model`, `work_class`, `attempt`, `outcome`) and `workstreams.waiting_reason`. The upgrade splits an old `Name (reason)` waiting-on value into the name and the reason.
- Named views such as `needs_me`, `due_soon`, `stale`, `drafts_pending`, `cost_by_ws` and `autopilot`.
- `trk ingest` for bulk updates from a JSON file, `trk render` for a markdown snapshot, `trk export` for JSON.
- `trk demo` fills a database with invented sample data: waiting reasons, a row waiting on four people, parked and approved-not-sent messages, a message nudged three times, runs with models and outcomes, and suggestions ready to look at.
- Optional `trk.config.json`: `me`, `product_name`, `categories`, `sources`, `approval_types` and `work_classes`.
- Your name is chosen in this order: `TRK_ME`, the config `me`, the `me` note in the database, then your OS user name. `TRK_ME` now beats the config file.

Autopilot

- `trk tick` raises suggestions with fixed rules (no model, no network): stale rows, dates coming up or past, blockers, waits that ran too long, nudges due, messages with no reply, stuck approvals and approved messages not sent. One suggestion per cause, expiry, reopening, a 7-day hold after a dismissal, snooze and `--dry-run`. Limits can be changed in the `autopilot` note.
- The Autopilot view and page, with groups, accept, snooze and dismiss, and a button to run the check now.
- The `autopilot` skill (modes `tick`, `brief`, `wrap`, `weekly`), a locked-down settings file for unattended runs, and example schedules for cron, launchd and Windows Task Scheduler. See `docs/AUTOPILOT.md`.

Model routing and cost

- `trk route` picks a model for a work class or a few words, goes up a tier after a failed attempt, caps `fable` at two running runs and steps down after three passes.
- `trk usage-sync` reads Claude Code transcripts (including subagents) and records tokens and cost on sessions. Tokens and cost show on the board, the panel and the cost page. Prices are a dated table that the `prices` note overrides.

Connectors

- `docs/CONNECTORS.md`: how to connect 15 sources (Gmail, Google Calendar, Google Drive, Microsoft 365, Slack, Notion, Linear, Jira and Confluence, GitHub, GitLab, Azure DevOps, Asana, ClickUp, Monday.com, Zoom), with read-only tool names, and `.mcp.json.example`.
- The `connect` skill saves which sources the sweep may read (`sources_enabled`).

Web app

- Local web app (`trk ui`) with list and board views, a detail panel, drag and drop, right-click menus, search, and live refresh when the CLI writes.
- Waiting chips (one per person, yours marked) with the reason on a line below, per-view rows and captions, and approvals and drafts grouped by workstream.
- Markdown for drafts, notes and details, with a built-in renderer that escapes everything and allows http, https and mailto links only.
- A sidebar you can resize and hide, 24 abstract category marks with "Change icon...", and text boxes that grow as you type.
- Light and dark themes, a side-pane layout that follows the container width, and a phone layout. No global keyboard shortcuts.
- New endpoints: `GET /api/suggestions`, `PATCH /api/suggestions/<id>`, `POST /api/tick`, `PATCH /api/category-icons`. `/api/board` also returns `wait_people`, `wait_me`, `tokens`, `cost_usd`, `category_icons`, `last_tick` and `tick_schedule`. Every write keeps the `Host`, `X-Trk` and JSON content-type checks.

Claude Code setup

- `CLAUDE.md`, four subagents (`sweep-reader`, `tracker-clerk`, `drafter`, `triager`) and the skills `setup`, `status`, `draft`, `sweep`, `connect` and `autopilot`.

Project

- Tests: unit tests, mutation-kill tests, fuzz tests and UI checks, run by `make ci`. `make coverage` and `make badges` refresh the coverage figures and the README badges. CI on GitHub is manual (`workflow_dispatch`).
