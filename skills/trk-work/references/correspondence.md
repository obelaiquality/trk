# Correspondence

## draft

Read `trk show ID` and the latest authorized thread. Confirm recipient, channel, requested scope and any communication restrictions. Stop for parked work. Use existing read-only access to verify each ask. Drop answered questions. Address fixes in scope before asking for review. Record sources and dependent follow-ups on the row. Keep uncertain inferences out of the draft.

Follow the message guidance below. Save a new file under `drafts/` next to the database. Use the body only, with `Subject: ...` first for email. Use the special review header during autopilot. Register it locally, for example `trk add msg 12 to="Alex" channel=email subject="Test access" body_path=drafts/12-test-access.md`. Use `chat`, `email`, `tracker` or `other` as appropriate.

Show the full text, recipient, channel and returned message ID. Leave the status at `draft` until the user approves that exact text. After approval, record the user's words with `trk set msg:7 status=approved approved_by_quote="EXACT WORDS"`. Show edits again for approval. Never treat wording approval as permission to send. Do not create a remote draft, post or reply without explicit instructions for that exact action.

Only after a verified send, use `trk set msg:7 status=sent`. Set `next_chase` to the agreed ISO date if needed. Mark replaced local drafts `superseded`. Never delete remote copies. After a verified reply, use `trk set msg:7 status=replied reply_summary="SUMMARY"`. Verify the workstream and update its next step.

## message

Match the user's voice sample and the thread's terminology. Continue from the last exchange. Answer outstanding questions and offers. Use short sentences and one idea per paragraph. Omit internal research, stock greetings, marketing language and unnecessary formatting. Preserve exact names, numbers and permissions. Check time-sensitive claims before using them.

End with one clear ask and its reason. When one recipient has several distinct open asks, combine them into one draft with a short line for each. Keep dependent requests for later. For multiple recipients, prepare the set together. Mention another person's ask only if already made and safe to disclose. If any approved send fails, flag affected statements immediately.

Show the same spacing the reader will see. Use blank lines or supported HTML paragraphs with descriptive links. Keep approved words unchanged when formatting. After an authorized send, check the delivered text and spacing when possible. Report any difference.
