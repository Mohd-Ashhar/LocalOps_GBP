# Data quality report

All figures are exact counts over every row, taken on 2026-12-24. Per-column results are in [exports/column_profile.csv](exports/column_profile.csv).

The source data is structurally clean. The differences between listings and truth look planted for the assignment, and they are the work the platform has to do. The real data risk is that the reviews are highly repetitive.

## Completeness, duplicates and formats

- **Nulls:** only two columns contain any. `gbp_listings.holiday_hours` is null in 18 of 26 rows (69.2%), and `t5_listing_issues.listing_id` is null in 1 of 17.
- **Blank text:** 4 reviews have an empty string, not a null.
- **Duplicate rows:** none in any table, ignoring the primary key.
- **Broken references:** none ([relationships.md](relationships.md)).
- **Hours:** all 51 records have seven days, each `HH:MM-HH:MM` or `closed`. No split shifts or past-midnight hours exist here, though Google supports them.
- **Phones:** all use `+91 80 NNNN NNNN` except L-G2-05, which uses `080-NNNN-NNNN`.
- **Invalid values:** none found. Ratings are 1 to 5, and every offer ends on or after its start date.

## A. Clients

There are 3 clients, and every field is filled: G1 Harbor Coffee, G2 Nova Dental Care and G3 Atlas Luggage.

- **Brand voice** is free text that mixes tone with hard rules. G1 allows one emoji at most. G2 allows none and bans medical promises in public replies. G3 mentions its 2-year warranty only when relevant.
- **Never-say rules** are 3 phrases per client. Exact matching would miss variants: "painless guaranteed" does not catch "guaranteed painless".
- **Escalation contact** is one email address per client. There is no backup contact, severity routing or response-time target.
- **Not present:** time zone, reply language, approval rules and reply sign-off.

## B. Locations (truth)

- 25 locations: 23 open, 2 closed (G1-06 and G3-04). No closing date is recorded.
- Names, addresses, phones and websites are all unique. Each client uses one set of hours and one set of categories.
- G3-05 is an "Atlas Luggage Outlet". Its name differs from the other stores on purpose.
- There is no holiday-hours column. The only source for holiday hours is the offer row O-G1-02.

## C. Listings compared with truth

| Observation | Listings | Label |
|---|---|---|
| No listing exists | G1-07 | `missing_listing` |
| Duplicate listing | L-G1-01b, L-G3-01b | `duplicate_listing` |
| Wrong phone | L-G1-02 | `phone_mismatch` |
| Weekday closing time one hour early | L-G1-03 | `hours_mismatch` |
| Wrong category | L-G1-08 | `category_mismatch` |
| Holiday hours missing | L-G1-09 | `missing_holiday_hours` |
| Holiday hours wrong | L-G1-10 | `holiday_hours_mismatch` |
| Website on a different domain | L-G2-01 | `website_mismatch` |
| Not verified | L-G2-02 | `unverified` |
| Few, old photos | L-G2-03, L-G3-03 | `stale_photos` |
| Closed but still listed | L-G3-04 | `closed_still_listed` |
| "Outlet" missing from name | L-G3-05 | `name_mismatch` |
| Formatting difference only | L-G1-04, L-G1-05, L-G2-05 | `no_issue` |
| **Closed but still listed** | **L-G1-06** | **none** |
| **Different street, area and PIN code** | **L-G2-04** | **none** |
| **Search keywords added to the name** | **L-G2-06** | **none** |
| **Sunday shown as closed, truth says open** | **L-G3-02** | **none** |
| No difference found | L-G1-01, L-G2-07, L-G2-08, L-G3-01, L-G3-06, L-G3-07 | none |

The four bold rows are differences without a label. They are probably held back for scoring, but that is an inference. Treat them as predictions to review, not confirmed errors.

G2 and G3 have no holiday hours on any listing, and nothing in the data says what theirs should be. L-G2-05 is labelled `no_issue` despite this, so a null alone should not be flagged. It is a reasonable question to ask the client.

## D. Reviews

Reviews run from 2026-09-25 to 2026-12-23.

| Rating | 1 | 2 | 3 | 4 | 5 |
|---|---:|---:|---:|---:|---:|
| Reviews | 60 | 35 | 36 | 41 | 128 |
| Share | 20.0% | 11.7% | 12.0% | 13.7% | 42.7% |

**Repetition.** The 300 reviews contain only 30 distinct texts. The most common appears 40 times. There are 20 distinct authors with exactly 15 reviews each, so author frequency says nothing useful about spam here.

**Content by type.** The database has no sentiment field. These counts extend each labelled text's label to its unlabelled copies, so they are inferred for 100 of the 300 rows.

| Type | Reviews | Labelled |
|---|---:|---:|
| Spam, competitor plugs and non-customers | 35 | 22 |
| Safety or health (food poisoning, glass in food) | 7 | 7 |
| Medical consent (child's tooth pulled) | 6 | 3 |
| Legal or consumer-court threat, excluding the glass complaint | 12 | 7 |
| Billing disputes and refund demands | 13 | 9 |
| Refused warranty claim | 10 | 6 |
| No text, 1 star | 4 | 2 |
| Hindi-English mix | 8 | 3 |

**Reply status.** 172 reviews are marked as replied, but the reply text is not stored. By inferred label, 18 of the 29 escalation-level reviews have no reply. 19 of the 35 fake reviews do have one.

## E. Offers

There are 7 offers with no missing fields. All start after 2026-12-24, so **there are no expired or active offers** to test expiry logic with.

| Offer | Dates | Locations | Points to handle |
|---|---|---|---|
| O-G1-01 Winter menu | 28 Dec to 18 Jan | All 10 G1 | Includes closed G1-06 and unlisted G1-07 |
| O-G1-02 New Year's Day hours | 1 Jan | All 10 G1 | An hours notice, not a promotion; same two locations |
| O-G1-03 Buy 1 get 1 cold brew | 5 to 12 Jan | 3 of 10 G1 | Includes closed G1-06; "weekdays only" appears only in the text, and the range spans a weekend |
| O-G2-01 Teeth whitening, 20% off | 1 to 31 Jan | All 8 G2 | Healthcare claims need careful wording |
| O-G2-02 Free check-up camp | 9 to 10 Jan | 2 of 8 G2 | **10 Jan is a Sunday, and both clinics are closed on Sundays** |
| O-G3-01 Year-end sale | 26 Dec to 5 Jan | All 7 G3 | Includes closed G3-04; "up to 40% off selected" must keep its qualifiers |
| O-G3-02 New cabin trolleys | 10 to 20 Jan | All 7 G3 | Includes closed G3-04; mentions the 2-year warranty |

Three pairs overlap at shared locations: O-G1-01 with O-G1-02, O-G1-01 with O-G1-03, and O-G2-01 with O-G2-02. None contradict each other.

Discounts, day limits and terms exist only in free text. There are no columns for coupon code, link, image or terms. See [exports/offer_checks.csv](exports/offer_checks.csv).

## F. Labels

See [training_labels_analysis.md](training_labels_analysis.md).
