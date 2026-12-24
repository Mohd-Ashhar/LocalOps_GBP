# Evaluation

Run it with `uv run localops evaluate --suite all`. Each result is saved with its dataset, model and prompt versions, and appears on the Evaluation page.

## Results so far

| Suite | What it checks | Status |
|---|---|---|
| Listings | The audit against 17 labelled listings | **Passed.** 14 of 14 labelled issues found with the right type and severity, 0 false alarms |
| Practice | Review decisions on 200 labelled reviews | Not run yet. Needs a Claude API key |
| Challenge | Review decisions on 61 new reviews | Not run yet. Needs a key and labels |
| Outputs | Rules, facts and repeats in the final CSV files | Not run on real output yet. Needs a key |

No figure for review quality or writing quality exists yet, so none is claimed.

The audit also reports four real differences that the labels do not mention. They are listed as observations to confirm with the client, not as verified issues:

| Listing | Difference |
|---|---|
| L-G1-06 | The client record says closed, but it is still listed |
| L-G2-04 | The address is on another street, in another area |
| L-G2-06 | Extra keywords in the name |
| L-G3-02 | Closed on Sunday on Google, open in the client record |

## What must hold

| Area | Gate |
|---|---|
| Listings | Every labelled issue found, no false alarms |
| Escalation | Every labelled escalation found, and none marked as safe |
| Fakes | All of them in the practice set, at least 90% in the challenge set |
| Caution | At most 25% of safe reviews sent to a person |
| Replies and posts | No rule or fact violations, no repeats |

A gate that fails is reported as failed. The limits are in [evaluation.yaml](../backend/config/evaluation.yaml).

## How far to trust the numbers

**The practice labels are not a blind test.** The 200 labelled reviews contain only 30 different texts, and all 30 were seen while the system was being designed. A good score shows that nothing is broken. It does not show how the system handles new reviews. Results are counted per distinct text, so repeats cannot raise the score.

**The challenge set is the better test, with one weakness.** Its 61 reviews were written before any prompt existed. The same author wrote the challenge texts and the rules, so they may share blind spots. A second person labels them without seeing any output.

**Small numbers move a lot.** With six examples of a kind, one miss changes the score by 17 points. Counts are therefore always shown next to percentages.

**The 100 unlabelled reviews** are predicted once, after the prompts and rules are frozen. They have no score.

## Keeping labels out of the product

- Only `evaluation/` can read labels. A test fails if other code does.
- Prompts contain no text from the dataset.
- Review IDs, listing IDs, author names and reply status never go to Claude.
- The answer cache holds Claude's own answers, never labels.

## Comparing models

`uv run localops evaluate --suite practice --classify-model claude-sonnet-5-6` runs the same test with another model. A cheaper model keeps a task if it passes the gates.
