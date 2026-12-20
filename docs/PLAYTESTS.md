# Playtest card

A playtest card asks a few questions about one build, and moves the tasks that wait for the answer. It is for a game ("Playtest"), and it works the same for software ("Acceptance check"): the word follows the config key `stage_profile` (`game` or `software`).

![A playtest card with one open question](screenshots/playtest.png)

## Why

Tasks that wait for a player pile up. The player has no list of what to look at, and the answers come back as chat lines that nobody ties to a task. One card gives the player one page of at most seven questions. When they finish, each task that was waiting for that answer gets the answer in its history and moves on.

## The flow

1. Tasks reach the stage `playtest` (status `waiting`). `trk play gaps` lists the ones that no card asks about yet. `trk lint` shows one line with the count.
2. Write the card:
   ```
   trk play new "Build 0.4" start="./game --build 0.4" intro="About ten minutes."
   trk play ask 1 "Does the double jump feel too floaty?" rows=21,22 place="Level 1" look="Jump over the first gap." options=Yes|No want=No
   trk play ready 1
   ```
   `trk today` then shows one action: `Play Build 0.4: 5 questions (12 rows wait)`.
3. The player opens the page `#/play` in the app. They tap an answer, say what they saw, and press `Finish` when done. Or you ask them in chat and record the exact words: `trk play answer <question id> Yes words="..."`. The page then shows the answer as "relayed".
4. `Finish` (`trk play finish <id>`) is one step. For each row with an answer it writes one event. A row at stage `playtest` moves to `ready`; an unstaged row that waits moves to `in_progress`; its `next_step` says `Act on the playtest answer: "<question>" <answer>`. A row in any other stage or status gets the event only. A row with no answer, or that another open card still asks about, stays as it is. The command prints how many rows moved, how many got an event only, and how many questions had no answer.
5. A done card takes no more answers. `trk play reopen <id>` opens it again.

## What the player sees

One calm column: the build, how to start, a progress bar, and the questions in order. One question is open at a time: where it is, the question, what to look at, a picture, big buttons (`Not sure` is always there) and a box "What did you see?". A click saves at once; words save when you leave the box or press `Next`. A failed save keeps the text and says so.

The `want` of a question (the answer you hope for) is hidden from the page and the API until the card is done. Then the done card shows `as hoped` or `not as hoped`, and what moved. The CLI shows `want` only with `--all`.

## Write a good question

One question, one fact, answerable in a second: a yes or no with a place to look. Limits: at most 7 questions on a card (split the card or drop a question), one `?` at the end, 120 characters, 2 or 3 options.

Good:
- "Does the double jump feel too floaty?" (one thing, tied to a place)
- "Did you see the checkpoint flag before you passed it?" (a fact, not an opinion of the whole game)
- "Can you reach the far ledge on your first try?" (the player can check it at once)

Bad:
- "What do you think of the game?" (no answer fits a button)
- "Are the controls responsive and is the camera comfortable?" (two questions in one)
- "Don't you agree the jump is too floaty?" (leads the player to the answer)

## Players and privacy

With one player the page shows their answer. With two or more, the page shows the count for each option, and labels the free text by player: `P1`, `P2`. Use these labels, not names. The player name on an answer is only what you pass as `player=`; the page never asks for one. Everything stays in your database; the page serves 127.0.0.1 only. Pictures are copied into `media/play/`.

## Software

Set `"stage_profile": "software"` and the page, the sidebar line and `trk today` say "Acceptance check" and `Check`. Rows wait at the stage "Awaiting validation". The rest is the same.

## Reference

`trk play`, `play <id> [--all] [--json]`, `play new`, `play ask`, `play drop`, `play ready`, `play finish`, `play reopen`, `play answer`, `play gaps`. API: `GET /api/play`, `GET /api/play/<id>`, `POST /api/play/answers`, `PATCH /api/play/<id>` with `{"status": "done"}` or `{"status": "ready"}`. Schema 14: run `trk init` once on an existing board. The play tables are not part of `trk export`.
