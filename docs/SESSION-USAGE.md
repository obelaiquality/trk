# Import session usage

Use this command for any provider that can supply a cumulative usage record. TRK reads one JSON object or a list of objects. It does not connect to a provider or scan session files. Prepare the records locally. Use aliases for accounts and sessions. Never include prompts, responses, secrets or customer data.

## Try a sample

Save this example as `usage.json`.

```json
[
  {"provider":"codex","account":"dev","session_id":"run-1","model":"model-a","last_active":"2026-12-16","state":"idle","input_tokens":120,"output_tokens":30,"cost_usd":0.003},
  {"provider":"local","session_id":"run-1","last_active":"2026-12-16","tokens":80}
]
```

Check the target database. Preview the changes before importing the file.

```sh
trk doctor
trk session-usage usage.json --dry-run --json
trk session-usage usage.json
trk sessions --json
trk session-usage --json
```

Use `-` in place of the file name to read standard input. One invalid record cancels the batch. Each session must occur once per batch.

## Prepare records

| Field | Meaning |
| --- | --- |
| `provider`, `session_id` | Required identifiers. TRK converts the provider to lowercase. |
| `account`, `model`, `state` | Optional identifiers. The default account is `default`. |
| `last_active`, `started` | Required activity date and optional start date. Use `YYYY-MM-DD` or `YYYY-MM-DDTHH:MM:SSZ`. TRK checks timestamp order before storing UTC dates. |
| `tokens` | Optional cumulative token count. Alternatively supply both `input_tokens` and `output_tokens`. Count cached tokens only once. Use nonnegative integers. |
| `cost_usd` | Optional cumulative cost in US dollars. Use a nonnegative number. Use zero only for known zero cost. Omit unknown cost or supply `null`. |
| `ws_id`, `item_id` | Optional TRK links. An item supplies its workstream. If you supply both, they must agree. |

Start identifiers with an ASCII letter or digit. Use only letters, digits, periods, hyphens and underscores. Each identifier can contain up to 128 characters. TRK rejects other fields.

TRK reserves the ID `usage:provider:account:session_id`. TRK uses its session creation event to identify imports. A matching ID without that event is excluded from the report and blocks the import. An import leaves the session unlinked unless you supply a link. Later imports preserve manual links and manual unlinks. To correct a link, use [the session commands](SESSIONS.md).

```sh
trk link usage:codex:dev:run-1 item:12
trk link usage:codex:dev:run-1 --clear
```

## Check the totals

Send cumulative snapshots. Repeating a snapshot adds no tokens, cost or events. Older dates, smaller token counts and decreases in known cumulative cost are stale. TRK compares prices at SQLite REAL precision. Use a new session ID when the provider resets counters. For equal counts on the same date, import metadata in order. An omitted token count retains the previous count. A missing cost retains the previous cost only when the token count stays the same. If the count grows without a price, the session cost becomes unknown until a matching cumulative price arrives. TRK keeps the last known price as a minimum for the next import. It excludes that minimum from totals while the current cost is unknown. If a previous version already cleared the price, TRK cannot recover that minimum from the session row.

Run `trk session-usage --json` for all imported sessions, grouped by provider and workstream. The example has 230 tokens. The known cost is USD 0.003. The full cost is unknown because the second session has no price. The report shows `null` for incomplete totals and includes known subtotals and missing counts.

The existing `cost_by_ws` view sums recorded amounts across sources. Use the import report to check coverage. Choose one source per session. Importing a session already tracked by `usage-sync` or a run can count it twice in combined views.
