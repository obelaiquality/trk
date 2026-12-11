---
name: message
description: Make a message sound like a real person, tell each reader what you asked the others, and lay it out so the paragraphs show. Use before you write, rewrite or send any chat message, email or comment for the user, when a draft sounds like AI, or when one topic needs messages to two or more people. Writes and formats only; approval and sending follow the draft skill.
allowed-tools: Bash(./bin/trk:*), Bash(trk:*), Read, Edit(./drafts/**)
---

# Message

How to write something a colleague would send. `docs/COMMS-STYLE.md` has the full style rules. The `draft` skill saves the text, asks for approval and records the send.

## 1. Sound like a person

- Read the thread first. Pick up where it stopped ("any luck with the access?"), and do not introduce the topic again.
- Write what the user would say to this person at their desk. Contractions, plain words, short sentences.
- Say what you need and why, in that order. Leave out how you found out and what you checked.
- Use the reader's own words for things. If they said "the dev job", do not call it "the development environment configuration".
- Keep exact names, numbers and permissions. Friendly wording must not make a request wider or vaguer than the user approved.
- Claim only what is true now. "I still can't get in" needs a check today; "any luck with the access?" does not.
- Read it out loud. If it sounds like a status report, a press release or a support ticket, rewrite it.

| Sounds like AI | Sounds like a person |
|---|---|
| I am following up regarding the outstanding access request. | Any luck with the access? |
| I have implemented the requested changes. | I've made the changes you mentioned. |
| This is currently blocked pending approval. | I'm stuck until that's approved. |
| Please review at your earliest convenience. | Could you take a look? |

## 2. Tell each reader what you asked the others

When one topic needs messages to two or more people, each message says in one sentence who else you asked and for what. Then nobody does the same work twice or waits on the wrong person.

- Write all the messages together, so they agree with each other.
- Name the person and the ask: "I've also asked Lee to approve the budget." Do not paste the other message.
- Before you mention it, check that the reader may know. Leave out anything private, or said in confidence. If unsure, ask the user.
- Send them together. If one does not go out, tell the user at once, because the other message now says something untrue.

## 3. Leave space between paragraphs

- One idea per paragraph, 1 to 3 sentences. Start a new one when the topic or the ask changes.
- Show the user the draft with the same gaps the reader will see.
- Many chat tools drop line breaks from plain text, or put no gap between paragraphs. Where the send tool takes HTML, use it:
  - `<p>` around each paragraph, and `<p>&nbsp;</p>` between two paragraphs and around a list or table. Microsoft Teams needs this.
  - `<a href="...">short name</a>` for a link, never a long bare address.
  - Change the markup only, never the approved words.
- Elsewhere, put one blank line between paragraphs.
- After a send, read the message back if the tool allows it. If the gaps are lost, tell the user.

## 4. Approval

This skill never sends by itself. "Approved, but make it more human" covers a change of tone; it does not cover a new recipient, a new ask or a wider request. Show those again first. After a send, show the user the final text and say what changed.
