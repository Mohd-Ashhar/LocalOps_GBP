# Technical note: Passionfruit LocalOps

## Approach

LocalOps audits the listings, triages the reviews and plans the posts. Everything goes to one approval page, where a CSM can approve, edit or reject it. Nothing is published automatically. After approval, the page shows the exact request Google would receive.

## Where I used the LLM and where I used code

| Part | Code | Claude |
|---|---|---|
| A. Listings | Everything: matching, comparison, duplicates, scores | Nothing |
| B. Reviews | Risk signals, final decision from a written policy, counts, trends, checks on replies | Reads what the review means and drafts the reply |
| C. Posts | Dates, locations, buttons, offer terms, checks for facts and repeats | Writes the text around the facts |

Haiku reads the reviews and drafts the replies. Sonnet writes only the posts, because its text was better there. Claude can raise the risk of a review, but it cannot lower a level set by a strong rule.

"Rd" and "Road" count as the same, and so do "Harbour" and "Harbor", because a customer still reaches the right place. A missing word such as "Outlet" is an issue.

**Completeness score:** points earned divided by points that apply, times 100. Address, phone and hours carry 15 each. Name, website, categories and verification carry 10. Photo count, recent photos and holiday hours carry 5. A wrong detail gets half.

## Results

| Check | Result |
|---|---|
| Labelled listing issues found | 14 of 14, with 0 false alarms |
| Listing issues in the CSV | 18. Four have no label, so the client should confirm them |
| Review decisions, 30 practice texts | 30 of 30, but these texts were seen during design |
| Review decisions, 61 new reviews | 59 of 61 on the first try. All 20 escalations found |
| Replies and posts | 128 and 94, with 0 rule, fact or repeat errors. One reply is held for an edit |
| Cost of one full run | About $0.22. Posts are 87% of it |

## What broke

- The source database only accepts IPv6, so the data copy runs outside Docker.
- Two closed locations still receive reviews, so the fix says to confirm with the client first.
- The labelled reviews hold only 30 different texts, so 61 new ones were written before any prompt. The first try found 7 of 8 fakes and missed the 90% target, because Claude had not been told which business was reviewed. It now finds all 8, but that is no longer a blind test.
- The first full run passed every automatic check, yet some dental replies implied a visit. The checks and prompts were tightened, and the final text was read again.

## What I would do next

Connect the real Google API for one client, measure how often CSMs edit the drafts, and use those edits to improve the prompts.
