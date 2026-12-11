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
trk facts ["<part>"] [--all] [--json]  the current facts by part, newest first (--all: the replaced and retired too, marked)
```

A fact has at most 25 words, at most 8 search words, a proof (the test, the decision or the trial) and a kind. Its part must be in the config key `parts`, a list in the config file such as `{"parts": ["Checkout", "Sync"]}` (the list is empty by default, so you add your parts first). Part names match without case; the config's spelling is stored.

Each refusal says in one sentence what to do, and writes nothing:

- the part is not in `parts`, or `parts` is empty;
- no proof, no kind, or a kind that is not in the list;
- the text has more than 25 words, or there are more than 8 search words;
- the picture is not a picture or video that a media folder holds;
- `replaces=ID` names a fact that does not exist, is already replaced or retired, or is in another part;
- the text is almost the same as a current fact of the same part (the same content words, half or more). The message names that fact. Use `replaces=ID` to replace it, or `--new` when it really is a different fact. trk never asks a question.

Saving a fact writes one row and no event. A replaced or retired fact leaves the search index.

## Where facts show

- `trk search` finds facts first and events last. It tries all the words (as prefixes, so it works while you type), then fills up with the content words of the question as whole words. A row that has more different words of the question comes first. A plain question works.
- People use other words than the part name. The optional config key `part_words` gives one home for them, for example `{"part_words": {"Checkout": ["till", "basket", "pay"]}}` (at most 20 words a part; the part must be in `parts`). A question word that is one of them also finds the facts of that part, with a lower weight than a direct match. No reindex.
- `trk lint` warns `crowded_part` when a part has more than 25 current facts: merge some, or split the part.
- `GET /api/facts` lists the parts (name, count of current facts, cover picture). `GET /api/facts?part=NAME` gives the current facts, the older ones and the tasks they point to.
- `trk export --json --redact` leaves the facts out, because they are private prose.
