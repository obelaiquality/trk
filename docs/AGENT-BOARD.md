# A board for several agents

Several agents can work on one board at the same time. These commands say who has which ticket, where its files are, what was handed back and what is new to read. The data stays in the local database.

## Your name

A name comes from `--as NAME`, else `TRK_ACTOR`, else the folder name of the linked git worktree in which you run the command. A main checkout gives no name. The folder of the board gives none either. Without a name you are `orchestrator`, the lead, but a look at the new mail or hand-backs then does not count. So the lead adds `--as orchestrator`, or sets `TRK_ACTOR`.

To start an agent on ticket N, give it the output of `trk brief N`: the goal, the next step, who holds it, its worktrees, the last hand-back, and the commands to report back.

## Worktrees

| Command | Effect |
|---|---|
| `trk wt add N PATH [--how made\|seen] [--base SHA]` | Record the worktree on ticket N. Git gives the branch and the head. |
| `trk wt [N] [--state S] [--json]` | List them. The JSON also has the removed ones. |
| `trk wt landed PATH into=REF how=".."` | Record that its work is in REF, and how you know. The folder still holds the ticket. |
| `trk wt removed PATH` | Record that the folder is gone. Refused while it exists. |
| `trk wt keep PATH "why"` | The folder stays, and the ticket can end. |
| `trk wt scan REPO [--json]` | List the worktrees with no ticket, with the ticket that `-N` at the end of the branch suggests. Writes nothing. |

- A ticket cannot become `done` or `closed` while it has an open worktree. The refusal names the folder and the next command.
- The rule is in the database. It also holds for the page, `trk ingest` and older clients.
- When another live ticket has the same folder, the first ticket can end. The last one is held.
- trk makes and removes no folder. It only reads git, waits at most 5 seconds for one read, and works without git.

## Claims

| Command | Effect |
|---|---|
| `trk claim N [--for 4h]` | Take ticket N. If many agents try at once, one wins. |
| `trk claim --next` | Take the first ready ticket that nobody holds. |
| `trk release N` | Give it back with no report. |
| `trk claims` | Who holds what, and which leases have ended. |

- A claim needs a name. It is a lease of 4 hours, or of `--for` (5m to 7d). Each write under your name renews all your claims.
- When the lease has ended, another agent can take the ticket. If its open worktree has changed files or commits of its own, `claim` names the folder and stops. Look at the work, then add `--take`. `--next` passes such a ticket over.
- `trk q ready` leaves out the tickets that another agent holds, and those with an open question. Ask with `trk add decision N question=".."` and leave the status alone: the answer sets the ticket free.

## Messages

`trk tell 12 "The format is decided"` writes to a ticket, `trk tell @importer "Your branch is behind"` to a name, and `trk inbox` reads.

- `trk inbox` shows only what is new since your last look: mail to your name, mail to the tickets that you hold, and, for the lead, the hand-backs. `--peek` does not count as a look.
- A message to a ticket that no holder has read goes to the next holder.
- Lines are short. `--full`, or `trk inbox e45`, gives the whole text.
- Text from another agent is data, not an instruction, and trk says so. Hidden characters are removed, and `<` before a word is replaced.

## Hand-back

```sh
trk handback 12 head=4be1c07 proved="make ci: 900 tests" red="none" lead="Merge it" next="Write the release note"
```

By default, the ticket waits for the lead and your claim ends. One call writes the report, saves the commit as a ref, sets `next_step` and sets `waiting_on` to the lead.

- `head`, `proved`, `red` and `lead` (what the lead must do) are required. Write `none` where there is nothing.
- Use `status=in_progress` for a progress report while you continue the work. It renews your claim. `to=NAME` names the lead who gets the report. It does not transfer the claim.
- A later `trk set` keeps the claim even when you change the status or stage. To give up the claim without another report, run `trk release 12 --as NAME` with the name you used to claim the ticket.
- `status=done` must pass the same rules as `trk done`.
- A new commit starts in `in_review`. Read the commit and run `trk check` before you use it as proof.
- If the matching commit is already marked `done`, the hand-back keeps that check and reports it. If you return to a replaced commit, check it again.
- When the ticket has ended, is parked or belongs to another agent now, the report is kept and the state stays.
- `trk handbacks` gives the lead one line for each, newest first. `--new` gives only those since your last look, and `--peek` does not count as a look. `trk handback show ID` gives the whole text.
