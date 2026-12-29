# Return on attention (RoA)

One question: which work gets my hours this week? Each open item gets a score. The list is ranked, and a line shows where this week's hours run out.

## The three answers

Set them in the app (open a workstream, Items tab, Score) or on the command line:

```
trk set item:12 roa_worth=10 roa_chance=likely roa_hours=1
```

- `roa_worth`: 1, 3, 10, 30 or 100. What it is worth if it works.
- `roa_chance`: `unlikely`, `maybe` or `likely`. Will it work and get used.
- `roa_hours`: your own hours, above zero.

Three more have defaults and sit behind "More": `roa_undo` (`easy`, `costly`, `one-way`; default `easy`), `roa_know` (how soon you know: `day`, `week`, `month`, `later`; default `week`) and `roa_opens` (what it opens up: 0, 3 or 10; default 0). `actual_hours` is the hours it really took.

## The score

```
RoA = F * (P*(V+O) - (1-P)*D) / (A + T/H)
```

V is worth and O is what it opens up. P is 0.3, 0.5 or 0.8 for unlikely, maybe, likely. D is the downside if it fails: 0 for easy, 0.3 V for costly, 1.0 V for one-way. F is the feedback speed: 1.0, 0.8, 0.6 or 0.4. A is your hours. T is the token cost in dollars of the sessions linked to the item (0 with none). H is what an hour of you is worth in dollars.

Check: worth 10, likely, 1 h plus $20 of tokens gives 5.3.

## The call

Items are ranked by score. Below the hurdle (default 1.0), or with no positive return: **Cut**. Otherwise **Fund** while the running hours (A + T/H) fit the weekly budget, and **Later** from the first item that does not fit. Cut is advice only: trk never closes an item by itself. Unscored open items are one count line at the end.

`trk roa` prints the list and `13.8 of 20 h used`; `trk roa --json` gives the same as data. The Portfolio view in the sidebar shows it as a table with one bar and the dashed budget line.

## Compare the next two choices

Run `trk groom --suggest` before you change a queue. Add `--json` for an agent. This reads one board snapshot. It never moves a ticket, starts a worker or approves a cost.

- **First** follows `trk claim --next`. It skips holds, restricted rows and all active claims. Your own active work can still appear in `trk q ready`. An expired claim with unfinished work stays with its holder.
- **Alternative** compares only tickets in the same priority band. A P1, an explicit rank or a deadline takes precedence. At most one open to-do, review or follow-up counts per ticket. Only its highest current return counts. The alternative must clear the configured hurdle and beat the first estimate. Ties keep the queue order.
- **Unknown** counts free tickets without a usable delivery estimate. Check items last edited more than seven days ago and estimates that have run out. An edit date alone cannot verify the estimate. Without comparable evidence, keep the order.

Use the existing score fields on a few real contenders. Name the failure in the item and the user outcome on its parent. Keep evidence in `source_link`. The preview reports whether a link exists. It does not print the link or verify it. Include the review in your hours. The score uses the full estimate and accepted `trk learn` factors. Remaining hours appear only if you recorded `actual_hours`.

Two items without session records can be compared on time alone. A missing cost stays unknown. An item with an unpriced session gets no score. Compare priced items only with other priced items. Recorded charges are historical. Check remaining costs, scarce equipment and review time separately. If they reverse the choice, keep the queue.

## Reserve one research question

Give an open item an explicit `effort="research: ..."` stopping rule. Use its title for the question, the parent's outcome for the decision and its next step for the cheapest test. Set `roa_hours` to the time limit. A score is optional. If you estimate the chance, estimate the chance of settling the decision. A result against the idea can save a full build.

For example, on a sample board where ticket 12 owns the experiment, run

```sh
trk set 12 outcome="Decide whether to build a new rig" next_step="Compare two still poses at play size"
trk add item 12 "Can the existing rig show a warning?" roa_hours=0.5 "effort=research: Keep the rig if both poses read. Stop after one pair."
trk groom --suggest --spare-hours 0.5 --json
```

Only give spare hours when a worker **and** the required equipment are free for independent work. This time is separate from the weekly budget. Without it, the oldest bounded question stays visible as deferred. With it, the oldest fitting question on a separate ticket gets first consideration. Age counts days since item creation. The deferred count covers distinct tickets. No percentage or quota applies.

The JSON keys are `first`, `alternative`, `research`, `reason`, `unknown` and `research_deferred`. A missing choice is `null`. Each choice has a ticket `id` and an `item_id` when available. The research state is `consider` or `deferred`.

An experiment missing its decision, test, stopping rule or time limit stays in the deferred count. When no bounded question is available, the preview names the oldest incomplete one and what it lacks.

Use `trk groom ID ...` only for a deliberate change. Recheck availability with `trk claim --next --brief --as worker` for the next free ticket. Read the returned ID. Another worker can have taken your first choice.

## Settings

Three keys in `trk.config.json`, all positive numbers: `roa_hour_value` (default 100), `roa_budget_hours` (default 20), `roa_hurdle` (default 1.0).

## Over the limit

When an item's `actual_hours` is more than 1.5 times `roa_hours`, the tick adds an `over_limit` suggestion. It shows in the Autopilot list under "Due soon". Set `actual_hours` while you work (`trk set item:12 actual_hours=2.5`). Only hours are checked, because no token plan is asked. Hours from linked sessions are not counted: trk stores session dates, not durations.

## The weekly note

When you close an item the app asks once: "About how many hours did it take?" (optional) and stores `actual_hours`.

`trk learn [--json]` looks at done items that have both `roa_hours` and `actual_hours`, per workstream category. Dropped items, and items under a `closed` workstream (superseded, dropped or taken over), are not delivered work and are left out. With at least 5 in a category it takes the median of actual divided by estimate, clamps it to 0.5 to 3, and shows a note only when the factor is outside 0.8 to 1.25. The Portfolio page shows the note with Accept and Dismiss. Accept stores the factor (notes key `roa`), and the score then uses `roa_hours` times the factor for that category. Either answer is logged as a note event, and the category stays quiet until 5 more items are done. The sweep skill reads `trk learn --json` once a week.
