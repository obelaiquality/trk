# Architecture

trk is one Python package (`trk/`) plus static UI files (`trk/ui/`). Python 3.9, standard library only. SQLite is the source of truth. The markdown file from `trk render` is a generated view.

```
bin/trk            thin shim: puts the repo on sys.path, calls trk.cli.main()
trk/cli.py         schema, write logic, views, tick, route, usage-sync, CLI commands, HTTP server, demo data
trk/openspec.py    reads a workstream's openspec/ folder (read only, lazily imported)
trk/links.py       decides which item a session belongs to (read only, lazily imported)
trk/reads.py       short reads: list options, `trk show --brief`, `trk brief` (lazily imported)
trk/writes.py      `field+=` and `trk done --items`: writes that read the old state in the same transaction (lazily imported)
trk/helptext.py    help of each command, other names, nearest names and the error line (lazily imported)
trk/media.py       pictures and videos: the path rule, byte ranges, the copy of `trk attach` (lazily imported)
trk/who.py         the name of the agent that runs a command, and the safe form of another agent's text (lazily imported)
trk/wt.py          the worktrees of a ticket (lazily imported)
trk/claims.py      who works on a ticket, and until when (lazily imported)
trk/mail.py        messages between agents (lazily imported)
trk/handback.py    the hand-back of a ticket to its lead (lazily imported)
trk/roa.py         return-on-attention formula, the Fund/Later/Cut call, the budget line (lazily imported)
.claude-plugin/    plugin.json and marketplace.json (the Claude Code plugin)
hooks/             hooks.json (the plugin's SessionStart and UserPromptSubmit hook)
trk/ui/            the app: index.html, app.css, app.js, icons.js, js/*.js (no build step, no framework)
.claude/           skills, subagents and settings for Claude Code (including the locked-down autopilot settings)
tests/             unittest suite on a temporary database
```

Speed matters, because Claude may call the CLI many times in a turn. The hot path imports only `sqlite3`, `sys`, `json`, `os` and `time`. Everything else is imported inside the command that needs it. Commands use a small hand-written dispatcher, not argparse.

## Storage

Paths: the database is `$TRK_DB`, else the nearest `tracker.db` in the current folder or a parent (up to the home folder, 25 levels), else the default recorded by `trk init` in `$XDG_CONFIG_HOME/trk/default` (else `~/.config/trk/default`), else `./tracker.db`. Config is `$TRK_CONFIG`, else `trk.config.json` next to the database if present (never the current folder). Drafts, notes and rendered files resolve next to the database.

Connection pragmas: `journal_mode=WAL`, `synchronous=NORMAL`, `foreign_keys=ON`, `busy_timeout=15000` (the hook waits 1 s), `temp_store=MEMORY`. WAL lets the app read while the CLI writes. The schema version is `PRAGMA user_version`; `trk init` runs the migrations up to the current version (15) and is safe to repeat. Version 2 adds the `suggestions` table and the routing columns on `runs`. Version 3 adds `workstreams.waiting_reason` and splits old `Name (reason)` values in `waiting_on`. Version 4 rebuilds `suggestions` so its kind list includes `spec_ready` (SQLite cannot change a CHECK in place; rows are copied). Version 5 adds the session link columns on `sessions` (`item_id`, `cwd`, `branch`, `link_source`). Version 6 adds the return-on-attention columns on `items` (`roa_worth`, `roa_chance`, `roa_hours`, `roa_undo`, `roa_know`, `roa_opens`, `actual_hours`) and rebuilds `suggestions` for the `over_limit` kind. Version 7 rebuilds `messages` and `deploys` without the CHECKs on `channel` and `method`, which now come from the config. Version 8 adds the `refs` table for the row check. Version 9 adds the reply columns on `messages`. Version 10 adds the `checks` and `misses` tables (and two triggers that make `checks` append-only). Version 11 adds the `facts` table and its two search triggers. Version 12 adds `workstreams.queue_rank`, 13 `workstreams.stage`, and 14 the playtest tables. Version 15 adds `worktrees`, `claims` and `cursors` with the trigger that holds a ticket, and rebuilds `events` without the CHECK on `kind`: the write path checks it. An older database is refused with "schema is old; run: trk init".

