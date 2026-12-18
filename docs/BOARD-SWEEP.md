# Board maintenance

Run `trk sweep` for a read-only review. Each group shows up to 20 workstream IDs. Overdue reviews follow the backlog order. Ready work comes before holds, including dependencies and shared waits. Each set follows priority order, with P1 first. Within a priority, ranked work comes first in queue order. Earlier target dates break ties, followed by undated work. Lower IDs break remaining ties. Use `trk show ID` to check the current evidence. A review date means the work needs a check. It does not grant approval.

| Command | Effect |
|---|---|
| `trk sweep --enable` | Check this board now and enable periodic checks. |
| `trk sweep --last --json` | Read the last saved report without scanning. |
| `trk sweep --due` | Check only if enabled and due. |
| `trk sweep --disable` | Stop future checks. Keep the previous report. |

After a CLI event or a non-preview CLI tick, TRK checks whether six hours have passed. It skips an unchanged event number on the same day. No daemon, model, provider API or network request is needed. An idle board uses no resources. The automatic check starts after the original write commits. It uses zero lock wait and a 25 ms SQLite progress budget. It can retry after contention. The time budget applies to SQL work, not disk latency. Manual sweeps run to completion.

The sweep expires up to 50 open, unsnoozed tick suggestions for completed or closed workstreams. It leaves decisions, human waits, priority, queue rank and dependencies intact. A reopened dependency can block work again. Suggestions from other sources stay intact.

## At handoff

Read the saved report when you finish a job. Check the highest priority affected row first. A repeated job summary, missing wait, missing next action, inactive dependency or overdue review is a prompt to inspect evidence. Preserve an open failure until you can name the result that superseded it. Record the result with `trk event`. Use `trk set` for the specific status or next action only. Keep test results separate from playtest approval. Do not clear a person's hold because a build passed.

Use `trk q ready --json` to resume work. A full history review and duplicate search can run separately when a repeated problem needs investigation.
