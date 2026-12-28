# Sessions and links

trk can tell which backlog item a Claude Code session is working on. It never guesses. A session is linked only when something on record says so. No match, or more than one match, leaves the session unlinked, and a person links it with one command or one click.

## The evidence rule

Three sources, strongest first:

1. **Started from the item.** `trk work item:12` creates the session with the item already set.
2. **An item key in the git branch or the first prompt.** A key is `trk-12` (also `trk:12`, `trk#12`, `trk item 12`, any case) or an outside key such as `ABC-526`. An outside key counts only when an open item has it in its title or `source_link`. In a branch name, a lower-case `abc-526` also counts, because tools like Linear name branches that way. One matching item links the session. Two or more link nothing.
3. **Only the folder matches.** The session's working folder is inside a workstream's local `repo` path (a path starting with `/` or `~/`; a GitHub slug is ignored). This links the workstream, never an item. The longest matching repo wins. A tie links nothing.

A bare `#42` is not a key: it is usually a pull request. Items that are done or dropped, and workstreams that are parked, done or closed, never match. Keys in the branch beat keys in the prompt.

The `link_source` column says how a link was made: `work`, `key`, `repo` or `manual`.

## Start a session on an item

```
trk work item:12            # runs: claude --session-id <uuid> "<prompt>"
trk work 12 --print         # creates a session and prints the launch command
trk work item:12 --brief    # prints the worker prompt without starting a session
```

Use `--brief` for review and portable handoffs. It reads the board in read-only mode, prints the prompt without a session identifier and exits. It creates no session or event. Choose either `--brief` or `--print`. The commands in the prompt name this board with `TRK_DB=..`. For a longer brief of an item or a whole workstream, with its facts and last notes, use `trk brief item:12` or `trk brief 5`.

The normal launch makes a session row (linked, source `work`), logs an event on the item, changes to the workstream's repo folder (or stays in the current one), and starts `claude` with a prompt that names the item and the `trk event` and `trk done` commands. It sets `TRK_DB` and `TRK_SESSION` for the session. If `claude` is not on the PATH it prints the command, and the row is still created. A done or dropped item is refused.

The prompt can include the parent workstream problem, outcome and next step. TRK limits each field to 140 characters. It can also list up to two recent files in the board media folder and summarize review history. Verify the current decision and scope before you use the evidence. A passing check does not grant approval.

TRK omits private details and skips the summary for parked, done or closed workstreams and those with communication rules. Keep sensitive text out of the summary fields. Use `--print` to inspect the command before you run it. This option still creates a session and an event.

## The hook (optional)

The hook links sessions you did not start with `trk work`. It is off until you add it. Two ways, plugin first.

**Plugin (recommended).** Install trk once, create the board, then add the plugin in Claude Code:

```
pipx install git+https://github.com/obelaiquality/trk
trk init
/plugin marketplace add obelaiquality/trk
/plugin install trk@trk
```

The plugin runs `bin/trk hook` from its own folder on `SessionStart` and `UserPromptSubmit` (timeout 5 s), and it also brings the trk skills. You never type a path. Which board the hook uses is deliberately narrower than for other commands (a cloned repo can ship its own `tracker.db`, and its item titles would reach Claude):

- The hook (`trk hook`): `$TRK_DB`, then the default recorded by `trk init`. It never looks at the session's folder or its parents. With neither, it exits 0 and says nothing.
- Every other command: `$TRK_DB`, then the nearest `tracker.db` in the current folder or a parent (up to your home folder), then the default. The nearest search skips a `tracker.db` that you do not own or that group or others can write.

Run `trk doctor` to see which rule picked your board, which board the hook uses, and whether the hook is installed.

**Manual (settings file).** If you would rather not use the plugin:

```
trk hook --install
```

This prints a JSON snippet for `.claude/settings.json` and edits nothing. When `trk` is on the PATH and a default board exists, the snippet runs just `trk hook`. Otherwise it runs `TRK_DB=<abs path to the database> <abs path to bin/trk> hook`, with absolute paths so it works from any folder. The snippet can hold absolute local paths, so paste it into `.claude/settings.local.json` (this project, not committed) or `~/.claude/settings.json` (every project), never into a tracked `.claude/settings.json`. Merge it with any `hooks` key already there. Do not use both ways at once: the hook would run twice (harmless, but wasteful).

What the hook does, on each event:

- Reads one hook JSON object from stdin (1 MB at most). Other events are ignored.
- Saves the session id, working folder, branch and last-active date.
- Looks for evidence. A single key links the item and tells Claude which item it is on (`additionalContext`). A folder match links the workstream only if the session has none, and tells Claude the workstream. Anything else prints nothing.
- Does nothing more once the session has an item, or once you unlinked it by hand.

What it never does: store the prompt (only the matched key and ids are written), print an error to Claude, take more than about one second on a busy database (it skips), start a process, or exit non-zero. If there is no database it exits quietly. Typical run time is about 30 ms with Python bytecode cached (about 65 ms when PYTHONDONTWRITEBYTECODE is set).

## Look and fix

```
trk sessions [--unlinked] [--limit N] [--json]   newest first, no cap unless --limit; --unlinked = no item and no workstream; ends with `showing N of M sessions`
trk link <session_id> item:12           link by hand (source manual)
trk link <session_id> 3                 link to workstream 3 only
trk link <session_id> --clear           unlink; the hook and the backfill leave it alone from then on
```

