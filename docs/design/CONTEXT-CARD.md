# Context for the next worker

A worker takes ticket 42 after a handoff. The latest notes describe a test.
An earlier answer required the narrow door to stay open. The team also
promised a second test on a small screen. Recover both before changing code.

```sh
trk brief 42 --context --as iris
```

Use the name that holds the claim. The same read with `--json` returns
the ticket revision, the commands for the current state and a `context`
object. See [the worker guide](../AGENT-BOARD.md#recover-an-answer-before-acting).

## What stays current

* Read the current answer and the first three open commitments. Follow the
  row references when text is missing or too long. A partial answer could
  drop an exception. An open question or a reversal hides the old answer.
* A receipt describes what changed. Keep it with the answer it applied.
  Corrections, reversals and transfers keep their history on the timeline.
  Moving a decision or commitment changes the receiving ticket's revision.
  A command copied from an older brief must stop.
* A restricted dependency can block a ticket. In the worker brief, show
  the hold and withhold the dependency details. Full local reads remain
  available to a board operator. The brief is a view on a local database.
  It does not provide access control between users of that database.
* Keep the normal brief short. Only the current holder receives a suggested
  context command. Open the longer view when a decision or promise matters.
  The view cannot establish that a person agreed, that work happened or
  that an external source is still current. Keep it away from blind testers.

## Decisions from the original proposal

The [original design](https://github.com/obelaiquality/trk/blob/128ba32d9c085ec2357ec6360667992e60781ffa/docs/design/CONTEXT-CARD.md)
predated the worker brief. Reuse that command and its revision checks.
Keep one source for each value. This change needs no database migration.

| Question | Decision and reason |
|---|---|
| Where does a source check go? | Use `trk check` for a dated observation of an external state. Record a reusable lesson with its proof as a [learned fact](../FACTS.md). Check the source again before claiming it is current. |
| Can a fact omit its part? | Keep the required part. Use a ticket event for evidence specific to one ticket. An optional part would affect replacement, lookup, deduplication and migration. Consider those together in a separate change. |
| How much goes in the board export? | Keep the context in the live brief. Copying each card into `TRACKER.md` would create another version of the answer. |
| Does a send add a stakeholder? | Preserve the existing communication rules. A send records contact. It cannot establish the recipient's role or authority. |
| What is a promise? | Record a promise to a person as a commitment. A follow-up item tracks the work. Keep it in the item list without counting it again as a promise. |

Keep the source and project with an external reference. Two repositories
can have the same change number. This view never combines references by
matching numbers alone. It also does not infer an expiry date from the age
of a promise. Close or update the original row when the evidence changes.
