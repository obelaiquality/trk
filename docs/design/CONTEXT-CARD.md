# Design: the context card (`trk context`)

Status: proposed. Nothing in this file is built yet. Build starts after the owner approves the design and answers the open questions at the end.

## Problem

An agent that drafts a reply or answers "where are we" must know the facts of a workstream:

- who the people are, and what each person said last;
- what is decided, and who decided it;
- what blocks progress;
- what was promised, by whom, to whom;
- which questions are open;
- which pull requests, tickets and data sources were checked, and what the check found.

trk stores most of these facts in typed tables. But no single read returns them, some writes miss the table, and some facts have no home. So each new turn goes back to the chat thread, the mail box and the code host, and finds the same facts again. That costs time and tokens, and a fact found twice can be found two different ways.

The goal: trk records each fact once, at the moment an agent learns it, and gives it back in one call. People see the same facts as a clean card.

## Worked example (synthetic)

Row 12, "Partner data feed", waits on you. On the day of the draft, an agent had to read these sources again:

| Fact | Where it was in trk | Gap |
|---|---|---|
| Priya (data team) chose the design on 3 Dec: one model, no separate job. | `reply_summary` of msg:31 and msg:34, cut to 200 characters. | No decision row. Two copies, both cut. |
| Sam asked three questions on 8 Dec. | One `reply_summary` of msg:40, mixed with your answer. | Not three open questions. Not in `trk today` as a reply owed. |
| You promised on 9 Dec to follow up by 10 Dec. | An event and item:88. | No commitment row. Nothing says it was promised to Sam. |
| PR 481 and PR 482 wait on review. | Four refs: `481`, `PR 481`, `482`, `PR 482`. | Two refs for each pull request. The newest saved check is 5 days old. The read of today is a note, not a `trk check`. |
| The source tables hold the data the model needs. | Nowhere. | No ref kind fits a data source. Facts need a `part`, and the board has no `parts`. |
| Sam wrote last on 8 Dec. | `stakeholders.last_contact` of Sam is empty. | The sweep sets it by hand, and missed it. |

And `trk show 12 --json` returns the workstream, items, messages, stakeholders, approvals, the last 10 events and `blocked_by`. It does not return refs, checks, decisions, commitments, risks or facts. The text form shows refs; the JSON form does not.

## What trk stores now

| Fact | Home now | Date | Source | How it is superseded |
|---|---|---|---|---|
| People and roles | `stakeholders` | `last_contact` (set by hand) | `notes` | none |
| Message out | `messages` (draft, approved, sent) | `sent_at` | `thread_link`, `approved_by_quote` | status `superseded` (automatic on a newer send to the same person) |
| Reply in | `messages.reply_summary`, `reply_at`; an event of kind `reply` | `reply_at`, event `ts` | the event (`e<id>`) | one summary for each message |
| Decision | `decisions` | `decided_on` | `quote` | status `reversed` |
| Promise | `commitments` | `by_date` | `source_link` | status |
| Question asked of you | `items` of kind `ask`, owner you | `created_at`, `due` | `source_link` | status `done` |
| What blocks | `dependencies`, `waiting_on`, refs that are not done | `since` | none | `resolved_on`, ref state |
| Check of a ref | `checks` (append only), `refs.state` | `ts`, `checked_at` | `via` | the newest check wins; `check_days` sets the age limit |
| Something learned | `facts` (kind `learned`, `decided`, `dropped`) | `ts`, `on` | `proof` | `replaced_by`, `retired_why` |
| What happened | `events` | `ts` | `actor`, `session_id` | append only |

So the gaps are of four kinds:

1. **A read gap.** No command returns all of it. This is the root cause: an agent that cannot see a fact in one call goes back to the source.
2. **Scattered writes.** A fact goes to an event or a summary, and not to its typed table (decision, promise, question, check).
3. **Duplicates and stale copies.** Two refs for one pull request. A `last_contact` that nobody updates.
4. **No home.** A check of a data source. A fact about one workstream, on a board that has no `parts`.

