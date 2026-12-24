# Known limitations

This is a working system for an assignment. It is not ready for production without the changes below. [Feature status](feature_status.md) lists what is tested, simulated or missing.

## Limits of the evidence

- The labelled reviews hold only 30 different texts, and all were seen during design.
- The challenge set was blind only once. That first result, 59 of 61 with one gate missed, is the one to trust. See [evaluation](evaluation.md).
- Writing quality has no score. Rules and facts are checked by code, and the texts were read in full, but no client has judged the tone.
- The rules and the challenge texts have the same author.
- Four listing differences have no label. We report them, but the client has to confirm them.
- G1-06 and G3-04 are marked closed but still receive reviews. We advise checking before closing them.
- The completeness score is our own formula. Its weights are a judgement.

## Choices someone may want to change

- G1-07 has no Google listing, so it gets no posts. `include_locations_without_listing` in `content.yaml` changes that.
- Nova Dental has no offer before 1 January, so its first week has no posts.
- New Year's Day hours are known for Harbor Coffee only. For the others we ask, and we do not count an issue.
- Google ignores the button on offer posts, so promotions are prepared as standard posts, which keep it.
- The dental camp also runs on a Sunday, when both clinics are closed. The post names Saturday only and has to be confirmed.

## Not built

- Publishing to Google. It is simulated on purpose.
- Regular reads from Google. The data is a snapshot that a person refreshes.
- Single sign-on, password reset by email, adding people in the web app, and alerts by email or chat.
- Automatic deletion of old data. [Data retention](data_retention.md) says what is kept and how to remove it by hand.

## Technical limits

- Promises, fault and medical claims are found with patterns in English, Hinglish and Hindi. Wordings the patterns do not know rely on the AI check for meaning and on the person approving the text.
- The winter menu gives 32 posts from one line of facts. They differ in wording and angle, but they share the same few facts.
- The budgets stop new calls. Calls already running can take it slightly over.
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
