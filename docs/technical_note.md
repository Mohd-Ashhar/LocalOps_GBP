# Technical note: Passionfruit LocalOps

## Approach

LocalOps audits the listings, triages the reviews and plans the posts. Everything goes to one approval page, where a CSM can approve, edit or reject it. Nothing is published automatically. After approval, the page shows the exact request Google would receive, and publishing is a separate simulated step.

I kept the system small: one Python application, one PostgreSQL database and one web app. There is no agent framework and no message queue, because the steps are fixed and the data is small.

## Where I used the LLM and where I used code

| Part | Code | Claude |
|---|---|---|
| A. Listings | Everything: matching, comparison, duplicates, scores | Nothing |
| B. Reviews | Risk signals, final decision from a written policy, counts, trends, checks on replies | Reads what the review means and drafts the reply |
| C. Posts | Dates, locations, buttons, offer terms, checks for facts and repeats | Writes the text around the facts |

Haiku reads every review first. Sonnet gives a second opinion only when there is a reason to doubt Haiku. Sonnet writes the replies and posts. Claude can raise the risk of a review, but it cannot lower a level set by a strong rule.

**"Rd" and "Road":** I treat them as the same, and also "Harbour" and "Harbor", because a customer still reaches the right place. A missing word such as "Outlet" is an issue, because it changes the name. Every accepted difference is listed in `accepted_differences.csv` with the reason.

**Completeness score:** points earned divided by points that apply, times 100. Address, phone and hours carry 15 points each. Name, website, categories and verification carry 10. Photo count, recent photos and holiday hours carry 5. A detail that is present but wrong gets half.

## Results

| Check | Result |
|---|---|
| Labelled listing issues found | 14 of 14, with 0 false alarms |
| Listing issues in the CSV | 18. Four have no label, so the client should confirm them |
| Review decisions, practice set | Pending: needs an API key |
| Review decisions, 61 new reviews | Pending: needs an API key and labels |
| Cost of one full run | Pending. The estimate is $0.80 |

## What broke

- The source database only accepts IPv6, so the data copy runs on my machine and not inside Docker.
- Two closed locations still receive reviews. The fix says to confirm with the client before closing them.
- The labelled reviews hold only 30 different texts. A high score on them proves little, so I wrote 61 new reviews before writing any prompt.
- Google ignores the button on offer posts. Promotions go out as standard posts to keep it.
- Resuming a run after a failed review step skipped the replies for those reviews. A test found it, and the run now plans the replies again.

## What I would do next

Connect the real Google API for one client, measure how often CSMs edit the drafts, and use those edits to improve the prompts.
