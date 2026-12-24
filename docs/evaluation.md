# Evaluation

Run it with `uv run localops evaluate --suite all`. Each result is saved with its dataset, model and prompt versions, and appears on the Evaluation page.

## Results so far

| Suite | What it checks | Status |
|---|---|---|
| Listings | The audit against 17 labelled listings | **Passed.** 14 of 14 labelled issues found with the right type and severity, 0 false alarms |
| Practice | Review decisions on 200 labelled reviews | **Passed.** 30 of 30 distinct texts decided correctly. Themes: 28 of 30 |
| Challenge, first contact | Review decisions on 61 new reviews | **Failed one gate.** 59 of 61 correct, but 7 of 8 fakes found (88%, needs 90%) |
| Challenge, after one fix | The same 61 reviews | **Passed.** 59 of 61 correct. No longer a blind test |
| Outputs | Rules, facts and repeats in the final replies and posts | **Passed.** 0 violations, 0 repeats |

### The first contact with the challenge set

This is the fairest measure of how the system handles new reviews. The labels were committed before the system read any of the texts.

| Measure | Result |
|---|---|
| Correct decisions | 59 of 61 (97%) |
| Escalations found | 20 of 20 |
| Escalations marked as safe | 0 |
| Fakes found | 7 of 8 |
| Safe reviews sent to a person | 0 of 21 |
| Risky reviews marked as safe | 1 of 40 |
| Average F1, each decision counting the same | 96% |

The last two were counted later, from the saved predictions. The file [first_contact.json](../evals/challenge/first_contact.json) keeps every prediction with the labels, models and prompt versions of that day, so the score can be worked out again without our database.

The two misses:

- **C-12,** a plug for a competitor. The reader was never told which business was being reviewed, so it could not know that the praised one was a rival. It now gets the business name and type. The definition of a competitor plug was tightened as well, after a separate probe of 13 invented cases showed a false alarm.
- **C-14,** a borderline complaint. The label says a person should check it, and the system called it safe. It was left alone, because tuning a rule to one example would only fit the test.

After the fix, all 8 fakes are found and the gate passes. One new miss appeared: C-54, a review with only emojis, now goes to a person when the label says it is safe. That is the cautious direction. The hardening work after `v1.0-submission` changed none of the 300 review decisions and left this score as it was.

### What reading the text found

The automatic checks passed on the first full run. Reading all 222 texts still found real problems: dental replies that implied a visit, an emoji on a refund demand, "we've shared your feedback" when nobody had, and a post with an end date the offer does not have. Each one became a new check or a clearer instruction. Two more runs were then read in full. **Automatic checks reduce the reading. They do not replace the person who approves.**

In the final run, 1 of 128 replies (R-0103) carries a warning from the meaning check and cannot be approved until someone edits it.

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

**The challenge set is the better test, with one weakness.** Its 61 reviews were written before any prompt existed. The same author wrote the challenge texts and the rules, so they may share blind spots. The project owner supplied the labels, with help from GPT, before the system had produced any output for them. They are therefore not a purely human judgement, and the score partly shows how far two AI models agree.

**Every run is marked.** The first run on the challenge set is "first contact", and there can only ever be one. All later runs, and every practice run, are "regression": they show whether a change broke something. If a label turns out to be wrong, the corrected score goes beside the first one, never over it.

**Accuracy can hide the worst mistake.** The Evaluation page therefore counts the risky reviews that were marked as safe, on their own. This number has no pass mark, because the results were known before one could be chosen. You or the client can set one.

**A score is only given for a complete set.** The IDs, the number of rows and a fingerprint of the file must match [manifest.yaml](../evals/challenge/manifest.yaml). One missing or doubled row stops the evaluation.

**Small numbers move a lot.** With six examples of a kind, one miss changes the score by 17 points. Counts are therefore always shown next to percentages.

**The 100 unlabelled reviews** are predicted in the final run, with the prompts and rules frozen. They have no score. The answers are in `review_decisions_all.csv`.

## Keeping labels out of the product

- Only `evaluation/` can read labels. A test fails if other code does.
- Prompts contain no text from the dataset.
- Review IDs, listing IDs, author names and reply status never go to Claude.
- The answer cache holds Claude's own answers, never labels.

## Comparing models

`uv run localops evaluate --suite practice --classify-model claude-sonnet-5-6` runs the same test with another model. `--second-model` does the same for second opinions. A cheaper model keeps a task if it passes the gates.

Haiku passed, so it reads every review. It also gives the second opinions: all 9 it gave on first contact were right, which left nothing for Sonnet to improve. For writing, Haiku and Sonnet were compared side by side. [Cost analysis](cost_analysis.md) explains the choice.
