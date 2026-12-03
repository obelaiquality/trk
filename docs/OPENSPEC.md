# OpenSpec

[OpenSpec](https://github.com/Fission-AI/OpenSpec) is a spec-driven workflow. A project keeps its current behaviour in `openspec/specs/` and each proposed change in `openspec/changes/<name>/` (a proposal, an optional design, a task list and spec deltas). Finished changes move to `openspec/changes/archive/`.

trk reads that folder for a workstream and shows the progress. It does not write to it, and it does not need the `openspec` command to do that. Setup for a new project is in [integrations/openspec/README.md](../integrations/openspec/README.md).

## The repo-path rule

A workstream has a spec only when its `repo` field is a local path that starts with `/` or `~`, for example `~/src/my-app`. A GitHub slug such as `example/payments` has no local folder, so it has no spec. trk does not search upward or sideways: `<repo>/openspec` must exist, must be a real folder (not a symlink), and must resolve to a place inside the repo folder. `~name/...` is refused.

## The command

```
trk spec [<ws-id>] [--json] [--validate]
```

- With no id, it lists every workstream that is not parked, done or closed and whose repo has a spec. Each line shows the open changes, the changes ready to archive and the number of specs. Under it, one line per change: name, done/total tasks, status and title.
- With an id, it shows that workstream only. It is an error if the id does not exist. If the repo has no spec, it prints one line that says so and exits 0 (`--json` prints `{"ws_id": .., "spec": null}`).
- `--validate` also runs `openspec validate --all --strict` for each workstream and prints the totals and the first issues. If the `openspec` command is not installed, it says so and carries on.

A change has the status `planning` (no tasks yet), `in-progress` or `complete` (every task done). The tasks are the markdown checkboxes in `tasks.md`: `- [ ]`, `- [x]`, `* [X]`. The title is the first heading in `proposal.md`, else the change name.

## The tick rule

`trk tick` raises a `spec_ready` suggestion for a live workstream when one or more changes have every task done and are not archived. There is one suggestion per workstream. It lists up to five change names. The action is "Check the acceptance evidence, then archive with openspec". It routes to `haiku` and is not a message. It expires on the next tick when the change is archived or a task is reopened.

The module is loaded only when some workstream has a repo that starts with `/` or `~`. A board without local repos pays nothing. A tick never runs `openspec`.

## The API field

`GET /api/ws/<id>` has a key `spec`. It is the same summary that `trk spec --json` prints, or `null` when the repo has no spec. The panel shows it as a "Spec" section on the Overview tab. The HTTP server never starts a process, so `validate` is not part of the API.

## Security model

- Read only. trk never creates, edits, moves or deletes a file in `openspec/`. The only database write is the existing tick upsert.
- Paths. `spec_root` accepts an absolute or `~` path, resolves it, and requires a real `openspec/` folder inside it. No upward search.
- Symlinks. Every entry that is a symlink is skipped: change folders, spec folders, and files such as `tasks.md`. Names must match `[A-Za-z0-9][A-Za-z0-9._-]{0,99}`. Terminal control characters are removed from titles.
- Caps. At most 256 KB is read from any file, at most 200 changes and 500 specs are listed (the result says `truncated`), and an error in one entry does not stop the rest.
- One subprocess, on request. `trk spec --validate` is the only place trk starts `openspec`, and the only subcommand it allows is `validate` (`ALLOWED` in `trk/openspec.py`). trk never runs init, update, archive, feedback, install or store: they write files, post to the internet or download code. The command is a fixed argument list with no shell, runs in the repo folder, takes no input, times out after 30 seconds, and its output is capped at 1 MB. The change name must be a safe name and an existing folder.
- Telemetry off. The process gets `DO_NOT_TRACK=1`, `OPENSPEC_TELEMETRY=0` and `CI=1`.
- No subprocess from the HTTP server. The API and the tick read files only.

## Limits

- trk reads the files. It does not check that a spec is good. Use `openspec validate --strict` for the format.
- Task counts come from checkboxes in `tasks.md`. Other task formats count as zero.
- A change is "ready" when its tasks are done. That is not the same as accepted. The owner decides that from the evidence.
- The `openspec` command searches upward for its folder, so trk always runs it inside the repo folder.
- Older databases need `trk init` once after the upgrade: the suggestion kind `spec_ready` is a new schema version (4).
