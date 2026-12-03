# Security

## Threat model

trk is a local tool for one person. It has no accounts, no cloud part and makes no network calls of its own.

- The database is a plain SQLite file. Anyone who can read your files can read it. Protect it with your normal disk and backup controls.
- `trk ui` binds to 127.0.0.1 only. It is not meant to be exposed to a network. Do not put it behind a proxy or a tunnel.
- The server rejects any request whose `Host` header is not `127.0.0.1:<port>` or `localhost:<port>`. This blocks DNS rebinding.
- Every API request needs the session cookie that the sign-in link (`trk ui --url`) sets. The token is in `.trk-ui-token` next to the database (owner-only), so a process that can reach 127.0.0.1 but cannot read your files is refused.
- Responses carry a strict Content-Security-Policy and `X-Frame-Options: DENY`.
- trk creates its files owner-only (umask 077). `trk ingest` cannot clear `parked`, `comms_rules` or `data_class`, approve or mark a message sent, or write `decision` events: only you do that, with `trk set`/`park`/`unpark` or the UI. An approval covers the exact draft text and recipient; a change sends the message back to draft.
- Writes need `Content-Type: application/json` and the header `X-Trk: 1`. There are no CORS headers, so other websites cannot write to the board from your browser.
- The file endpoint reads only `.md` and `.txt` files inside `drafts/`, `notes/` and `docs/` next to the database, up to 256 KB. Path traversal and symlinks that leave those folders are refused.
- Static files are served only from `trk/ui/`.
- OpenSpec support (`trk spec`, the `spec_ready` tick rule, the `spec` field of `GET /api/ws/<id>`) only reads files: a real `openspec/` folder inside a local repo path, symlinks skipped, 256 KB per file, 200 changes and 500 specs at most. The one command it can start is `openspec validate`, only for `trk spec --validate`, with a fixed argument list, no shell, a timeout and telemetry off. The HTTP server starts no process. See [docs/OPENSPEC.md](docs/OPENSPEC.md).
- Session links (`trk hook`, `trk work`, `trk link`, the sessions API): the hook reads only its stdin (1 MB at most), stores ids, the folder and the branch but never the prompt, cannot block Claude (it always exits 0, with a 1 s database timeout) and writes only through the one write path. It starts no process. The text it hands back to Claude uses titles from the board, flattened and shortened. `trk work` starts only `claude`, with a fixed argument list and no shell. `trk hook --install` prints a snippet and edits no settings file. `trk ingest` cannot set `link_source`. See [docs/SESSIONS.md](docs/SESSIONS.md).
- Which database trk opens. A repository you clone can ship its own `tracker.db`, and its item titles would reach Claude through the hook. So the hook uses only `$TRK_DB`, then the default that `trk init` recorded; it never searches the current folder or its parents, and with neither set it stays silent. Other commands use `$TRK_DB`, then the nearest `tracker.db`, then the default, and the nearest search skips any `tracker.db` that you do not own or that group or others can write. `trk doctor` says which rule picked the board. See [docs/SESSIONS.md](docs/SESSIONS.md).
- SQL uses bound parameters. Field names are checked against the table's columns.

Out of scope: another user on the same machine who can already read your files, a process running as you, and anything a connector you add to Claude Code does. Note that browser cookies are not separated by port: a server another local user runs on a different 127.0.0.1 port could receive the `trk_<port>` cookie if you open its page. Do not browse to unknown local servers.

## Reporting a problem

Please report privately through GitHub security advisories on this repository (Security tab, "Report a vulnerability"). Do not open a public issue for a security problem. If that button is missing, private reporting is off: open a public issue that says only "please enable private vulnerability reporting", with no details, and wait for it.

Maintainers: turn on private vulnerability reporting when the repository is created (Settings, Code security, or `gh api -X PUT repos/<owner>/trk/private-vulnerability-reporting`). Say what you found, how to reproduce it, and which version. We will reply, fix it, and credit you if you wish.
