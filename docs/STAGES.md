# Delivery stages and definition of done

Open a ticket and choose **Stage**. After the first assignment, select **Stage** in the list or board grouping controls. Unchanged tickets remain under **No stage**. The queue retains priority, rank and dependency rules. Assign a stage by the next action the work needs.

| Stage | Enter when | Leave when |
|---|---|---|
| Ready | The next action is executable and approval requirements are met. | A worker starts. |
| Developing | Someone owns an active change or investigation. | Record the revision, checks, remaining risk and next step. |
| Awaiting integration | Work needs review, merge, a dependency or a combined build. | Verify the change in the intended target. |
| Awaiting playtest | The target is available for hands-on testing. | Record the result against the build and route. Return failures to Ready. |
| Awaiting decision | A named person must decide. | Record the decision and resume the next applicable stage. |
| Verified | The definition below is met. | Reopen if a regression appears. Supply fresh evidence when verifying again. |

## Definition of done

1. Describe an observable outcome and the acceptance conditions before starting.
2. Deliver the change in the intended target. For a code ticket, identify the integrated revision. For a playable feature, identify the actual package. For a prototype, identify the agreed study.
3. Run the applicable regression, integration and release checks. Reproduce the original defect and show the corrected behaviour. Investigate failed checks. Explain any inapplicable checks.
4. Verify the result where the user experiences it. Record the route, inputs, expected and observed result. For feel, comprehension, sound or art, include the required human response. A technical pass alone cannot approve those decisions.
5. Link evidence, resolve required dependencies and record any separate follow-ups. If an acceptance condition is outstanding, keep the ticket open at the relevant stage.

TRK requires a populated outcome and fresh verification evidence on entry to Verified. It also enforces configured proof rules. The reviewer checks the substance of the evidence. Closed means withdrawn or superseded. Existing tickets without a stage retain their legacy workflow.

## CLI example

Run `trk init` once after updating an existing board to schema 13. Use the new client for every writer.

```sh
trk set 42 stage=ready outcome="A retry restores the last checkpoint and keeps the earned key"
trk set 42 stage=developing
trk set 42 stage=integration waiting_on="Candidate build 8"
trk set 42 stage=playtest waiting_on="Retry at the tower on build 8"
trk ls --stage playtest
trk set 42 stage=verified status_reason="Build 8, tower retry restored the key on both inputs. See attached replay and regression report."
```

Ready and Developing retain the legacy in_progress status. The three waiting stages require a dependency and remain outside the ready queue. Verified maps to done. Software teams can skip playtesting when automated or other acceptance checks fully cover the outcome.
