# trk

<!-- badges:start -->
[![ci](https://github.com/obelaiquality/trk/actions/workflows/ci.yml/badge.svg)](https://github.com/obelaiquality/trk/actions/workflows/ci.yml)
![coverage](https://img.shields.io/badge/coverage-92%25-brightgreen)
![mutation score](https://img.shields.io/badge/mutation%20score-77%25-yellowgreen)
![tests](https://img.shields.io/badge/tests-199-brightgreen)
![python](https://img.shields.io/badge/python-3.9%2B-blue)
![zero runtime dependencies](https://img.shields.io/badge/runtime%20dependencies-0-brightgreen)
[![MIT licence](https://img.shields.io/badge/license-MIT-blue)](https://github.com/obelaiquality/trk/blob/main/LICENSE)
[![works with Claude Code](https://img.shields.io/badge/works%20with-Claude%20Code-d97757)](https://docs.claude.com/en/docs/claude-code)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/obelaiquality/trk/badge)](https://securityscorecards.dev/viewer/?uri=github.com/obelaiquality/trk)
<!-- badges:end -->

A personal work orchestrator for Claude Code: one SQLite board that you and your Claude sessions share, with a command line tool and a local web app.

![The trk board in dark mode](docs/screenshots/board-dark.png)

| | |
|---|---|
| ![The Needs me view lists only what waits on you](docs/screenshots/needs-me-dark.png) | ![The Autopilot page groups suggestions such as nudges and stale rows](docs/screenshots/autopilot-dark.png) |
| ![Drafts waiting for your approval, rendered as markdown](docs/screenshots/drafts-light.png) | ![The app in a narrow side pane next to Claude Code](docs/screenshots/side-pane.png) |
| ![The phone layout with a bottom tab bar](docs/screenshots/phone.png) | ![The cost page with tokens and cost per workstream](docs/screenshots/cost-dark.png) |

## Why

- One place for what is going on. Claude Code sessions forget between runs. A board in a local file does not.
- You stay in charge. Claude drafts, reads and files things. It never sends, posts or deletes without your approval of the exact text.
- Nothing to sign up for. One Python package, no dependencies, no account, no server. The data is a single SQLite file on your disk.

## Quick start

```
git clone <this repo> trk && cd trk
./bin/trk init
./bin/trk demo
./bin/trk ui --open
```

`init` creates `tracker.db` in the current folder. `demo` fills it with invented sample work. `ui --open` serves the app at http://127.0.0.1:7317/ and opens your browser with a sign-in link (`?t=<token>`); the browser remembers it. `trk ui --url` prints the link again. To start with your own board, skip `demo` and run `./bin/trk add ws "My first workstream"`.

With Claude Code: open the folder in Claude Code and ask it to run the `setup` skill. It creates the database, asks your name, writes `trk.config.json` and starts the UI. Then ask for `status`, a `sweep`, a `draft` or `autopilot`.

## Connect your sources (optional)

trk works with no accounts and no connectors. If you want the `sweep` and `autopilot` skills to read your mail, chat, calendar and trackers, connect them through Claude Code. There are three ways: a claude.ai connector, `claude mcp add --transport http <name> <url>`, or a project `.mcp.json` (start from `.mcp.json.example`). Run `/mcp` in Claude Code to sign in.

Covered: Gmail, Google Calendar, Google Drive, Microsoft 365, Slack, Notion, Linear, Jira and Confluence, GitHub, GitLab, Azure DevOps, Asana, ClickUp, Monday.com and Zoom. Each has its URL, what the sweep reads and the read-only tools to allow, in [docs/CONNECTORS.md](docs/CONNECTORS.md).

Ask Claude Code to run the `connect` skill. It lists the servers in your session, does one harmless read per source and saves your choice, so the sweep reads only those sources.

- Read-only by default. The sweep never sends, posts, replies or deletes.
- Drafts are never sent. You approve the text and send it yourself.
- Data lands only in your local `tracker.db`. trk has no network code.

## Autopilot

- `trk tick` checks the board with fixed rules, with no model and no network. It raises suggestions: stale rows, dates coming up, blockers, waits that have run too long, messages with no reply and approvals that are stuck.
- The Autopilot page shows them. Accept, snooze or dismiss each one with the mouse.
- The `autopilot` skill adds the model part: it reads your sources and writes drafts for the nudges that are due. It never sends anything.
- Run it by hand, with `/loop`, or on a schedule (cron, launchd, Task Scheduler) with a locked-down settings file.
- Details, schedules and the safety settings: [docs/AUTOPILOT.md](docs/AUTOPILOT.md).

## Model routing

- `trk route <work class or text>` says which Claude model should do a job: `haiku` for reading and lists, `sonnet` for drafts and code, `opus` for triage and design, `fable` for gates and root causes across systems.
- It goes up a tier after a failed attempt, caps `fable` at two at once and steps down after three passes.
- `trk usage-sync` reads your Claude Code transcripts and records tokens and cost per workstream. Change the class table with `work_classes` in the config. See the [user guide](docs/USER-GUIDE.md#model-routing-and-cost).

## What it needs

- Python 3.9 or newer. Nothing else to install.
- A browser, for the web app.
- Node, only to run the UI checks (`make ui-check`).

## Docs

- [Quick start, five minutes](docs/QUICKSTART.md)
- [User guide](docs/USER-GUIDE.md): concepts, the app, every command, config, FAQ
- [Autopilot](docs/AUTOPILOT.md) and [Connectors](docs/CONNECTORS.md)
- [Architecture](docs/ARCHITECTURE.md): schema, views, API, security
- [Contributing](CONTRIBUTING.md), [Security](SECURITY.md), [Changelog](CHANGELOG.md)

## Licence

MIT. See [LICENSE](LICENSE).
