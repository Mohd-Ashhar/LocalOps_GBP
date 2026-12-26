# Cost analysis

## One full run costs about $0.22

A full run covers three clients, 300 reviews, 128 replies and 94 posts. These figures were measured on the run that produced the files in `outputs/`.

| Task | Model | Calls | Tokens in, per call | Tokens out, per call | Cost |
|---|---|---:|---:|---:|---:|
| Write posts | Sonnet 5.6 | 24 | 2,400 | 590 | $0.188 |
| Write replies | Haiku 5.5 | 41 | 1,600 | 540 | $0.013 |
| Check meaning | Haiku 5.5 | 63 | 1,700 | 140 | $0.009 |
| Read reviews, with second opinions | Haiku 5.5 | about 34 | 2,700 | 170 | $0.006 |
| Read offers | Haiku 5.5 | 7 | 750 | 60 | under $0.001 |
| **Total** | | **about 169** | | | **$0.22** |

The final run reused readings that were saved minutes earlier, so its own total was $0.21. The reading row is what those readings cost per call during evaluation, applied to the 31 distinct texts.

By client: Harbor Coffee $0.099, Nova Dental $0.069, Atlas Luggage $0.042. That is under one cent per location for four weeks of posts and every waiting reply.

Prices per million tokens, checked on 10 December 2026: Haiku 5.5 costs $0.10 in and $0.50 out. Sonnet 5.6 costs $2 in and $10 out.

## Why it is low

- **Code does most of the work.** The listing audit, scores, schedule and weekly summary cost nothing.
- **Haiku does everything except the posts.** It passed the review gates, including second opinions, so Sonnet is not needed there.
- **Identical reviews are read once.** The 300 reviews hold 30 different texts. Real reviews repeat far less, so expect to pay for almost every review. At about $0.0002 each, this hardly matters.
- **Posts and replies are written in groups,** which shares the instructions.

## Why the posts use Sonnet

Posts are 87% of the cost, so this is the one choice worth questioning.

| Posts written by | Cost of a full run | Quality |
|---|---:|---|
| Haiku 5.5 | about $0.055 | Passes every check. Reads stiffly when an offer has only one line of facts, as with the 24 whitening posts |
| Sonnet 5.6 | about $0.22 | Passes every check. Reads more naturally, and scenes fit the offer |

Posts are public and long-lived, so 16 cents for better text is a fair price. For replies the two models were close, and Sonnet cost 7 to 13 times more per call, so Haiku writes them. To switch, change `write_posts` in [models.yaml](../backend/config/models.yaml).

The Batch API would halve the price of tokens, but answers can take up to 24 hours. It would save about 11 cents a run, so it is not used.

## Limits on spending

| Limit | Default | What it covers |
|---|---:|---|
| `run_budget_usd` | $0.50 | One run for one client |
| `total_budget_usd` | $1.00 | Every run and evaluation, ever |

No new call starts once a limit is reached, and the remaining items go to a person. The total is a testing limit, so **raise it before regular use.** Building, testing and trying out the system has used $0.58 of it by 26 December 2026, in 1,054 calls: $0.34 for posts, $0.16 for evaluation and $0.08 for replies. Less than one cent for earlier live checks on a copy of the database is not in this ledger.

**The checks after an edit cost almost nothing.** The 23 most recent checks for meaning cost $0.0021 together. A person who edits 50 texts a week adds about one cent.

## How cost is tracked

Every call, including failed ones, is saved with its token counts as reported by the API. Code multiplies them by the prices in the configuration. Claude is never asked what something cost. The Operations page shows the total by workflow, task, model, client and day, with the cost per reply and per post, the time calls take, and the share of calls that failed, were repeated or were rewrites. Calls made before the upgrade have no record of repeats and rewrites, so they are left out of those two shares. `localops run` prints the total for that run.

This is our estimate. Anthropic's invoice is the final figure.
