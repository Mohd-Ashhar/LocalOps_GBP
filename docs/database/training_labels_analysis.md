# Training labels analysis

**Main finding:** the 200 review labels are consistent, but they cover only 30 distinct texts. A random split would put the same texts on both sides and measure memorisation. The effective sample size is 30, not 200.

## Coverage

| Label view | Labelled | Unlabelled |
|---|---|---|
| `t5_review_labels` | 200 of 300 reviews (66.7%) | 100 reviews |
| `t5_listing_issues` | 16 of 26 listings, plus the missing listing for G1-07 | 10 listings |

The unlabelled reviews are mixed through the same ID and date ranges as the labelled ones, so the split looks random by row, not by time. Coverage by client is 91 of 121 for G1, 50 of 87 for G2 and 59 of 92 for G3.

Of the 10 unlabelled listings, 4 differ from the truth table and 6 do not ([data_quality_report.md](data_quality_report.md), section C).

## Review label distribution

| Decision | Rows | Share | Distinct texts |
|---|---:|---:|---:|
| `auto_approve` | 127 | 63.5% | 15 |
| `needs_human` | 31 | 15.5% | 5 |
| `flag_fake` | 22 | 11.0% | 4 |
| `escalate_now` | 20 | 10.0% | 6 |

There are 18 themes. The largest are `service` (40) and `wait_time` (34). The smallest are `no_text` and `safety_legal`, with 2 each. The full list is in [exports/label_distribution.csv](exports/label_distribution.csv).

## Consistency

- No nulls, duplicate IDs or references to missing reviews.
- Each of the 30 texts always has the same decision, fake flag and theme. There are no conflicting labels.
- `is_fake` is true exactly when the decision is `flag_fake`, so it adds no information.

### Policy questions for Passionfruit

These labels are consistent but show unclear policy boundaries. They are not confirmed errors.

| Case | Label | Question |
|---|---|---|
| 1 star with no text (R-0161) | `auto_approve` | Should a silent 1-star review get an automatic reply? |
| Charged for an X-ray not received (R-0098) | `needs_human` | Why is this less urgent than the next row? |
| Charged twice, wants money back (R-0159) | `escalate_now` | Is the trigger the refund demand, the rating or the lack of response? |
| Warranty refused, will post everywhere (R-0049) | `needs_human` | Does a threat of public pressure count as escalation? |
| Failed implant, extra charge, legal complaint (R-0015) | `escalate_now`, theme `legal` | Only one theme is allowed. Is losing the medical and billing themes acceptable? |

Four themes cross decision boundaries: `service`, `wait_time`, `product_quality` and `billing_refund`. Theme alone cannot determine the decision.

## Why accuracy will mislead

| Method | Accuracy on the 200 labelled rows |
|---|---:|
| Always answer `auto_approve` | 63.5% |
| Use only the star rating | 85.0% |
| Look up the exact text | 100% |

The star-rating rule picks the most common decision for each rating. It reaches 85% **while catching none of the 22 fake reviews**. It sends 13 of them to escalation and auto-approves the 9 five-star spam reviews.

The lookup result would also carry over to the 100 unlabelled reviews, because every one of their texts appears in the labelled set. If the final scoring uses those rows, a lookup would score perfectly and prove nothing.

## Can the data be split into development and holdout sets?

**Reviews: only by distinct text, and only weakly.** With 4 to 6 texts in each minority class, one missed escalation text moves recall by about 17 points. All 30 texts were also read during this discovery, so none of them can serve as a truly blind holdout.

**Listings: no.** There are 17 rows across 13 label values, and 10 of those values appear once. Treat them as acceptance tests for rules, not training data. The vocabulary is also incomplete: no label covers a wrong address or keyword stuffing, yet both appear in unlabelled rows.

`correct_value` is often an instruction ("merge into L-G1-01 and remove") or shorthand ("novadentalcare.com page"). It cannot be scored by exact match.

## Recommended evaluation design

1. **Group by normalised text.** Use leave-one-text-out or grouped cross-validation, never a random row split.
2. **Report by class and by distinct text.** Lead with escalation recall and fake recall, and show the counts behind each percentage.
3. **Build a separate challenge set.** Someone who does not write the prompts should create and label it. Include paraphrases, Hindi-English text, sarcasm, mixed intents and prompt injection. This is the only way to get a blind measure of generalisation.
4. **Treat the 100 unlabelled reviews as a prediction set.** Run them once, at the end.
5. **Score listing checks by location and field,** and count false alarms on the 3 `no_issue` rows.

## Leakage controls

- Do not put labelled examples in a prompt while evaluating copies of the same text. This includes retrieved examples and cached responses.
- Do not add exact-text rules or lookups for known reviews.
- Do not give the model the review ID, listing ID pattern, author or `replied` flag as classification evidence.
- Record the split, prompt version and model version with every result.
- Do not try to access `answer_key`.
