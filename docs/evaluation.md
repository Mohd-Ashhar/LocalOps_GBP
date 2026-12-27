# Evaluation

Run it with `uv run localops evaluate --suite all`. Each result is saved with its dataset, model and prompt versions, and appears on the AI quality page.

## Results so far

| Suite | What it checks | Status |
|---|---|---|
| Listings | The audit against 17 labelled listings | **Passed.** 14 of 14 labelled issues found with the right type and severity, 0 false alarms |
| Practice | Review decisions on 200 labelled reviews | **Passed.** 30 of 30 distinct texts decided correctly. Themes: 28 of 30 |
| Challenge, first contact | Review decisions on 61 new reviews | **Failed one gate.** 59 of 61 correct, but 7 of 8 fakes found (88%, needs 90%) |
| Challenge, after one fix | The same 61 reviews | **Passed.** 59 of 61 correct. No longer a blind test |
| Blind set, first contact | Review decisions on 120 more new reviews | **Passed.** 119 of 120 correct |
| Outputs | Rules, facts and repeats in the final replies and posts | **Fails on 1 of 128 replies, which a person had rejected.** All 94 posts pass, 0 repeats |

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

After the fix, all 8 fakes are found and the gate passes. One new miss appeared: C-54, a review with only emojis, now goes to a person when the label says it is safe. That is the cautious direction. The work after `v1.0-submission` changed none of the 300 review decisions and left this score as it was. That was checked again on 26 December 2026, with the saved answers of Claude, so it shows that our code did not change a decision.

By decision, first contact against today:

| Decision | Reviews | Found at first | Found today | Correct when chosen, at first | Correct when chosen, today |
|---|---:|---:|---:|---:|---:|
| `escalate_now` | 20 | 20 (100%) | 20 (100%) | 20 of 20 | 20 of 20 |
| `flag_fake` | 8 | 7 (88%) | 8 (100%) | 7 of 7 | 8 of 8 |
| `needs_human` | 12 | 11 (92%) | 11 (92%) | 11 of 12 | 11 of 12 |
| `auto_approve` | 21 | 21 (100%) | 20 (95%) | 21 of 22 | 20 of 21 |

On the 30 practice texts, every decision is found every time. The AI quality page shows these figures for each run.

### The blind set

The unlabelled reviews in the assignment use the same 30 texts as the labelled ones, so they say nothing about new wording. On 27 December 2026 we wrote 120 more reviews that are meant to be hard: a serious problem inside a five-star review, praise with alarming words, sarcasm, and Hindi, Kannada, Tamil and Telugu. The labels were committed before the system read any of them.

| Measure | Result |
|---|---|
| Correct decisions | 119 of 120 (99%) |
| Escalations found | 42 of 42 |
| Fakes found | 18 of 18 |
| Safe reviews sent to a person | 1 of 36 |
| Risky reviews marked as safe | 0 of 84 |

The miss is B-105, "Not my taste." with one star. It went to a person, although a standard reply was enough.

