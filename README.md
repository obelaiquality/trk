# TRK

**Track your work, decisions and evidence in one local issue tracker.**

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

[Delivery stages and definition of done](docs/STAGES.md) · Group the board by stage and record acceptance evidence before verification.

[Playtest card](docs/PLAYTESTS.md) · Ask a player a few questions about one build, and move the tasks that wait for the answer.

TRK helps developers keep track of work across projects. Use it to manage bugs, features, tasks, reviews and follow-ups. Keep the next action and the evidence for each decision in the same place.

Use the command-line interface (CLI) or the local web app. You can also use TRK with a coding agent. You do not need an AI model, an account or a hosted service to use the core functions.

![TRK board with workstreams grouped by status](docs/screenshots/board.png)

## Why use TRK?

- Know what to do next. See work that is ready, overdue or waiting for your input.
- Keep context between development sessions. Record decisions, test results and next steps.
- Review changes with evidence. Attach screenshots and video clips to an issue.
- Keep control of external actions. Review drafts before you send them.
- Keep your tracker data on your machine.

TRK is a local tracker. It is not a hosted team collaboration service.

## Quick start

You need Python 3.9 or later and a browser. For the installation below, you also need Git and pipx.

1. Install TRK:

   ```sh
   pipx install git+https://github.com/obelaiquality/trk
   ```

2. Open a terminal in your project folder. Create a board:

   ```sh
   trk init
   trk doctor
   ```

3. Add your first workstream:

   ```sh
   trk add ws "Fix upload timeout" priority=P1
   ```

4. Open the web app:

   ```sh
   trk ui --open
   ```

   The command prints a sign-in link. Keep the token in this link private. Press Ctrl+C in the terminal to stop the server.

To try TRK without installation, clone this repository and use `./bin/trk` instead of `trk`. To explore sample data, run `trk demo` on a separate, empty board. See the [quick-start guide](docs/QUICKSTART.md).

## Core concepts

| Term | Meaning |
|---|---|
| Board | The collection of work that TRK stores in a SQLite database. |
| Workstream | A bug, feature or other unit of work with a status, owner and next step. |
| Item | A task or follow-up in a workstream. |
| Event | A dated record of a decision, result or change. |
| Evidence | Information that shows what occurred, such as a test result or screenshot. |
| Draft | A message that waits for review before you send it. |

## A typical workflow

For example, a developer must correct an upload error. Add the workstream, record the test result and set the next step.

```sh
trk add ws "Retry timed-out uploads safely" category=Engineering priority=P1
```

Use the ID that TRK returns. The commands below use ID 1 as an example.

```sh
trk add item 1 "Add a concurrent retry test"
trk set 1 status=in_progress next_step="Run the retry test"
trk event 1 "Reproduced the timeout on staging."
trk set 1 outcome="Two concurrent retries return the same file ID."
trk show 1
trk q needs_me
```

Use `trk ls` to list workstreams. Use `trk q backlog` to review the backlog. Open the web app to review the board.

![Example of an engineering issue](docs/screenshots/engineering.png)

### Review visual changes

Attach images or video to a workstream. For example, compare two versions of a game level or a user interface.

```sh
trk attach 1 ./before.png "Before the change"
trk attach 1 ./after.png "After the change"
trk ui --open
```

Use your own files and workstream ID. Open a thumbnail to see the full image.

![Visual review with before and after evidence](docs/screenshots/review.png)

See [visual review](docs/VISUAL-REVIEW.md) for media storage and backup instructions.

## Use TRK with coding agents

Use the same local board with Codex, OpenCode, Claude Code or another agent that can run terminal commands.

| Agent | Integration |
|---|---|
| OpenAI Codex | CLI and local Codex plugin |
| OpenCode | CLI and project skills |
| Claude Code | CLI and existing plugin |
| Other local agents | CLI and portable instructions |

Follow the [agent integration guide](docs/AGENT-INTEGRATIONS.md) to set up your agent. The guide explains which functions are specific to Claude Code.

The [portable skill](skills/trk-work/SKILL.md) includes [eight workflows](docs/AGENT-INTEGRATIONS.md#choose-a-workflow) for setup, source connections, status, sweeps, maintenance, specifications, drafts and messages. Copy the full skill folder so the agent can open each reference.

See the [compatibility matrix](docs/COMPATIBILITY.md) for test coverage. Import [session totals](docs/SESSION-USAGE.md) from different providers or [route work by capability](docs/ROUTING.md).

## Additional functions

| Function | Use |
|---|---|
| Needs me | Find work that waits for your input. |
| [Board maintenance](docs/BOARD-SWEEP.md) | Preview stale statuses with `trk sweep`. Use `trk sweep --enable` to check this board during normal work. |
| Autopilot | Use `trk tick` to find stale work, due dates and approvals. Review the suggestions. |
| Drafts | Prepare messages for human review. |
| OpenSpec | Show progress for workstreams with a local specification folder. |
| Return on attention | Rank work against your available hours. |
| Model routing and cost | Select a Claude model for a task and read usage from Claude Code transcripts. |
| Connectors | Use optional Claude Code connections to read external sources. |

The core Autopilot checks use fixed rules. They do not need an AI model or a network connection.

## Data and security

TRK selects a database in this order:

1. The path in the `TRK_DB` environment variable.
2. The nearest `tracker.db` in the current folder or a parent folder, up to your home folder.
3. The default board that `trk init` records in `~/.config/trk/default`.

Run `trk doctor` to check which board is active. Use `trk init --default` to select a new default.

The local web server listens on 127.0.0.1. Access requires a token. The core tracker does not send data to an external service. Optional agent integrations can access external sources through their own tools and permissions.

Back up the database and its related media, drafts and configuration. Do not commit private tracker data to Git. See [security](SECURITY.md) and [visual review](docs/VISUAL-REVIEW.md).

## Documentation

| Guide | Contents |
|---|---|
| [Quick start](docs/QUICKSTART.md) | Installation and first board |
| [User guide](docs/USER-GUIDE.md) | Commands and web app |
| [Autopilot](docs/AUTOPILOT.md) | Checks and schedules |
| [Connectors](docs/CONNECTORS.md) | Optional external sources |
| [Sessions](docs/SESSIONS.md) | Links between work and agent sessions |
| [OpenSpec](docs/OPENSPEC.md) | Specification progress |
| [Return on attention](docs/ROA.md) | Work priorities and time budgets |
| [Architecture](docs/ARCHITECTURE.md) | System design |
| [Changelog](CHANGELOG.md) | Changes between versions |

## Contribute

Read [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md). Run `make ci` locally before you open a pull request.

TRK uses the Python standard library at runtime. The web app has no framework or build step.

## Licence

MIT. See [LICENSE](LICENSE).
