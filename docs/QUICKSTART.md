# Quick start

Five minutes from clone to your first workstream. You need Python 3.9 or newer and a browser. Nothing else.

## 1. Get it

```
git clone https://github.com/obelaiquality/trk.git && cd trk
```

Check Python: `python3 --version`.

## 2. Without Claude Code

Create a database in the current folder and look at the sample board:

```
./bin/trk init
./bin/trk demo
./bin/trk ui --open
```

The app opens at http://127.0.0.1:7317/ through the sign-in link that `trk ui` prints (it ends in `?t=...`; `trk ui --url` prints it again). Click around, then stop the server with Ctrl+C.

Start your own board. Delete the sample first (it is only a file):

```
rm -f tracker.db tracker.db-shm tracker.db-wal
./bin/trk init
```

Add your first workstream, a to-do and a note:

```
./bin/trk add ws "Billing revamp" category=Product priority=P1 next_step="Draft the spec"
./bin/trk add item 1 "Review the pricing copy" priority=P2 due=2026-12-04
./bin/trk event 1 "Kickoff done, scope agreed"
./bin/trk ls
./bin/trk show 1
```

`1` is the workstream id that `add ws` printed. See what needs you:

```
./bin/trk q needs_me
```

Optional: put `trk` on your PATH so you can type `trk` instead of `./bin/trk`. Either symlink `bin/trk` into a folder on your PATH, or run `pip install -e .` in the repo (needs pip 21.3 or newer).

Run the free check that raises suggestions, then look at the Autopilot page in the app:

```
./bin/trk tick
./bin/trk q autopilot
```

Where the files go: the database is `./tracker.db`, or the path in `$TRK_DB`. Set `TRK_DB` if you want to run `trk` from any folder.

## 3. With Claude Code

1. Open Claude Code in the repo folder (`cd trk && claude`).
2. Ask it to run the `setup` skill. It checks Python, creates the database, asks for your name and categories, writes `trk.config.json`, can load the demo data, and starts the UI.
3. Talk to it normally:
   - "Add a workstream for the billing revamp, P1, waiting on Priya."
   - "What needs me?" (the `status` skill)
   - "Draft a nudge to Priya about the estimate." (the `draft` skill; it never sends)
   - "Do a sweep." (the `sweep` skill; reads your connected tools, if any)
   - "Connect Slack and GitHub." (the `connect` skill; shows the steps and saves which sources the sweep may read)
   - "Run autopilot." (the `autopilot` skill; reads your sources, drafts the nudges that are due, never sends)
4. Keep `./bin/trk ui --open` running in a browser tab or a side pane. The page refreshes by itself when Claude writes to the board.

Claude reads `CLAUDE.md` in the repo, which tells it to use `./bin/trk` for every change and never to send, post or delete without your approval of the exact text.

## 4. Optional: cost and model choice

```
./bin/trk usage-sync      # read Claude Code transcripts, record tokens and cost
./bin/trk route triage    # which model should do this kind of job
```

## Next

- [User guide](USER-GUIDE.md) for every command and the app tour.
- [Autopilot](AUTOPILOT.md) to run the checks on a schedule.
- [Connectors](CONNECTORS.md) to connect Slack, mail, Notion and others (optional).
