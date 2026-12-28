# Facts

A fact is a small, clean note that outlives the task it came from. The log of a long project fills with machine notes, hangs on tasks that end, and repeats one fact in many files. Search cannot repair that, so trk keeps facts clean itself: the tool refuses a bad fact, the writer needs no discipline.

## The rules

1. Save only what changes a later choice.
2. Save at three moments: someone decides, a test proves something, or something was tried and dropped.
3. One fact has one home. Every other place links to it (`f12`).
4. A new fact replaces the old one. Only what is true now shows; older facts stay one step away.
5. Working papers (briefs, reports, logs) are not facts.

Read `trk facts "<part>"` before you work on a part.

## Commands

```
trk fact add "<text>" part=.. kind=decided|learned|dropped proof=".." [words="a, b, c"] [picture=NAME/file.png] [ws=ID] [on=YYYY-MM-DD] [replaces=ID] [--new]
trk fact retire <id> why=".."
trk fact show <id> [--json]          the fact, with the chain of facts it replaced
trk facts                            the parts with their number of facts, and how to read on
trk facts "<part>"                   the current facts of one part, newest first
trk facts <word> ...                 no part has that name: the 10 best facts with that word, one line each
trk facts --all                      every fact of every part, with the replaced and retired ones, marked
```

`trk facts` with no argument is short on purpose: the texts of all parts can cost 10,000 tokens. `--limit N` (0 = all), `--fields id,text` and `--width N` work with each form. `--json` stays whole unless you give a limit or fields. A word gives the same JSON shape as a part, with the key `search`. A word with no fact and no part is an error (exit 1). Replaced and retired facts are searched only with `--all`.

A fact has at most 25 words, at most 8 search words, a proof (the test, the decision or the trial) and a kind. Its part must be in the config key `parts`, a list in the config file such as `{"parts": ["Checkout", "Sync"]}` (the list is empty by default, so you add your parts first). Part names match without case; the config's spelling is stored.

Each refusal says in one sentence what to do, and writes nothing:

- the part is not in `parts`, or `parts` is empty;
- no proof, no kind, or a kind that is not in the list;
- the text has more than 25 words, or there are more than 8 search words;
- the picture is not a picture or video that a media folder holds;
- `replaces=ID` names a fact that does not exist, is already replaced or retired, or is in another part;
- the text is almost the same as a current fact of the same part (the same content words, half or more). The message names that fact. Use `replaces=ID` to replace it, or `--new` when it really is a different fact. trk never asks a question.

Saving a fact writes one row and no event. A replaced or retired fact leaves the search index.

## Test a lesson on another task

When working in parallel, use the `lesson_command` from `trk brief ID --as NAME --json`. Keep `--if-event`. A new observation requires the same ticket revision and no conflicting live claim. If someone already reported a different result, read the evidence before correcting it. An exact retry returns its original receipt and leaves later results in place.

Use this optional command after you test a current `learned` fact. Give the target workstream, the exact fact ID and a short reference to the result.

Link the fact to the source task with `ws=` when you save it. For example, a camera comparison belongs to the task that supplied the pictures. Another artist can find it with two relevant terms in the new task's title or goal. The worker brief identifies the source, its evidence and a contrary result if there is one. Test the new scene independently before recording a result. Keep unverified guesses out of the evidence.

```
trk lesson 42 f12 applied proof="Replay 7 created one order after two retries" --as tester
trk lesson 57 f12 contradicted proof="Replay 8 created two orders"
trk lesson 61 f12 unclear proof="The clock stopped before the retry"
trk lesson summary
trk lesson summary f12 --json
```

Use `applied` when the result supports the fact, `contradicted` when the test shows the opposite, and `unclear` when the test cannot decide. The proof can have up to 300 characters. TRK reads no files from it. Both forms accept `--json`. The writer can omit `--as NAME`.

Each observation adds a task event. An exact retry returns its original event reference. The summary uses the latest result per task and fact. It separates the source task, other tasks and facts without a linked source. Different task IDs alone cannot prove independent tests. Use `summary f12` to read the evidence. The results never change a fact or approve a task.

A brief shows the latest result and at most one current counterexample per relevant learned fact. The most recent visible contradiction includes the task, event reference and up to 120 characters of proof, even after a later success on another task. The optional JSON field is `counterexample`. Parked tasks, tasks with communication restrictions, sensitive data classes and failed data boundaries stay out. A completed task can supply evidence. Only active tasks accept new observations. Replacement and retirement remove a lesson from current results. The task timeline keeps the original events.

## Many parts: groups

With more than 8 parts the sidebar needs a shape. The optional config key `part_groups` is an ordered object of group name to part names, for example `{"part_groups": {"Money": ["Checkout", "Billing"], "Data": ["Sync"]}}`. A part is in at most one group; a part in no group shows under "Other", and the name "Other" is kept for that. The config check names an unknown part or a part in two groups.

- The sidebar shows one closed line for each group with its count of current facts; a click opens it and shows its parts. The group of the open part is open, and the open groups are remembered in the browser. With more than 8 parts and no groups it shows one line, "Notes". The round letter of a part shows only in the narrow rail (the first word that is not "the", "a" or "an").
- `#/notes` is the overview: each group a small section, each part a row with its count and its newest fact, and a filter box (name and `part_words`).
- `trk facts groups [--json]` prints the groups and their counts.
- `trk facts groups --suggest [--n K] [--json]` proposes groups from the words of each part's name, `part_words` and current facts (tf-idf, cosine, average-link clustering, K defaults to the rounded square root of the parts; no group is larger than twice the average, so a few common words cannot pull most parts into one group). It prints JSON to paste into the config, with a name idea for each group (its two most typical words). A part that shares no word with any other is left out and stays under Other. It never writes the config, and the same input gives the same output.
- `trk lint` warns `ungrouped_parts` when there are more than 8 parts and some are in no group.

`trk dupes` lists current facts of one part that say nearly the same (the test of `trk fact add`), so that one can replace the other.

## Where facts show

- `trk search` finds facts first and events last. It tries all the words (as prefixes, so it works while you type), then fills up with the content words of the question as whole words. A row that has more different words of the question comes first. A plain question works.
- People use other words than the part name. The optional config key `part_words` gives one home for them, for example `{"part_words": {"Checkout": ["till", "basket", "pay"]}}` (at most 20 words a part; the part must be in `parts`). A question word that is one of them also finds the facts of that part, with a lower weight than a direct match. No reindex.
- `trk lint` warns `crowded_part` when a part has more than 25 current facts: merge some, or split the part.
- `GET /api/facts` lists the parts (name, count of current facts, cover picture, newest fact, `part_words`) and the groups. `GET /api/facts?part=NAME` gives the current facts, the older ones and the tasks they point to.
- `trk export --json --redact` leaves the facts out, because they are private prose.
