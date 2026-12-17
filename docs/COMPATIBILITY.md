# Agent compatibility

| Integration | Verified here | Still needs a live environment |
|---|---|---|
| Claude Code | Existing plugin retained. Shared CLI and portable workflows use the same board. | Provider hooks and live sessions |
| Codex | Local marketplace build, isolated CLI install and skill discovery | A real session using the installed plugin |
| OpenCode | Project skill paths and CLI contract | OpenCode binary and model session |
| Other command-line agents | Shared board, explicit JSON session import and profile selection | A provider-specific exporter |

The [setup guide](AGENT-INTEGRATIONS.md) covers each client. All four rows use the same [session format](SESSION-USAGE.md) and [capability profiles](ROUTING.md). Profiles express requirements. They do not start agents. Avoid importing a session already counted by another integration.

Run `make test`. The four-client fixture uses the same session identifier under different providers on a temporary board. It checks replay safety, known and unknown costs, routing, a shared ready queue and a preserved human wait. The Codex installation test skips if the executable is absent. No live model or paid provider call is required.

## Delivery phases

| Phase | Local evidence |
|---|---|
| A01 | README and AGENTS.md |
| A02 | Portable trk-work skill and agent setup from PR #31 |
| A03 | Ten shared workflow skills including trk-work |
| A04 | Codex marketplace builder and isolated installation test |
| A05 | OpenCode project layout and CLI setup for other tools |
| A06 | Provider and account scoped session identifiers |
| A07 | Replay-safe usage totals with explicit unknown costs |
| A08 | Optional capability profiles and legacy routing compatibility |
| A09 | Four-client interoperability fixture and this matrix |
