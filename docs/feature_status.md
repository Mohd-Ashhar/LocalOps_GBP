# Feature status

| Word | Meaning |
|---|---|
| **Tested** | It works, and automatic tests cover it |
| **Implemented** | It works and was tried by hand, but no automatic test covers it |
| **Simulated** | The steps are real, the effect outside LocalOps is not |
| **Not built** | It does not exist |
| **Needs approval** | Someone outside this project has to agree first |

**Everything that involves Google was tested against a mock, not against Google.** The real API needs Google's approval first.

"Tested" describes the software. How good the decisions are is a separate question, answered in [Evaluation](evaluation.md).

## Listings

| Feature | Status |
|---|---|
| Matching listings to locations without IDs, comparison, duplicates, missing listings | Tested |
| Hours, addresses, phone numbers and websites in many common forms | Tested |
| Listings that fit no location, places that are closed for now, and gaps in the client record | Tested |
| Completeness score, held at 50 while a serious fault is open | Tested. The weights and the limit are our own |
| Evidence per finding, with both values as they were compared | Tested |
| Reading listings from Google every day, with a person who confirms which profile is which | Tested against a mock |
| Performance figures from Google | Tested against a mock |
| Sending listing fixes to Google | Not built. The exact request is shown, and a person makes the change |

## Reviews

| Feature | Status |
|---|---|
| Rules for danger, health, legal, refund and spam in English, Hinglish and Hindi | Tested |
| Setting a strong rule aside for clear praise | Tested with a scripted model, and tried on 14 reviews with the real one |
| Reading by Claude, with a second reading when in doubt | Tested with a scripted model, and measured with the real one |
| Decision and risk level set by code from a written policy | Tested |
| Reply drafts with the phone number of the location, and checks for claims, privacy, brand, tone and repeats | Tested |
| Weekly summary | Tested |
| Reading reviews from Google | Tested against a mock |

## Posts

| Feature | Status |
|---|---|
| Four-week schedule from offers, closed days and holiday hours, with news posted some days ahead | Tested |
| Offers and holiday hours in many common English wordings, and a question when one is unclear | Tested |
| Text by Claude, facts filled in by code | Tested |
| Incomplete, changed or withdrawn offers, and offers that give orders to an AI | Tested |
| Photos for posts | Not built |

## Approval

| Feature | Status |
|---|---|
| Approve, edit, reject, ask, escalate, reopen, and approve many at once | Tested |
| Every edit read by the AI check before approval | Tested, and tried with the real model |
| Only a version that passed can be approved, alone or in bulk | Tested |
| A check counts as outdated when the rules or the offer change | Tested |
| Accepting unchecked text: admins only, with a reason, in the audit log | Tested |
| Versions, history and protection against two people editing at once | Tested |
| Publishing for imported clients | **Simulated.** No request leaves the system |
| Publishing replies and posts to Google, with a last check, retries and no double sending | Tested against a mock. Real use needs approval from Google and from each client. See [Google Business Profile](google_business_profile.md) |

## Alerts

| Feature | Status |
|---|---|
| Email to the team when something is escalated, with retries and no double sending | Tested against a scripted Resend, and tried once with the real one and its test inbox |
| Alerts by chat, or to the client's own contact | Not built |

## Google connection

| Feature | Status |
|---|---|
| Connecting, renewing, reconnecting and disconnecting, with encrypted tokens | Tested against a mock |
| Deleting Google content after 30 days | Tested |
| Google requests, errors and waiting times on the Google page | Tested against a mock |

## AI assistants

| Feature | Status |
|---|---|
| MCP server with 25 tools, 7 resources and 5 prompts | Tested |
| Access tokens with chosen clients, permissions and an end date | Tested |
| Approve, reject and publish only after the person confirms in LocalOps | Tested |
| Connecting Claude Code | Implemented |
| Reaching the MCP server over HTTPS on a server | Tested with the official MCP client |
| Connecting Claude Desktop | Tested with the official MCP client over the same channel, not with the app itself |
| Connecting the Claude app on the web, with a token | Follows Anthropic's instructions, not tried with the app itself |

## Running it

| Feature | Status |
|---|---|
| Importing data with empty fields or bad rows | Tested |
| Steps, retries, cancel, resume, and one worker per run | Tested |
| Limits on spending, per run and in total | Tested |
| Cost by workflow, task, model, client and day, and per reply or post | Tested. It is our estimate, not Anthropic's bill |
| What people did with the drafts, what the checks stopped, how escalations ended | Tested |
| How long runs, steps and AI calls take | Tested |
| Logs, one JSON line per event, without names or texts | Tested |
| A place that collects the logs | Not built. They stay with Docker |
| Sign-in limits, sessions that can be ended, roles, client isolation | Tested |
| History that the database refuses to change | Tested |
| Checks on GitHub for every push | Tested |
| Backup and restore | Implemented, by hand |
| Removing a client's data | Implemented, as [a script](data_retention.md#removing-a-client) |
| Automatic deletion of other old data, password reset by email | Not built |
| Single sign-on | Not built. Needs approval from Passionfruit's IT |
| Sending review text to Anthropic for real clients | Needs approval from each client |

## Evaluation

| Feature | Status |
|---|---|
| Listing, practice, challenge, blind and output suites, with gates | Tested |
| A first contact that is kept, and later runs marked as regression | Tested |
| A test set written by someone else | Not built. It is the most useful next step for quality |
