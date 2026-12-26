# Data retention

What LocalOps keeps, for how long, and how to remove it. **Nothing is deleted automatically today.** The periods below are proposals, and Passionfruit has to agree them with each client.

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
| Logs | Docker, until the container is removed | They hold IDs of staff and items, never names or texts | 30 days |
| Practice labels and results | the `eval` schema | Review text, without names | As long as the evaluation is used |
| Backups | Where you store them | Everything above | 30 days |

Review text is also sent to Anthropic for the clients with AI switched on. How long Anthropic keeps it depends on the agreement with them, so check that agreement.

## Removing a client

Take a backup, then run:

```bash
docker compose exec -T db psql -U localops -d localops -v client=G2 < scripts/remove_client.sql
```

It removes the client's reviews, listings, drafts, decisions and results in one transaction. It keeps the cost ledger and the audit trail, which hold the client's ID but no text. It was tried on a copy of the database, not in regular use.

- It has to run as the owner of the tables. The database normally refuses to delete history, and the script switches that protection off for this one step.
- It also empties `analysis_cache`, because a saved answer does not say whose review it was. Reading the reviews again costs about $0.0002 each.
- Remove the client from the source first, or the next ingest brings it back.
- The `eval` schema keeps practice reviews of all clients. Delete them there if the client asks for it.
- Old backups still hold the data until they expire.

## Removing one review

LocalOps never deletes a review by itself, not even when Google does. A request from a reviewer is handled by hand: delete the review in the source, then its rows in `review_analyses`, `work_items` and `reviews`, in that order. `work_items` needs the same switch as in the script above. The next run writes `location_summaries` again.

## Clearing old sessions

Sessions that ended stay in the table until someone removes them. This is safe at any time:

```bash
docker compose exec db psql -U localops -d localops -c "DELETE FROM sessions WHERE expires_at < now() - interval '30 days'"
```

A browser without a session on record counts as unknown again, which only matters for [the limits on wrong passwords](security.md#access).

## Not built

- A job that applies these periods.
- A way to remove a client or a review in the web app.
- A copy of the audit trail outside the database.
