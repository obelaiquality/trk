# Use TRK with coding agents

TRK uses a local database. All agents use the same CLI to read and change the board. You do not need a plugin to use the CLI.

## Set up

Install TRK as shown in the [README](../README.md). Open a terminal in your project folder. Run:

```sh
trk init
trk doctor
trk ui --open
```

Start your agent in the project folder. Give it access to the CLI and the correct board. Do not give it unrestricted access to your machine.

## Codex

Codex can use the CLI in a local workspace. To install the TRK skill for a project, run these commands from that project folder. Replace /path/to/trk with the path to a clone of TRK.

```sh
mkdir -p .agents/skills
cp -R /path/to/trk/skills/trk-work .agents/skills/
```

Start or restart Codex in the project. Ask it to use the `trk-work` skill. You can also invoke it with `$trk-work`.

Add the following instructions to your project's existing AGENTS.md. Do not replace that file.

```md
Use TRK for work tracking when requested.
Run trk doctor before you change the board.
Use the TRK CLI for all board changes.
Record test results and next steps.
Do not perform external actions without explicit approval.
```

See [Codex skills](https://developers.openai.com/codex/skills).

## OpenCode and other agents

For OpenCode, add the same instructions to your project's AGENTS.md. Start OpenCode in the project folder. Ask it to run TRK commands. For other agents, add the instructions to the project instruction file that the agent supports. If the agent can read skills, copy the full `skills/trk-work` folder. Keep the `references` folder beside `SKILL.md`.

See [OpenCode instructions](https://opencode.ai/docs/instructions/).

## Claude Code

Use the existing plugin:

```
/plugin marketplace add obelaiquality/trk
/plugin install trk@trk
```

Ask Claude Code to run the setup skill. See [sessions](SESSIONS.md) for the optional hook.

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
trk check 1 PR-17 source=code_host kind=change state=draft via="Read the PR-17 review page"
trk set 1 status=in_progress "next_step=Resolve the review comments on PR-17"
trk show 1
```

If you cannot read the source, report the gap. Keep its last verified state.

## Example requests

- Show work that needs my input.
- Add a workstream for the upload error.
- Record the test result and update the next step.
- Show the OpenSpec progress for this board.

## Integration limits

| Function | Local CLI agents | Claude Code plugin |
|---|---|---|
| Board, tasks, evidence and fixed-rule checks | Yes | Yes |
| Portable work skill | Manual installation or read the skill | Optional |
| Automatic session links | Not provided | Optional hook |
| Transcript cost collection | Not provided | Supported |
| Source review | Use sources available to the agent | Uses configured connectors |
| Model routing | Agent controls model selection | Plugin rules |

The portable skill is an initial integration. Test it in your agent before you use it on important work. A remote agent cannot access a local board unless its environment has access to that board. Do not expose the local web server to the internet to solve this problem.

## Development plan

Keep the CLI as the only agent write interface. Keep provider-specific hooks and transcript readers separate. Test each adapter with a temporary board before release. Add plugin packaging only after the local workflows pass these tests.
