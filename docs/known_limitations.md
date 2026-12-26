# Known limitations

This is a working system for an assignment. [Feature status](feature_status.md) lists what is tested, simulated or missing.

## What blocks real use

LocalOps must not go live for a real client before these are done.

| Blocker | Who has to act |
|---|---|
| Hosting with HTTPS and automatic backups. Today it runs on one machine and backups are made by hand | Passionfruit |
| A real connection to Google. Publishing is simulated, and the audit reads a snapshot | Google and each client, then [the plan](api_integration.md) |
| Consent to send review text to Anthropic, with a data processing agreement | Each client |
| Single sign-on, or at least password reset by email and a second factor | Passionfruit's IT |
| Automatic deletion of old data, after the periods are agreed | Each client, then a small job. See [Data retention](data_retention.md) |
| A test set written and labelled by people who did not build the system | Passionfruit |
| A new password for the source database, because it was shared in a document | Passionfruit |

## Limits of the evidence

- The labelled reviews hold only 30 different texts, and all were seen during design.
- The challenge set was blind only once. That first result, 59 of 61 with one gate missed, is the one to trust. See [evaluation](evaluation.md).
- Writing quality has no score. Rules and facts are checked by code, and the texts were read in full, but no client has judged the tone.
- The rules and the challenge texts have the same author.
- Four listing differences have no label. We report them, but the client has to confirm them.
- G1-06 and G3-04 are marked closed but still receive reviews. We advise checking before closing them.
- The completeness score is our own formula. Its weights are a judgement.

## Limits of the AI check

- **It does not always give the same answer.** We asked it again about 16 drafts that had passed, and it objected to 3. It errs on the careful side, but it can stop a good text, and it can miss a bad one. LocalOps does not ask twice about the same words under the same rules, so nobody can repeat the question until the answer is yes. The way out is to change the text.
- **A changed brand rule makes every waiting draft of that client outdated.** Each needs "Check again", at most about $0.0002 each. From the test above, expect that some of them will then need a small edit.
- Texts from before this was recorded do not say which rules they were checked under. Approval applies today's rules in code to them, but it cannot tell that the AI check is out of date.
- During an outage of Claude, a CSM cannot approve new edits. They wait, or an admin accepts the text with a reason.
- Instructions hidden in an offer or an edited text are found with English patterns. Other wordings rely on the AI check and on the person approving.

## Choices someone may want to change

- G1-07 has no Google listing, so it gets no posts. `include_locations_without_listing` in `content.yaml` changes that.
- Nova Dental has no offer before 1 January, so its first week has no posts.
- New Year's Day hours are known for Harbor Coffee only. For the others we ask, and we do not count an issue.
- Google ignores the button on offer posts, so promotions are prepared as standard posts, which keep it.
- The dental camp also runs on a Sunday, when both clinics are closed. The post names Saturday only and has to be confirmed.

## Not built

Besides the blockers above:

- Adding people in the web app.
- Alerts by email or chat. Problems show on the Today and Operations pages, and in the logs.
- A place that collects the logs. They stay with Docker, which removes them together with the container.

## Technical limits

- Promises, fault and medical claims are found with patterns in English, Hinglish and Hindi. Wordings the patterns do not know rely on the AI check for meaning and on the person approving the text.
- The winter menu gives 32 posts from one line of facts. They differ in wording and angle, but they share the same few facts.
- The budgets stop new calls. Calls already running can take it slightly over.
- If the server is killed while Claude answers, that call may be billed without appearing in our ledger. It is one call, well under a cent.
- Repeat detection compares wording, not meaning. Two posts that say the same thing in different words can both pass.
- Someone who guesses passwords from many networks at once can stop a person from signing in with a new browser for 15 minutes. The browsers that person already uses keep working.
- The owner of the database can switch off the protection of the history.
- Ended sessions stay in the database until someone removes them.
- A rerun of reviews writes new drafts also for items that people have already decided, and then discards them. For 128 replies that wastes at most two cents.
- "Texts written again" and "calls tried again" are unknown for calls made before the upgrade.
- Lists use page offsets, which is fine for hundreds of rows and slow for millions.

## Changes from the first plan

- Native browser controls and small components are used instead of shadcn/ui and TanStack Table. The screens did not need more.
- Decisions can be reopened with a reason. The first plan had no way to correct a mistaken approval.
- Items that a later run no longer proposes are closed automatically.
