# Board maintenance

Run `trk sweep` for a read-only review. Each group shows up to 20 workstream IDs. Overdue reviews follow the backlog order. Ready work comes before holds, including dependencies and shared waits. Each set follows priority order, with P1 first. Within a priority, ranked work comes first in queue order. Earlier target dates break ties, followed by undated work. Lower IDs break remaining ties. Use `trk show ID` to check the current evidence. A review date means the work needs a check. It does not grant approval.

| Command | Effect |
|---|---|
| `trk sweep --enable` | Check this board now and enable periodic checks. |
| `trk sweep --last --json` | Read the last saved report. Check visibility only for the listed IDs. |
| `trk sweep --due` | Check only if enabled and due. |
| `trk sweep --disable` | Stop future checks. Keep the previous report. |

When enabled, TRK checks whether six hours have passed after a successful board change. This includes `add`, `set`, `check`, `event`, `done`, `park`, `unpark`, `ingest`, handbacks, waits, deliveries, playtest card changes, workstream edits in the app and non-preview ticks. It skips an unchanged event number on the same day. Reading a brief or previewing a delivery does not start a sweep.

The check starts after the write commits. It uses zero lock wait and a 25 ms SQLite progress budget. Disk latency can add time. If the database is busy, the next write can retry. An idle board does no work. There is no background process or model call.

The saved report keeps its original day and event number. `stale=true` in JSON means the day, board event or visibility changed. The report omits IDs that are now parked or restricted. Use `trk sweep` for a current view before acting. Manual sweeps run to completion.

The sweep expires up to 50 open, unsnoozed tick suggestions for completed or closed workstreams. It leaves decisions, human waits, priority, queue rank and dependencies intact. A reopened dependency can block work again. Suggestions from other sources stay intact.

## Recover an open item

`open_on_done_row` lists shared done or closed tickets with an open or waiting item. Drafts alone appear only in `trk lint`. The saved report omits a ticket when its last open item leaves or finishes.

Check the board with `trk doctor`. Read the evidence on the old ticket. Use the item brief to confirm its parent and revision. A note on the item alone can make its revision newer than the ticket's.

```sh
trk show 8
trk brief item:4 --as iris --json
```

If the check passed, record its proof for this item only. Replace `8` and `e12` with the parent ID and revision from the brief.

```sh
trk done item:4 "Verified the export in build 7" --ended-parent --parent 8 --if-event e12 --actor iris
```

If work remains, choose a live shared ticket on the same board instead. Read its brief and use its revision for `--if-destination`. This example moves the item to ticket 9.

```sh
trk brief 9 --as iris --json
trk set item:4 ws_id=9 --parent 8 --if-event e12 --if-destination e16 --actor iris
```

A move keeps the item's status, owner and due date. A waiting review stays waiting. Both commands leave the old ticket, its reason and approvals intact. Each requires current revisions and respects other workers' live claims. If a check fails, read the briefs again before acting.

## Check waits

These groups show IDs only. The sweep omits parked work, communication restrictions, failed data boundaries and data outside the public and internal classes. It leaves waits, stages and next steps alone.

| Group | What to check |
|---|---|
| `delivered_wait` | An active workstream still waits for a delivery with recorded proof. Check that the receipt covers this wait. |
| `untracked_integration` | No matching registered release wait. Check the source or use a ticket dependency. |
| `source_ended` | The source ticket ended while the integration wait remained. Look for proof or cancellation. |
| `closed_with_wait` | A done or closed workstream still has a value in `waiting_on`. |
| `closed_with_next_step` | A done or closed workstream still has a next step. Check for unfinished work. |
| `integration_with_ready_card` | A question on a ready [playtest card](PLAYTESTS.md) links to work still in integration. Check the target before you change the stage. |

The sweep compares the entire wait with the delivery key, ignoring case and extra spaces. Registered waits also require the same source ticket and an exact revision in its receipt. Older waits can match by name for review only. A note, a different build number or a longer request does not match. A receipt does not confirm a playtest or grant approval.

## Replace a build wait with the next action

