# Data retention

What LocalOps keeps, for how long, and how to remove it. **Only content read from Google is deleted automatically.** The other periods below are proposals, and Passionfruit has to agree them with each client.

## What is kept

| Data | Where | Personal? | Proposed period |
|---|---|---|---|
| Review text, rating, reviewer name | `reviews` | Yes | As long as the client's contract runs |
| Copies of review text and name beside an item | `work_items` | Yes | Same |
| Quotes and summaries of reviews | `review_analyses`, `location_summaries`, `analysis_cache` | Yes, they quote the review | 12 months |
| Replies and posts, with every version | `work_item_versions`, `publish_jobs` | A reply may hold a first name | Same as the contract, because they show what was approved |
| Who decided what, and why | `work_item_events`, `audit_events` | They point to staff members, and hold hashed network addresses | 24 months |
| People and their sessions | `users`, `sessions` | Names and email addresses of staff | Sessions: 30 days after they end |
| Cost of each AI call | `llm_calls` | No. It holds IDs, token counts and cost, never text | No limit |
| Access to Google | `google_connections`, encrypted | No | Until someone disconnects the client |
| Google's IDs, profile names and figures | `google_locations`, `google_metrics` | No | See [Google content](#google-content) |
| Requests to Google and calls of AI assistants | `google_calls`, `tool_calls` | No. IDs, results and times, never text | 24 months |
| Access tokens and confirmations | `access_tokens`, `confirmations` | They point to staff members. Only a hash of a token is kept | 24 months |
| What was sent to Google, step by step | `publish_attempts` | No | Same as the approvals |
| Logs | Docker, until the container is removed | They hold IDs of staff and items, never names or texts | 30 days |
| Practice labels and results | the `eval` schema | Review text, without names | As long as the evaluation is used |
| Backups | Where you store them | Everything above | 30 days |

Email alerts go through Resend. They hold the client, the location, the star rating, the kind of problem and a link, but no review and no reviewer's name.

Review text is also sent to Anthropic for the clients with AI switched on. How long Anthropic keeps it depends on the agreement with them, so check that agreement.

## Google content

Google allows its content to be kept for 30 days. The worker looks once an hour, and deletes what Google has not confirmed for that long. Content that is read again every day stays fresh and is kept.

| Deleted | Kept |
|---|---|
| Reviews, listing values, figures | Google's IDs |
| Copies of them inside approval items, findings and summaries | Who decided what, when and why |
| Claude's saved answers about these reviews | Replies and posts that we wrote |

An item that still waits for a decision is closed, because nobody can judge a review they cannot see.

Disconnecting a client deletes all of its Google content at once, with its connection. An imported client then goes back to its imported data. Data from the import is never touched by this rule. The period is `keep_days` in [google.yaml](../backend/config/google.yaml).

**Backups are not covered.** Delete backups of a database with Google content after 30 days as well.

## Removing a client

If the client is connected to Google, disconnect it in the web app first. The script refuses otherwise, because only the web app can end the access at Google. Take a backup, then run:

```bash
docker compose exec -T db psql -U localops -d localops -v client=G2 < scripts/remove_client.sql
```

It removes the client's reviews, listings, drafts, decisions and results in one transaction. It keeps the audit trail and the records of AI calls, Google requests and assistants, which hold IDs but no text. Access tokens lose this client, and a token for this client alone is ended. It was tried on a copy of the database, not in regular use.

- It has to run as the owner of the tables. The database normally refuses to delete history, and the script switches that protection off for this one step.
- It also empties `analysis_cache`, because not every saved answer says whose review it was. Reading the reviews again costs about $0.0002 each.
- Remove the client from the source first, or the next ingest brings it back.
- The `eval` schema keeps practice reviews of all clients. Delete them there if the client asks for it.
- Old backups still hold the data until they expire.

## Removing one review

A review that was deleted on Google is marked as gone and disappears here within 30 days. A request from a reviewer about an imported review is handled by hand: delete the review in the source, then its rows in `review_analyses`, `work_items` and `reviews`, in that order. `work_items` needs the same switch as in the script above. The next run writes `location_summaries` again.

## Clearing old sessions

Sessions that ended stay in the table until someone removes them. This is safe at any time:

```bash
docker compose exec db psql -U localops -d localops -c "DELETE FROM sessions WHERE expires_at < now() - interval '30 days'"
```

A browser without a session on record counts as unknown again, which only matters for [the limits on wrong passwords](security.md#access).

## Not built

- A job that applies the other periods.
- A way to remove a client or a review in the web app.
- A copy of the audit trail outside the database.
