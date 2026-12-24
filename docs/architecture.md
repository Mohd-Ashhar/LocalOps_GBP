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
  Q -->|approved, then published by a person| P[Simulated publisher]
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
| Engines without database or network access | Each rule can be tested on its own. `listings/`, `reviews/`, `content/` and `validation/` take data in and give results back |

## A run

A run covers one client. It is split into steps, and each step is a row in `workflow_steps`.

1. **Audit listings.** Match each listing to a location, compare fields, score.
2. **Read reviews.** One step per distinct review text.
3. **Choose replies, then write them.** One step per group of identical reviews.
4. **Summarise the week** for each location.
5. **Plan posts, then write them.** Code picks every date. One step per offer and week.
6. **Finish.** Close queue items that no longer apply.

A step does its slow work first, then saves everything in one transaction, so a crash never leaves half a result. A failed step is tried three times, with a growing pause. After that a person gets the item, marked as not written by AI, and the rest of the run continues. A rejected API key stops the run, because every later call would fail too. Resume skips finished steps.

The worker holds a two-minute lease on its run and keeps renewing it. If the worker dies, another one takes over. Each lease names its owner, and every save checks that name first. A worker that was only asleep, and was replaced, finds out and saves nothing. A step that stops the worker three times is marked failed, so it cannot hold up the rest.

A later run never overwrites work that a person has touched.

## Matching listings to locations

Listing IDs are never used, even though they look meaningful. Name, address, phone and website are compared with every location:

| Result | Rule |
|---|---|
| Matched | At least three of the four agree with one location, and no other location has more than one |
| Uncertain | Two agree, or two locations compete. A person decides |
| Duplicate | A second listing matches the same location. The one with fewer differences is kept |
| No match | Fewer than two agree |

"Rd" and "Road", or "Harbour" and "Harbor", count as the same after a short, listed set of spellings. Every such acceptance is written to `accepted_differences.csv` with the reason. A missing or added word, such as "Outlet", is a real difference. Phone numbers are never matched approximately.

## Approval

```mermaid
stateDiagram-v2
  [*] --> Waiting: proposed and checked
  [*] --> Escalated: serious reviews start here
  Waiting --> Waiting: edit, checked again
  Waiting --> Question: ask
  Question --> Waiting: answer
  Waiting --> Approved
  Waiting --> Rejected: reason required
  Waiting --> Escalated
  Escalated --> Approved: admin only
  Escalated --> Rejected: admin only
  Approved --> Published: separate, simulated step
```

Approved and rejected items can be reopened with a reason. They return to the status they had before the decision, so reopening cannot be used to skip an escalation. If a later run stops proposing an item, it is closed as no longer needed.

Every edit makes a new version. Old versions are never changed. If two people edit the same item, the second save is refused and that person sees the newer version.

## After approval

Approving sends nothing. The item page shows the exact request that would go to Google. "Publish (simulated)" is a second action that records the request and marks the item as published. There is no Google client in the code. A test fails if any module imports a general HTTP or Google library.

### Connecting the real Google API

These details come from Google's reference pages, read in December 2026. Check them again before building.

**Access.** Apply through the Business Profile API contact form ("Application for Basic API Access"). Google asks for a verified profile that has been active for 60 days or more. A quota of 0 requests per minute means not approved, and 300 means approved. Sign-in is OAuth with the scope `https://www.googleapis.com/auth/business.manage`, given by an owner or manager of each client's profiles.

| Approved item | Request |
|---|---|
| Review reply | `PUT mybusiness.googleapis.com/v4/{review}/reply` with `comment`. Verified listings only, at most 4096 bytes |
| Post | `POST mybusiness.googleapis.com/v4/{location}/localPosts` |
| Listing change | `PATCH mybusinessbusinessinformation.googleapis.com/v1/{location}?updateMask=...` |
| New listing | `POST .../v1/{account}/locations?requestId=...`, then verification |
| Duplicate listing, new photos | Done by a person in Business Profile Manager |

**What to build**

1. A table that links our location IDs to Google's account and location IDs. The source data does not have them.
2. Encrypted storage for each client's refresh token.
3. A real publisher behind the same function that now records the request. It should use the publish job's ID as its own guard against sending twice, retry only errors that are safe to retry, and store Google's answer.
4. `validateOnly=true` on listing changes first, so Google's objections appear before anything changes.
5. A daily read of listings and reviews to replace the snapshot, and to confirm that published changes are live. Google can also change listings itself.
6. A switch per client, off by default.