## Design rules

1. **The card is a read, not a new store.** `trk context` builds the card from the tables above. It adds no notes table. Each fact keeps its one home.
2. **New storage only where no typed home exists.** This design needs two small additions (see "Schema changes").
3. **A guard in the tool, before a rule in prose.** A guard records the fact itself, or refuses the write with one sentence that says what to do. A guard never asks a question, because agents run with no person to answer.
4. **Guards sit in the shared write path.** That is `create_row` and `update_row` for rows, and `match_reply` for replies. The CLI, `trk ingest`, the POST API and the app all go through them. A guard on `trk set` alone would miss the sweep, which writes through ingest.
5. **Supersede with the rules trk has.** `facts.replaced_by`, the message status `superseded`, the newest check wins, `check_days`, the decision status `reversed`. No new `as_of` column where a date column exists.

## The card

Each line of the card has a fact, a date and a source. The source is a reference that opens the row it came from: `msg:40`, `e588`, `decision:3`, `commitment:2`, `item:88`, `f12`, `ref:20`. One form is new: `check:7`, a saved check. The build adds it as a target and as a link in the app; trk has no `check:` target now.

| Section | Built from | Stale when |
|---|---|---|
| **Now** | `status`, `next_step`, `waiting_on`, `waiting_reason`, `target_date` | `trk lint` already flags it (`state_behind_notes`, `past_target`) |
| **People** | `stakeholders`, each with the last message out (newest `sent_at` to that person) and the last message in (newest `reply` event that names that person, else `reply_at`) | no contact either way for more than `context_quiet_days` (default 7) while the row waits on that person |
| **Decided** | decisions with status `decided`, and current facts of kind `decided` on the row, newest first | never; a reversed decision or a replaced fact leaves the card |
| **Blocked by** | open dependencies, `waiting_on`, and refs that are not `done` or `cancelled` | the ref's newest check is older than `check_days` (the `checks_due` rule) |
| **Promised** | open commitments on the row, both ways; open items of kind `followup` that you own | past `by_date` or `due` |
| **Open questions** | open decisions (for you to decide); open items of kind `ask` that you own (asked of you); open items of kind `ask` owned by another person (asked by you) | an ask of you older than `context_quiet_days` |
| **Checked** | for each ref, the newest check: state, `via`, date; current facts of kind `learned` on the row, with `proof` | older than `check_days` |
| **Last messages** | the newest sent message and the newest reply on the row, one line each | none |

The card leaves out an empty section. The full history stays one step away: `trk timeline`, `trk facts --all`, `trk show`.

### Agent view

```
trk context <ws> [--json] [--since YYYY-MM-DD]
```

- Text form: the card as markdown, at most one line for each fact.
- `--json`: the same facts, compact. No null fields, no empty lists. Every entry has `src` and `on`. Stale entries have `"stale": true`.
- `--since`: also lists the events after that date, so a sweep reads only what is new.
- Read only. Exit 0, or 1 for an unknown row.

Example (synthetic):

```json
{
  "ws": 12, "title": "Partner data feed", "status": "waiting", "waiting_on": "me",
  "next_step": "Answer Sam's three questions (item:90, item:91, item:92). Due Thu 10 Dec.",
  "people": [
    {"name": "Sam", "role": "owner", "last_in": {"on": "2026-12-08", "src": "e612", "text": "asked about the go-live date, the scope cut and the second data source"},
     "last_out": {"on": "2026-12-08", "src": "msg:40"}},
    {"name": "Priya", "role": "approver", "last_in": {"on": "2026-12-03", "src": "e588"}, "last_out": {"on": "2026-12-09", "src": "msg:42"}, "quiet_days": 6, "stale": true}
  ],
  "decided": [
    {"text": "One model scores the rows; no separate job.", "by": "Priya", "on": "2026-12-03", "src": "decision:7", "quote": "one model, drop the job"}
  ],
  "blocked_by": [
    {"ref": "PR 481", "state": "open", "raw": "active, 0 reviewers", "checked": "2026-12-09", "src": "check:55"},
    {"ref": "PR 482", "state": "open", "checked": "2026-12-04", "src": "check:41", "stale": true}
  ],
  "promised": [
    {"who": "me", "to": "Sam", "what": "Follow up on the second data source", "by": "2026-12-10", "src": "commitment:5"}
  ],
  "questions": [
    {"ask": "Is the second data source in the first release?", "of": "me", "from": "Sam", "on": "2026-12-08", "src": "item:91"}
  ],
  "checked": [
    {"text": "The source tables hold rows from 1 Nov; no gaps.", "on": "2026-12-09", "proof": "SQL count by day on the source tables", "src": "f31"}
  ]
}
```

