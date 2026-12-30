# User guide

- [Concepts](#concepts)
- [The app](#the-app)
- [Command reference](#command-reference)
- [Config file](#config-file)
- [Autopilot](#autopilot)
- [Check before you ask](#check-before-you-ask)
- [Model routing and cost](#model-routing-and-cost)
- [Working with Claude Code](#working-with-claude-code)
- [Optional connectors](#optional-connectors)
- [Data and privacy](#data-and-privacy)
- [FAQ and troubleshooting](#faq-and-troubleshooting)

trk runs on its own. It needs Python 3.9 or newer and nothing else: no issue tracker, no hosted service, no account. Tools like Linear, Jira, Slack or Notion are optional sources that a Claude Code session can read for you. See [Optional connectors](#optional-connectors).

## Concepts

**Workstream.** One thing you are driving: a project, a topic, a recurring duty. It has a title, category, status, priority, health, who it is waiting on, a next step and dates. Workstream ids are plain numbers (`1`, `2`, ...).

**Item.** A small to-do, ask or follow-up that belongs to a workstream. Written `item:<id>`. Kinds: `ask`, `todo`, `followup`, `approval`, `decision`, `review`. Status: `open`, `waiting`, `done`, `dropped`.

**Draft (message).** Text you may send to someone. trk never sends. A draft is a row in `messages` that points at a text file in `drafts/`. Status goes `draft`, `approved`, `sent`, `replied`. Approval stores the exact words you used (`approved_by_quote`). Written `msg:<id>`.

**Approval.** A sign-off you need from someone (legal, privacy, security, a manager, finance and so on) before a workstream can move. Status: `pending`, `approved`, `declined`, `withdrawn`. Written `approval:<id>`.

**Waiting.** A workstream can wait on one or more people (`waiting_on`, for example `Priya, Sam`) and carry a short reason (`waiting_reason`, for example `estimate`). The app shows each person as a chip, with your own chip marked, and the reason on a line below.

**Suggestion.** A prompt from autopilot: "this has gone quiet", "nudge Priya", "approved but not sent". Suggestions are rows in their own table, made by `trk tick`. See [Autopilot](#autopilot).

**Event.** An entry in an append-only log. Every write by the CLI, the app or ingest adds one, with who did it (`actor`), when, and what changed. You can add a dated note with `trk event`. Each event has a short, stable reference, `e` plus its id (for example `e588`). Write `e588` or `#e588` in a next step, a status reason, an item title or a message subject, and the app shows it as a link to that event in the timeline. `trk timeline <ws-id>` lists a workstream's events, newest first.

Also stored: stakeholders, decisions, dependencies, risks, commitments, deploys, sessions and runs (Claude Code sessions and agent runs, with tokens, cost and, for runs, the model, work class, attempt and outcome). Add them with `trk add <table>`.

**Status.** `in_progress`, `blocked`, `waiting`, `stale`, `parked`, `done`, `closed`.

**Done and closed.** The two end states mean different things:

- `done`: the work was delivered. Done items count in return on attention (`trk learn`).
- `closed`: the work was superseded, dropped or taken over by someone else. Put the reason in `status_reason`. A closed row does not count as delivered: `trk learn` leaves out the items under it. `trk set` and `trk add` print a warning (not an error) when a workstream is set to `closed` without a `status_reason` in the same command.
**Priority.** `P1`, `P2`, `P3` (default `P3`).
**Health.** `green`, `amber`, `red`.

**Parked.** You decided to leave it alone for now. A parked workstream is hidden from the lists and views, and Claude must not raise or chase it until you unpark it.

**Snooze.** Set `next_review` to a future date. The workstream drops out of `needs_me` until then.

### Views

A view is a saved query. Run one with `trk q <name>`. The app shows the same views in its sidebar.

| View | What it shows |
|---|---|
| `needs_me` | What only you can move: your open items, drafts waiting for you, approvals addressed to you, and workstreams waiting on you that are urgent (P1 or P2, a date inside two working days, or an open decision). Parked, finished and snoozed rows are left out. |
| `my_backlog` | Workstreams waiting on you that are not urgent. Together with `needs_me` this covers everything waiting on you. |
| `due_soon` | Items, targets and reviews dated within the next two working days (or already late). |
| `stale` | Live workstreams with no activity for more than 3 days, and items open for more than 3 days with no event. |
| `waiting_on_others` | Waiting or blocked workstreams where someone else holds the next move. |
| `drafts_pending` | Drafts that are not sent yet (`draft` or `approved`). |
| `sent_no_reply` | Sent messages with no reply, with age in days. |
| `parked` | Parked workstreams and messages. |
| `approvals_pending` | Approvals still open. |
| `commitments_open` | Promises made that are still open. |
| `decisions_open` | Decisions not made yet. |
| `cost_by_ws` | Tokens, AI cost and days per workstream. |
| `autopilot` | Open suggestions from `trk tick`, most urgent first. Snoozed ones are left out until their date. |
| `checks_due` | Refs that are not settled (not `done` or `cancelled`) on live, unparked rows, whose last saved check is older than the limit for their kind, or that were never checked. Never-checked first, then oldest. Columns: `ref`, `kind`, `source`, `state`, `last_checked`, `age_days`, `limit_days`. The limit is 7 days unless the config key `check_days` says otherwise. Only a saved check counts (see [Saved checks](#saved-checks-and-recorded-misses)); a state set by hand or proposed by ingest without `via` does not. Command line only. |
| `backlog` | All live work in execution order, with held rows last and a hold reason. Run `trk groom 42 19` to move those tasks to the front within their respective priorities. Other ranked tasks retain their relative order. Ranks use steps of ten. Edit Queue rank in the task panel or use `trk set 19 queue_rank=15` to insert between 10 and 20. Clear with `queue_rank=`. Ready position is global across groups. On proof-required boards a checked work item moving from done to open returns its completed ticket to the queue with the same rank. Explicit Done sign-offs, closed and parked work stay unchanged. Check deadlines before grooming as explicit ranks precede dates. |
| `ready` | Live rows that nothing holds: no open dependency, no open question (a decision with the status `open`), no person named in `waiting_on`, and no live [claim](AGENT-BOARD.md#claims) of another agent. Waiting and blocked statuses also hold work, even without a name. Ordered by priority, then manual queue rank (unset last), then `target_date` (none last), then id. Columns: `kind`, `id`, `ws_id`, `title`, `status`, `priority`, `target_date`, `next_step`. A dependency is open until `resolved_on` is set, or, when it names a `blocked_by_ws`, until that workstream is `done` or `closed`. |
| `review_rows` | Live workstreams that need a row check (see [Row check](#row-check)). The `reason` column names each cause: `idle`, `items all closed`, `refs all closed`, `refs partly closed`, `ref not checked`, `next step unchanged`. `open_refs` lists the refs that are not closed. Snoozed rows are left out. Command line only for now: the app's sidebar does not list it. |
| `unclear` | What a reader did not follow: notes that start with `Not clear: ` (the button in the app writes them), newest first, until a newer note on the row starts with `cleared:`. |

"Me" is the name in your config (see below). A row matches when its owner, approver or waiting-on text contains that name.

## The app

Start it with `trk ui --open`. It listens on 127.0.0.1 only, and opens a sign-in link (`http://127.0.0.1:7317/?t=<token>`); the browser keeps a cookie, so later visits to `http://127.0.0.1:7317/` work. `trk ui --url` prints the link again. The token lives in `.trk-ui-token` next to the database (owner-only); delete that file to sign every browser out. The page title shows the count of things that need you. Everything is done with the mouse; the only keys that do anything are Esc (close the open menu, panel or dialog), Enter (confirm a text field), Tab, and Left and Right on the sidebar's drag handle while it has focus.

![Board view](screenshots/board.png)

**Sidebar.** A search box at the top. Below it the views with live counts (including Autopilot), then your categories (count, a mark and the worst health dot), then Drafts, Approvals, Decisions, Risks, Log and Cost. Click the search box to search everything and to quick-add: type text, then choose "Add item", "Add note" or "New workstream". On a wide window, drag the right edge of the sidebar to resize it (double-click the edge to reset). Use the sidebar button in the header to hide it fully and bring it back. The browser remembers both.

**Category icons.** Each category has a small abstract mark (24 to choose from; none carries a meaning). Right-click a category in the sidebar and choose "Change icon..." to pick another. The choice is stored in the database, so it is the same in every browser.

**List view.** One row per workstream. Group by category, status, priority or (when a row has one) section from the header. A row with a picture shows its first one. Click a row to open its panel. In the Needs me view, rows are grouped by the reason they need you.

**Board view.** Switch with the List / Board toggle in the header. One column per status: In progress, Waiting, Blocked, Stale, Done. Choose Category, Priority or Section in the header for columns of that kind instead. Cards show title, priority, health, who it waits on and the due date.

**Waiting chips.** A row that waits on people shows one chip per person, and your own chip is marked. The reason (`waiting_reason`) sits on a line under the title. Each list view has its own columns and captions, so Needs me shows why a row needs you and Waiting shows who holds it and for how long.

**Autopilot page.** Open Autopilot in the sidebar. Suggestions are grouped by what they ask of you: Blocked, Ready to send, Nudges due, Stuck approvals, Due soon, Gone quiet and No reply yet. Each row has a main button (for example "Draft nudge" or "Mark sent"), a snooze menu (tomorrow, 3 days, next Monday) and a dismiss button. Every action has an Undo toast. The header shows when the last check ran and a button to run one now. The check is the same as `trk tick`.

**Drag and drop.**
- On the board, drag a card to another column to set its status. A toast offers Undo.
- In a grouped list, drag a row to another group to set that field.
- Drop a row on a sidebar category to change its category.
- Drop a row on Parked to park it. You are asked for a reason.

**Right-click menu.** Right-click any row or card (or press the "..." button on hover; on a phone, long-press). Open, Open full page, Status, Priority, Waiting on, Due date, Snooze, Add item, Add note, Copy link, Park or Unpark, Mark done. Right-click an item in the panel for Mark done, Edit, Set owner, Set due. Right-click a draft for Mark approved, Mark sent, Log reply, Copy text. Right-click a sidebar category for Open or New workstream here.

**Select several.** Tick the checkbox that appears on hover. A bar at the bottom lets you change status, priority, waiting on, snooze or park them all at once.

**Detail panel.** Opens beside the list. Tabs: Overview, Items, Drafts, People, Approvals and decisions, Deps and risks, Deploys, Timeline. Edit the title, next step and every property in place. Add an item or a note. Mark an item done. For a draft, the panel shows "Approved is not sent": the app records approval (it asks for your exact words) and "Mark sent" and "Log reply", but it never sends anything. Draft text, notes and the long `details` history are shown as markdown (headings, lists, bold, code, tables and links). The renderer is built in, escapes everything and opens only http, https and mailto links. Text boxes grow as you type. Drafts are grouped by workstream, and so are approvals.

**Overview.** The story of the row: an open question, the problem, its pictures, the long text (`details`), the outcome, then the properties; in the panel the empty ones fold into one line. When the first line of `details` is a markdown heading, it is the title of that section.

**Questions.** An open decision on a row shows on top of its Overview as a card. Click an answer and it is saved: the decision becomes `decided`, by you, today, with your answer as its `quote`. You can add a word first, or type another answer and press Save. Undo takes it back. Write `options` with one answer on each line (or on one line, with `;` between them); a picture in an option shows above its button. The `recommendation` shows as "My pick".

**Pictures and videos.** `![caption](NAME/path.png)` alone on a line of a problem, an outcome, details, a decision or a note shows as a picture; several lines in a row show side by side. Click one to see it large. NAME is a media folder: `media` (next to the database) or one from the config key `media_dirs`. Types: png, jpg, jpeg, webp, gif, mp4, webm, mov. A path has only letters, digits and `. _ - , @ + = ~`. A web address never shows as a picture.

**Not clear.** When you do not follow a row, press Not clear and say what. The view `unclear` collects these for whoever writes the board; Clear now, or a note that starts with `cleared:`, ends it.

**Timeline.** The Timeline tab in the detail panel shows the row's events, newest first, grouped by day ("Today · Thu 3 Dec", "Yesterday · ...", then the date). Each event shows its time, its text, its kind and actor, and its reference (`e588`). Click the reference to copy it. Facts show by default. Field changes (for example "priority: P3 -> P2") are hidden; the "Show field changes" button shows them and says how many there are. Two menus filter the list by actor and by kind. Add a note at the top of the tab.

**Event references.** `e588` or `#e588` in a next step, a status reason, an item title or a message subject shows as a link. Click it to open the row's Timeline tab, scroll to the event and highlight it. If the event belongs to another row, that row opens. A filter that hides the event is cleared.

**One action in the next step.** The next step is for the one thing to do next. History goes in the timeline. When you edit a next step that holds more than one dated clause (for example "30 Nov: kickoff done. 3 Dec: confirm the window"), a hint under the text box offers "Move history to the timeline?". Its button adds each older clause as a note on the timeline (oldest first, with the text "From the next step: ...") and keeps only the newest clause, with any text before the first date. The moved notes get the time of the move; their date stays in their text. Undo on the toast puts the old next step back; the notes stay, because the log is append-only. The hint never blocks a save.

**Undo.** Every change shows a toast with Undo. The app updates at once and rolls back if the write fails.

**Side pane.** The layout follows the width of the window, so it works in a narrow browser pane next to Claude Code. Below about 560 px it switches to a phone layout with a bottom tab bar, and the board stacks its columns.

**Themes and density.** Follows your OS light or dark setting. Choose a theme and a row height (30, 36 or 44 px) from the search popover; the browser remembers it.

**Live refresh.** The app listens to the server. When the CLI, ingest or Claude writes to the database, the page updates within a second without losing your place.

### Short lists

- **Eight lines at most in each sidebar section.** Views, Categories and Notes follow one rule. A longer section keeps its first lines and puts the rest under one closed "More" line (a click opens it, and the open lines are remembered in the browser). Notes with many parts show one closed line for each group, or one line "Notes" that leads to the overview (see [FACTS.md](FACTS.md)). Arriving at a line inside a closed group opens that group once.
- **Earlier.** In All workstreams and in a category, `done` and `closed` rows are not in the list; they sit under a closed "Earlier" part after it, newest first, and a filter opens it. They are not counted in the header number. The decisions page shows the open decisions first and the answered ones (`decided`, `reversed`) under a closed "Earlier". The board keeps its Done column. No data changes.
- **The log tells the story.** On the Log page a run of field changes of one workstream on one day is one line (`changed status, next step and 2 more`) that opens to show each change; the button at the top shows every change at once. `trk log` does the same on the command line (`--all` for every change).


## Command reference

Every command finds the board in this order: `$TRK_DB`, the nearest `tracker.db` in the current folder or a parent (up to your home folder), then the default that `trk init` recorded (`~/.config/trk/default`), then `./tracker.db`. Read commands accept `--json`. Exit codes: 0 ok, 1 runtime error, 64 usage error. An error is one line on stderr. It shows the right form of the command and the nearest name of a command, field or value. When stdout is a pipe or a file, the same line goes to stdout too, because a pipe hides the exit code; with `--json` that is one object, `{"error": ".."}`. With `2>&1` the error is written once.

Run `trk help` for the short list, `trk help <command>` (or `trk <command> --help`) for one command, and `trk help --all` for every command.

Every list (`ls`, `q`, `log`, `timeline`, `search`, `facts`) takes three options. `--limit N` is the number of rows (0 = all). `--fields a,b` prints only those fields. `--width N` is the number of characters of a long text (0 = whole). Text stops at 30 rows (`ls` 50, `search` 10) and the last line says what is left, for example `(12 more: --limit 0; a text with … is cut: --width 0)`. `--json` has all rows and whole texts unless you give `--limit` or `--fields` (`log` has the newest 100, `search` the best 30, as before). For an agent, `trk q ready --json --limit 5 --fields id,title,next_step` costs a small part of the whole list.

Texts from the board can come from anywhere, so trk treats them as data. `trk brief`, `trk log`, the hook and the prompt of `trk work` say so. In text output each board text stays on one line, a tag such as `<system>` loses its first bracket, and invisible characters are dropped. `--json` and the database keep the exact text.

Some other names work: `note` is `event`, `list` is `ls`, `update` is `set`, `events` is `timeline` (or `log` with no id), `event add 5 ".."` is `event 5 ".."`, and the fields `cat=` and `pri=` are `category=` and `priority=`. `close` is `done`, with the same gates; use `trk set <id> status=closed status_reason=".."` for dropped work.

Targets: `49` is workstream 49. Other tables use a prefix: `item:12`, `msg:3`, `approval:2`, `decision:1`, `risk:4`, `commitment:2`, `deploy:1`, `dep:1`, `stakeholder:1`, `session:<id>`, `run:<id>`.

| Command | What it does |
|---|---|
| `trk init [--default]` | Create or upgrade the database in place. Safe to repeat. Records the board as the default tracker when none is set; `--default` replaces it. |
| `trk demo [--force]` | Create the database if needed and add sample workstreams, items, drafts, approvals, events, costs and playtest cards. Write missing sample files to `drafts/`. Print the total number of workstreams on the board. If the board already has workstreams, TRK refuses to add sample rows unless you specify `--force`. |
| `trk ls [--cat X] [--status S] [--stage S] [--pri P1] [--all] [--limit N] [--fields a,b] [--width N] [--json]` | List workstreams. Hides done, closed and parked ones unless `--all`. A row with an open dependency shows `[dep N]` after its title; `--json` adds `blocked_by` (a list, empty when nothing blocks the row). |
| `trk show <id> [<id> ...] --brief [--json]` | At most six short lines for each workstream: title, status and priority, the whole next step, what it waits on, the number of open items, the last event. Use this to read many rows in one call. |
| `trk show <id> [<id> ...] [--full] [--fields a,b] [--json]` | One workstream with its open items, messages, stakeholders, approvals, open dependencies (a "Blocked by" section, left out when there are none) and last 10 events. `--json` has the open dependencies under `blocked_by`. The next step is always whole. Any other text that is cut ends with `[+N: --full]`, and `--full` cuts nothing. `--fields next_step,status` prints only those fields, whole (also `open_items`, `blocked_by`, `last_event`). One id gives a JSON object, more ids give a list. |
| `trk brief <id\|item:id> [--json]` | What a worker needs to start: goal, problem, the whole next step, what holds the row, the claim, the worktrees and the last hand-back of [other agents](AGENT-BOARD.md) in one line each, open items, at most 4 facts, the last 3 notes, and the exact commands to read more and to report back. The commands name this board (`TRK_DB=..`), so a worker in another folder cannot write to another board; a program that wraps trk sets `TRK_PROG`. A fact is shown only when it is clearly about the row: it was saved on the row, the title or the goal says the name of its part, or it shares two words with them that few facts have. With none, one line says how to search. The long text (`details`) is left out, and so is every text of a row that is parked, ended or has `comms_rules`. |
| `trk q <view> [--limit N] [--fields a,b] [--width N] [--json]` | Run a view (see Views above). |
| `trk facts groups [--json]` | The parts by group (config key `part_groups`; parts in no group are under Other) with the count of current facts. |
| `trk facts groups --suggest [--n K] [--json]` | Propose groups for the parts from the words of their facts. Prints JSON to paste into the config, never writes it. |
| `trk add ws "<title>" [field=value ...]` | New workstream. Prints `ok workstreams <id>`. |
| `trk add item <ws> "<title>" [field=value ...]` | New item on a workstream. |
| `trk add msg <ws> to=<person> channel=<c> subject=<s> body_path=drafts/<file>.md` | Register a draft. Channels: `chat`, `email`, `docs`, `tracker`, `other`. |
| `trk add <table> [<ws>] field=value ...` | Other tables: `stakeholder`, `approval`, `decision`, `dep`, `deploy`, `risk`, `commitment`, `session`, `run`. For `session` and `run` give `session_id=` or `run_id=`. |
| `trk set <id or table:id> field=value ...` | Change fields. Unknown fields and bad values fail. Bumps `updated_at`, and `last_activity` for workstreams. `to=` works for messages. An empty value clears a field. The word `today` works in date fields. |
| `trk set <id or table:id> field+="<text>"` | Add a line at the end of a long text field (`next_step`, `details`, `status_text` ..). trk reads the old text inside the write, so workers that write at the same time all keep their text. A field with one value (status, priority, a date) refuses it. |
| `trk done <ws-id> [reason] --items close` | End the row and drop its open items in one step. `--items move=<other id>` moves them to another live row (not ended, not parked). It also works on a row that has ended already, and then changes only the items. Without `--items`, a command that ends a row says how many items are still open. |
| `trk done item:<id> [reason]` | Close an item (also `trk done <ws-id> [reason]` for a workstream). Use it for delivered work; for superseded, dropped or taken-over work use `trk set <id> status=closed status_reason="<why>"`. |
| `trk park <id> "<reason>" [--by NAME]` | Park a workstream. A reason is required. |
| `trk unpark <id>` | Unpark it. |
| `trk event <id or item:id> "<text>" [--actor X] [--session S] [--kind K]` | Add a dated note to the log. Kinds: `note`, `status`, `field`, `created`, `closed`, `sent`, `reply`, `deploy`, `decision`, `import`. Prints `ok e<id>`, the new event's reference. With `--kind reply` on a workstream (or one of its items), a message sent on that row whose recipient the text names is closed as replied: see [Replies and nudges](#replies-and-nudges). |
| `trk attach <ws-id> <file> "<caption>" [--as NAME]` | Copy a picture or video into `media/<ws-id>/` next to the database and add a note that shows it. `--as` gives the copy a name. It never overwrites a file. When preparing a worker prompt, TRK checks the digest suffix of each selected copy. A mismatch omits that path and adds a warning. Older names without a digest have no content check. Matching bytes do not establish design currency or human approval. |
| `trk nudge msg:<id> [--date YYYY-MM-DD] [--json]` | Record that you nudged a sent message. It sends nothing. It adds 1 to `nudge_count`, sets `last_nudge_at` and moves `next_chase` to `nudge_gap_days` working days after the date (default today). Prints `ok msg:7 nudge 2, next chase Fri 11 Dec`. It refuses a message that is not sent, one that has a reply, and one that expects no reply. |
| `trk timeline <ws-id> [--all] [--limit N] [--fields a,b] [--width N] [--json]` | The workstream's events, newest first, one per line: `e<id>  Thu 3 Dec 19:20  actor  text` (local time; the year shows when it is not this year). Field changes are hidden unless `--all`; a last line says how many. `--json` gives the rows with a `ref` field. |
| `trk ingest <file.json> [--actor X] [--session S] [--no-render]` | Apply a bulk update in one transaction (see below). Writes `TRACKER.md` afterwards unless `--no-render`. |
| `trk render [--out F]` | Write a markdown snapshot, `# Work tracker`, default `TRACKER.md` next to the database. It is generated; do not edit it. |
| `trk export --json [--redact]` | The whole board as JSON on stdout, including `checks` and `misses`. `--redact` drops parked workstreams, rows with `comms_rules`, workstream `details`, draft file paths, ref URLs, and the free text of checks and misses (`via`, `claim`, `truth`). |
| `trk ui [--port N] [--open] [--url]` | Serve the app on 127.0.0.1. Without `--port` it takes 7317, or the next free port when another board is open there. `--url` prints the sign-in link for the port where this board's page runs (it reads `.trk-ui-addr` next to the database) and exits. |
| `trk tick [--dry-run] [--json] [--record]` | Check the board and refresh the suggestions (see [Autopilot](#autopilot)). `--dry-run` shows what it would do and writes nothing. `--record` also stores the current UTC time in the note `autopilot.last_run`; `--json` includes `last_run` (that note, or null) and `sources_enabled` (from the config, or null). |
| `trk route <class or text> [--pri P1] [--attempt N] [--json]` | Which Claude model should do a job (see [Model routing and cost](#model-routing-and-cost)). |
| `trk usage-sync [--since YYYY-MM-DD] [--dry-run] [--json]` | Read Claude Code transcripts and record tokens and cost on sessions and workstreams. |
| `trk stats [--json]` | Row count per table and the database size. |
| `trk spec [<ws-id>] [--json] [--validate]` | OpenSpec progress for workstreams with a local repo. Read only (see [OPENSPEC.md](OPENSPEC.md)). |
| `trk work <item:N\|N> [--print\|--brief]` | Start a Claude Code session on an item, linked by evidence. `--brief` prints only the worker prompt without writing to the board. `--print` creates a session and prints the launch command (see [SESSIONS.md](SESSIONS.md)). |
| `trk sessions [--unlinked] [--limit N] [--json]` | Sessions, newest first, all of them unless `--limit` is set. `--unlinked` shows sessions with no item and no workstream, each with suggestions. The last line is `showing N of M sessions`. `--json` is a plain list. |
| `trk link <session_id> <item:N\|ws id>` / `trk link <session_id> --clear` | Link a session to an item or workstream by hand, or unlink it. |
| `trk hook` / `trk hook --install` | The Claude Code hook (reads one event on stdin) / print the settings snippet. Edits nothing. |
| `trk today [--json] [--max N]` | Your top actions for today, default 7 (see [Today](#today)). Read only. |
| `trk log [--ws ID] [--all] [--limit N] [--fields a,b] [--width N] [--json]` | The newest events of the board, newest first (30 in text, 100 in JSON). Consecutive `field` changes of one workstream on one day show as one line, for example `changed status, next step and 2 more`; `--all` lists every change. The database keeps every event. |
| `trk dupes [--json]` | Pairs of live workstreams (by title), and of current facts in one part, that say nearly the same: the test of `trk fact add` (half the content words shared), with the shared words as the reason. Only prints; nothing is merged. |
| `trk lint [--json] [--draft-days N] [--state-grace-min N]` | Board hygiene warnings (see [Lint](#lint)). Read only. Always exit 0. |
| `trk doctor [--json]` | Check the setup: which board it found and why, the schema, the hook or plugin, the row-check roles and the sources that fill them (information only), the last session, and the last tick. A warning (`warn`) is not a failure: the tick check warns when `trk tick` never ran or the last tick is more than 1 working day old (a Friday tick checked on Monday is fine). `--json` lists the names in `warnings`. Read only. Exit 1 when a check fails. |
| `trk doctor --board PATH [--json]` | Verify that the selected database matches the expected absolute path before opening it. Check the TRK schema and run SQLite's quick check and foreign key check in one read transaction. Skip host settings and hooks. Exit 1 on failure. For a [standalone backup](AGENT-INTEGRATIONS.md), use `TRK_DB=/restore/tracker.db trk doctor --board /restore/tracker.db --json`. |
| `trk add ref <ws> ref=<id> kind=<k> [state=<s>] [source=<name>] [url=..] [title=..]` | Add a ref to a workstream by hand (see [Row check](#row-check)). One ref per id per workstream. `trk set ref:<id> state=done` updates it; a state you give sets `checked_at` to now. |
| `trk check <ws> <ref> state="<the tool's own word>" via="<how it was read>" [source=..] [kind=..] [url=..] [title=..]` | Save one direct read of a ref (see [Saved checks](#saved-checks-and-recorded-misses)). Prints `ok check 12: ABC-1 open -> done [Closed] (changed)`. `via` is required. For a ref already on the row, `source` and `kind` come from the stored row; a new ref needs both. Needs no network. |
| `trk miss <ws> "<the wrong claim>" truth="<what was true>" type=<t> source=<s> [item=<id>] [since=YYYY-MM-DD] [caught_by=user\|check]` | Record a claim the user corrected. Types: `already_done`, `missed_reply`, `stale_state`, `wrong_person`, `wrong_fact`, `other`. Prints `ok miss 3 (stale_state)`. |
| `trk misses [--json]` | The known blind spots: counts by type, source and week (split by who caught it), most frequent first, and the last 5 claims. Read only. |
| `trk fact add "<text>" part=.. kind=decided\|learned\|dropped proof=".." [words=".."] [picture=..] [ws=ID] [on=DATE] [replaces=ID] [--new]` | Save a fact: a small, clean note that outlives tasks (see [FACTS.md](FACTS.md)). The part must be in the config key `parts`. Writes one row and no event. Refuses a missing proof or kind, a text over 25 words, more than 8 search words, and a text almost the same as a current fact (use `replaces=ID` or `--new`). |
| `trk fact retire <id> why=".."` | Take a fact out of the current set, with the reason. |
| `trk fact show <id> [--json]` | One fact with the chain of facts it replaced. |
| `trk facts [--all] [--json]` | The parts with their number of facts, and how to read on. `--all` prints every fact, the replaced and retired ones too, marked. |
| `trk facts "<part>" \| <word> ... [--limit N] [--fields a,b] [--width N] [--json]` | The current facts of one part, newest first. When no part has that name, the 10 best facts with that word, one line each. |
| `trk search "<text>" [--limit N] [--fields a,b] [--width N] [--json]` | Search rows, facts and events. All the words first (as prefixes), then the content words as whole words, most different words first. Facts come first, events last. |
| `trk wt`, `trk claim`, `trk release`, `trk claims`, `trk handback`, `trk handbacks`, `trk tell`, `trk inbox` | For several agents on one board: worktrees, claims, hand-backs and messages. See [AGENT-BOARD.md](AGENT-BOARD.md). |
| `trk resume --as NAME [--json]` | [Recover your place](AGENT-BOARD.md#resume-after-an-interruption). Preview active and expired claims, open holds, worktree references, unread mail and one queue candidate. This read leaves the board unchanged. |
| `trk inbox --as NAME --recent --peek --full [--json]` | Preview the newest visible unread messages first. Omit `--recent` and `--peek` to read and acknowledge the oldest pending page. |
| `trk pause N "reason" --if-event eID [--as NAME]` | [Hold a ticket for review](AGENT-BOARD.md#pause-a-ticket-for-review). Ordinary messages are advisory. A pause blocks progression and completion even after the message is read. |
| `trk resolve N eMESSAGE "reason" --if-event eID [--as NAME]` | Clear one pause as its sender or the live claim holder. Use the original pause ID and the current `revision` from `trk brief N --json`. Other holds remain. |
| `trk play [<id>] [--all] [--json]` | The playtest cards, or one card. `play new "<build>" [start=..] [intro=..]`, `play ask <id> "<question>?" rows=ID,ID [place=..] [look=..] [picture=..] [options=A\|B\|C] [want=..] [at=N]`, `play drop <question>`, `play ready <id>`, `play answer <question> <option> words=".." [player=P1]`, `play finish <id>`, `play reopen <id>`, `play gaps`. See `docs/PLAYTESTS.md`. |
| `trk roa [--json]` | Rank open items by return on attention: Fund, Later or Cut against the weekly hours budget (see [ROA.md](ROA.md)). |
| `trk groom --suggest [--spare-hours HOURS] [--json]` | Preview the next free ticket, one alternative and one independent [research question](ROA.md#reserve-one-research-question). Keep the queue unchanged. |
| `trk learn [--json]` | The weekly note: how your hour guesses compare with what happened. |

Options `--actor` and `--session` on write commands set who is recorded in the log. Defaults: `$TRK_ACTOR` (else `orchestrator`) and `$TRK_SESSION`.

### Environment variables

| Variable | Meaning |
|---|---|
| `TRK_DB` | Database path. Default `./tracker.db`. |
| `TRK_CONFIG` | Config file path. Default `trk.config.json` next to the database, if it exists. |
| `TRK_ME` | Your name. It wins over the config file. Default: see "Who is me" below. |
| `TRK_PROG` | For a program that wraps trk and sets the board itself: the words its reader types, for example `python3 tools/board.py task`. `trk brief`, the hook, the prompt of `trk work`, and the commands in help, errors and hints then have this name and no `TRK_DB=..`. |
| `TRK_ACTOR` | Default actor name in the log. Default `orchestrator`. |
| `TRK_SESSION` | Default session label recorded on events. |

### Common fields

Workstream: `title`, `category`, `status`, `priority`, `health`, `confidence`, `owner`, `waiting_on`, `waiting_reason`, `next_step`, `status_reason`, `target_date`, `next_review`, `started_on`, `last_activity`, `problem`, `outcome`, `benefit`, `quarter`, `estimate_days`, `actual_days`, `tokens_used`, `ai_cost_usd`, `human_hours`, `data_class` (`public`, `internal`, `customer_pii`, `hr`, `finance`), `repo`, `environment`, `comms_rules`, `details` (long markdown history). Dates are `YYYY-MM-DD`.

Item: `title`, `kind`, `priority`, `owner` (default: you), `due`, `status`, `source`, `source_link`, `closed_reason`.

Ref: `ws_id`, `item_id`, `kind` (`work_item`, `change`, `doc`, `message`, `meeting`), `ref`, `url`, `title`, `source` (a name from the config `sources`), `state` (`open`, `in_review`, `blocked`, `done`, `cancelled`, `unknown`), `raw_state`, `checked_at`.

Message: `to_person` (or `to`), `channel`, `subject`, `body_path`, `status`, `approved_by_quote`, `approved_in`, `thread_link`, `reply_summary`, `nudge_count`, `expects_reply` (1 or 0), `last_nudge_at`, `next_chase`. An approval covers the exact text: changing `to_person`, `subject`, `channel` or `body_path` of an approved message, or editing its draft file (checked by `trk tick`), sends it back to `draft`.

Ingest files are written by agents that read other people's text, so `trk ingest` refuses: message `status` `approved` or `sent`, `approved_by_quote`, `approved_in` and `sent_at`; workstream `parked`, `parked_on`, `parked_reason`, `comms_rules` and `data_class`; and events of kind `decision`, `sent`, `status`, `field`, `created` or `closed`. An event's `actor` is recorded as `ingest/<actor>`. Set those with `trk set`, `trk park`/`unpark` or the UI.

Run: `run_id`, `ws_id`, `kind`, `name`, `agents`, `tokens`, `duration_s`, `result_path`, `started_at`, `status`, `model`, `work_class`, `attempt`, `outcome` (`pass`, `fail` or `partial`).

Approval: `item`, `approver`, `type`, `asked_on`, `status`, `evidence_link`, `decided_on`, `notes`.

For the full column list see [ARCHITECTURE.md](ARCHITECTURE.md).

### Ingest file

```json
{
  "events":      [{"ws_id": 1, "actor": "sweep", "kind": "note", "text": "Priya confirmed the spec"}],
  "items":       [{"ws_id": 1, "title": "Send estimate", "priority": "P2", "due": "2026-12-04"}],
  "workstreams": [{"id": 1, "set": {"health": "amber", "waiting_on": "Priya"}}],
  "messages":    [{"ws_id": 1, "to": "Priya", "channel": "chat", "subject": "Estimate", "body_path": "drafts/1-estimate.md"}],
  "sessions":    [],
  "runs":        [],
  "deploys":     [],
  "evidence":    [{"ws": 1, "role": "changes", "source": "code", "ref": "#41", "summary": "Still in review", "proposed_state": "in review"},
                  {"ws": 1, "role": "outbound", "source": "email", "summary": "You sent the estimate on Tue 2 Dec", "proposed_state": "done"}]
}
```

`evidence` holds row-check findings. `ws`, `role` (`outbound`, `work_items`, `changes`, `docs`, `calendar`), `source` (a name in the config `sources`) and `summary` are required. With a `ref`, the ref is added or updated: its kind comes from the role, `proposed_state` (the tool's own word) goes through the source's `state_map` (a normalised state passes as is; an unmapped word becomes `unknown` and is kept in `raw_state`), and `checked_at` is set to now. Without a `ref`, `proposed_state` may only be `done` or `closed`, and it is logged as a note: a proposal for you, never a change. Each entry also adds a note event with the summary. An optional `via` (text) says you fetched this exact ref yourself, for example `"via": "tracker_a get ABC-12"`: the entry is then saved as a check (see [Saved checks](#saved-checks-and-recorded-misses)). `via` needs a `ref` and a `proposed_state`. The entry's `source` replaces the ref's stored source (as it does without `via`), and the evidence note says so. Without `via` nothing changes: the entry stays a proposal and saves no check.

All keys are optional. Anything unknown fails the whole file and nothing is applied. Items are matched by `id`, or by workstream plus title, and updated; otherwise they are inserted. Messages match by `id` or by `body_path` plus subject. A workstream id that does not exist is created only if `set` has a `title`.

## Config file

Optional. Put `trk.config.json` next to the database, or point `$TRK_CONFIG` at it. A `trk.config.json` in the folder you run `trk` from is not read (unless the database is there too). All keys are optional:

```json
{
  "me": "Alex",
  "product_name": "Alex's board",
  "categories": ["Product", "Engineering", "Operations", "People", "Admin"],
  "sources": ["chat", "email", "docs", "tracker", "meeting", "session", "me", "other",
              {"name": "code", "roles": ["changes"], "ref_patterns": ["#[0-9]+"], "state_map": {"merged": "done", "in review": "in_review"}}],
  "approval_types": ["legal", "privacy", "security", "manager", "owner", "finance", "other"],
  "channels": ["chat", "email", "docs", "tracker", "other"],
  "deploy_methods": ["merge", "pipeline", "manual", "other"],
  "broadcast_channels": ["chat"],
  "work_classes": {"opus": ["triage", "design"], "sonnet": ["draft", "docs"]},
  "roa_hour_value": 100,
  "roa_budget_hours": 20,
  "roa_hurdle": 1.0,
  "check_days": {"default": 7, "change": 2},
  "done_needs_proof": true,
  "due_group_min": 3,
  "story_required": false,
  "media_dirs": {"shots": "~/Pictures/refit"},
  "hide": ["deploys", "cost"]
}
```

| Key | Meaning | Default |
|---|---|---|
| `me` | Your name. Drives `needs_me`, the default owner and the "me" in the app. | See "Who is me" below |
| `product_name` | Shown in the app's title and sidebar. | `Orchestrator` |
| `categories` | Allowed values for a workstream's `category`. They become the sidebar groups. | Product, Engineering, Operations, People, Admin |
| `sources` | Allowed values for an item's and a ref's `source`. An entry is a name, or an object `{name, roles, ref_patterns, state_map}` for the [row check](#row-check): `roles` from `outbound`, `work_items`, `changes`, `docs`, `calendar`; `ref_patterns` are regexes, or host names (such as `tracker.example.org`) that match URLs on that host; `state_map` maps the tool's states (case ignored) to `open`, `in_review`, `blocked`, `done`, `cancelled` or `unknown`. The name must match the name in `sources_enabled`. A list you give replaces the defaults, so keep the plain names you use. | chat, email, docs, tracker, code, meeting, session, me, other |
| `approval_types` | Allowed values for an approval's `type`. | legal, privacy, security, manager, owner, finance, other |
| `channels` | Allowed values for a message's `channel`. | chat, email, docs, tracker, other |
| `deploy_methods` | Allowed values for a deploy's `method`. | merge, pipeline, manual, other |
| `broadcast_channels` | Channel names whose messages expect no reply. A new message on one of them gets `expects_reply=0`, unless you set `expects_reply` yourself. The list may be empty. | empty |
| `work_classes` | Which work classes go to which model for `trk route`. Keys are `haiku`, `sonnet`, `opus` and `fable`; each is a list of class names. A tier's list replaces the default list for that tier. | See the class table below |
| `roa_hour_value` | What one of your hours is worth, in the same units as an item's worth. A number above zero. | 100 |
| `roa_budget_hours` | Your weekly hours budget for `trk roa`. A number above zero. | 20 |
| `check_days` | How old a ref's last saved check may get before `trk q checks_due` lists it. An object of days (1 to 365) per ref kind, with `default` for the rest, for example `{"default": 7, "change": 2}`. | 7 for every kind |
| `roa_hurdle` | The score an item must reach to be Fund. A number above zero. | 1.0 |
| `due_group_min` | `0` (off) or a whole number of at least 2. When that many live workstreams of one category share one target date inside the due window, the tick raises one `due_soon` suggestion ("18 rows are due 2026-12-09: Website") instead of one each. Below the number the separate suggestions come back. `overdue` is never grouped. | `0` |
| `done_needs_approvals` | List the approval types that gate completion when attached to a ticket. Use names from `approval_types`. | `[]` |
| `claim_renewal` | `worker` renews all claims under the writer's name. Choose `ticket` to renew only the live lease on the ticket the holder works on. [See examples](AGENT-BOARD.md#renew-one-ticket-at-a-time). | `worker` |
| `reviewed_areas` | List the `plan_area` values that require a [reviewed start](#reviewed-starts) through a trusted project adapter. | `[]` |
| `done_needs_proof` | `true` or `false`. When `true`, a workstream becomes `done` only with proof (see [Proof before done](#proof-before-done)). | `false` |
| `parts` | The parts that facts may belong to, for example `["Checkout", "Sync"]`. Names match without case and may not repeat. | `[]` (no fact can be saved until you add parts) |
| `part_groups` | Groups for the Notes sidebar and overview: an ordered object of group name to part names, for example `{"Money": ["Checkout", "Billing"]}`. A part is in at most one group; a part in no group is under Other. See [FACTS.md](FACTS.md). | `{}` |
| `part_words` | Other words that people use for a part, so search finds its facts: an object of part name to a list of at most 20 words, for example `{"Checkout": ["till", "basket", "pay"]}`. Every part must be in `parts`. | `{}` |
| `story_required` | `true` or `false`. When `true`, `trk lint` also reports rows that say or ask too little (see [Lint](#lint)). | `false` |
| `media_dirs` | Folders whose pictures and videos the app may show: an object of name (`a-z`, `0-9`, `-`) to absolute or `~` path, for example `{"shots": "~/Pictures/refit"}`. | `media` next to the database |
| `hide` | Pages and tabs that this project does not use. Any of: `my backlog`, `due soon`, `stale`, `waiting on others`, `drafts pending`, `sent no reply`, `parked`, `not clear`, `autopilot`, `portfolio`, `all workstreams`, `items`, `drafts`, `people`, `approvals`, `decisions`, `risks`, `deploys`, `timeline`, `log`, `cost`. A name that is both a page and a tab hides both. | nothing |
| `sources_enabled` | Which connected sources the `sweep` and `autopilot` skills may read, for example `["slack", "github"]`. An empty list means read nothing. Set by the `connect` skill. | not set: read every connected source |

**Who is me.** `trk` picks your name in this order: `$TRK_ME`, the config key `me`, the `me` note in the database (`trk demo` stores "Alex" there when nothing else is set), then your OS user name.

Values are checked when you write, so a typo in `category=` fails with the list of allowed values. Existing rows are not rewritten if you change the lists. An unknown key, a wrong type or an unreadable file stops the command with a clear error.

### Reviewed starts

Enable this option only for projects that have a trusted review adapter. For example, add `"reviewed_areas": ["trial"]` to `trk.config.json` for every client on the board. Area names match regardless of case. Create the implementation ticket in a waiting state.

```sh
trk add ws "Implement the selected importer" plan_area=trial status=waiting waiting_on=review
```

Use the adapter to start the selected version after review. A manual `stage=ready`, claim or inbox message cannot authorize the start. Worker names are self-declared. Keep review authority in the external system.

The adapter verifies the evidence, then calls [`trk.reviews.start`](../trk/reviews.py) with the current ticket revision, worker, area, reference and SHA-256 digests of the version and review. In one transaction, TRK checks the revision and holds, records the decision and moves the ticket to `developing`. The adapter must check the version again before integration.

Use `reviews.prepare` for a read-only preview. Verify files before taking the write lock. If a decision depends on linked facts, pass a short `review(db)` function that checks those rows and returns the digest inside the transaction. Keep file and network operations outside the lock.

The adapter only clears the specific wait named `review`. Another hold, a pending decision, an open worktree or a change since the brief stops the start. Integration and playtest can use the receipt. Parking, blocking, returning to a decision or finishing ends it. The history keeps the original evidence.

Keep research and routine repairs outside the reviewed area when they require no production decision. To withdraw a proposal, close the ticket with a reason.

## Playtest card

A playtest card is a short list of questions about one build, for a game ("Playtest") or for software ("Acceptance check", set `stage_profile` to `software`). Rows that wait at the stage `playtest` are the ones it moves. Write the card with `trk play new` and `trk play ask`, mark it `ready`, and the player answers on the page `#/play` (the sidebar shows it when a card exists). Press `Finish`, or run `trk play finish <id>`: each answered row gets one event, and rows at `playtest` move to `ready`. The answer you hope for (`want`) stays hidden until the card is done. The row panel shows a row's questions and answers. Read `docs/PLAYTESTS.md` for the flow, how to write a good question and how several players are shown.

## Today

`trk today` lists what you should do next, in five tiers. It is for you only: "you" is the configured `me`, matched the same way as `trk q needs_me` (items and approvals by an owner that starts with your name, workstreams by a `waiting_on` that contains it). Parked, done and closed rows and rows snoozed past today (`next_review` after today) are left out.

1. **overdue**: your open items with a due date before today, and your live workstreams (waiting on you, or with no `waiting_on`) with a target date before today. Verb: "Do or re-date".
2. **due today**: the same sets with a date of today, and workstreams waiting on you with `next_review` today. Verb: "Finish".
3. **blocked on me**: live workstreams with status `blocked` or `waiting` whose `waiting_on` names you. Someone needs your decision. Verb: "Decide or unblock".
4. **ready draft**: messages that are `approved` (send them) and then `draft` (review them). Verbs: "Send", "Review".
5. **reply owed**: your open items of kind `ask` with no due date. Someone asked you and you owe an answer. Dated asks are already in tiers 1 and 2. Verb: "Answer".

Each item, workstream or message appears once, at its highest tier. Inside a tier the order is priority (P1 first, none counts as P3), then date (oldest first, none last), then id. `--max N` changes the limit. `--json` prints `{date, total, shown, actions}`; each action has `rank`, `tier`, `verb`, `ref` (`item:12`, `ws 4`, `msg:7`), `ws_id`, `title` and `why`. `trk q needs_me` lists everything.

## Lint

`trk lint` warns about rows that have drifted. It changes nothing and always exits 0. A live row is one that is not parked and not `done`, `closed` or `parked`. The rules:

- `multi_date_next_step`: a live workstream whose `next_step` names more than one distinct date (`2026-12-03`, `3 Dec`, `Thu 4 Dec`, `Dec 4`). Times such as 11:14 do not count, and the same date written twice counts once. Move the history to events (`trk event`, then `trk timeline`) and keep one action.
- `past_target`: a live workstream whose `target_date` has passed.
- `waiting_no_chase`: a live workstream with status `waiting`, a name in `waiting_on` and no chase date. A waiting row with no name waits on no person and is not flagged. A chase date is a `next_review` of today or later, or the `next_chase` of an open sent message on the row.
- `dependency_circle`: live rows whose open dependencies lead back to themselves (A waits on B, B waits on A, or a row waits on itself). One finding per circle, naming its rows. None of them can start until one dependency is resolved.
- `old_draft`: a draft message on a live row (or on no row) that is more than `--draft-days` calendar days old (default 3).
- `open_on_done_row`: a `done` or `closed` workstream that still has open or waiting items, or draft or approved messages. One finding per row, with counts and the command that ends the items (`trk done <id> --items close`, or `--items move=<other id>`).
- `missing_media`: a picture or video in the text of a live row that names no file.
- `crowded_part`: a part with more than 25 current facts: merge some, or split the part.
- `ungrouped_parts`: more than 8 parts and some are in no `part_groups` group: `trk facts groups --suggest` proposes groups.
- `too_many_in_progress`: more than 8 live workstreams and more than half of them in progress. The message asks which really move this week; set the others to `waiting` or park them.
- `state_behind_notes`: a live row (status `in_progress` or `waiting`) whose newest note (any actor) is newer than its last change to `status`, `next_step`, `waiting_on` or `status_text` by more than `--state-grace-min` minutes (default 60). A row never changed counts its created time. A note is not a state: after a result, change the row's state in the same step as the note.
- `thin_row` (only with `"story_required": true`): a live row with neither `problem` nor `details`.
- `no_question` (only with `"story_required": true`): a live row that waits on you with no open decision and no pending approval.

Text output is a table of rule, ref and detail with a count line, or `(none)` when the board is clean. `--json` prints a list of `{rule, ref, ws_id, detail}`.

## Proof before done

To require a decision on existing review requests, add `"done_needs_approvals": ["security", "owner"]` to the board configuration. Every attached request of a listed type must be `approved` before the workstream can enter `done` or `verified`. Pending, declined and withdrawn requests block that transition. A separate approved request cannot cancel an unresolved one. Record the actual reviewer’s decision on the original request.

The setting defaults to an empty list. It creates no requests. Tickets with no matching requests keep their usual completion rules. Adding a request later does not reopen delivered work. This check reads the recorded state. It does not authenticate reviewers or check whether their evidence still matches the latest change.

With `"done_needs_proof": true` in the config, a workstream can become `done` only when one of these holds:

- it has at least one ref whose newest saved check (see [Saved checks](#saved-checks-and-recorded-misses)) says `done`, and no ref on the row is still unsettled (settled means `done` or `cancelled`); or
- it has a decision on that row with status `decided`, a non-empty `quote`, and a question that starts with `Done:`. A quote about the plan does not prove that the work is finished.

`closed` (dropped, superseded) and items are not gated, and a row that is already `done` can still be edited. A new workstream cannot start as `done` either. The refusal says what is missing and the command that gives it, for example: `trk check 7 ABC-1 state="<its word>" via="<how you read it>"` or `trk add decision 7 question="Done: <what>" status=decided quote="<their words>"`. The gate sits behind every write, so `trk set`, `trk done`, `trk ingest` and the web app all meet it. A state set by hand with `trk set ref:N` is not a saved check. `trk demo` is not gated.

## Autopilot

`trk tick` is the free half of autopilot. It uses fixed rules, no model and no network, and it is safe to run every 15 minutes. It writes suggestions to the `suggestions` table, which the Autopilot view and the Autopilot page show.

| Kind | Raised when |
|---|---|
| `stale` | A live workstream has had no activity for more than 5 working days |
| `due_soon`, `overdue` | A target date or item due date is within 2 working days, or has passed. With the config key `due_group_min`, workstreams of one category on one target date make a single `due_soon` suggestion once there are that many |
| `blocker` | A workstream is blocked |
| `waiting_too_long` | Waiting on someone else for 2 working days or more (this and the nudge kinds draft a message) |
| `nudge_due` | A sent message expects a reply, its `next_chase` date has come, and fewer than 3 nudges went out. Messages with no `next_chase` (sent before schema 9) use the old rule: no reply for 2 working days, and the last nudge 3 working days ago or more |
| `no_reply` | The `next_chase` date has come and all 3 nudges are used (old rows: no nudge is due) |
| `approval_stuck` | An approval has been pending for 3 working days |
| `spec_ready` | A workstream's local repo has an OpenSpec change with every task done that is not archived (see [OPENSPEC.md](OPENSPEC.md)) |
| `approved_not_sent` | A draft is approved and not sent. The action is "Send it (needs you)" |

How it behaves:

- One suggestion per cause (a `dedupe_key`), so running it twice adds nothing.
- A suggestion whose cause is gone expires. If the cause comes back, it reopens.
- Accepting a suggestion marks it `accepted`; when the cause is fixed it becomes `done`.
- A dismissed suggestion stays quiet for 7 days. Snoozing hides it until the date you pick.
- Parked, done and closed workstreams get no suggestions. A workstream with `comms_rules` gets none that need a message.
- Each suggestion carries `route_model`, the model autopilot should use for it.

Change the limits with a JSON object in the database note `autopilot`, for example `{"stale_days": 7, "wait_days": 3}`. Keys: `stale_days`, `wait_days`, `nudge_gap_days`, `max_nudges`, `due_soon_days`, `approval_days`. An unknown key or a bad value stops the command with an error. `trk tick` records the time in the note `last_tick`, and the app shows it. The note `tick_schedule` is free text, such as `weekdays at 08:30`, that the app shows as "next scheduled".

The model half is the `autopilot` skill. It reads your sources, writes drafts for the nudges that are due and leaves a digest. It never sends anything. How to run it, schedule it and lock it down: [AUTOPILOT.md](AUTOPILOT.md).

### Row check

A sweep reads every source, but a row can still be wrong: the next step is already done, a linked change is still open, or another team took the work over. The row check tests each live row against the evidence. It has three layers, and none of them names a tool.

**1. Core (deterministic).** A workstream can hold refs: the outside things it depends on. A ref has a `kind` (`work_item`, `change`, `doc`, `message`, `meeting`), the `ref` itself (an id such as `ABC-12` or `#41`), an optional `url`, `title` and `source`, a normalised `state` and `checked_at`. The states are `open`, `in_review`, `blocked`, `done`, `cancelled` and `unknown`; `raw_state` keeps the tool's own word. `trk q review_rows` uses only these states and the row's own dates:

| Reason | Rule |
|---|---|
| `idle` | No activity for more than 7 days. |
| `items all closed` | The row has items, and every one is done or dropped, while the row is live. |
| `refs all closed` | Every ref is `done` or `cancelled` while the row is live: a close candidate. |
| `refs partly closed` | Some refs are closed and some are not. `open_refs` names the open ones; `next_step` must name them too. |
| `ref not checked` | A ref that is not closed has not been checked for more than 7 days: stale evidence. |
| `next step unchanged` | `next_step` has not changed for more than 7 days. |

**2. Adapters (config).** In `trk.config.json`, a `sources` entry can be an object that says which roles a source fills, how to find its refs in row text, and how its states map to the normalised ones. Roles: `outbound` (what you sent or published), `work_items`, `changes`, `docs`, `calendar`. Examples for common tools are in [CONNECTORS.md](CONNECTORS.md#roles-and-state-maps-row-check); none is a default. `trk doctor` lists each role and the sources that fill it.

**3. Judgement (the skills).** The `sweep` and `autopilot` skills ask six questions:

1. Did you already do the next step? (Search the `outbound` role since `last_activity`, with the row's keywords and stakeholders.)
2. Do all the refs named in the row agree with the row state?
3. Did another team take the work over? Then it is `closed` with a reason, not `done`.
4. Is the next step stale (older than 7 days, or from an earlier cycle)?
5. Is it a recurring series (keep it open as the parent; single occurrences get their own rows) or a one-off?
6. Is it a checklist with several parts (report each part)?

Readers return what they find in the ingest key `evidence` (see [Ingest file](#ingest-file)). Ingest updates refs, but evidence never changes a workstream's status. In a sweep you started, Claude applies the clear cases (for example every ref closed) with `trk set` and logs the evidence. Everything else, and everything in an autopilot pass, is listed as "Proposed close" with the evidence, for you to decide. The sweep's "Gaps" line lists each role that no source is configured for, and each configured source that is not connected. A connected source with no roles (a plain name) is still read for `outbound` evidence and ref states; a state it reports is read as a normalised state where the word matches (case ignored, "In review" is `in_review`), else `unknown`, and the sweep proposes a source object for it.

**No connectors?** Add refs and states by hand: `trk add ref 4 ref=ABC-12 kind=work_item state=open source=me`, then `trk set ref:1 state=done` when it is done (a state you give counts as checked now). Or put an ingest file with `evidence` together from a folder of notes.

### Saved checks and recorded misses

A sweep reads sources but, without this, does not keep what it read: refs go stale and the next sweep starts from nothing. Two commands fix that.

**`trk check`.** A check is a direct read of a source that you made yourself: a CLI command, an API call, a message read. Right after the read, save it:

```
trk check 4 ABC-12 state="In Progress" via="tracker_a get ABC-12" source=tracker_a kind=work_item
trk check 4 ABC-12 state="Closed" via="tracker_a get ABC-12"
```

The state goes through the same path as ingest (the source's `state_map`), `checked_at` is set, and one row is appended to the `checks` table: ref, previous state, new state, a verdict, `via`, actor, session and time. The verdict is `first` (no check saved before), `confirmed` (same state), `changed`, or `reopened` (a `done` or `cancelled` ref moved back to an open state, including to `unknown`). `trk check` needs no network and refuses without `via`. It refuses an unknown workstream, an unknown source, a `source` or `kind` that differs from the stored ref, and an unknown ref given without `source=` and `kind=`. A subagent's summary or a keyword search is not a check. The `checks` table cannot be updated or deleted.

If you omit `source=`, TRK refuses a `via` that gives only the stored source name or a configured source name. Include the command or read method, such as `via="tracker_a get ABC-12"`. If a client drops a filter and sends only source names, stop the refresh. Use a client that sends the selected ref and revision.

To update one existing ref, read the revision from `trk brief 4 --json`. Replace `e17` with that revision. Use the exact source and ref on the ticket.

```
trk check 4 ABC-12 state="Closed" via="tracker_a get ABC-12" source=tracker_a --if-changed --if-event e17
```

The command checks the revision and claim holder first. It prints `no change` if the ref and its latest check both match the normalised state and the check has the same `via`. This leaves the check time and revision unchanged. Include a stable result ID in `via` to record a new result once, even when the outcome stays the same. Read the brief again after a write. Use the ordinary check to record every read.

`trk ingest` evidence can save a check too: add `via` to an entry that has a `ref` and a `proposed_state`. An entry without `via` keeps its old behaviour (it updates the ref and `checked_at`, and saves no check row).

**Which refs are due.** A finished ref (`done` or `cancelled`) is settled and never due again. Every other ref expires: `trk q checks_due` lists those on live, unparked rows whose last saved check is older than the limit for their kind (7 days, or the config key `check_days`), and those never checked, oldest first. This is a different clock from `review_rows`, whose `ref not checked` reason reads `checked_at`, which any state change sets. After you upgrade to schema 10 every unsettled ref shows as never checked, because no check was saved before.

**`trk miss`.** When the user corrects a wrong claim, record it:

```
trk miss 4 "Said the reply to Sam was still owed" truth="Sent Tuesday in chat" type=already_done source=chat since=2026-12-02
```

`source` is a name from the config `sources`: where the true answer would have shown. `item=` links an item of that workstream. `since` gives the date the claim became wrong, and `days_wrong` is computed from it. `caught_by` is `user` (default) or `check`. The claim and the truth stay in the `misses` table; the row gets a short event that holds only the miss id, type and source.

`trk misses` lists the counts by type, source and week, each split by `caught_by`, and the last 5 claims. Read it as a "known blind spots" list: check those sources and claim types first. Below 5 misses it prints the claims and no rankings, so a pattern is not read into noise. It only counts: nothing changes a rule or a limit by itself.

### Replies and nudges

Each message has `expects_reply` (default 1). A message on a channel in the config key `broadcast_channels` starts at 0, and a message with 0 never gets a nudge or a "no reply" suggestion. When a message becomes `sent` (set to sent, or created as sent) and expects a reply, `next_chase` is set to `wait_days` working days after the send (default 2), unless you gave one. The tick raises `nudge_due` when that date comes. After you nudge, run `trk nudge msg:<id>`: it counts the nudge and moves `next_chase` out by `nudge_gap_days`. After `max_nudges` nudges the next suggestion is `no_reply`.

A newer sent message to the same person on the same row supersedes the older one that has no reply: the older one becomes `superseded` and the row gets an event. This happens only when the newer message is sent, never for a row-less message.

A reply closes the message. Add the reply as an event of kind `reply` (`trk event 4 "Sam replied: ok" --kind reply`, ingest, or `POST /api/events`). Every sent message on that row, with no reply yet, that expects a reply and was sent before the event, whose recipient the text names, is set to `replied` with `reply_at` and a `reply_summary`. A name matches as a whole word, in any case: the full `to_person`, or its first word when that has 3 or more letters ("Sam" matches "Sam replied" and not "Samuel"; "Al" matches "Al" and not "Also"). `trk event` prints what it closed: `ok e88 (closed msg:7 as replied)`. The tick also skips a message when an earlier reply event on its row names the recipient, so replies logged before this check do not cause nudges.

**Next step and dates.** `next_step` holds only the next action, its owner and its due date, for example "Sam: review the draft by Thu 4 Dec". It is never a history log. What happened goes into events, one per fact, each starting with its date: `trk event 4 "Tue 2 Dec: draft shared with the team"`. When a sweep finds a `next_step` with more than one dated clause, it moves the old clauses into events and keeps only the current action. In text, write dates as "Thu 4 Dec", with a time and its zone only when the time matters ("Thu 4 Dec 14:00 SAST"). Date fields (`due`, `target_date`, `next_review`) take ISO dates (`2026-12-04`).

## Check before you ask

Before Claude drafts an ask to another person, it checks each item itself. It uses the access it already has:

- read-only CLI or API reads;
- an eligible just-in-time read-only role, only when you asked it to use one (the least role, for the shortest time, with a read-only reason);
- the admin portal in a browser;
- the infrastructure-as-code or platform repo that may already hold the account or setting;
- the tracker history and the thread itself.

What follows:

1. An ask that is already done, or that Claude can answer itself, is dropped. The evidence goes in the draft's notes (an event on the row), not in the message.
2. If the check finds a fix to your own work (for example your own open pull request has open review points), Claude fixes it before asking anyone to review it, or the ask says the fixes follow.
3. One message per person. All open asks to that person go into one short message. The older drafts get the message status `superseded` (`trk set msg:<id> status=superseded`; the same status is set automatically when a newer message to the same person on the same row is sent).
4. The message has a polite opener, each ask in one line with the reason, the exact identifiers the receiver needs to act (names and IDs), and a closing offer. No internal evidence and no extra asks.
5. A step that depends on the first answer goes in the notes as a later follow-up, not in this message.
6. After you send it: the old drafts are marked `superseded`, a chase date is set (`next_chase`), and you delete the stale drafts in your own mail client. trk never deletes them for you.

The `draft` skill holds the full rule. The `sweep` and `autopilot` skills point to it.

## Model routing and cost

**`trk route`** answers "which model should do this job?". Give it a work class or a few words:

```
trk route triage                      # opus   (class triage)
trk route "why did the build fail"    # opus   (root-cause words go to opus)
trk route docs --attempt 2            # opus   (one tier up after a failed attempt)
```

The default table follows one rule: the orchestrator decides and reviews, and each class of work goes to the cheapest tier that does it well.

| Model | Default classes |
|---|---|
| `haiku` | read, inventory, log, status, list, sweep-read, evidence |
| `sonnet` | draft, message, docs, python, data, tracker, refactor, tests, small-merge |
| `opus` | triage, cpp, design, review, research, synthesis, multi-system, security |
| `fable` | gate, mechanism, root-cause-cross-system, guard-review, spend, release-review |

Text that is not a class is matched on keywords; the highest tier that matches wins, and the default is `sonnet`. After a failed attempt (`--attempt 2`) the answer moves up a tier, but only to `opus`. `fable` is for the third attempt on a P1 (`--pri P1 --attempt 3`). At most 2 `fable` runs can be running at once; a third gets `opus`. When the last 3 runs of a class at a tier all passed (the `outcome` column of `runs`), the answer steps one tier down. Add `--json` for a machine-readable answer. Change the table with `work_classes` in the config file.

**`trk usage-sync`** records what Claude Code spent. For each session in the `sessions` table that has a `uuid`, it reads the transcript under `~/.claude/projects` (and the subagent transcripts), counts each message once, prices it and writes `tokens` and `cost_usd` on the session. The `cost_by_ws` view, the cost page and the board then show tokens and cost per workstream. It remembers file sizes and times, so a second run is fast. Use `--since` to skip older sessions and `--dry-run` to preview. Models it does not know are counted in tokens only.

Prices are a built-in table of list prices per million tokens, with the date it was checked (2026-12-02). They go out of date. Override or add a model with a JSON object in the note `prices`, for example `{"claude-opus-5-5": {"out": 20}}`, with the fields `in`, `out`, `w5` (5-minute cache write), `w1` (1-hour cache write) and `cr` (cache read). The cost is an estimate, not an invoice.

## Working with Claude Code

The repo is set up for Claude Code. Open Claude Code in the folder and it picks up `CLAUDE.md`, `.claude/settings.json`, the agents and the skills.

**The orchestrator session.** Your main Claude Code session is the orchestrator. It reads the board, decides what matters, delegates the legwork and keeps the database current. You decide and approve. If you run several sessions on different workstreams, point them all at the same `TRK_DB` so they share one board, and give each a name with `TRK_ACTOR` so the log shows who did what.

**Subagents** (`.claude/agents/`):

| Agent | Job |
|---|---|
| `triager` | Read-only analyst for triage, review and design calls. Returns findings and a recommendation; changes nothing. |
| `sweep-reader` | Reads one source (chat, mail, tickets, code host) with read-only tools and returns ingest JSON. Never writes to the board. |
| `tracker-clerk` | Applies changes with `./bin/trk` only. |
| `drafter` | Writes draft text to `drafts/` and registers it. Never sends. |

**Skills** (`.claude/skills/`):

| Skill | Use it to |
|---|---|
| `setup` | First run: create the database, write your config, optionally load the demo, start the UI. |
| `status` | Build a short prioritised table from `needs_me`, `due_soon`, `waiting_on_others` and `drafts_pending`. |
| `draft` | Write a message in your voice and register it as a draft, then wait for your approval. |
| `message` | Make a message sound like you, say who else was asked, and keep the gaps between paragraphs. |
| `sweep` | Read your connected tools for news and to-dos, merge them into one ingest file and apply it. |
| `connect` | Choose which sources the sweep may read. Lists the servers in your session, shows how to add a missing one, tests each with one harmless read, and saves `sources_enabled` in the config. |
| `autopilot` | One unattended pass: `trk usage-sync` and `trk tick`, read the enabled sources, write drafts for the nudges that are due, leave a digest. Modes: `tick`, `brief`, `wrap`, `weekly`. |

**The approvals rule.** Claude never sends, posts, replies, merges, publishes or deletes for you without your approval of the exact text or action, given in the same session. The flow for a message is: Claude writes `drafts/<file>.md`, registers it with `trk add msg` (status `draft`), shows you the text. When you approve the wording, Claude records it with `trk set msg:<id> status=approved approved_by_quote="<your words>"`. You send it, or tell Claude to. A message from another session counts as your approval only if it quotes your exact words and names the scope. Parked topics stay untouched until you unpark them.

**Permissions.** `.claude/settings.json` lets `./bin/trk`, `trk`, the test commands and read-only git run without a prompt. `git push`, `gh repo create` and `gh pr merge` always ask. Reading `.env` files and `secrets/` folders is denied.

## Optional connectors

None is required. With none connected, the `sweep` skill says so and stops; everything else works. To let a sweep read your tools, add the connector in Claude Code (`/mcp`) and sign in, or ask Claude to run the `connect` skill. Covered: Gmail, Google Calendar, Google Drive, Microsoft 365, Slack, Notion, Linear, Jira and Confluence, GitHub, GitLab, Azure DevOps, Asana, ClickUp, Monday.com and Zoom. Sweeps read only. Each source's URL, read-only tools and checks are in [CONNECTORS.md](CONNECTORS.md); the ingest format is in [integrations/README.md](../integrations/README.md). You can also feed the board from any script with `trk ingest`.

## Data and privacy

- Everything is in one SQLite file (`tracker.db`, plus `tracker.db-wal` and `tracker.db-shm` while it is open) and the files under `drafts/`. Nothing leaves your machine. trk makes no network calls, and the app serves only to 127.0.0.1.
- Claude Code itself sends what it reads to the model, as usual. Keep that in mind for what you put on the board.
- Back up by copying `tracker.db` (stop the app first, or run `sqlite3 tracker.db ".backup backup.db"`). Also keep `drafts/` and `trk.config.json`. Both are in `.gitignore` here, along with the database, so a personal board is never committed by mistake.
- To share a snapshot, use `trk export --json --redact`, and check the output before you share it.
- To start over, delete `tracker.db*`.

## FAQ and troubleshooting

**Does it need Linear, Jira or any other service?** No. It is a stand-alone tool. Connectors only help a sweep gather news so you do not type it in.

**`trk: no database at ...; run: trk init (or: trk demo)`.** trk found no board: no `$TRK_DB`, no `tracker.db` in this folder or a parent, and no default recorded. Run `trk init`, or set `TRK_DB` to the right file, or `cd` to the folder that holds it. `trk doctor` shows what it looked at.

**`trk: schema is old; run: trk init`.** Run `trk init`. It upgrades in place, to the current schema, version 10. Each upgrade adds its own pieces: v2 the suggestions table and the `runs` routing columns, v3 `waiting_reason` (and splits an old `Name (reason)` waiting-on value), v4 the `spec_ready` kind, v5 the session link columns, v6 the return-on-attention columns and the `over_limit` kind, v7 drops the fixed lists for message channels and deploy methods (they come from the config), v8 the `refs` table, v9 the reply columns on messages (`expects_reply`, `last_nudge_at`, `next_chase`), v10 the `checks` and `misses` tables. Until you run it, commands and the hook refuse to run.

**`category: 'X' is not one of ...`.** Use one of the configured categories, or add `X` to `categories` in `trk.config.json`.

**`config: unknown key(s): ...`.** The config file allows only `me`, `product_name`, `categories`, `sources`, `approval_types`, `channels`, `deploy_methods`, `broadcast_channels`, `work_classes`, `sources_enabled` (a list of source names the autopilot reads), `roa_hour_value`, `roa_budget_hours`, `roa_hurdle`, `check_days`, `done_needs_proof`, `done_needs_approvals`, `due_group_min`, `parts`, `part_words` and `part_groups`.

**My config is ignored.** It is read from `$TRK_CONFIG`, else `trk.config.json` next to the database (not from the folder you run `trk` in). `trk doctor` shows which database trk found.

**`needs_me` is empty.** It matches your name. Check `me` in the config (or `TRK_ME`) against the owner and waiting-on text. The demo uses your configured name.

**The Autopilot page is empty.** Run `trk tick`, or press the check button on the page. With no suggestions it says "Nothing to chase".

**Cost shows zero.** Run `trk usage-sync`. It needs sessions with a `uuid` and transcripts under `~/.claude/projects`. Demo sessions have no `uuid` on purpose, so the demo shows sample numbers only.

**The server fails with "Address already in use".** Another `trk ui` is running on that port. Stop it, or choose another port with `--port`.

**The app shows "bad Host header" or a blank page.** Open it at `http://127.0.0.1:<port>/` or `http://localhost:<port>/`. Other host names are refused on purpose.

**The page shows "This page has a new version".** The server restarted with newer files. Press Reload, or wait: the page reloads by itself when nothing is open or unsaved.

**The app asks for a sign-in link, or the API answers "not signed in".** Run `trk ui --url` and open the link it prints. The cookie is per port, so a new `--port` needs the link once.

**The page does not update when I run a command.** Both must use the same database. Check `trk stats` in the shell where you started the app.

**Can several people use one board?** It is built for one person. Two people editing one file over a shared drive is not supported.

**Can I use it on Windows?** Run `python -m trk` from the repo folder. Windows support is still under test. On Windows, `trk ui --url` checks the process ID and start time. If you started the page with an older version, restart it once so TRK can save the start time. You can also use `trk ui --url --port N` if you know the port for this board.
