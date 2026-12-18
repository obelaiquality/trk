# Route work by capability

Use `trk route` to recommend a local target for a job. TRK reads your declarations only. It does not check availability, start a worker, send data or grant approval.

## Try a profile file

Save this JSON array as `workers.json`. Use labels for people, tools or models. Keep credentials out of the file.

```json
[
  {"name":"local-checker","roles":["reader","builder"],"capabilities":["python"]},
  {"name":"engine-team","roles":["builder","reviewer"],"capabilities":["cpp","unreal"]},
  {"name":"release-team","roles":["architect"],"capabilities":["security"]}
]
```

```sh
trk route docs --profiles workers.json --requires python --json
trk route "review the C++ build" --profiles workers.json --requires cpp,unreal
```

The first job selects `local-checker`. The second selects `engine-team`. Put the preferred target first. Each profile needs a unique name and at least one role. The optional `capabilities` list contains case-sensitive labels without commas. Use one `--requires` option with all required labels, for example `--requires cpp,unreal`. TRK rejects repeated `--requires` options. A target must declare the selected role and every requested capability. Add each role that a target can fulfil. A reviewer does not automatically qualify as a builder.

TRK keeps its [class, retry and run history rules](USER-GUIDE.md#model-routing-and-cost). It maps the resulting tier to a role.

| Legacy tier | Role | Typical work |
| --- | --- | --- |
| haiku | reader | Inventory or log collection |
| sonnet | builder | Documentation or implementation |
| opus | reviewer | Investigation or design |
| fable | architect | Release gates or a third P1 attempt |

With profiles, `--json` adds `role`, `required` and `target`. Check `target` before delegation. A successful query with no qualifying target returns JSON `null` in that field and prints `(no match)` in text mode. The `model` field remains the legacy tier for existing clients. Without profiles, the command keeps its original output. It rejects `--requires` if no profiles are supplied.

## Use profiles across a board

Set `capability_profiles` in `trk.config.json` to the same array. An explicit `--profiles` file overrides that array for one query.

`trk tick --json` and `GET /api/suggestions` add `route_role` and `route_target` to suggestions that have a tier. They match by role only. Use `trk route` with `--requires` to check additional skills. Human actions stay unassigned. Changing profiles leaves the stored `route_model` and run history intact.
