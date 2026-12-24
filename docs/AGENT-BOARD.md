# A board for several agents

Several agents can work on one board at the same time. These commands say who has which ticket, where its files are, what was handed back and what is new to read. The data stays in the local database.

## Your name

A name comes from `--as NAME`, else `TRK_ACTOR`, else the folder name of the linked git worktree in which you run the command. A main checkout gives no name. The folder of the board gives none either. Without a name you are `orchestrator`, the lead.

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
