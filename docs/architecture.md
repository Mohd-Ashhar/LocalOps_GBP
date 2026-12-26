# Architecture

LocalOps is one Python application with a web front end and one PostgreSQL database. The Passionfruit source database is only ever read.

```mermaid
flowchart LR
  SRC[(Passionfruit database<br/>read-only)] -->|ingest| DB[(LocalOps database)]
  DB --> W[Worker or command line]
  W --> L[Listings<br/>code only]
  W --> R[Reviews<br/>rules and Claude]
  W --> C[Content<br/>code schedule, Claude text]
  R & C --> G[Gateway<br/>schema, retries, budget, cost]
  G --> CL[Claude API]
  L & R & C --> Q[Approval queue]
  UI[Web app] --> API[API] --> DB
  Q -->|approved, then published by a person| P[Publisher]
  P -->|GOOGLE_MODE=off| S[Records the request only]
  P & W <-->|GOOGLE_MODE=mock or live| GB[Mock Google or Google]
  AI[AI assistant] -->|access token| M[MCP server] --> API
  DB --> CSV[CSV files]
```

## Main decisions

| Decision | Why |
|---|---|
| One application, not services | One team, small data, and one thing to deploy and debug |
| A PostgreSQL table for jobs, not Redis and Celery | Step history, cancel and resume have to be in the database anyway. A full run has about a hundred steps |
| No agent framework | The order of work is fixed. A model that chooses its own next step would add risk without adding value |
| No vector database | There are seven offers and three brand guides. They fit in the prompt |
| Rules in YAML | A threshold can be changed and reviewed without reading code |
| The MCP server calls our own API routes | Assistants meet the same rules as people, and there is one place to change them |
| One module may call Google, and one may call Claude | Timeouts, retries, errors and records are the same everywhere. A test fails if other code uses the network |
| Engines without database or network access | Each rule can be tested on its own. `listings/`, `reviews/`, `content/` and `validation/` take data in and give results back |

## A run

A run covers one client. It is split into steps, and each step is a row in `workflow_steps`.

