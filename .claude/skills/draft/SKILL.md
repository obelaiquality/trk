---
name: draft
description: Write a draft message (chat, email, ticket comment) in the user's voice, register it in the tracker, and wait for approval. Never sends. Use when the user asks for a draft, a reply, a nudge or "what should I say".
allowed-tools: Bash(./bin/trk:*), Bash(trk:*), Read, Edit(./drafts/**)
---

# Draft

In a clone without trk on the PATH, use ./bin/trk.

0. For an ask to another person, run "Check before you ask" below first.
1. Identify the workstream and recipient. `trk show <id>` and read the latest thread or note the user points to. If the workstream is parked, stop and say so.
2. Write the draft. Use the `message` skill (tone, who else was asked, paragraph spacing) and follow `docs/COMMS-STYLE.md`: conversational, short, one ask at the end, prose not lists, no AI tells. If the user has a voice sample file, match it; it overrides the style file. Use the names and facts from the board and the thread only, and mark anything inferred in your reply to the user, not in the draft. If the wording could be read two ways, ask one question first. Before you save, check: would the sender say this out loud; does every sentence tell the reader something new; exactly one ask, at the end; none of the rule 6 items (em dashes, headings, bold, filler openers and closers, marketing words).
3. Save it as `drafts/<ws-id>-<slug>.md` (create `drafts/` next to the database). Body only; for email put `Subject: ...` on line 1.
4. Register: `trk add msg <ws> to="<person>" channel=<chat|email|tracker|other> subject="<subject>" body_path=drafts/<file>.md`. Status stays `draft`.
5. Show the user the full text and the message id. Ask: approve as written, or change?
6. Only on a clear yes to that exact text: `trk set msg:<id> status=approved approved_by_quote="<their words>"`. If they edit the text, update the file and show it again; approval applies to the final text only.
7. Sending is the user's action. Do not call any send, post, reply or create-draft tool on a connector unless the user explicitly tells you to for this exact message. After they confirm it was sent: `trk set msg:<id> status=sent`.
8. If the reply comes later: `trk set msg:<id> status=replied reply_summary="<one line>"`.

## Check before you ask

Before you draft an ask to another person, verify each item yourself with the access you already have:

- read-only CLI or API reads;
- an eligible just-in-time read-only role, only when the user asked you to use it: activate the least role, for the shortest time, with a read-only reason;
- the admin portal in a browser;
- the infrastructure-as-code or platform repo, which may already hold the account or setting;
- the tracker history and the thread itself.

Then:

1. Drop every ask that is already done or that you can answer yourself. Keep the evidence in the draft's notes (an event on the row), not in the message.
2. If the check shows a fix to the user's own work (for example their own open pull request has open review points), fix it before asking anyone to review it, or say in the ask that the fixes follow.
3. One message per person. Fold all open asks to that person into one short message, and mark the older drafts `superseded` (`trk set msg:<id> status=superseded`).
4. Shape: a polite opener (for example "sorry to bother you with another set of requests"), each ask in one line with the reason, the exact identifiers the receiver needs to act (names and IDs), and a closing offer (for example "please let me know if there is any further information or context I can provide"). No internal evidence and no extra asks. This shape replaces the "one ask" and "prose, not lists" rules in `docs/COMMS-STYLE.md` when a person has several open asks.
5. Steps that depend on the first answer go to the notes as a later follow-up, not into this message.
6. After the user sends it: mark the old drafts `superseded`, set a chase date (`trk set msg:<id> next_chase=<date>`), and tell the user to delete the stale drafts in their own mail client. Never delete them yourself.

One draft per request unless asked for more. Delegate many drafts to the `drafter` subagent and review its output before showing it.