A typical card is under 2 KB of JSON. A draft or a sweep starts from it, and goes to a source only for what is stale or missing.

### People view

- **App.** The Overview tab of a workstream opens with the card, above the story. Each source reference is a link. A stale line has a dot and its age.
- **`TRACKER.md`.** `trk render` writes a short card (at most 6 lines: Now, the people the row waits on, open questions, promises, stale checks) under each live row. Open question 3 asks which rows get it.

## Write rules: when a fact is recorded

| Moment | Command | Guard in the tool |
|---|---|---|
| A message is sent | `trk set msg:<id> status=sent` (also ingest, API, app) | Sets `last_contact` of each named stakeholder to the send date. A `last_contact` never moves back. A recipient who is not a stakeholder: see open question 4. Optional `promise="<what>" by=<date>` in the same write adds a commitment (who: you, to: the recipient, `source_link=msg:<id>`). |
| A reply arrives | `trk event <ws> "<text>" --kind reply` (also ingest, API) | `match_reply` closes the open message (as now), and sets `last_contact` of the person it names. Each `--ask "<question>"` adds one item of kind `ask`, owner you, `source_link=e<id>`. So the questions show in `trk today` as replies owed. |
| Someone decides | `trk add decision <ws> question=.. status=decided decided_by=.. quote=.. source_link=..` | A decision with status `decided` needs `decided_by`, `decided_on` (default today) and `quote`, or the write is refused. |
| You promise | `promise=` on the send, or `trk add commitment <ws> who=me to_whom=.. what=.. by_date=..` | none beyond the existing checks |
| A ref is read at its source | `trk check <ws> <ref> state=.. via=..` (exists) | The ref id is normalised. When the row has a ref with the same normal id, the check is saved on that ref; no second ref is made. Only `trk add ref` refuses a duplicate, and its error names the ref that exists (see "Ref ids"). |
| A data source or a fact is checked | `trk fact add "<what was found>" ws=<id> kind=learned proof="<query or command>"` | The existing fact guards: 25 words, a proof, near-copy refused (use `replaces=`). New: `part` is optional when `ws` is given (see "Facts on a workstream"). |

### Ref ids

A ref id is normalised before it is stored or matched:

1. When a `ref_patterns` regex of the source matches and has a capture group, the normal id is the source name and the first group.
2. Else the normal id is the id in lower case, with a leading source name, a leading kind word (`pr`, `mr`, `change`) and punctuation removed.

`PR 481`, `pr-481` and `481` from one source are one ref.

- `trk check` and ingest evidence normalise both ids and save the check on the ref that exists. So an agent never has a reason to log a read as a note.
- `trk add ref` refuses a second ref with the same normal id on one row.
- trk compares normal ids when it matches. It stores no normal id, and the migration rewrites no stored ref: a rewrite of two refs that exist would break `UNIQUE(ws_id, ref)`. A row has few refs, so the cost of the compare is small.
- `trk dupes` also lists refs of one row with the same normal id, so the owner can merge the old ones by hand. Nothing is merged automatically.

### Facts on a workstream

A fact with `ws` and no `part` follows the fact rules, with the workstream in place of the part:

