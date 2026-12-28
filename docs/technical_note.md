# Technical note: Passionfruit LocalOps

LocalOps audits the listings, triages the reviews and plans the posts. A CSM approves, edits or rejects every result on one page. Nothing is published without a person, and publishing to Google is simulated for the assignment data.

## Where I used the LLM and where I used code

| Part | Code | Claude |
|---|---|---|
| A. Listings | Everything | Nothing |
| B. Reviews | Risk words, final decision from a written policy, trends, checks on replies | Reads the meaning, drafts the reply |
| C. Posts | Dates, locations, buttons, offer terms, checks for facts | Writes the text around the facts |

Claude can raise the risk of a review. It can overrule a strong risk word in one case only: two sure readings both quote the word and call the review praise.

**Completeness score:** points earned divided by points that apply, times 100. A serious fault, such as a wrong phone number, holds it at 50. The [weights](../backend/config/scoring.yaml) are in one file.

## Results

| Check | Result |
|---|---|
| Labelled listing issues | 14 of 14 found, 0 false alarms |
| 61 new reviews, first try | 59 correct, all 20 escalations found |
| 120 harder reviews, written by Claude, first try | 119 correct, all 42 escalations found |
| 128 replies and 94 posts | All pass the checks, 0 repeats |
| One full run | About $0.20 |

## What broke

- **The labels were too easy.** The labelled reviews hold only 30 different texts, so I added 61 new ones. The first try found 7 of 8 fakes, below my 90% target. After a fix it finds all 8, on texts it has now seen.
- **Passing the checks was not enough.** Some dental replies implied that the reviewer had been a patient. I tightened the prompts and the checks, then read the final texts again.
- **Edits were a gap.** An edited reply could be approved without a new check of its meaning.

## What I improved

- Code and Claude check every edit. If Claude cannot answer, only an admin can accept the text, with a reason.
- A changed brand rule or offer makes the old check invalid.
- Unclear data, such as odd opening hours, becomes a question for the client, never a guess.
- Claude can work in LocalOps as an assistant. It can ask for an approval, but a signed-in person has to confirm it.

## What I would do next

1. Get Google's approval, then test on a profile we own. So far the connection has only met a mock.
2. Get each client's consent to send reviews to Anthropic.
3. Add single sign-on, and a test set from someone who did not build the system.
4. Start with one client and use the edits of the CSMs to improve the prompts.

[Evaluation](evaluation.md) has every result, and [Known limitations](known_limitations.md) what is missing.
