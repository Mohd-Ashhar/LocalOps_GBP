# Database discovery report

Date: 2026-12-24. This report summarises the evidence for planning the Google Business Profile operations platform. The linked files hold the detail.

## Conclusions

1. **The data is small and clean.** Its problems look planted, so they define the work the platform must do.
2. **Reviews repeat heavily.** 300 reviews contain 30 distinct texts, and a random evaluation split would be meaningless.
3. **Listing checks should be rules, not AI.** Every labelled listing problem can be found by comparing fields or applying a simple threshold.
4. **Four listings differ from the truth table but have no label.** They need a human decision.
5. **The offer calendar cannot be published as it stands.** Five of 7 offers include a closed location, and another runs on a day when its clinics are closed.

## 1. Database structure

There are five tables in `t5_gmb` and two label views in `train_labels`. Each table has a primary key. There are no foreign keys, check constraints or secondary indexes. All relationships hold when checked against the data.

Listings have no column linking them to a location. They can still be matched: every listing agrees with its correct location on at least 3 of 4 signals (name, address, phone, website) and with no other location on any.

See [schema_inventory.md](schema_inventory.md), [relationships.md](relationships.md) and [data_dictionary.md](data_dictionary.md).

## 2. Table counts

| Relation | Rows |
|---|---:|
| `clients` | 3 |
| `locations_truth` | 25 |
| `gbp_listings` | 26 |
| `reviews` | 300 |
| `offers_calendar` | 7 |
| `t5_listing_issues` | 17 |
| `t5_review_labels` | 200 |

## 3. Data quality

- Only `holiday_hours` (18 of 26) and one label's `listing_id` contain nulls. Four reviews have empty text.
- There are no duplicate rows, broken references or invalid values.
- 25 locations have 26 listings: two duplicates and one location with none.
- Unlabelled differences: L-G1-06 (closed but listed), L-G2-04 (different address), L-G2-06 (keywords in the name) and L-G3-02 (Sunday hours).

See [data_quality_report.md](data_quality_report.md).

## 4. Label distribution

| Decision | Rows | Share | Distinct texts |
|---|---:|---:|---:|
| `auto_approve` | 127 | 63.5% | 15 |
| `needs_human` | 31 | 15.5% | 5 |
| `flag_fake` | 22 | 11.0% | 4 |
| `escalate_now` | 20 | 10.0% | 6 |

Labels are consistent. A rule using only the star rating scores 85% yet catches no fake reviews, so accuracy should not be the headline measure.

The 17 listing labels cover 12 issue types plus `no_issue`, mostly one example each. See [training_labels_analysis.md](training_labels_analysis.md).

## 5. Important edge cases

- **Reviews with several serious intents,** such as glass in food plus a lawyer, but room for only one theme.
- **Five-star spam and sarcastic praise,** where the rating or the wording misleads.
- **Differences that look alike but are not.** "Rd" for "Road" is fine; a missing "Outlet" is an error.
- **Closed locations still receiving reviews,** so the closed status needs confirming.
- **A walk-in event on a closed day:** O-G2-02 on Sunday 10 January.

See [edge_cases.md](edge_cases.md).

## 6. Implementation challenges

| Challenge | Consequence |
|---|---|
| Only 30 distinct review texts | Results on this data cannot prove the system generalises |
| Unclear line between `needs_human` and `escalate_now` | Needs a written policy from Passionfruit |
| Rules stored as free text | Brand voice, offer terms and day limits must be turned into checkable rules |
| Dental client | Public replies must not confirm that someone is a patient or discuss treatment |
| Untrusted review text | Reviews can contain links, phone numbers or instructions aimed at the model |
| Missing data | No reply text, closing dates, G2 or G3 holiday hours, offer links or images |
| Read-only access | Drafts, approvals and audit logs need a separate database |
| IPv6-only database host | Many hosting platforms will need the session pooler |

## 7. Recommendations for the AI architecture

**Use rules where the answer can be calculated.** This covers listing matching, field comparison, duplicate detection, offer eligibility and date checks. Show the evidence behind each finding, and add an "uncertain" outcome for cases like L-G2-04.

**Use a language model where judgement is needed.** This covers classifying reviews, drafting replies and drafting offer posts. Ask for structured output with several intents, a decision, evidence and a confidence level. Then map it to the single-theme label for scoring.

**Put safety checks around the model.**
- Before: a high-recall rule layer that sends safety, medical, legal and refund signals to a human, whatever the model says.
- After: checks for banned phrases and their variants, emoji limits, medical promises, repeated links or phone numbers, and offer facts that do not match the source.

**Require human approval for anything public or hard to reverse.** This includes merging duplicates, marking a location closed, changing an address and replying to escalated reviews. Start with all replies going to approval. Allow automatic replies only after the challenge set supports it.

**Filter offers before drafting.** Remove closed and unlisted locations, compare dates with opening hours, and send O-G1-02 to the holiday-hours workflow instead of the promotions one.

**Build evaluation first.** Group by distinct text, report escalation and fake recall, and write an independent challenge set.

## Questions for Passionfruit

1. What separates `needs_human` from `escalate_now`, especially for billing and warranty complaints?
2. Will scoring use the 100 unlabelled reviews, or new texts?
3. Should 1-star reviews with no text get an automatic reply?
4. Are G1-06 and G3-04 permanently closed, and since when?
5. Do the two clinics open on Sunday 10 January for the check-up camp?
6. What are the holiday hours for G2 and G3?
7. Which AI providers may process review text?
8. What is the session pooler hostname, for deployment?

## Limits of this analysis

- Labels for the 100 unlabelled reviews were inferred from identical text, not confirmed.
- The four unlabelled listing differences are observations, not confirmed errors.
- The repetition and even author counts suggest synthetic data. Real reviews will vary far more.
