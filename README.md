<div align="center">

# trk

**One SQLite board that you and your Claude Code sessions share.**

<!-- badges:start -->
[![ci](https://github.com/obelaiquality/trk/actions/workflows/ci.yml/badge.svg)](https://github.com/obelaiquality/trk/actions/workflows/ci.yml)
![coverage](https://img.shields.io/badge/coverage-94%25-brightgreen)
![mutation score](https://img.shields.io/badge/mutation%20score-77%25-yellowgreen)
![tests](https://img.shields.io/badge/tests-473-brightgreen)
![python](https://img.shields.io/badge/python-3.9%2B-blue)
![zero runtime dependencies](https://img.shields.io/badge/runtime%20dependencies-0-brightgreen)
[![MIT licence](https://img.shields.io/badge/license-MIT-blue)](https://github.com/obelaiquality/trk/blob/main/LICENSE)
[![works with Claude Code](https://img.shields.io/badge/works%20with-Claude%20Code-d97757)](https://docs.claude.com/en/docs/claude-code)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/obelaiquality/trk/badge)](https://securityscorecards.dev/viewer/?uri=github.com/obelaiquality/trk)
<!-- badges:end -->

<img src="docs/screenshots/board.png" alt="The trk board" width="900">

</div>

## What it is

trk is a work tracker for people who run many Claude Code sessions. It keeps workstreams, items, drafts, approvals and cost in one SQLite file on your disk. You use it from a command line tool and a local web app. Claude reads and writes the same board, so a new session starts with the full picture instead of from nothing.

## Features

| | |
|---|---|
| **Needs me view** lists only what waits on you. | **Autopilot** raises stale rows, due dates and stuck approvals with fixed rules. |
| **Drafts** are written as markdown. You approve and send them yourself. | **Model routing** picks haiku, sonnet, opus or fable for each job. |
| **Cost per workstream** from your Claude Code transcripts. | **Local web app** with list, board, side pane and phone layouts. |
| **Session links** tie a Claude Code session to the item it works on, by evidence. | **Return on attention** ranks items Fund, Later or Cut against your weekly hours. |
| **OpenSpec** progress shows on each workstream that has a spec folder. | |
| **Claude Code skills** for setup, status, sweep, connect, draft, message, spec and autopilot. | **No dependencies.** Python 3.9 standard library only. |

## Screenshots

<table>
<tr>
<td width="50%"><img src="docs/screenshots/needs-me.png" alt="The Needs me view"><br><sub>Needs me: only what waits on you</sub></td>
<td width="50%"><img src="docs/screenshots/panel.png" alt="A workstream panel"><br><sub>Workstream panel with tokens and cost</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/screenshots/autopilot.png" alt="The Autopilot page"><br><sub>Autopilot: nudges, stale rows, stuck approvals</sub></td>
<td width="50%"><img src="docs/screenshots/drafts.png" alt="The Drafts page"><br><sub>Drafts rendered as markdown, never sent</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/screenshots/cost.png" alt="The Cost page"><br><sub>Tokens and cost per workstream</sub></td>
<td width="50%"><img src="docs/screenshots/phone.png" alt="The phone layout"><br><sub>Phone layout with a bottom tab bar</sub></td>
</tr>
</table>

## Quick start

1. Install the command.

   ```
   pipx install git+https://github.com/obelaiquality/trk
   ```

2. Create your board. This also records it as your default tracker, so every folder finds it.

   ```
   trk init
   ```

3. In Claude Code, add the plugin. It brings the skills and the hook that links sessions to your items.

   ```
   /plugin marketplace add obelaiquality/trk
   /plugin install trk@trk
   ```

Then run `trk doctor` to check the setup, `trk demo` to fill the board with invented sample work, and `trk ui --open` to open the app (it prints a sign-in link, `?t=<token>`, and your browser remembers it). `trk ui --url` prints the link again. For your own board, run `trk add ws "My first workstream"`.

trk finds the board in this order: `$TRK_DB`, the nearest `tracker.db` in the current folder or a parent (up to your home folder), then the default that `trk init` recorded in `~/.config/trk/default`. To work from a clone without installing, use `./bin/trk` in place of `trk`.

## Use with Claude Code

Open the folder in Claude Code and ask it to run the `setup` skill. It creates the database, asks your name, writes `trk.config.json` and starts the app. After that, ask for `status`, a `sweep`, a `draft`, `connect`, `spec` or `autopilot`. Session links are in [docs/SESSIONS.md](docs/SESSIONS.md), return on attention in [docs/ROA.md](docs/ROA.md) and OpenSpec in [docs/OPENSPEC.md](docs/OPENSPEC.md).

<img src="docs/screenshots/side-pane.png" alt="The app in a narrow side pane next to Claude Code" width="280">

## Connect your sources

trk works with no accounts. To let the `sweep` and `autopilot` skills read mail, chat, calendar and trackers, connect them through Claude Code and run the `connect` skill. Access is read-only. The URLs and the tools to allow for each source are in [docs/CONNECTORS.md](docs/CONNECTORS.md).

## Autopilot

`trk tick` checks the board with fixed rules. It needs no model and no network, and it raises suggestions you accept, snooze or dismiss on the Autopilot page. The `autopilot` skill adds drafts for the nudges that are due. It never sends anything. Schedules and safety settings are in [docs/AUTOPILOT.md](docs/AUTOPILOT.md).

## Model routing

`trk route <work class or text>` says which model should do a job. It goes up one tier after a failed attempt and caps `fable` at two at once. `trk usage-sync` reads your Claude Code transcripts and records tokens and cost per workstream. See the [user guide](docs/USER-GUIDE.md#model-routing-and-cost).

## Security

- The app listens on 127.0.0.1 only, and every request needs the token.
- Data stays in your local `tracker.db`. trk has no network code.
- It never sends, posts or deletes for you. Drafts wait for your approval.

Details and how to report a problem: [SECURITY.md](SECURITY.md).

## Documentation

- [Quick start](docs/QUICKSTART.md)
- [User guide](docs/USER-GUIDE.md)
- [Autopilot](docs/AUTOPILOT.md)
- [Connectors](docs/CONNECTORS.md)
- [OpenSpec](docs/OPENSPEC.md)
- [Sessions and links](docs/SESSIONS.md)
- [Return on attention](docs/ROA.md): which work gets your hours this week
- [Architecture](docs/ARCHITECTURE.md)
- [Changelog](CHANGELOG.md)

## Contributing

Run `make ci` before you open a pull request. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

MIT. See [LICENSE](LICENSE).