Use a dependency for ordinary work that another ticket blocks. For a specific release, register the revision and the step after delivery. A worker with a clean Git change can [register it in the hand-back](AGENT-BOARD.md#hand-back-a-change-that-needs-a-release). Otherwise, use the separate wait below. For example, a worker changes a platform on #42 and the release is tracked on #81.

```sh
registration=$(trk wait 42 source=81 key="Candidate 8" ref=asset-73 then=playtest on=@reviewer next="Check the landing at both edges" --if-event e89 --as iris) &&
trk release 42 --as iris --if-event "${registration%% *}"
```

Use the `revision` in your brief for `e89`. Wait registration changes that revision. The shell uses the first word of the successful reply as the new event ID. In a JSON client use the `event` field of `wait --json`. If another change intervenes, check the [original assignment](AGENT-BOARD.md#resume-the-same-assignment) before retrying the release. Keep the guard.

The release lead previews the delivery separately. The preview shows which tickets would advance and what still blocks the others. Run it without `refs` to see the requested references. Confirm inclusion against the actual artifact. TRK records evidence supplied by the lead or a build adapter.

```sh
trk deliver 81 key="Candidate 8" refs=asset-73 --as lead --json
```

Replace `e90` and `e91` with the source `revision` and comma-separated `bindings` from the preview. These options restrict a delayed write to the source and waits you reviewed. A later change to the source stops the write. A late registration stays pending, even for the same revision. Without those options `deliver` checks all current waits.

```sh
trk deliver 81 key="Candidate 8" refs=asset-73 proof="Manifest 821 lists asset-73" --if-event e90 --bindings e91 --as lead --apply
```

Before you finish a release, read `trk brief 81`. It shows up to three registered waits on that source. Use the delivery preview for the full list. If a source ends or a receipt leaves a matching wait in place, `trk q brief --json` includes up to three affected ticket IDs in `release_review`, in queue order. Read `trk brief 42` on the first affected ticket.

| What you see | What to check |
|---|---|
| `awaiting receipt` | Verify the exact artifact and revision before delivery. |
| `receipt held` | Preview again. Check new edits, claims, open dependencies and decisions. |
| `ticket changed` | The sweep reports `changed_wait`. [Review the changed wait](#review-a-changed-wait) before you retry. |
| `source ended` | Look for evidence or cancellation. Confirm the next action with the ticket owner. |

These reads leave the queue, claims and inbox unchanged. They omit parked and restricted links. A source can end without delivering anything. For older text-only holds, use the sweep and inspect the evidence.

Unread messages from other workers on the source block delivery, even when nobody holds the ticket. The source holder reads them with `trk inbox --as lead --full` using their own name. Releasing the claim or using `--peek` leaves unread messages pending. Resolve open source dependencies, decisions and approvals before applying a receipt.

If the source is already done, nobody can claim it. A named delivery preview shows `source_mail` when that reader still has messages to review. Use `trk inbox --finished 81 --full --as lead` with the source number and the same reader name. Read each page. Resolve any concerns before you preview and apply the receipt again. This review only moves that reader's position on the finished ticket. Looking up individual events or using `--peek` leaves the position unchanged. No claim, ticket, receipt or other inbox changes.

The source ticket, delivery key and case-sensitive reference must match. Use a fresh key for a replacement build. Adding a verified reference under the same proof is allowed. Without confirmed references a receipt can flag old waits for review, but advances none. Repeating an identical delivery does not duplicate the receipt. Preview again after a blocker clears.

With the default setting, a write can renew your own expired claim between preview and delivery. In [ticket mode](AGENT-BOARD.md#renew-one-ticket-at-a-time), an expired claim requires an explicit claim. If the result says `claimed`, check the holder before doing anything else. Only release your own claim when finished. Refresh the preview and retry with the same proof.

`on=@reviewer` requests one local inbox notice with the ticket and receipt IDs. `on=Reviewer` is a label only. Neither sends anything outside this board. Reviewers keep their own decision.

For a software release use `then=ready next="Run the external smoke check"`. The ticket returns to the queue at its old priority and rank. For acceptance use `then=decision on=Approver` and name the question in `next`. Review stages remain waiting. Nothing here approves, finishes or changes a person's decision.

An integration with its own start checks can set `TRK_MANUAL_READY_AREAS` to a comma-separated list of `plan_area` values. Matching tickets require the integration's usual manual start check. Delivery can still send them for review.

Create a ticket in a reserved area with `status=waiting`. Start it with the integration's reviewed update. A bulk import can add evidence or edit a note. If it tries to start reserved work or remove a reserved area, TRK rolls back the batch. Use a separate reviewed update for an area change.

Register a first wait on active, unblocked work. For an existing wait, [review the registration](#review-a-changed-wait) with its owner. Keep the hold in place. Applying a receipt checks for intervening edits, live claims, worktrees, dependencies, decisions and approvals inside the write transaction. Any new note or change to the target invalidates the instruction, even if the old values are restored. Claim and release events alone allow a retry once the claim ends.

If every reviewed ticket acquires a claim while you check the release, you can still record its verified contents. Use `--bindings none` with the preview's `--if-event eID`, verified `refs=` and proof. This moves zero tickets even if the claims end during the check. Their briefs show the held receipt. Preview again after the holders finish.

A late handback stays in the timeline. It cannot replace a registered release wait or redirect a decision or playtest. Read the report before changing the instructions. A fresh report on a registered ticket counts as a change and blocks the old instruction.

### Review a changed wait

Keep the ticket in integration. Never clear the hold with `set` before changing the registration. Only the current claim holder can revise it. If nobody holds the ticket, the last registrant can revise it. Use your own name in place of `iris`.

1. Read `trk brief 42 --as iris --json` and `trk show 42 --json`. Check the edits, `waiting_on` and `waiting_reason`. If `claim.live` is true, check `claim.holder`. Stop if another worker holds the ticket or if a different wait, decision, approval, dependency or open worktree needs attention.
2. Preview `trk deliver 81 key="Candidate 8" refs=asset-73 --json` without `--apply`. If `receipt` has an event ID, stop. Inspect its proof in `trk timeline 81 --json` and review the next action with the owner. Do not register a delivered revision again.
3. Match the `binding` for #42 in the brief to the registration in `trk timeline 42 --json`. Review the source, key, reference, next step, stage and reviewer. If the instructions changed, the source ended or the hold has no registration, stop and consult the owner.

**Same delivery.** After a note triggers `ticket changed`, use `--reaffirm` if the original plan still applies. In each example, replace `e91` with the reviewed binding and `e92` with the current `revision` of #42.

```sh
# Stop if the release already has a receipt for this reference.
trk wait 42 source=81 key="Candidate 8" ref=asset-73 --reaffirm e91 --if-event e92 --as iris
```

**Different delivery.** Use `--replace` to change the source, key or exact reference in one transaction. Preview the replacement too, for example `trk deliver 81 key="Candidate 9" refs=asset-74 --json`. If either preview shows a receipt, stop and inspect the proof on that source. Leave another worker's claim alone.

Choose one example. For `--if-source e93`, use the original source's `revision` from `trk brief 81 --json`. Add `--if-destination` only when the source changes. For #82, preview the delivery on #82 and use the `revision` from `trk brief 82 --json` for `e94`.

```sh
# Same source. Keep the original next step.
trk wait 42 source=81 key="Candidate 9" ref=asset-74 --replace e91 --if-event e92 --if-source e93 --as iris --json
```

```sh
# Different source. Update the playtest question.
trk wait 42 source=82 key="Candidate 9" ref=asset-74 next="Check both edges after a jump" --replace e91 --if-event e92 --if-source e93 --if-destination e94 --as iris --json
```

Both forms keep the review stage and reviewer. The player still decides. If a check fails, reread the briefs and receipts before retrying. After success, release your own claim when finished. Preview delivery again to get the new binding.

## At handoff

Read the saved report when you finish a job. Check the highest priority affected row first. A repeated job summary, missing wait, missing next action, inactive dependency or overdue review is a prompt to inspect evidence. Preserve an open failure until you can name the result that superseded it. Record the result with `trk event`. Use `trk set` for the specific status or next action only. Keep test results separate from playtest approval. Do not clear a person's hold because a build passed.

Use `trk q ready --json` to resume work. A full history review and duplicate search can run separately when a repeated problem needs investigation.