Dates are `YYYY-MM-DD` (local time). Timestamps are `YYYY-MM-DDTHH:MM:SSZ` (UTC). Booleans are 0 or 1.

## Schema

| Table | Purpose and main columns |
|---|---|
| `workstreams` | One row per thing you drive. `id`, `title`, `category`, `status`, `status_text`, `status_reason`, `health`, `confidence`, `priority`, `waiting_on` (people, comma separated), `waiting_reason`, `next_step`, `owner`, `session_label`, `session_id`, dates (`started_on`, `target_date`, `last_activity`, `next_review`, `closed_on`), `problem`, `outcome`, `benefit`, `quarter`, effort and cost (`estimate_days`, `actual_days`, `tokens_used`, `ai_cost_usd`, `human_hours`), data handling (`data_class`, `boundary_ok`, `security_review`, `audit_relevant`), delivery (`repo`, `environment`, `deploy_state`, `last_deploy_sha`, `monthly_run_cost`), `comms_rules`, parking (`parked`, `parked_reason`, `parked_by`, `parked_on`), `details`, `created_at`, `updated_at` |
| `items` | To-dos, asks and follow-ups. `ws_id`, `title`, `kind`, `priority`, `owner`, `due`, `status`, `source`, `source_link`, `created_by`, `effort`, `tokens`, `closed_reason`, `closed_at`, and (schema 6) `roa_worth`, `roa_chance`, `roa_hours`, `roa_undo`, `roa_know`, `roa_opens`, `actual_hours` (see [ROA.md](ROA.md)) |
| `messages` | Drafts and sent messages. `ws_id`, `to_person`, `channel`, `subject`, `body_path`, `status`, `approved_by_quote`, `approved_in`, `sent_at`, `thread_link`, `reply_summary`, `reply_at`, `nudge_count`, and (schema 9) `expects_reply` (1, or 0 for a broadcast), `last_nudge_at`, `next_chase` (the date the next chase is due) |
| `stakeholders` | People per workstream. `person`, `role`, `last_contact`, `contact_channel`, `notes`. Unique on (`ws_id`, `person`, `role`). |
| `approvals` | Sign-offs. `item`, `approver`, `type`, `asked_on`, `status`, `evidence_link`, `decided_on`, `notes` |
| `decisions` | `question`, `options`, `recommendation`, `decided_by`, `decided_on`, `quote`, `status` |
| `dependencies` | What blocks what. `item_id`, `blocked_by_ws`, `blocked_by_person`, `blocked_by_text`, `since`, `type`, `resolved_on` |
| `sessions` | Claude Code sessions. `session_id` (primary key), `uuid`, `account`, `title`, `ws_id`, `model`, `started`, `last_active`, `state`, `tokens`, `cost_usd`, and (schema 5) `item_id`, `cwd`, `branch`, `link_source` (`work`, `key`, `repo` or `manual`, checked by the write path; the table has no CHECK for it). See [SESSIONS.md](SESSIONS.md) |
| `runs` | Workflow and agent runs. `run_id` (primary key), `ws_id`, `kind`, `name`, `agents`, `tokens`, `duration_s`, `result_path`, `started_at`, `status`, and the routing columns `model`, `work_class`, `attempt`, `outcome` (`pass`, `fail`, `partial`) |
| `deploys` | `app`, `env`, `sha`, `method`, `at`, `verified`, `check_text` |
| `risks` | `risk`, `likelihood`, `impact`, `mitigation`, `owner`, `status` |
| `commitments` | `who`, `what`, `to_whom`, `by_date`, `status`, `source_link` |
| `suggestions` | What `trk tick` raises. `ws_id`, `item_id`, `msg_id`, `approval_id` (all optional links), `kind`, `title`, `detail`, `action`, `route_model` (`haiku`, `sonnet`, `opus`, `fable`), `comms` (0 or 1: the action is a message), `dedupe_key` (unique), `status` (`open`, `accepted`, `dismissed`, `done`, `expired`), `snooze_until`, `source`, `created_at`, `updated_at`. Kinds: `stale`, `due_soon`, `overdue`, `waiting_too_long`, `nudge_due`, `approved_not_sent`, `no_reply`, `blocker`, `approval_stuck`, `spec_ready`, `over_limit`. |
| `refs` | (schema 8) The outside things a workstream depends on, for the row check. `ws_id`, `item_id`, `kind` (`work_item`, `change`, `doc`, `message`, `meeting`), `ref` (unique per workstream), `url`, `title`, `source`, `state` (`open`, `in_review`, `blocked`, `done`, `cancelled`, `unknown`), `raw_state` (the tool's own word), `checked_at`. Ingest `evidence` writes it through the source's `state_map`; no tool is named in code. A check (`record_check` in `trk/cli.py`) writes it through the same `update_row` and `create_row` and appends to `checks`. `export --redact` drops `url`. |
| `checks` | (schema 10) One append-only row per saved check of a ref (`trk check`, or ingest evidence with `via`). `ts`, `ws_id`, `ref_id`, `ref`, `prev_state`, `state`, `raw_state`, `verdict` (`first`, `confirmed`, `changed`, `reopened`), `via` (how the source was read), `actor`, `session_id`. Triggers refuse UPDATE and DELETE. `trk q checks_due` reads the last `ts` per ref. `export --redact` drops `via`. |
| `misses` | (schema 10) A wrong claim the user corrected (`trk miss`). `ts`, `ws_id`, `item_id`, `claim`, `truth`, `type` (`already_done`, `missed_reply`, `stale_state`, `wrong_person`, `wrong_fact`, `other`), `source` (a config source), `since`, `days_wrong`, `caught_by` (`user`, `check`), `actor`, `session_id`. `export --redact` drops `claim` and `truth`. |
| `facts` | (schema 11) Small clean notes that outlive tasks (`trk fact`, see [FACTS.md](FACTS.md)). `ts`, `part` (from the config key `parts`), `kind` (`decided`, `learned`, `dropped`), `text`, `words`, `proof`, `picture`, `ws_id`, `replaced_by` (the newer fact), `retired_why`, `actor`, `session_id`. One row and no event per save. Triggers keep only current facts (not replaced, not retired) in the `search` index. `export --redact` drops all rows. |
| `worktrees`, `claims`, `cursors` | (schema 15) The board for agents: see [AGENT-BOARD.md](AGENT-BOARD.md). A worktree row has `path`, `repo`, `branch`, `base`, `head`, `state` (`open`, `kept`, `removed`), `reason`, `landed_into` and `landed_how` (the JSON keys `into` and `how`), `origin` (`made`, `seen`) and `holder`. Not in `trk export`. |
| `events` | Append-only log. `ts`, `ws_id`, `item_id`, `actor`, `session_id`, `kind`, `text`. Every write adds one. |
| `notes` | Static markdown blocks that `trk render` appends, and a few settings (below). `key`, `body`, `ord` |
| `search` | FTS5 virtual table (`porter unicode61`) kept up to date by triggers on workstreams, items, messages, decisions and events. |

Some `notes` rows are settings or caches, not prose. `trk render` skips them:

| Key | Holds |
|---|---|
| `me` | Your name, when neither `TRK_ME` nor the config set one (`trk demo` writes `Alex`) |
| `autopilot` | JSON overrides for the tick limits (`stale_days`, `wait_days`, `nudge_gap_days`, `max_nudges`, `due_soon_days`, `approval_days`) |
| `prices` | JSON overrides for the model price table |
| `usage_cache` | File size and time per transcript, so `usage-sync` skips unchanged files. Changed prices clear it. |
| `category_icons` | JSON map of category to mark |
| `last_tick`, `tick_schedule` | When the last check ran, and a free-text schedule shown in the app |
| `legend` | Text that `trk render` puts at the top of the markdown snapshot |
| `roa` | Accepted and dismissed estimate factors per category, from `trk learn` |

Foreign keys and indexes cover every `ws_id`, plus `status`, `priority`, `due`, `last_activity` and the other columns the views filter on.

Fixed lists (statuses, priority, health, item kind, message status, approval status and so on) are SQL `CHECK` constraints. Five lists come from your config and are checked in Python when you write, not in SQL, so you can change them without a migration: workstream `category`, item `source`, approval `type`, message `channel` (config key `channels`) and deploy `method` (`deploy_methods`).

Two config keys change behaviour beyond lists. `due_group_min` (default 0, off) lets the tick raise one `due_soon` suggestion for that many workstreams of one category on one target date (dedupe key `due_soon:workstreams:group:<date>:<category>`). `done_needs_proof` (default false) gates a write: when true, `update_row` and `create_row` call `require_proof` before a workstream gets the status `done`, so the CLI, ingest and the API share one check. It reads `refs`, `checks` and `decisions` and changes no schema.

## One write path

The CLI, `trk ingest` and the HTTP API all call `create_row` and `update_row`. These check every field name against the table's columns, coerce types, validate dates and fixed lists, refuse read-only columns, and write an event in the same transaction (`BEGIN IMMEDIATE`). So the three entry points have the same rules and every change is logged. Writes do not render `TRACKER.md`; `trk render` and `trk ingest` do.

## Views

Each view is one SQL query with bound parameters; the same code serves `trk q <name>` and `GET /api/views/<name>`. Definitions are in `views()` in `trk/cli.py`. "Me" comes from `TRK_ME`, then the config, then the `me` note, then the OS user. It is matched with `LIKE` using `ESCAPE`, so a name with `%` or `_` matches literally. The list of views and their meaning is in the [user guide](USER-GUIDE.md#views). A dependency is open (`OPEN_DEP_SQL`) until `resolved_on` is set or the workstream named in `blocked_by_ws` is `done` or `closed`; `trk show`, `trk ls`, `trk q ready` and `trk lint` (rule `dependency_circle`) all use that one definition.

## Autopilot, routing and usage

These three commands are plain functions in `trk/cli.py`. None calls a model or the network.

- **`tick`** (`collect_suggestions`, `tick`). Runs the rules over the live rows and upserts into `suggestions` inside one `BEGIN IMMEDIATE` transaction. A dry run rolls back. The key `kind:table:id` makes a suggestion unique, so a repeat run adds nothing. A suggestion whose cause is gone becomes `expired` (or `done`, if you accepted it). A returning cause reopens it. A dismissal holds for 7 days. Limits come from the `autopilot` note. Rows that are parked, done or closed raise nothing, and `comms_rules` blocks the ones that need a message. A tick that changes anything writes one event.
- **`route`** (`classify`, `route`). Maps a work class or free text to a model with `DEFAULT_WORK_CLASSES` and `CLASS_WORDS`, plus the config key `work_classes`. It raises the tier on a later attempt, caps `fable` at `FABLE_CAP` (2) running runs, and steps down after 3 passes in `runs`.
- **`usage-sync`** (`usage_sync`). For each session with a `uuid` it reads `~/.claude/projects/*/<uuid>.jsonl` and the subagent transcripts, keeps the fullest line per `message.id`, prices tokens from `DEFAULT_PRICES` (dated; the `prices` note overrides it) and writes `tokens` and `cost_usd` on the session. Dated model ids use the base price; unknown models count tokens only. The `cost_by_ws` view sums sessions per workstream.

## OpenSpec

`trk/openspec.py` (stdlib only, read only) reads a workstream's `openspec/` folder: `spec_root` resolves the `repo` path, `summary` lists changes, tasks, specs and archived changes, and `validate` runs `openspec validate` on request. `trk spec` prints it, `collect_suggestions` uses it for `spec_ready`, and `GET /api/ws/<id>` returns it as `spec`. The module is imported lazily, only when some repo is a local path. See [OPENSPEC.md](OPENSPEC.md).

`trk/roa.py` (stdlib only, lazily imported, no import of `cli`) holds the return-on-attention formula, the Fund/Later/Cut call, the budget line and the weekly estimate note. The commands `trk roa` and `trk learn`, `GET /api/roa`, `POST /api/roa/learn` and the `over_limit` tick rule call it; the item fields go through `create_row` and `update_row` like any other. See [ROA.md](ROA.md).

`trk/links.py` (stdlib only, read only, lazily imported) decides which item a session belongs to: `find_keys`, `item_keys`, `git_branch` (reads `.git/HEAD`, no subprocess) and `resolve`. The commands that store a link (`trk work`, `trk hook`, `trk link`, the `usage-sync` backfill, `PATCH /api/sessions/<id>`) all go through `link_session` in `cli.py`, which uses `update_row` and logs one event. See [SESSIONS.md](SESSIONS.md).

## HTTP API (`trk ui`)

`ThreadingHTTPServer` from the standard library, bound to 127.0.0.1. Default port: the first free one from 7317 on.

| Request | Returns |
|---|---|
| `GET /` | `trk/ui/index.html` |
| `GET /ui/<file>` | Static files from `trk/ui/` |
| `GET /api/board` | `{workstreams, counts: {by_status, by_category, by_priority}, views: {name: n}, generated_at, config: {me, product_name, categories}, category_icons, last_tick, tick_schedule}`. Each workstream has `wait_people`, `wait_me`, `tokens` and `cost_usd`, `question` (its first open decision) and `cover` (the path of its first picture) and omits `details`. |
| `GET /api/roa` | The ranked items, the budget line and the weekly estimate notes (what `trk roa --json` prints). Read only |
| `POST /api/roa/learn` | Accept or dismiss a weekly estimate note |
| `GET /api/sessions[?unlinked=1]` | Sessions, newest first, at most 100, with `candidates` for the unlinked ones. `unlinked=1` here means no item (a session with a workstream but no item is still listed, so the app can offer item links); the CLI's `--unlinked` also needs no workstream. Read only |
| `PATCH /api/sessions/<id>` | Link or unlink by hand: only `item_id` and `ws_id` (integer or null). Sets `link_source=manual`, actor `ui` |
| `GET /api/ws/<id>` | The workstream (with `details`), its `spec` summary (or null), its items, messages, stakeholders, approvals, decisions, dependencies, deploys, risks, commitments, sessions and the last 50 events. When [verified archive links](SESSIONS.md) exist, optional `traces` gives their count and up to five rows with provider, event, message range and evidence type. The browser receives no transcript or archive identifiers. |
| `GET /api/views/<name>` | Rows of a view (`autopilot` returns the open suggestions) |
| `GET /api/suggestions?status=&ws=` | Open suggestions by default (snoozed ones carry `snoozed: 1`); `status=all` or a status name; `ws` filters by workstream |
| `GET /api/list/<table>?status=&ws=` | Rows of `items`, `messages`, `approvals`, `decisions`, `risks`, `deploys`, `commitments`, `dependencies` or `stakeholders`, with the workstream title |
| `GET /api/events?limit=&before=&ws=` | The log, newest first |
| `GET /api/file?path=` | Text of a draft or note (see guards) |
| `GET /api/media?path=NAME/rel/path` | A picture or video of a media folder, with an ETag and one `Range` (see guards) |
| `GET /api/search?q=` | `[{kind, ref, title, snippet}]`: all the words (prefixes) first, then content words as whole words, ranked by how many differ; part_words add facts by part; facts first, events last |
| `GET /api/facts` | `{parts: [{name, count, cover}]}` in config order |
| `GET /api/facts?part=NAME` | `{part, facts, older, tasks}`; 404 for an unknown part |
| `GET /api/stream` | Server-Sent Events: `event: version` first (a hash over trk/ui/**; a page left open reloads when it changes), then `event: change` when the data changes |
| `POST /api/ws`, `PATCH /api/ws/<id>` | Create or update a workstream |
| `POST /api/items`, `PATCH /api/items/<id>` | Create or update an item |
| `POST /api/messages`, `PATCH /api/messages/<id>` | Create or update a draft |
| `POST /api/events` | Add a note: `{text, kind?, ws_id?, item_id?}` |
| `PATCH /api/decisions/<id>` | Answer a question, or take the answer back: only `status`, `quote`, `decided_by` and `decided_on` |
| `PATCH /api/suggestions/<id>` | Accept, dismiss or snooze: only `status` and `snooze_until` are allowed, anything else is an error |
| `POST /api/tick` | Run the check now. Takes no body (an empty `{}` is fine). Returns the counts: new, reopened, still open, expired, done |
| `PATCH /api/category-icons` | `{category, icon}`: set a category's mark. `icon: null` clears it. The icon must be one of the 24 known names |

Writes use the same validation as the CLI and log the actor `ui`. Errors return `{"error": "..."}` with a 4xx code. PUT and DELETE return 405, and so does a wrong method on a known write path (for example `POST /api/suggestions`). Nothing in the API deletes rows. The three new write endpoints go through the same `Host`, `X-Trk` and JSON content-type checks as the others, and their bodies are checked field by field: unknown fields fail.

## Security guards

- Binds to 127.0.0.1 only.
- Every request except the sign-in page needs the session cookie `trk_<port>` (HttpOnly, SameSite=Strict). The browser gets it from `GET /?t=<token>`; the token is in `.trk-ui-token` next to the database (mode 0600), so another local user or process that can reach 127.0.0.1 but cannot read your files gets 403.
- Every response sends a strict Content-Security-Policy (`script-src 'self'`, `frame-ancestors 'none'`) and `X-Frame-Options: DENY`.
- Idle connections time out after 30 s; at most 12 `/api/stream` connections are open at once, and each ends after 10 minutes (EventSource reconnects).
- The `Host` header must be `127.0.0.1:<port>` or `localhost:<port>` (blocks DNS rebinding).
- Writes need `Content-Type: application/json` and the header `X-Trk: 1`, which a cross-site form post cannot send. No CORS headers are set.
- Request bodies are limited to 2 MB.
- `/ui/` serves only files inside `trk/ui/` (real paths are compared, so `..` and symlinks cannot escape).
- `/api/file` reads only `.md` and `.txt` files under `drafts/`, `notes/` and `docs/` next to the database, up to 256 KB, with the same real-path check.
- `/api/media` sends only png, jpg, webp, gif, mp4, webm and mov files, up to 500 MB, in chunks, from the folders of `media_dirs` and `media/` next to the database, with the real-path check. `media.valid` and `mediaSrc` in `js/md.js` hold the same path rule; the page builds a picture's address nowhere else.
- Responses send `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.
- SQL values are bound parameters. Table and column names come from fixed tables or checked against `PRAGMA table_info`.

See [SECURITY.md](../SECURITY.md) for the threat model.

## Live refresh

`GET /api/stream` opens a Server-Sent Events connection. The server holds its own SQLite connection and checks `PRAGMA data_version` every 700 ms. That value changes whenever another connection (the CLI, a second process) commits a write. On a change the server sends `event: change`; every 14 seconds of quiet it sends a keepalive comment. The browser then refetches `/api/board` and the open panel, and patches rows in place so the cursor, scroll position and focus stay put. No polling of the data itself, and no file watcher.

## The UI

Plain ES modules, no framework, no CDN, no build step. `app.js` holds the wiring; `js/state.js` the store and helpers, `js/list.js` the list, board and Autopilot views, `js/panel.js` the detail panel, `js/roa.js` the Portfolio view, `js/rows.js` per-view rows and captions, `js/sidebar.js` the resizable sidebar, `js/md.js` the markdown renderer (it escapes everything and allows http, https and mailto links only), `js/media.js` the large view of a picture, `js/story.js` the Overview's question card, picture strip and covers, `js/drag.js` drag and drop, `js/ui.js` menus, toasts and dialogs, and `icons.js` the icons and the 24 category marks. System fonts, so it works offline. Routing is the URL hash (`#/view/needs_me`, `#/view/autopilot`, `#/cat/<slug>`, `#/ws/<id>`, `#/drafts`, `#/log`, `#/cost`, `#/view/portfolio`). Writes are optimistic with rollback and an undo stack. Colours come from CSS tokens with light and dark sets; Layout uses container queries, so the same code fits a full window, a narrow side pane and a phone. There are no global keyboard shortcuts. `make ui-check` runs a contrast check over the token pairs, an audit that bans stray hex colours, `transition: all` and gradients, and the tests of the renderer and the story of a row (`md-test.mjs`, `story-test.mjs`). `trk/ui/walkthrough.mjs` is a mouse walkthrough that needs Chrome and is not part of `make ci`.

## Tests

`tests/test_trk.py` runs on a temporary database in about a second. It covers config, write-time validation, views, ingest, demo data, paths and the HTTP guards. `tests/test_mutation_kills.py` holds tests written to kill mutants. `make fuzz` adds property tests (hypothesis) for the CLI and the API; `make mutate` runs mutation tests (mutmut); `make coverage` measures coverage. The tests cover tick rules, routing, usage-sync, the "me" order, the demo and the guards of every write endpoint.