- The near-copy test compares it with the current facts of the same workstream that have no part.
- `replaces=ID` must name a current fact of the same workstream with no part.
- `trk dupes` and the `crowded_part` lint count these facts per workstream.
- In the search index its title is the workstream title, not an empty part. The search trigger changes for that.
- A fact that has a `part` keeps the rules of today, also when it has a `ws`.

### Lint

Two new rules in `trk lint`. Both only warn.

- `check_as_note`: a note on a live row, newer than the newest check of a ref of that row, that names the ref's id and a state word of its source (from `state_map`). Save the read with `trk check`.
- `reply_in_summary`: a message whose `reply_summary` holds a question mark and whose row has no open `ask` item with a `source_link` to the reply. Add the questions with `--ask`.

## Schema changes (v13)

1. `decisions.source_link TEXT`. Decisions are the only typed home with no source field.
2. `facts.part` may be empty when `facts.ws_id` is set: `CHECK(part IS NOT NULL OR ws_id IS NOT NULL)`. This needs a table rebuild, with the existing rebuild helper. A fact with no part shows on its workstream's card and in search, not on the Notes page.

No other table changes. Option B for data sources (a new ref kind `data`) is in open question 1.

## Skills and docs to change (this repo)

| File | Change |
|---|---|
| `.claude/skills/draft/SKILL.md` | Step 1: run `trk context <ws> --json` before any other read. Use its facts; read a source only for a stale or missing fact. Step 8: replace `trk set msg:<id> status=replied reply_summary=..` with `trk event <ws> "<reply>" --kind reply --ask ".."`. |
| `.claude/skills/sweep/SKILL.md` | Start each row from `trk context <ws> --json --since <last sweep>`. After the scan: replies with `--kind reply --ask`, decisions with `trk add decision`, checks with `trk check`, data reads with `trk fact add ws=`. Remove the hand-set `last_contact` step. |
| `.claude/skills/autopilot/SKILL.md` | Drafts start from `trk context`. The ingest review step names the four writes above. |
| `.claude/skills/status/SKILL.md` | Read `trk context` for each row it reports on. |
| `CLAUDE.md`, `AGENTS.md` | One line in the core commands. One hard rule: "Before you draft or report on a row, read `trk context <ws>`." |
| `docs/USER-GUIDE.md`, `docs/FACTS.md`, `docs/ARCHITECTURE.md`, `CHANGELOG.md` | The command, the guards, the lint rules, facts with `ws`. |
| ingest file format | Events of kind `reply` take `asks: [..]`. Decisions take `source_link`. |

## Tests (when built)

- `trk context` on the demo board: every section, the JSON shape, no null fields, the size of a typical card.
- Each guard through each write path: CLI, ingest, POST API.
- A duplicate ref is refused in `trk add ref`.
- `last_contact` never moves back.
- A decided decision with no quote is refused.
- A fact with `ws` and no `part`: the near-copy test, `replaces=` and the search title. A fact with neither is refused.
- `trk check` with `PR 481` on a row that holds `481` saves the check on the ref that exists.
- The two lint rules, each with one case that fires and one that does not.
- Migration from v12 keeps every fact and decision.

## Out of scope

- Reading chat, mail or code hosts. trk stays offline. Agents read the sources and write what they find.
- Summaries made by a model inside trk.
- Automatic merge of duplicate refs or facts.

## Open questions

1. **Data sources.** Record a check of a data source as a fact of kind `learned` on the row (recommended: it has a proof, dedup and `replaces`), or as a ref of a new kind `data` with `trk check`?
2. **Facts on a board with no parts.** Allow `ws=` with no `part` (recommended), or require the board to configure `parts`?
3. **`TRACKER.md` size.** Card under every live row, under P1 and P2 rows only, or a link to `trk context` only?
4. **Send to a person who is not a stakeholder.** Add the person as a stakeholder with role `informed` (recommended: it records), or refuse the send until the person is added?
5. **Promises.** Keep two homes in the card (commitments, and `followup` items you own), or make commitments the only home for a promise to a person?
