# Technical note: Passionfruit LocalOps

## Approach

LocalOps audits the listings, triages the reviews and plans the posts. Everything goes to one page, where a CSM can approve, edit or reject it. An edited text is checked again, and only a text that passed can be approved. Nothing is published automatically. For the assignment data, publishing is simulated and the page shows the request Google would receive.

## Where I used the LLM and where I used code

| Part | Code | Claude |
|---|---|---|
| A. Listings | Everything: matching, comparison, duplicates, scores | Nothing |
| B. Reviews | Risk signals, final decision from a written policy, counts, trends, checks on replies | Reads what the review means and drafts the reply |
| C. Posts | Dates, locations, buttons, offer terms, checks for facts | Writes the text around the facts |

Haiku reads the reviews and drafts the replies. Sonnet writes only the posts, because its text was better there. Claude can raise the risk of a review. It can set a strong rule aside in one case only: two sure readings both quote the alarming word and call the review praise.

"Rd" and "Road" count as the same, and so do "Harbour" and "Harbor", because a customer still reaches the right place. A missing word such as "Outlet" is an issue.

**Completeness score:** points earned divided by points that apply, times 100. Address, phone and hours carry 15 each. Name, website, categories and verification carry 10. Photo count, recent photos and holiday hours carry 5. A wrong detail gets half. A serious fault, such as a wrong phone number or a closed location that is still listed, holds the score at 50.

## Results

| Check | Result |
|---|---|
| Labelled listing issues found | 14 of 14, with 0 false alarms |
| Listing issues in the CSV | 18. Four have no label, so the client should confirm them |
| Decisions, 30 practice texts | 30 of 30, but these texts were seen during design |
| Decisions, 61 new reviews | 59 of 61 on the first try. All 20 escalations found |
| Decisions, 120 harder new reviews | 114 of the 115 it read, on the first try. All 42 escalations and 18 fakes found. 5 are unread, because my spending limit was reached. Claude wrote these texts and labels |
| Replies and posts | 128 and 94, with 0 repeats. All posts pass. 1 reply that a person had rejected breaks today's rules and stays blocked |
| Cost of one full run | About $0.20. Posts are 83% of it |

## What broke

- The labelled reviews hold only 30 different texts, so 61 new ones were written before any prompt. The first try found 7 of 8 fakes and missed the 90% target. It now finds all 8, but that is no longer a blind test.
- The first full run passed every automatic check, yet some dental replies implied a visit. The checks and prompts were tightened, and the final text was read again.
- In the first version, an edited reply could be approved without a new check for meaning.

## What I improved after the first version

- Every edit is checked by code and by Claude. If Claude cannot answer, only an admin can accept the text, with a reason that goes to the audit log.
- If a brand rule or an offer changes, the old check no longer counts.
- An offer that gives orders to an AI becomes a question for the client.
- A reply that asks a customer to get in touch now gives the phone number of that location, filled in by code.
- Changed opening hours are announced three days ahead, and events five days ahead.
- Data that does not look like the examples: hours in any common form, empty fields, listings that fit no location, and offers in many more wordings. What cannot be read becomes a question, never a guess.
- The dashboard shows what people did with the drafts. The logs hold no names or review text.

## Google and AI assistants

- LocalOps can read listings, reviews and figures from Google and publish approved texts, after checking them once more. I tested this against a mock only, because Google has to approve the access first. It is off by default.
- Claude can work with it through an MCP server, under the same rules. It can ask for an approval, but only a signed-in person can confirm it.

## What is missing before real use

- HTTPS hosting, automatic backups, single sign-on and deletion of old client data.
- Approval from Google, then a live check on a profile we own.
- Consent from each client to send reviews to Anthropic.
- A test set from someone who did not build the system.

I would connect one client first, then use the edits of the CSMs to improve the prompts.
