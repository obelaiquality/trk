# Contributing

Thanks for helping. Small, focused changes are easiest to review.

## Set up

```
git clone <your fork> trk && cd trk
pip install -e '.[dev]'     # optional: only needed for fuzz and mutation tests
make ci
```

`make ci` runs the unit tests, the mutation-kill tests, the fuzz tests and the UI checks. Run it before you open a pull request. It is free and runs on your machine; the GitHub workflow is manual only (Actions tab, "Run workflow").

| Command | What it does |
|---|---|
| `make test` | Unit tests and mutation-kill tests (`python3 -m unittest`). Needs only the system Python. |
| `make venv` | Create `.venv` with hypothesis, mutmut, pytest and coverage (needs network once) |
| `make fuzz` | Property tests with hypothesis, for the CLI and the HTTP API |
| `make ui-check` | Contrast check, token audit and markdown renderer tests (needs Node) |
| `make ci` | test + fuzz + ui-check |
| `make coverage` | Measure unit-test coverage of `trk/` and write `coverage.json` |
| `make mutate` | Mutation tests with mutmut (slow, optional). The score feeds the badge. |
| `make badges` | Run coverage, then refresh the badge block in `docs/badges.md` and, with `--readme`, in README.md |
| `make demo` | Fill a database with sample data |
| `make run` | Start the local UI |

`make badges` runs `scripts/update_badges.py`. To refresh the block inside README.md, run `.venv/bin/python scripts/update_badges.py --readme`. The block sits between the two `badges:start` and `badges:end` marker lines, so keep them. The mutation score is as old as your last `make mutate`.

## Rules

- No runtime dependencies. The CLI and server use the Python 3.9 standard library only. `hypothesis` and `mutmut` are dev tools. The UI has no build step, no framework and no CDN.
- Keep imports on the hot path small (`sqlite3`, `sys`, `json`, `os`, `time`). Import other modules inside the command that needs them, so each command starts fast.
- All writes go through `create_row` and `update_row` so the CLI, ingest and the API share one set of checks and every write logs an event.
- A new write endpoint needs the same `Host`, `X-Trk` and content-type guards as the others, a guard test, and a 405 for a wrong method.
- UI: no global keyboard shortcuts, colours only from the CSS tokens (`make ui-check` fails on stray hex), and layout by container query so the side pane works.
- Add a test for each change. Use a temporary database, never your own.
- Style: plain Python, short functions, no clever tricks. Comments say why, not what. In text and docs, use short plain English.
- No personal, company or client data in the repo, the tests or the demo. Demo data is invented.

## Screenshots

`trk demo` stores "Alex" as "me" unless `TRK_ME` or the config sets a name, so a demo board shows no real name. Still check a screenshot before you add it. Take them with `TRK_ME=Alex` and the demo data only.
