# Known limitations

This is a working system for an assignment. It is not ready for production without the changes below.

## Not measured yet

- **Review decisions and writing quality.** They need a Claude API key and labels for the challenge set. The code around them is tested with a scripted model, which shows that the plumbing works, not that the answers are good.
- **The real cost of a run.** The figure in the cost analysis is an estimate.

## Limits of the evidence

- The labelled reviews hold only 30 different texts, and all were seen during design.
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
- Single sign-on, password reset, user management in the web app, and alerts by email or chat.
- Automatic deletion of old data.

## Technical limits

- After a person edits a text, code checks it again, but the Claude meaning check does not run.
- Banned phrases, fault and medical claims are checked with English patterns. A Hindi-English reply relies more on the meaning check and on the person approving it.
- The budget stops new calls. Calls already running can take it slightly over.
- Repeat detection compares wording, not meaning. Two posts that say the same thing in different words can both pass.
- Repeated wrong passwords lock an email for everyone, so someone could lock out a colleague for 15 minutes. There is no limit per network address.
- Lists use page offsets, which is fine for hundreds of rows and slow for millions.

## Changes from the first plan

- Native browser controls and small components are used instead of shadcn/ui and TanStack Table. The screens did not need more.
- Decisions can be reopened with a reason. The first plan had no way to correct a mistaken approval.
- Items that a later run no longer proposes are closed automatically.
