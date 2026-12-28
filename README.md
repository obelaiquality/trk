# TRK

**A local issue tracker for software and game development.**

Keep the bug, the next step and the proof of a fix on one ticket. Review a failed upload in the terminal or compare two frames from a playtest in the browser. Both views read the same SQLite database.

**Python 3.9+** · **No runtime dependencies** · **Works offline** · [MIT](LICENSE)

[Try the demo](#try-the-demo) · [Track a bug](#track-a-bug) · [Review a build](#review-a-build) · [Work with agents](#work-with-agents) · [User guide](docs/USER-GUIDE.md)

[![A TRK board with an upload bug and a game ticket open beside two screenshots of the same jump](docs/screenshots/review.png)](docs/screenshots/review.png)

[See the full board](docs/screenshots/board.png) · [Inspect an engineering ticket](docs/screenshots/engineering.png) · [Open a playtest example](docs/screenshots/playtest.png)

## Try the demo

Use Git and Python 3.9 or later. Run this in Bash or Zsh to open a sample board in your browser. The demo uses a temporary folder. It leaves your default board alone.

```sh
git clone https://github.com/obelaiquality/trk.git && cd trk && (
  demo=$(mktemp -d) || exit 1
  export TRK_DB="$demo/tracker.db" TRK_ME=Alex
  ./bin/trk demo && ./bin/trk ui --open
)
```

Open a ticket to see its next step and history. The server listens on `127.0.0.1`. Keep the sign-in link private. Press **Ctrl+C** in the terminal to stop the server.

## Track a bug

Install the CLI with [pipx](https://pipx.pypa.io/). You can also run `./bin/trk` from the clone.

```sh
pipx install git+https://github.com/obelaiquality/trk
```

Start in a new project folder. TRK calls an issue a **workstream** (`ws`). Set its priority, the result you expect and the next step.

```sh
export TRK_DB="$PWD/tracker.db"
trk init
trk doctor
trk add ws "Retrying an upload creates a duplicate" priority=P1 stage=ready \
  outcome="Two retries return the same file ID" \
  next_step="Simulate a timeout after the server saves the file"
trk q ready --limit 1
```

Check the database path in `trk doctor`. The Claude Code hook is optional. Use the ID from `trk add` in place of `1`. The results below illustrate one investigation.

```sh
trk set 1 stage=developing
trk event 1 "Build 41 created two files when the first response timed out."
trk set 1 stage=validation waiting_on="QA on build 42" \
  next_step="Repeat the timeout test on staging"
```

Once you check the delivered fix, record the build and what happened. **Verified** requires an outcome and fresh evidence. The reviewer decides whether the evidence meets the [definition of done](docs/STAGES.md).

```sh
trk set 1 stage=verified \
  status_reason="Staging build 42 passed the retry suite. Both retries returned ID 73. One file exists."
trk show 1 --brief
```

<details>
<summary>See the retry investigation in the web app</summary>

![The issue shows the missed response, the two-worker retry check and the expected file ID](docs/screenshots/engineering.png)

</details>

## Review a build

Capture the same viewport for a UI bug or the same camera position for a game. Attach screenshots or a video to the ticket. In this example, ticket `12` tracks a landing that players miss in fog. Substitute your own ticket ID and files.

```sh
trk attach 12 ./before.png "Build 41 · Fog hides the edge"
trk attach 12 ./after.png "Build 42 · Amber light marks the landing"
trk ui --open
```

**Could you see the far edge before you jumped?** Put the question on a [playtest card](docs/PLAYTESTS.md) for that build. When the player finishes the card, TRK records each answer on the linked tickets. The software profile calls this an **Acceptance check**.

<details>
<summary>See a player’s view of a build check</summary>

![A playtest card asks whether the checkpoint flag was visible before the player passed it](docs/screenshots/playtest.png)

</details>

## Work with agents

Workers in Claude Code, Codex or Pi can use the same shell commands without a session hook. Give each worker a stable name. `trk brief 42 --json --as iris` shows the goal, claim, open worktrees, pending messages, last handoff and evidence for relevant lessons. Reading the brief leaves the inbox untouched.

| When you need to… | Run |
|---|---|
| Find work that is ready | `trk q ready --limit 5` |
| [Claim the next available ticket](docs/AGENT-BOARD.md#claims) and get its brief in one call | `trk claim --next --brief --as iris` |
| Check who owns each ticket | `trk claims` |
| Preview the worker's full messages | `trk inbox --peek --full --as iris` |
| [Hand back a clean change](docs/AGENT-BOARD.md#hand-back-a-change-that-needs-a-release), release the claim and register a wait | Add `source=81 key="Candidate 8" then=ready` to `trk handback` |
| [Preview a release](docs/BOARD-SWEEP.md#replace-a-build-wait-with-the-next-action) and see which waits it affects | `trk deliver 81 key="Candidate 8" refs=asset-73` |
| [See where a lesson held up or failed](docs/FACTS.md#test-a-lesson-on-another-task) | `trk lesson summary f12` |
| Look up [conversation history](docs/SESSIONS.md#local-archive-links) for one ticket | `trk trace 42` |

### Report a result after a handoff

Read a [fresh brief](docs/AGENT-BOARD.md#claims) and choose one of its `commands`. Keep any board prefix, the worker name and `--if-event`. Substitute your own evidence. In this example, Iris verified the upload fix on ticket `42` at revision `e91` and requested a receipt.

```sh
TRK_TRACE_RECEIPT=1 trk event 42 "Build 42 returned file ID 73 on both retries." --actor iris --if-event e91
```

For a game, report how many players spotted the landing in fog on that build. If a teammate moves an item onto the ticket, TRK rejects the stale command. Refresh the brief after a write or refusal and review what changed.

With `TRK_TRACE_RECEIPT=1`, an eligible write prints `trk.trace-receipt/2 TICKET EVENT DIGEST` for a [private indexer](docs/SESSIONS.md#local-archive-links). The receipt alone records no conversation. **Conversation history** on the ticket shows up to five verified links from the index. Use `trk trace 42 --json` for all matches. An empty lookup means unknown.

- [Set up Codex, OpenCode or Claude Code](docs/AGENT-INTEGRATIONS.md) · [Portable skill](skills/trk-work/SKILL.md) · [Compatibility](docs/COMPATIBILITY.md)
- [Link sessions](docs/SESSIONS.md) · [Track usage](docs/SESSION-USAGE.md) · [Route work by capability](docs/ROUTING.md)

## Your data

Run `trk doctor` to see the active database. TRK checks `TRK_DB` first, then looks for the nearest `tracker.db` in the current folder or its parents, then tries the saved default. Use `unset TRK_DB` to resume automatic selection.

The core tracker needs no account or AI model. Keep private board files out of Git. Back up the database, media, drafts and configuration together. See [media storage](docs/VISUAL-REVIEW.md) and [security](SECURITY.md).

## Guides

| Topic | Guides |
|---|---|
| Getting started | [Quick start](docs/QUICKSTART.md) · [Commands and web app](docs/USER-GUIDE.md) |
| Planning | [Time budgets](docs/ROA.md) · [OpenSpec](docs/OPENSPEC.md) · [Facts and decisions](docs/FACTS.md) |
| Board maintenance | [Sweep](docs/BOARD-SWEEP.md) · [Autopilot](docs/AUTOPILOT.md) · [Optional connectors](docs/CONNECTORS.md) |
| Development | [Architecture](docs/ARCHITECTURE.md) · [Changelog](CHANGELOG.md) · [MIT licence](LICENSE) |

## Contribute

To contribute, read [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md). Run `make ci` before opening a pull request.

<details>
<summary>Project badges and last recorded test measurements</summary>

<!-- badges:start -->
[![ci](https://github.com/obelaiquality/trk/actions/workflows/ci.yml/badge.svg)](https://github.com/obelaiquality/trk/actions/workflows/ci.yml)
![coverage](https://img.shields.io/badge/coverage-94%25-brightgreen)
![mutation score](https://img.shields.io/badge/mutation%20score-77%25-yellowgreen)
![tests](https://img.shields.io/badge/tests-1057-brightgreen)
![python](https://img.shields.io/badge/python-3.9%2B-blue)
![zero runtime dependencies](https://img.shields.io/badge/runtime%20dependencies-0-brightgreen)
[![MIT licence](https://img.shields.io/badge/license-MIT-blue)](https://github.com/obelaiquality/trk/blob/main/LICENSE)
[![works with Claude Code](https://img.shields.io/badge/works%20with-Claude%20Code-d97757)](https://docs.claude.com/en/docs/claude-code)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/obelaiquality/trk/badge)](https://securityscorecards.dev/viewer/?uri=github.com/obelaiquality/trk)
<!-- badges:end -->

[How to refresh the measurements](docs/badges.md)

</details>
