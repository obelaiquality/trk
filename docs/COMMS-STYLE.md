# Comms style for drafts

How trk's `draft` skill and `drafter` agent write messages for you. The goal: a draft you could send as it is, because it sounds like you and wastes nobody's time.

## Rules

1. **Talk like the sender.** A colleague, not a report. Use contractions and short sentences. Open with the name and the point.
2. **Say only what the reader does not know.** Do not explain how a thing works to the people who designed, approved or asked for it. Do not repeat their earlier points back to them. Do not answer a concern nobody raised in this thread.
3. **One message, one ask.** End with one clear question that invites their input. When one person has several open asks, send one message with all of them: see [Check before you ask](USER-GUIDE.md#check-before-you-ask).
4. **Prose, not structure.** A status update is 1 to 3 short sentences, never a numbered list. Use a list only when the reader must act on 3 or more separate items. Support tickets may use numbered steps.
5. **Short.** Chat: 2 to 5 sentences. Mail: under about 120 words, unless exact steps are needed.
6. **No AI tells.** Avoid:
   - em dashes
   - headings or bold
   - "I hope this finds you well", "just wanted to", "Happy to", "To be clear", "Here's", "Let me know if you have any questions"
   - words like "leverage", "seamless", "robust"
   - sets of three adjectives
   - a summary line at the end
7. **Say who else you asked.** When two or more people get a message about the same thing, each one hears in one sentence what you asked the others.
8. **Space.** One idea per paragraph, and an empty line between paragraphs that the reader can see in their tool.
9. **Facts first.** Read the thread before drafting. State only what happened. Mark anything you inferred next to the draft (in your reply to the user), not in it.

## Example

Situation: you want the approvers of a new integration to name the users for a pilot.

Before:

```
Hi all, I hope this finds you well. Here's an update on the pilot:

1. The integration syncs tickets between the two systems.
2. As you know, it needs approval before any user gets access.
3. We want a robust, seamless, low-risk rollout.

To be clear, nothing changes for anyone until you approve. Let me know if you have any questions.
```

After:

```
Hi Sam and Lee, the integration is ready for a pilot. Which 5 or 6 users should we start with?
```

The "before" explains the integration and the approval step to the people who set both up, and it asks nothing. The "after" says what is new and asks once.

## Example: two people, one topic

To Sam:

```
Hi Sam, I've asked Lee to approve the change, so I can try it as soon as I'm in.

Any luck with the test access? I just need the viewer role.
```

To Lee:

```
Hi Lee, I've made the changes you mentioned. I've asked Sam for test access, and I'll try it once I'm in.

Could you take a look and approve it if you're happy?
```

Both know what the other was asked, and each has one thing to do. The `message` skill has the steps.

## Check list

Run this on every draft before you show it:

- Would the sender say this out loud?
- Does every sentence tell the reader something new?
- Is there exactly one ask, at the end?
- Is anything from rule 6 in it?
- If others were asked too, does it say so?
- Is there an empty line between paragraphs?

## Your own voice

The rules above are a floor, not a voice. To sound like you, a draft needs your real habits, so measure them:

1. Collect messages you typed yourself: short chat replies are best. Leave out long, structured messages sent after you started using an AI drafter, because they show the drafter's voice, not yours.
2. Count what they share: typical length, how you open (name only, with or without a comma, or no greeting in a thread), sign-off or none, how you ask, chase and thank, and the words you never use.
3. Write those as rules with the counts next to them, and add two real before-and-after pairs: a draft you rejected and the version you sent.

Length is the strongest signal. In one real case, the sender's own chat messages had a median of 8 words, and almost every message over 40 words was an AI draft.


The `draft` skill and the `drafter` agent read this file. If you keep a personal voice sample (a file with a few of your real messages), tell the orchestrator its path, for example in `CLAUDE.md` or in your request. The drafter then matches that sample, and where the sample and this file disagree, the sample wins. trk has no config key for it: the setting is only a file path, and a config key would add schema, docs and tests for no gain.
