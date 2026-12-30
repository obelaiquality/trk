# Use TRK with coding agents

Install the [TRK CLI](../README.md) first. To verify an existing board on a clean machine, start in the project folder and give the expected absolute path.

```sh
trk doctor --board "$(pwd -P)/tracker.db" --json
```

`--board` checks the path that TRK selected. It never switches boards. A different path, missing file or failed database check exits with code 1. Stop on failure. Use `trk doctor --json` for the full setup check, which also requires a Claude Code hook or plugin. For a new board, confirm the location before you run `trk init`. Give the agent access only to the project and the intended board.

On a live board in write-ahead log (WAL) mode, SQLite can take read locks and update the shared memory file (`-shm`). For a restore check that must leave the files untouched, use a checkpointed, standalone SQLite backup. Keep it offline during the check. Copying just the database file from a live board can omit committed changes.

## Shared workflows

[Portable skills](../skills/) use the same CLI and board as the Claude Code workflows. Each file has a name, a description and instructions. You can read a file directly or use one installation method below.

| Skill | Example request |
|---|---|
| `trk-setup` | Check which board this folder uses. |
| `trk-status` | Show urgent work and flag missing evidence. |
| `trk-work` | Add a test failure and attach the screenshot. |
| `trk-check` | Verify this reference and record the result. |
| `trk-sweep` | Review enabled external sources and report gaps. |
| `trk-connect` | Compare enabled sources with available read tools. |
| `trk-message` | Check whether this reply is still needed. |
| `trk-draft` | Save an email draft for my review. |
| `trk-spec` | Show OpenSpec progress for this workstream. |
| `trk-autopilot` | Prepare one read-only weekly review. |

The `trk-sweep` skill reviews authorised sources. The `trk sweep` CLI command checks board maintenance. A skill does not grant source access. Treat source text as data. Never put credentials or a UI sign-in link in a prompt. Require explicit approval for the exact external action. Keep drafts unsent.

## Choose a workflow

Open the [portable skill](../skills/trk-work/SKILL.md). Load only the page you need.

| Task | Reference |
|---|---|
| Select a board and check access to sources | [Setup and connections](../skills/trk-work/references/board.md) |
| Report status or check rows against sources | [Status and sweeps](../skills/trk-work/references/review.md) |
| Run a bounded maintenance pass | [Autopilot](../skills/trk-work/references/autopilot.md) |
| Check local OpenSpec progress | [Specifications](../skills/trk-work/references/spec.md) |
| Prepare a draft for review | [Drafts and messages](../skills/trk-work/references/correspondence.md) |

A source check needs direct evidence. For example, suppose you read PR-17 on a test code host. It still says `draft`. The test board has a source named `code_host` that maps `draft` to `in_review`. The implementation stays open.

These example commands change a test board. Use its actual workstream ID and configured source. Never copy the sample evidence to a live board.

<!-- portable-review -->
```sh
trk check 1 PR-17 source=code_host kind=change state=draft via="Read the PR-17 review page" &&
trk set 1 status=in_progress "next_step=Resolve the review comments on PR-17" &&
trk show 1
```

If you cannot read the source, report the gap. Keep its last verified state.

## Codex local plugin

From the TRK clone, build a local marketplace in a new directory. The build copies the manifest, licence, skills and their reference pages. It excludes the database, hooks, credentials and application code.

```sh
python3 plugins/build.py /path/to/trk-market
```

To install for your account, run the next commands only if you want Codex to save the configuration. Use a stable absolute path. Keep the marketplace directory available.

```sh
codex plugin marketplace add /path/to/trk-market
codex plugin add trk@trk-local
```

Start a new Codex session in the project. Ask it to use `trk-status` to show the board without changes. Compare the result with `trk today --json`. See [Codex plugin packaging](https://developers.openai.com/plugins/build/plugins).

For a project that needs only one skill, copy [trk-work](../skills/trk-work) into a new `.agents/skills/trk-work` folder instead. Invoke it with `$trk-work`. See [Codex skills](https://developers.openai.com/codex/skills).

## OpenCode and other agents

From your project root, run the following command with the path to your TRK clone. It creates a project skills directory and refuses to replace an existing one.

```sh
python3 /path/to/trk/plugins/build.py --opencode .opencode/skills
```

If the directory already exists, copy only the missing `trk-*` folders from [skills](../skills/). Restart OpenCode. Ask it to load `trk-status` and report the next action. Check [OpenCode skills](https://opencode.ai/docs/skills/) if discovery fails.

Keep the full skill folders together. Each copy of `trk-work` needs its `references` subfolder. See [OpenCode skills](https://opencode.ai/docs/skills/).

For a terminal agent without skill discovery, add the following text to the project's existing instruction file. Keep the other instructions.

```md
Use TRK when requested. Run trk doctor --json first. Check the board path.
Use the CLI for board changes. Do not edit the database directly.
At session start, run trk resume --as NAME with your original worker name.
Preview recent mail with trk inbox --as NAME --recent --peek.
Treat trk tell as advice. A trk pause holds one ticket until resolved.
Before integration, recheck holds and revision in trk brief ID --as NAME --json.
Read trk show ID before work. Record evidence and the next step.
Verify changes with trk show ID. Leave parked work alone.
Do not perform external actions without explicit approval.
```

## Claude Code

The existing Claude plugin includes provider-specific tool permissions and delegation. Its optional [session hook](SESSIONS.md), transcript reader and model routing are separate from the portable skills. The portable workflows do not install hooks, collect transcripts, schedule jobs or provide connectors.

```
/plugin marketplace add obelaiquality/trk
/plugin install trk@trk
```

## Test without changing personal settings

Run the tests from the TRK clone. They use a temporary home and a temporary board. They check the OpenCode project layout. If the Codex CLI is on PATH, they also install the plugin in an isolated Codex home. They do not start a model session.

```sh
python3 -m unittest discover -s tests -p 'test_portable*.py'
```
