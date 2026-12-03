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

## Settings

Three keys in `trk.config.json`, all positive numbers: `roa_hour_value` (default 100), `roa_budget_hours` (default 20), `roa_hurdle` (default 1.0).

## Over the limit

When an item's `actual_hours` is more than 1.5 times `roa_hours`, the tick adds an `over_limit` suggestion. It shows in the Autopilot list under "Due soon". Set `actual_hours` while you work (`trk set item:12 actual_hours=2.5`). Only hours are checked, because no token plan is asked. Hours from linked sessions are not counted: trk stores session dates, not durations.

## The weekly note

When you close an item the app asks once: "About how many hours did it take?" (optional) and stores `actual_hours`.

`trk learn [--json]` looks at done items that have both `roa_hours` and `actual_hours`, per workstream category. Dropped items, and items under a `closed` workstream (superseded, dropped or taken over), are not delivered work and are left out. With at least 5 in a category it takes the median of actual divided by estimate, clamps it to 0.5 to 3, and shows a note only when the factor is outside 0.8 to 1.25. The Portfolio page shows the note with Accept and Dismiss. Accept stores the factor (notes key `roa`), and the score then uses `roa_hours` times the factor for that category. Either answer is logged as a note event, and the category stays quiet until 5 more items are done. The sweep skill reads `trk learn --json` once a week.