In the UI, an item in the Items tab lists its sessions and has a "Copy start command" button (`trk work <id>`). A workstream's Overview shows unlinked sessions whose evidence points at it, each with a Link button. The same data is at `GET /api/sessions?unlinked=1`, and `PATCH /api/sessions/<id>` takes only `item_id` and `ws_id`.

## Local archive links

```
trk trace 42
trk trace 42 --json
trk trace --anchors --json
```

To opt in, use your local archive tool to put an index at `<database path>.traces.jsonl`. For example, use `tracker.db.traces.jsonl` next to `tracker.db`. To select another private file, set `TRK_TRACE_INDEX`. Keep the index out of source control. These commands read only the board and index. They do not open an archive or change session links.

The text view gives the event number and a selector, `provider:session:version:first-last`. Give that selector to your local archive reader. Match the provider and both hashes exactly. Read only the indicated range of dialogue in that version. The first and last numbers start at 1 and include both ends. A session can cover several tickets. If the reader cannot verify the version or range, treat the link as unknown.

The text view lists up to 30 links. The `trk.trace-links/1` JSON response gives the requested `ticket` and all matching rows in `links`. An empty list means unknown. TRK checks the event and its visibility again on each lookup. A completed ticket can supply evidence. Missing, parked or restricted tickets cannot.

On eligible tickets, **Conversation history** shows up to five links. Its copy button adds `--if-board HEX` to the lookup. Keep that option. It checks the local database and index files used by the preview. If a different default board is active or the index changed, check the board and refresh the ticket before copying again.

Pair each index with its intended board. An event can be identical in two database copies. Setting `TRK_TRACE_INDEX` trusts that pairing. The copied command checks the selected files locally and cannot verify the original project or grant access.

For an indexer, `--anchors --json` gives `trk.trace-anchors/1` with an `events` list. Each entry has `ticket`, `event`, the board's UTC timestamp `ts` and a SHA-256 digest `anchor` of the exact event. Copy the ticket, event and anchor into a link only when you have evidence for that dialogue range. A timestamp alone cannot establish a match.

Set `TRK_TRACE_RECEIPT=1` on a single `event`, `set`, `done` or `check` write with the workstream number first. After commit, the final line gives `trk.trace-receipt/2 TICKET EVENT DIGEST`. Both numbers are decimal. `ok check` gives a separate check number.

To verify the digest, look up the exact ticket and event in a fresh `--anchors --json` export. Use the argument array as dispatched to TRK, starting with the verb. Preserve option order, argument boundaries and whitespace inside quoted values. A wrapper may consume its own options before dispatch.

```python
import hashlib, json

raw = json.dumps(argv, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
data = b"trk.trace-receipt/2\0" + bytes.fromhex(anchor) + hashlib.sha256(raw).digest()
expected = hashlib.sha256(data).hexdigest()
```

Verify privately. Keep arguments and intermediate hashes out of logs. A mismatch, ambiguous invocation or version 1 marker cannot confirm a link. A match detects a copied marker beside different arguments. It cannot establish transcript authorship.

TRK omits the receipt for restricted work, unchanged assignments, item operations, writes with several events and failed commands. Treat a missing receipt as unknown. Never select the latest event as a substitute. The option does not change JSON output or record a conversation.

Write one UTF-8 JSON object per line with exactly these fields.

| Field | Value |
| --- | --- |
| `schema` | `trk.trace/1` |
| `ticket`, `event`, `first`, `last` | Positive integers. Use `last` greater than or equal to `first`. |
| `anchor`, `session`, `version` | 64 lowercase hexadecimal characters each |
| `provider` | A lowercase ASCII letter followed by up to 23 lowercase ASCII letters, digits, hyphens or underscores |
| `basis` (optional) | Use `citation` or `legacy` only. Omit the field for a confirmed event receipt. |

The text view labels a citation or a legacy reference. JSON keeps its `basis`. A citation records a curator's explicit link from a hashed message to an exact event. It does not establish who executed the task. A legacy match relies on identifiers and time. For the same event and selector, a confirmed receipt takes priority over a citation. A citation takes priority over a legacy match.

TRK skips invalid lines and counts identical links once. Use a regular file of up to 32 MiB and 50,000 lines. Each line can use up to 1,024 bytes including its newline. If the index is missing, unreadable, too large or a symbolic link, TRK returns no links. An anchor request over 50,000 events fails as a whole.

## Backfill

`trk usage-sync` also looks at sessions that have a uuid and no item. It reads the first 200 lines (512 KB at most) of the transcript for the folder, the branch and the first prompt, and links only on one exact key, or on a folder match when the workstream is empty. It respects `--dry-run`, logs events as `usage-sync`, and stores the folder and branch but not the text.

## Limits

- A key must belong to an open item. A key for a closed item links nothing.
- Two keys in the branch or prompt link nothing. Unlink-and-relink by hand if the first one was wrong.
- The folder rule never picks an item.
- `trk ingest` may set `item_id` and `ws_id` on a session, but not `link_source`.
- Existing databases need `trk init` once (schema version 7).
