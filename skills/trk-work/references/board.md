# Board and sources

## setup

Check `python3 --version` for Python 3.9 or newer. Do not install software without permission. Use `trk doctor --json` to distinguish a missing board from an inaccessible one. TRK looks for `TRK_DB`, a nearby `tracker.db` or a recorded default. For an existing board, run `trk stats` and preserve its data.

For an authorized new board, run `trk init` in the intended folder. The first board can become the default. Ask for the user's display name and any custom categories. Preserve existing config keys. Use `TRK_CONFIG` if set, otherwise `trk.config.json` next to the database. A minimal example is `{"me":"Alex"}`. Verify with `trk doctor --json` and `trk ls --json`.

Offer `trk demo` only for an authorized sample board. Replacing data with `--force` requires explicit confirmation. For real work, offer `trk add ws "First release" category=Engineering` using a configured category. If the user wants the local UI, use `trk ui --port 7317` or `--port 0` for a free port. Keep it on loopback. Direct the user to the sign-in link in their terminal. Never copy the token into chat.

## connect

1. Inventory the session's available **read** tools by source. Distinguish availability from authentication. Ask which sources the user wants enabled. A local board works without connectors.
2. For missing access, let the user connect through their host. Never request tokens or sign-in codes. Test only chosen sources with one minimal read each. Avoid unrelated bodies. Report failures and exclude them from the enabled list.
3. For an authorized configuration change, preserve other keys and set `sources_enabled` to the exact source names that passed. For example, `{"sources_enabled":[]}` disables all external reads. Keep credentials and message content out of config.
4. Recheck `trk doctor --json` and `trk tick --dry-run --json`. Verify the roles and enabled list. If the installed CLI rejects the key, undo only your edit and report the incompatibility. Use the same process to remove a source.

## Pause one ticket

Use `trk tell 12 "Check the totals" --as fern` for advice. To stop work, read the current `revision` with `trk brief 12 --as fern --json`. Substitute it for `e90` in `trk pause 12 "Missing last row" --as fern --if-event e90`.

Read the returned message with `trk inbox e91`. After verification, only the sender or live holder can clear it. In `trk resolve 12 e91 "Counted all rows" --as iris --if-event e94`, use the original message ID for `e91` and a fresh revision for `e94`. Recheck the brief for remaining holds.
