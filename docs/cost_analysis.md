# Cost analysis

**These are estimates. No paid run has been made yet.** The measured cost replaces them after the first full run.

## One full run: about $0.80

A full run covers three clients, 300 reviews, 128 replies and 94 posts. The number of calls and the prompt sizes come from a rehearsal of the real pipeline on the real data with a scripted model. The output sizes are assumptions, and so is the number of second opinions.

| Task | Model | Calls | Tokens in, per call | Tokens out, per call (assumed) | Cost |
|---|---|---:|---:|---:|---:|
| Read reviews | Haiku 5.5 | 31 | 1,600 | 500 | $0.01 |
| Second opinion | Sonnet 5.6 | 15 | 1,600 | 900 | $0.18 |
| Write replies | Sonnet 5.6 | 32 | 1,000 | 700 | $0.29 |
| Write posts | Sonnet 5.6 | 16 | 1,300 | 1,150 | $0.23 |
| Check meaning | Haiku 5.5 | 46 | 900 | 400 | $0.01 |
| Read offers | Haiku 5.5 | 7 | 400 | 300 | under $0.01 |
| 10% for retries | | | | | $0.07 |
| **Total** | | **147** | | | **$0.80** |

Prices per million tokens, checked on 10 December 2026: Haiku 5.5 costs $0.10 in and $0.50 out. Sonnet 5.6 costs $2 in and $10 out.

## Why it is low

- **Code does most of the work.** The listing audit, scores, schedule and weekly summary cost nothing.
- **A cheap model reads first.** Sonnet reads a review only when there is a reason to doubt Haiku.
- **Identical reviews are read once.** The 300 reviews hold 30 different texts, so 31 readings cover them all. Real reviews repeat far less, so expect the reading cost per review to be higher in normal use. Replies are still written for each review.
- **Posts and replies are written in groups,** which shares the instructions.

## If we want to spend less

Writing is about 70% of the cost. With the same token counts, moving everything to Haiku would bring a run to about $0.07. That is worth doing only if the text is as good, so the next step is to compare about 20 pairs side by side. The Batch API would halve the price of tokens, but answers can take up to 24 hours. The saving is well under $1 a run, so it is not used.

## How cost is tracked

Every call, including failed ones, is saved with its token counts as reported by the API. Code multiplies them by the prices in [models.yaml](../backend/config/models.yaml). Claude is never asked what something cost. The Operations page shows the total by task, model, client and day, and `localops run` prints the total for that run.

This is our estimate. Anthropic's invoice is the final figure.