Reading from Google is a run of its own. It finds the profiles, then reads each confirmed one, and starts a listing audit when it is done. [Google Business Profile](google_business_profile.md#reading) describes it.

1. **Audit listings.** Match each listing to a location, compare fields, score.
2. **Read reviews.** One step per distinct review text.
3. **Choose replies, then write them.** One step per group of identical reviews.
4. **Summarise the week** for each location.
5. **Plan posts, then write them.** Code picks every date. One step per offer and week.
6. **Finish.** Close queue items that no longer apply.

A step does its slow work first, then saves everything in one transaction, so a crash never leaves half a result. A failed step is tried three times, with a growing pause. After that a person gets the item, marked as not written by AI, and the rest of the run continues. The run then ends as "Partial" and says what is missing. Resume does only the steps that did not finish. A rejected API key stops the run, because every later call would fail too.

The worker holds a two-minute lease on its run and keeps renewing it. If the worker dies, another one takes over. Each lease names its owner, and every save checks that name first. A worker that was only asleep, and was replaced, finds out and saves nothing. A step that stops the worker three times is marked failed, so it cannot hold up the rest.

A later run never overwrites work that a person has touched, including an edit that is still being checked. A failed or worse draft never replaces a clean one while the facts behind it are the same.

## Matching listings to locations

Listing IDs are never used, even though they look meaningful. Name, address, phone and website are compared with every location:

| Result | Rule |
|---|---|
| Matched | At least three of the four agree with one location, and no other location competes |
| Uncertain | Two agree, or two locations compete. A person decides |
| Duplicate | A second listing matches the same location. The one with fewer differences is kept |
| No match | Fewer than two agree. It is reported to the client it resembles most, so no listing is dropped |

Branches may share a name or a website. Another location competes only if at least two of its details agree, and the best location does not agree on all of those and more. A detail that the client record leaves empty is not counted for or against a match, and the client is asked for it.

Opening hours, addresses, phone numbers and websites are put in one form first, so "8 AM – 10 PM" equals "08:00-22:00". "Rd" and "Road", or "Harbour" and "Harbor", count as the same after a short, listed set of spellings. Every such acceptance is written to `accepted_differences.csv` with the reason. A missing or added word, such as "Outlet", is a real difference. Phone numbers are never matched approximately.

## Approval

```mermaid
stateDiagram-v2
  [*] --> Waiting: proposed and checked
  [*] --> Escalated: serious reviews start here
  Waiting --> Waiting: edit, then checked
  Waiting --> Question: ask
  Question --> Waiting: answer
  Waiting --> Approved
  Waiting --> Rejected: reason required
  Waiting --> Escalated
  Escalated --> Approved: admin only
  Escalated --> Rejected: admin only
  Approved --> Published_simulated: Google is off
  Approved --> Publishing: Google is on
  Publishing --> Published: Google shows it
  Publishing --> Publish_failed: refused, or unclear
  Publish_failed --> Publishing: try again
```

Approved and rejected items can be reopened with a reason. They return to the status they had before the decision, so reopening cannot be used to skip an escalation. If a later run stops proposing an item, it is closed as no longer needed.

Every edit makes a new version. Old versions are never changed, so the AI's words stay beside a person's. If two people edit the same item, the second save is refused and that person sees the newer version.

## The check behind every approval

Each version of a reply or post carries its own result. **Only a version that passed can be approved, one by one or in bulk,** and publishing asks again.

```mermaid
stateDiagram-v2
  [*] --> pending: the words are saved first
  pending --> passed: rules in code, then Claude, found nothing
  pending --> failed: a problem was found
  pending --> not_checked: Claude could not answer
```

| State | What a person can do |
|---|---|
| `pending` | Wait. If the check was interrupted, "Check again" finishes it |
| `passed` | Approve |
| `failed` | Edit the text. Nobody can approve it as it is, not even an admin |
| `not_checked` | "Check again", or an admin accepts this one version with a reason |

- **The words are saved before the check starts.** If the server stops halfway, the edit is still there, and still blocked.
- **A result stays with the version it was made for.** It can be written once. The database refuses a second result and any change to the words. An edit starts again at `pending`.
- **A result can go out of date.** The version records the model, the prompt, and a fingerprint of the brand rules and of the review or offer it was compared with. If one of them has changed since, the text counts as outdated and has to be checked again. Accepting it does not outlive the rules either.
- **Only one clear answer from Claude counts as a pass.** No answer, two answers, an answer about another text, or an "ok" that also names a problem does not.
- **An admin's acceptance** is written to the item's history and to the audit log, with the person, time, version and reason.

A temporary failure is retried first, as [AI workflows](ai_workflows.md#calling-claude) describes. Listing fixes hold no free text for the public, so code alone checks them.

## The web app

| Group | Pages |
|---|---|
| Workspace | Overview, Clients, Locations |
| Manage | Approval queue, Reviews, Listing audits, Content calendar, Workflow runs |
| Insights | Performance, Reports, AI usage, Team activity |
| Integrations | Google Business Profile, AI assistants |
| Administration, for admins | Team & access, AI quality, Settings |

- **The address holds the context:** client, location, filters and the open item. A view can be bookmarked or sent to a colleague, who sees it only with the right access.
- **The server decides.** Buttons follow the actions the API allows for this person and this item, and the API checks again.
- **One place names every state:** `frontend/src/lib/status.ts`. "Simulated" and "Mock" never look like "Published" or "Live".
- `src/components/ui` holds the design system, `src/features` one folder per part of the product, and `src/app` only the addresses.

## After approval

Approving sends nothing. The item page shows the exact request for Google. Publishing is a second action, and its button says what it does:

| Client | Button | Effect |
|---|---|---|
| Imported data, or Google is off | Publish (simulated) | Records the request. Nothing leaves the system |
| Connected to the mock | Publish to the mock | Sends it to the test server |
| Connected to Google | Publish to Google | Sends it to Google |

A real publication goes into a queue. The worker checks everything again, sends it once, and calls it published only when Google shows it. [Publishing a reply or post](google_business_profile.md#publishing-a-reply-or-post) has the details. Listing fixes are never sent.

An AI assistant can ask for an approval or a publication, and [a person confirms it](mcp.md#how-a-decision-is-made).

## Seeing what happens

| Question | Where to look |
|---|---|
| Did the run work, how long did it take, which step is slow? | Workflow runs: state, duration, time per kind of step, retries, errors |
| What does Claude cost, and is it slow? | AI usage: tokens and cost per task and per day, the average time, and the time 95% of calls stay within |
| Is Google answering? | Google Business Profile: requests, failures by cause, time per kind of request, readings, and what became of each publication. Counted apart from Claude's errors |
| What do AI assistants do? | AI assistants: calls and failures per tool, and the decisions they asked for |
| Are the drafts any good? | "What people did with the drafts": written, waiting, approved unchanged, edited, rejected, time to approval, what the checks stopped most often, and how escalations ended |
| What exactly happened to this item or request? | The logs, by ID. See [Deployment](deployment.md#reading-the-logs) |

Every figure is counted by SQL from the application's own tables. Claude is never asked for one.

The API and the worker write one JSON line per event: ingestion, runs, steps and retries, AI calls, checks, decisions, requests to Google, publishing, assistant calls and failed requests. `request_id` and `run_id` tie the lines together. An event can only carry the fields listed in [logs.py](../backend/localops/logs.py), such as IDs, states, counts and times, so a review or a name cannot get in by accident. A decision is reported only after it is saved.
