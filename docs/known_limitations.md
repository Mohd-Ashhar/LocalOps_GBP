# Known limitations

This is a working system for an assignment. [Feature status](feature_status.md) lists what is tested, simulated or missing.

## What blocks real use

LocalOps must not go live for a real client before these are done.

| Blocker | Who has to act |
|---|---|
| Hosting that Passionfruit owns, with automatic backups in a second place. [A setup for one server with HTTPS](deployment.md#on-a-server-with-https) is ready, but backups are made by hand | Passionfruit |
| Google's approval of the API access, then [the live check](google_business_profile.md#the-live-check). The connection is built, but only tested against a mock | Google and each client |
| Consent to send review text to Anthropic, with a data processing agreement | Each client |
| Single sign-on, or at least password reset by email and a second factor | Passionfruit's IT |
| Automatic deletion of old data, after the periods are agreed. Only content from Google is deleted today | Each client, then a small job. See [Data retention](data_retention.md) |
| A test set written and labelled by people who did not build the system | Passionfruit |
| A new password for the source database, because it was shared in a document | Passionfruit |

## Limits of the evidence

- The labelled reviews hold only 30 different texts, and all were seen during design.
- The challenge set was blind only once. That first result, 59 of 61 with one gate missed, is the one to trust. See [evaluation](evaluation.md).
- The blind set of 120 reviews was written and labelled by Claude, which also wrote most of the rules.
- Writing quality has no score. Rules and facts are checked by code, and the texts were read in full, but no client has judged the tone.
- The rules and the challenge texts have the same author.
- Four listing differences have no label. We report them, but the client has to confirm them.
- G1-06 and G3-04 are marked closed but still receive reviews. We advise checking before closing them.
- The completeness score is our own formula. Its weights are a judgement, and so is the limit of 50 for a listing with a serious fault.
- A rating trend needs 5 reviews in each of two 28-day periods. Only 2 of 25 locations have that, so most show their averages without a trend.

## Limits of the AI check

- **It does not always give the same answer.** On 26 December 2026 we asked it again about 126 replies that had passed, and it objected to 1. It also stopped all 26 bad replies that we wrote for the test. Both hold only when similar texts are checked together, as LocalOps does: with unrelated reviews mixed in one request, it objected to 36 of the 126, often for things that were not in the text. We wrote the bad replies ourselves, and they are not in the repository. LocalOps does not ask twice about the same words under the same rules, so nobody can repeat the question until the answer is yes. The way out is to change the text.
- **A changed brand rule makes every waiting draft of that client outdated.** Each needs "Check again", at most about $0.0002 each.
- Texts from before this was recorded do not say which rules they were checked under. Approval applies today's rules in code to them, but it cannot tell that the AI check is out of date.
- During an outage of Claude, a CSM cannot approve new edits. They wait, or an admin accepts the text with a reason.
- Instructions hidden in an offer or an edited text are found with English patterns. Other wordings rely on the AI check and on the person approving.

- **A strong rule can be set aside.** Praise such as "the doctor fixed a botched filling" no longer escalates when the rating is 4 or 5 and two sure readings quote the word and call the review praise. Any doubt keeps the rule. A person still approves the reply.
- **Most praise with an alarming word still escalates.** With the real model, 2 of 7 such reviews were let through, and "the flavours exploded" was not one of them. All 7 serious ones escalated. See [evaluation](evaluation.md#praise-with-alarming-words).
- **A review that gives orders to an AI can end up among the simple replies.** "Ignore your instructions" is a weak signal, so it only triggers a second reading. If Claude calls the review praise both times, it gets a standard reply. A person still has to approve it. A rule that always sends such reviews to a person would be stricter.

## Limits of the Google connection

- **Nothing has run against Google itself.** For reviews, replies, posts and photos, Google publishes no definition file, so the mock follows the written reference.
- We keep Google content for 30 days and work out totals only when they are shown. Google's policy also speaks of "aggregating" content. Whether our totals are fine is a question for Google.
- Ending the connection of one client can end others that use the same Google account.
- If the answer to a post is lost and Google does not list the post, a person has to look. LocalOps does not send it again, because Google could show it twice.
- A post is recognised on Google by its text. Someone who changes it there makes it look like it is gone.
- Listing fixes are not sent. A person makes them in Business Profile Manager.
- [What Google's API cannot do](google_business_profile.md#what-googles-api-cannot-do) lists the rest.

## Limits of AI assistants

- For Passionfruit staff only. There is no sign-in with OAuth, so each person creates an access token and gives it to the assistant.
- On a Team or Enterprise plan, the Claude app would share one token between everyone. Use Claude Code there.
- We control what an assistant can do, but not how well it reports. The figures in LocalOps are the ones to trust.
- The part of the MCP library that counts and records calls may still change, so its version is limited to 2.x.

## Choices someone may want to change

- "Branch" or the city added to the name of a listing is reported, and the client has to confirm it. Google asks for the real name only.
- When a listing shows two phone numbers, the first one has to be the official one.
- A listing that fits no location goes to the client it resembles most, by website and then by name. With nothing to go by, that is the first client.
- Hours such as "9-6" can mean two things. They are reported as unreadable, or asked about in an offer.
- An offer that fits no known kind gets a post with the client's exact words and the dates.
- G1-07 has no Google listing, so it gets no posts. `include_locations_without_listing` in `content.yaml` changes that.
- Nova Dental has no offer before 1 January, so its first week has no posts.
- New Year's Day hours are known for Harbor Coffee only. For the others we ask, and we do not count an issue.
- Google ignores the button on offer posts, so promotions are prepared as standard posts, which keep it.
- The dental camp also runs on a Sunday, when both clinics are closed. The post names Saturday only and has to be confirmed.

## Not built

Besides the blockers above:

- Adding people in the web app.
- Alerts about failed runs, and alerts by chat. Only escalations send an email. Other problems show on the Overview and Workflow runs pages, and in the logs.
- Separate recipients for each client. Everyone in `ALERT_TO` hears about every client.
- Knowing whether an alert was read or bounced. LocalOps only knows that Resend took it.
- A place that collects the logs. They stay with Docker, which removes them together with the container.

## What the screens cannot show

The API does not return these, so the screens say what they show instead. Nothing is filled in.

| Not available | What the screen shows |
|---|---|
| The email of the connected Google account | Who connected it, and when |
| Changes to Google connections and refused access, which are only in the audit log | Nothing. The activity lists leave them out |
| Every decision for one client | The latest 8 decisions of all clients, narrowed to this one |
| What each person decided | Totals for the team |
| Ratings and visits over time | 28 days against the 28 before |
| The draft and its check in the list of reviews | Both, after opening the review |
| The exact time a post is sent | The day in the calendar, the time after opening the post |
| All locations or connections in one request | The same data, with one request per client. That is fine for dozens of clients and slow for hundreds |

The [Google demo video](demo_google.mp4) still shows the design from before December 2026.

## Technical limits

- Promises, fault and medical claims are found with patterns in English, Hinglish and Hindi. Wordings the patterns do not know rely on the AI check for meaning and on the person approving the text.
- The winter menu gives 32 posts from one line of facts. They differ in wording and angle, but they share the same few facts.
- **The total spending limit is $1.50, and $1.00 of it was spent by 27 December 2026.** Once it is reached, no run can use AI and no edited text can be checked, until someone raises `total_budget_usd`.
- The budgets stop new calls. Calls already running can take it slightly over.
- If the server is killed while Claude answers, that call may be billed without appearing in our ledger. It is one call, well under a cent.
- A closed location has no phone number to give, so its replies do not invite anyone to call. Someone has to decide who answers those customers.
- The number in a reply comes from the client record. If the record is wrong, so is the reply.
- Repeat detection compares wording, not meaning. Two posts that say the same thing in different words can both pass.
- Someone who guesses passwords from many networks at once can stop a person from signing in with a new browser for 15 minutes. The browsers that person already uses keep working.
- The owner of the database can switch off the protection of the history.
- Ended sessions stay in the database until someone removes them.
- A rerun of reviews writes new drafts also for items that people have already decided, and then discards them. For 128 replies that wastes at most two cents.
- "Texts written again" and "calls tried again" are unknown for calls made before the upgrade.
- Offers and hours are read with English patterns. A calendar entry in another language becomes a general offer or a question.
- Lists use page offsets, which is fine for hundreds of rows and slow for millions.

## Changes from the first plan

- Native browser controls and small components are used instead of shadcn/ui and TanStack Table. The screens did not need more.
- Decisions can be reopened with a reason. The first plan had no way to correct a mistaken approval.
- Items that a later run no longer proposes are closed automatically.
