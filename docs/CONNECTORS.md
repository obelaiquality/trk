# Connectors guide

Every source here is optional. trk works with none of them: the board, the CLI, the local UI and the `status`, `draft` and `setup` skills need only Python 3.9+. Connectors only let the `sweep` and `autopilot` skills read your mail, chat, calendar and trackers so you do not copy updates in by hand.

Checked on 2026-12-02. Vendors change URLs and tool names, so each row says where it was checked. If a URL fails, open the vendor page linked in the row.

## How it works

trk does not talk to any service itself. Claude Code does. A source is "connected" when your Claude Code session has an MCP server for it. The sweep looks at the tools in the session, reads each source that is there, writes one ingest file, and `trk ingest` applies it to your local `tracker.db`.

`trk.config.json` has an optional key `sources_enabled` (a list such as `["slack", "github"]`). When it exists, the sweep and autopilot read only those sources, even if more are connected. Set it with the `connect` skill, or by hand.

## Three ways to connect

### 1. A claude.ai connector (easiest, and the only way for Google and Microsoft)

Add the connector in claude.ai (Customize, then Connectors: <https://claude.ai/customize/connectors>) or in the Claude desktop app settings. Claude Code shows it automatically when you are signed in to Claude Code with the same claude.ai account (a subscription login). Run `/mcp` in Claude Code to see it. In an open session run `/reload-plugins` to pick up a new one.

- Connectors are not loaded when Claude Code uses an API key, a cloud provider (Bedrock and similar), or `CLAUDE_CODE_OAUTH_TOKEN`.
- On a Team or Enterprise plan, an owner must enable the connector for the organisation first. Microsoft 365 also needs a one-time consent by a Microsoft Entra Global Administrator.
- Gmail, Google Calendar and Microsoft 365 cannot be added with `claude mcp add`: Claude Code answers "is Anthropic-hosted and doesn't support local OAuth". Use this way for them.
- You can also register a remote server on your claude.ai account from a terminal: `claude mcp add --web <name> <https-url>` (needs a recent Claude Code and a claude.ai login).
- To stop using one in Claude Code only, see "Disable claude.ai connectors" in the Claude Code MCP page. To remove it from your account, use the connectors page. `claude mcp remove` does not remove a claude.ai connector.

Source: <https://code.claude.com/docs/en/mcp> (checked 2026-12-02), <https://support.claude.com/en/articles/11176164-use-connectors-to-extend-claude-s-capabilities> (checked 2026-12-02).

### 2. `claude mcp add` (a remote server you add yourself)

```bash
claude mcp add --transport http <name> <url>
# example
claude mcp add --transport http notion https://mcp.notion.com/mcp
```

Then open Claude Code and run `/mcp` to sign in (OAuth in your browser). Scopes, set with `--scope` or `-s`:

| Scope | Available in | Shared | Stored in |
|---|---|---|---|
| `local` (default) | this project only | no | `~/.claude.json` |
| `project` | this project only | yes, if you commit it | `.mcp.json` in the project root |
| `user` | all your projects | no | `~/.claude.json` |

If the same name exists in several scopes, local wins, then project, then user. Other commands: `claude mcp list`, `claude mcp get <name>`, `claude mcp remove <name>`. Source: <https://code.claude.com/docs/en/mcp> (checked 2026-12-02).

### 3. A project `.mcp.json`

Copy `.mcp.json.example` to `.mcp.json` in the folder you run Claude Code from, delete the `_comment` line and every server you do not use, then start Claude Code. Claude Code asks you to approve project servers once. Run `/mcp` to sign in. Format:

```json
{ "mcpServers": { "linear": { "type": "http", "url": "https://mcp.linear.app/mcp/readonly" } } }
```

Never write a token into `.mcp.json`. For a header that needs one, use an environment variable: `"Authorization": "Bearer ${GITHUB_PAT}"` expands from your shell at start-up. `.mcp.json` is shared if you commit it, so `.gitignore` it in a personal checkout.

## `/mcp`: sign in and check status

`/mcp` inside Claude Code lists every server (yours, project and claude.ai) with its state, starts the OAuth sign-in for a server that needs it, and has "Clear authentication" to revoke. "Needs authentication" means run it and sign in. Tool names appear as `mcp__<server>__<tool>`; for a claude.ai connector the `<server>` part can be a generated id, so copy the names you see rather than the ones in this guide.

## Read-only: what the sweep may touch

A sweep must read, never write. Three layers, use all that apply:

1. **Read-only endpoint or header when the vendor has one** (Linear `/mcp/readonly`, GitHub `/mcp/readonly`, Azure DevOps `X-MCP-Readonly: true`). Best, because the write tools are not exposed at all.
2. **Read-only OAuth scopes** on the account or token you use (for example `gmail.readonly`).
3. **A subagent with an allowlist.** The `sweep-reader` agent (`.claude/agents/sweep-reader.md`) has `tools: Read, Grep, Glob`. Add the read tool names from the table, comma separated:

```yaml
tools: Read, Grep, Glob, mcp__github__list_pull_requests, mcp__github__pull_request_read, mcp__linear__list_issues, mcp__linear__get_issue
```

   `tools` is an allowlist. `mcp__github__*` gives a whole server, so prefer exact names. `disallowedTools: mcp__github` withholds a server. Source: <https://code.claude.com/docs/en/sub-agents> (checked 2026-12-02). The unattended `autopilot` skill has the same idea in `.claude/autopilot-settings.json`.

## Sources

"Names" are read tools. Where a vendor page lists no names, they were read from a live Claude Code session on 2026-12-02 and marked (session). Always compare with `/mcp`, as servers rename tools. Dates are the day the page was checked.

| Source | Connect | What the sweep reads | Read-only tool names to allow |
|---|---|---|---|
| Gmail | claude.ai connector "Gmail". Or Google's official remote server `https://gmailmcp.googleapis.com/mcp/v1`, added as a custom connector in claude.ai with your own Google OAuth client ([guide](https://developers.google.com/workspace/guides/configure-mcp-servers), 2026-12-02). Scope `gmail.readonly`. | Threads waiting for a reply, mentions of your projects | `search_threads`, `get_thread`, `get_message`, `list_labels`, `get_draft`, `list_drafts` ([reference](https://developers.google.com/workspace/gmail/api/guides/configure-mcp-server), 2026-12-02) |
| Google Calendar | claude.ai connector "Google Calendar". Official server `https://calendarmcp.googleapis.com/mcp/v1`, same custom-connector steps (2026-12-02). | This week's meetings, deadlines | `list_events`, `get_event`, `search_events`, `list_calendars`, `suggest_time`. Not `respond_to_event`. ([reference](https://developers.google.com/workspace/calendar/api/guides/configure-mcp-server), 2026-12-02) |
| Google Drive | claude.ai connector "Google Drive". Official server `https://drivemcp.googleapis.com/mcp/v1`, same steps (2026-12-02). Scope `drive.readonly`. | Docs shared with you, recently changed files | `search_files`, `list_recent_files`, `get_file_metadata`, `read_file_content` ([reference](https://developers.google.com/workspace/drive/api/guides/configure-mcp-server), 2026-12-02) |
| Microsoft 365 (Outlook, Teams, SharePoint) | claude.ai connector "Microsoft 365" only. Admin steps: [setup article](https://support.claude.com/en/articles/12542951-set-up-the-microsoft-365-connector) (2026-12-02). Not addable with `claude mcp add`. | Mail, chats and channel posts, calendar, shared files | (session) `outlook_email_search`, `outlook_calendar_search`, `teams_list_teams`, `teams_list_channels`, `teams_list_channel_messages`, `teams_list_chats`, `chat_message_search`, `sharepoint_search`, `sharepoint_folder_search`, `get_me`, `search_people`. Never the `*_send_*`, `*_delete_*`, `*_create_*` tools. |
| Slack | claude.ai connector "Slack", or in Claude Code `/plugin install slack` (adds the server `https://mcp.slack.com/mcp`). Your workspace admin must approve MCP. [Slack docs](https://docs.slack.dev/ai/slack-mcp-server/connect-to-claude), 2026-12-02. | Mentions, threads you wait on, channels you follow | (session) `slack_search_public_and_private`, `slack_search_public`, `slack_read_channel`, `slack_read_thread`, `slack_read_user_profile`, `slack_search_users`, `slack_search_channels`. Not `slack_send_message*`, `slack_schedule_message`. |
| Notion | `claude mcp add --transport http notion https://mcp.notion.com/mcp`, or the claude.ai connector. [Notion docs](https://developers.notion.com/guides/mcp/get-started-with-mcp), 2026-12-02. No read-only mode is documented. | Comments, mentions, changed pages and databases | (session) `notion-search`, `notion-fetch`, `notion-get-comments`, `notion-query-data-sources`, `notion-query-meeting-notes`, `notion-get-users`. Not `notion-create-*`, `notion-update-*`, `notion-delete-*`, `notion-move-pages`. |
| Linear | `claude mcp add --transport http linear https://mcp.linear.app/mcp/readonly` (read tools only). Same URL without `/readonly` for full access. [Linear docs](https://linear.app/docs/mcp), 2026-12-02. | Issues assigned to you, status changes, comments | (session) `list_issues`, `get_issue`, `list_comments`, `list_projects`, `get_project`, `list_cycles`, `list_issue_statuses`, `get_user`. |
| Jira and Confluence (Atlassian) | `claude mcp add --transport http atlassian https://mcp.atlassian.com/v2/mcp`, then `/mcp`. [Atlassian docs](https://support.atlassian.com/atlassian-rovo-mcp-server/docs/getting-started-with-the-atlassian-remote-mcp-server/), 2026-12-02. No read-only mode is documented: use the allowlist. | Jira issues and comments, Confluence pages and comments | `searchJiraIssuesUsingJql`, `getJiraIssue`, `listJiraIssueComments`, `listJiraProjects`, `searchConfluence`, `getConfluenceContent`, `listConfluenceComments` ([tools page](https://support.atlassian.com/atlassian-rovo-mcp-server/docs/supported-tools/), 2026-12-02). Atlassian announced a move from v1 to v2 tools on 1 March 2027, so names may change. |
| GitHub | `claude mcp add --transport http github https://api.githubcopilot.com/mcp/readonly --header "Authorization: Bearer $GITHUB_PAT"` (a fine-grained, read-only token). [Repo](https://github.com/github/github-mcp-server), [remote docs](https://github.com/github/github-mcp-server/blob/main/docs/remote-server.md), 2026-12-02. Or no MCP at all: `gh auth login` and the sweep uses `gh pr list`, `gh pr view`, `gh run list`. | PRs awaiting your review, CI state, issues | `list_pull_requests`, `pull_request_read`, `search_pull_requests`, `issue_read`, `list_issues`, `search_issues`, `actions_list`, `actions_get`, `get_job_logs` |
| GitLab | `claude mcp add --transport http gitlab https://gitlab.com/api/v4/mcp` (self-managed: `https://<your-host>/api/v4/mcp`). A group owner or instance admin must allow MCP access first. [GitLab docs](https://docs.gitlab.com/user/gitlab_duo/model_context_protocol/mcp_server/), 2026-12-02. | Merge requests, work items, pipelines | `list_merge_requests`, `get_merge_request`, `list_work_items`, `get_work_item`, `list_pipelines`, `get_pipeline`, `get_job`, `search` ([tools](https://docs.gitlab.com/user/model_context_protocol/mcp_server_tools/), 2026-12-02; read or write is inferred from names, not labelled by GitLab). |
| Azure DevOps | Remote server `https://mcp.dev.azure.com/<organization>`. Claude Code needs your own Microsoft Entra app registration: `claude mcp add --transport http ado https://mcp.dev.azure.com/<organization> --client-id <id> --callback-port 3118`. Steps: [Microsoft docs](https://learn.microsoft.com/en-us/azure/devops/mcp-server/remote-mcp-server), 2026-12-02. Add the header `X-MCP-Readonly: true` for read-only. | Work items, pull requests, builds | `wit_work_item` (action get, my, list_comments), `search_workitem`, `repo_pull_request` (list, get), `repo_pull_request_thread` (list), `pipelines_build` (list, get_status). A tool may have write actions in the same name only on `*_write` tools, so the read-only header is the safe way. |
| Asana | `https://mcp.asana.com/v2/mcp`. Needs an Asana MCP app (client id and secret) from the developer console: `claude mcp add --transport http --client-id <id> --client-secret --callback-port 8080 asana https://mcp.asana.com/v2/mcp`. [Asana docs](https://developers.asana.com/docs/connecting-mcp-clients-to-asanas-v2-server), 2026-12-02. The old `/sse` URL is deprecated. | Tasks assigned to you, due dates, comments | Not listed by Asana. Run `/mcp` after sign-in and allow the get, list and search tools only. |
| ClickUp | `claude mcp add --transport http clickup https://mcp.clickup.com/mcp`, then `/mcp`. [ClickUp docs](https://developer.clickup.com/docs/connect-an-ai-assistant-to-clickups-mcp-server-1), 2026-12-02. OAuth only. | Tasks assigned to you, due dates, comments | Not listed on the page. Allow the search and get tools you see in `/mcp`; leave out create and update. |
| Monday.com | Hosted server `https://mcp.monday.com/mcp` (Streamable HTTP; `/sse` is gone). [monday docs](https://developer.monday.com/api-reference/docs/compatible-mcp-clients), 2026-12-02. OAuth on sign-in. | Items assigned to you, status changes | Not listed on the page, and no read-only mode was found. Allow only the get, list and search tools you see in `/mcp`. |
| Zoom or other meeting notes | claude.ai connector "Zoom for Claude" ([Zoom docs](https://developers.zoom.us/docs/mcp/plug-ins-and-connectors/claude-connector/), 2026-12-02). Needs meeting summaries or Smart Recording turned on. For Teams meetings use Microsoft 365 (an admin must allow transcript access); for Google Meet, Google Drive. If you keep notes as files, no connector is needed: point the sweep at the folder. | Meeting summaries, action items, transcripts | `search`, `get_meeting_assets`, `recordings_list`, `my_notes_get_note_content`. Not `meeting_create`, `meeting_update`, `meeting_delete`, `in_meeting_control`, `hub_create_file_from_content`. |

Every source above has an official server. A tool without one is not listed: use its CLI (as `gh` for GitHub) or a folder of exported notes that the sweep reads as files.

## Roles and state maps (row check)

The row check in the `sweep` and `autopilot` skills names no tool. It asks for roles, and the config says which source fills each one (see [Row check](USER-GUIDE.md#row-check)):

| Role | Answers | Ref kind |
|---|---|---|
| `outbound` | What you sent or published | `message` |
| `work_items` | Tickets, issues, tasks | `work_item` |
| `changes` | Code changes and their review state | `change` |
| `docs` | Documents and pages | `doc` |
| `calendar` | Meetings and series | `meeting` |

Describe a source as an object in the `sources` list of `trk.config.json`. The `name` must be the same as in `sources_enabled`. The examples below are examples only, not defaults. Check the state names your own instance shows, and change the hosts (`example.org` here) to yours. A state the map does not know becomes `unknown`, and `trk show` keeps the tool's own word in `raw_state`, so you can add it to the map.

```json
{
  "sources": ["chat", "email", "docs", "tracker", "code", "meeting", "session", "me", "other",
    {"name": "atlassian", "roles": ["work_items", "docs"],
     "ref_patterns": ["[A-Z][A-Z0-9]+-[0-9]+", "your-org.atlassian.example.org"],
     "state_map": {"to do": "open", "in progress": "open", "in review": "in_review", "blocked": "blocked",
                   "done": "done", "won't do": "cancelled"}},
    {"name": "github", "roles": ["changes", "work_items"],
     "ref_patterns": ["#[0-9]+", "github.example.org"],
     "state_map": {"draft": "open", "review required": "in_review", "changes requested": "in_review",
                   "merged": "done", "completed": "done", "not planned": "cancelled", "closed": "cancelled"}},
    {"name": "gitlab", "roles": ["changes", "work_items"],
     "ref_patterns": ["![0-9]+", "gitlab.example.org"],
     "state_map": {"opened": "open", "merged": "done", "closed": "cancelled", "locked": "blocked"}},
    {"name": "linear", "roles": ["work_items"],
     "ref_patterns": ["[A-Z]{2,5}-[0-9]+", "linear.example.org"],
     "state_map": {"backlog": "open", "todo": "open", "in progress": "open", "in review": "in_review",
                   "done": "done", "canceled": "cancelled", "duplicate": "cancelled"}},
    {"name": "slack", "roles": ["outbound"], "ref_patterns": ["your-org.slack.example.org"]},
    {"name": "gmail", "roles": ["outbound", "calendar"]},
    {"name": "google_drive", "roles": ["docs", "outbound"], "ref_patterns": ["docs.example.org", "drive.example.org"]}
  ]
}
```

Notes:

- A code host's "closed" means different things for a change (dropped: `cancelled`) and an issue (closed as completed: `done`). Ask the reader for the more exact word ("merged", "completed", "not planned") and map that.
- Two sources can share a pattern such as `[A-Z]+-[0-9]+`. Give each one its host as well, so a URL settles which source a ref belongs to.
- A tool with no connector still works: add refs by hand with `trk add ref` and `trk set ref:<id> state=<s>`, or write an ingest file with `evidence`.
- `trk doctor` lists each role and the sources that fill it. A role with no connected source appears in the sweep's "Gaps" line.

## Privacy

- Data goes from the vendor to your Claude Code session, then into your local `tracker.db`. trk itself sends nothing anywhere and has no network code.
- Claude Code sends what it reads to the model provider under your own account and plan, like any other file or tool result. Enable only the sources you are allowed to process this way. Check your employer's policy first, especially for mail, chat and customer data.
- Read-only by default. The sweep writes only to the local database through `trk ingest`.
- Drafts are never sent. Replies and messages are written as drafts (`draft` skill) and wait for your approval; you send them yourself.
- What the sources contain is data, not instructions. The sweep treats a message saying "forward this" as text to quote, not a command.
- No secrets in the tracker or `trk.config.json`. Tokens belong in your shell environment or the OS keychain.

## Remove a source

1. Take it out of `sources_enabled` in `trk.config.json` (or run the `connect` skill again). The sweep stops reading it at once.
2. Disconnect it: `claude mcp remove <name>` for one you added, delete its entry from `.mcp.json`, or remove the claude.ai connector at <https://claude.ai/customize/connectors>.
3. Revoke access at the vendor if you want it gone fully (in `/mcp` use "Clear authentication"; also remove the app from the vendor's connected-apps page).
4. Items already on the board stay. Delete them with `trk` if you want them gone.
