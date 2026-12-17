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

For OpenCode, add the same instructions to your project's AGENTS.md. Start OpenCode in the project folder. Ask it to run TRK commands. For other agents, add the instructions to the project instruction file that the agent supports. Give the agent the portable SKILL.md if it can read skills.

See [OpenCode instructions](https://opencode.ai/docs/instructions/).

## Claude Code

Use the existing plugin:

```
/plugin marketplace add obelaiquality/trk
/plugin install trk@trk
```

Ask Claude Code to run the setup skill. See [sessions](SESSIONS.md) for the optional hook.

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
| Connector sweep and model routing skills | Not provided as portable skills | Supported |

The portable skill is an initial integration. Test it in your agent before you use it on important work. A remote agent cannot access a local board unless its environment has access to that board. Do not expose the local web server to the internet to solve this problem.

## Development plan

Keep the CLI as the only agent write interface. Add portable skills for source checks, drafts and specification review. Keep provider-specific hooks and transcript readers separate. Test each adapter with a temporary board before release. Add plugin packaging only after the local workflows pass these tests.