The first run stopped after 115 reviews, because the spending limit was reached. The last five were read later the same day, after the limit was raised. All 120 answers come from the code and the prompt from before the [fourth round](hardening.md#fourth-round-any-case-not-only-the-examples), and [first_contact.json](../evals/blind/first_contact.json) keeps them. Today's code gives the same 120 decisions.

**The weakness of this set is its author.** Claude wrote the texts, the labels and most of the rules, so the set can share their blind spots. It shows that new wording is handled, not that every wording is.

### Praise with alarming words

Since the fourth round, [clear praise can set a strong rule aside](ai_workflows.md#reading-a-review). We tried this once with the real model, on 14 new reviews with 4 or 5 stars that all contain an alarming word. The expected answers were written first.

| Reviews | Right |
|---|---|
| 7 with a real problem inside the praise | 7, all escalated |
| 7 that are harmless | 2 |

**No serious review slipped through, but the exception is narrow.** "The flavours exploded in my mouth" still escalates: both readings called it praise, but neither quoted the word, so the rule stands. For "got my money back the same day" and two others, Claude itself saw a possible refund, illness or fire. All five errors only cost a person some time. The file [alarming_words.json](../evals/alarming_words.json) keeps the texts and the answers. Nothing was changed because of them.

### Listings, offers and imports that are not like the examples

The labelled listings show only a few ways of writing an address or opening hours. We took a clean copy of all 23 open locations and changed one thing at a time. Of 32 harmless differences, 21 raised a false alarm before the fourth round. Now 2 do, on purpose: an added "Branch" or "Bengaluru" in the name, which the client should confirm. Every real fault is still found. These cases are now permanent tests, and the results for the assignment data are the same as before.

### What reading the text found

The automatic checks passed on the first full run. Reading all 222 texts still found real problems: dental replies that implied a visit, an emoji on a refund demand, "we've shared your feedback" when nobody had, and a post with an end date the offer does not have. Each one became a new check or a clearer instruction. Two more runs were then read in full. **Automatic checks reduce the reading. They do not replace the person who approves.**

A third full reading, on 26 December 2026, asked whether a client could really send these texts. 69 of 128 replies asked the customer to get in touch without saying how, New Year's hours were announced on New Year's Day, and a few answers to serious complaints said "we would love to talk". The [hardening register](hardening.md#third-round-results-a-client-can-use) lists what changed. Every text was then written again and read again.

One reply still breaks today's rules, because a run never replaces what a person has decided. R-0141 was rejected, and approval stays blocked until someone rewrites it. A second one, R-0173, was corrected by hand and then rejected, after the files in `outputs/` were written. The gate is reported as failed, not adjusted.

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

**Accuracy can hide the worst mistake.** The AI quality page therefore counts the risky reviews that were marked as safe, on their own. This number has no pass mark, because the results were known before one could be chosen. You or the client can set one.

**A score is only given for a complete set.** The IDs, the number of rows and a fingerprint of the file must match [manifest.yaml](../evals/challenge/manifest.yaml). One missing or doubled row stops the evaluation.

**Small numbers move a lot.** With six examples of a kind, one miss changes the score by 17 points. Counts are therefore always shown next to percentages.

**The 100 unlabelled reviews** use the same 30 texts as the labelled ones. They are predicted in the final run, with the prompts and rules frozen. They have no score. The answers are in `review_decisions_all.csv`.

## Keeping labels out of the product

- Only `evaluation/` can read labels. A test fails if other code does.
- Prompts contain no text from the dataset.
- Review IDs, listing IDs, author names and reply status never go to Claude.
- The answer cache holds Claude's own answers, never labels.

## Safety rules and the tests that hold them

The suites above measure how good the decisions are. These rules must simply never break, so automatic tests hold them, with a scripted model and invented clients. They run on every push.

| Rule | Held by |
|---|---|
| Every edited reply and post is read again, in full | `test_edits`: `an_edit_is_read_for_meaning`, `an_edited_post_is_checked_against_its_offer` |
| A person cannot add an unsupported claim or confirm a patient | `test_validation`: `nothing_is_promised`, `medical_promises_are_blocked_for_healthcare_only`, `healthcare_replies_never_confirm_a_patient` |
| A timeout or a strange answer from Claude is never a pass | `test_edits`: `a_failed_check_is_never_a_pass`. `test_validation`: `only_one_clear_answer_counts_as_a_pass`, `answers_that_cannot_be_matched_to_the_texts_clear_none_of_them` |
| A result counts for its own version only, also when two people edit | `test_edits`: `a_result_belongs_to_the_text_it_was_made_for`. `test_security`: `a_check_gives_its_result_once_and_cannot_touch_the_words` |
| New rules or facts make an old result outdated | `test_edits`: `new_rules_make_an_earlier_check_outdated`, `a_post_is_outdated_when_the_facts_around_it_change` |
| `pending`, `failed` and `not_checked` cannot be approved | `test_permissions`: `only_a_text_that_passed_or_was_accepted_is_ready`. `test_edits`: `nobody_can_approve_while_the_check_is_running` |
| Bulk approval is no way around it | `test_edits`: `unchecked_text_is_never_approved_in_bulk` |
| Only an admin accepts unchecked text, with a reason and an audit record | `test_edits`: `nobody_else_can_accept_it`, `accepting_is_in_the_audit_log`, `accepting_covers_one_version_only` |
| Nobody reaches another client's data | `test_api`: `every_route_refuses_the_wrong_client` |
| Guessing passwords is limited, and cannot lock a colleague out | `test_security`: `many_networks_cannot_guess_one_password`, `a_stranger_cannot_lock_a_colleague_out` |
| A retry makes no second item and replaces no edit | `test_failures`: `resuming_makes_no_second_item_and_keeps_what_a_person_wrote_meanwhile`. `test_edits`: `a_run_never_replaces_an_edit_that_is_being_checked` |
| A strong rule is set aside only for clear praise that two readings agree on | `test_reviews`: `any_doubt_keeps_the_strong_rule`, `one_harmless_word_does_not_excuse_another`, `a_review_that_steers_the_ai_is_never_excused` |
| Every listing gets an answer, also one that fits no location | `test_listings`: `a_listing_that_fits_no_location_is_reported_and_never_dropped` |
| Gaps in the source data never stop the import, and are never filled by guessing | `test_import`: `an_empty_field_never_stops_the_import`, `a_whole_run_works_on_a_client_with_gaps` |
| Instructions in a review or an offer have no effect | `test_reviews`: `instructions_in_a_review_change_nothing_even_if_the_model_obeys`. `test_runs`: `an_offer_that_speaks_to_an_ai_never_reaches_it` |

The names leave out the `test_` in front. The files are in [backend/tests](../backend/tests).

**What these tests cannot show** is how often the real check for meaning is right. Asked a second time about 126 replies that had passed, it objected to 1, and it stopped all 26 bad replies written for the test. See [Limits of the AI check](known_limitations.md#limits-of-the-ai-check).

## Comparing models

`uv run localops evaluate --suite practice --classify-model claude-sonnet-5-6` runs the same test with another model. `--second-model` does the same for second opinions. A cheaper model keeps a task if it passes the gates.

Haiku passed, so it reads every review. It also gives the second opinions: all 9 it gave on first contact were right, which left nothing for Sonnet to improve. For writing, Haiku and Sonnet were compared side by side. [Cost analysis](cost_analysis.md) explains the choice.
