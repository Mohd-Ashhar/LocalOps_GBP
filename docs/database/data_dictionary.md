# Data dictionary

The database has no column comments, so the meanings below come from names and values. Every column allows nulls except the primary keys. "Nulls" is what the data actually contains.

## `t5_gmb.clients` (3 rows)

| Column | Type | Nulls | Meaning |
|---|---|---:|---|
| `client_id` | text, PK | 0 | `G1`, `G2`, `G3` |
| `client_name` | text | 0 | Brand name |
| `brand_voice` | text | 0 | Tone guidance mixed with hard rules |
| `never_say` | text[] | 0 | 3 banned phrases per client |
| `escalation_contact` | text | 0 | One email address. Treat as personal data |

## `t5_gmb.locations_truth` (25 rows)

| Column | Type | Nulls | Meaning |
|---|---|---:|---|
| `location_id` | text, PK | 0 | For example `G1-01` |
| `client_id` | text | 0 | Refers to `clients` |
| `name` | text | 0 | Official name, "Brand – Area" with an en dash |
| `address` | text | 0 | Single line: number, street, area, city and PIN code |
| `phone` | text | 0 | `+91 80 NNNN NNNN` |
| `hours` | jsonb | 0 | Keys `mon` to `sun`; value `HH:MM-HH:MM` or `closed` |
| `categories` | text[] | 0 | Business categories. The first may be the primary one (unconfirmed) |
| `website` | text | 0 | Location page |
| `status` | text | 0 | `open` (23) or `closed` (2) |

## `t5_gmb.gbp_listings` (26 rows)

| Column | Type | Nulls | Meaning |
|---|---|---:|---|
| `listing_id` | text, PK | 0 | Do not use its pattern to find the location |
| `name`, `address`, `phone`, `website` | text | 0 | As shown on Google |
| `hours` | jsonb | 0 | Same format as the truth table |
| `holiday_hours` | jsonb | 18 | Date to `HH:MM-HH:MM` or `closed`. Only 2027-01-01 appears |
| `categories` | text[] | 0 | As shown on Google |
| `photo_count` | integer | 0 | 2 to 30 |
| `last_photo_date` | date | 0 | 2025-08-14 to 2026-11-21 |
| `verified` | boolean | 0 | 24 true, 2 false |

There is no status column, so a listing cannot show that it is closed. The two listings labelled `stale_photos` have 4 and 6 photos, last added 228 and 186 days before 2026-12-24. Every listing without an old-photo problem had a photo added within the last 51 days. The exact threshold is unknown.

## `t5_gmb.reviews` (300 rows)

| Column | Type | Nulls | Meaning |
|---|---|---:|---|
| `review_id` | text, PK | 0 | `R-0001` to `R-0300`, not in date order |
| `listing_id` | text | 0 | Refers to `gbp_listings` |
| `rating` | integer | 0 | 1 to 5 |
| `text` | text | 0 | 0 to 109 characters; 4 are empty |
| `author` | text | 0 | Reviewer name. Personal data |
| `posted_at` | timestamptz | 0 | Returned in UTC; locations are in India |
| `replied` | boolean | 0 | Whether a reply exists. The reply itself is not stored |

## `t5_gmb.offers_calendar` (7 rows)

| Column | Type | Nulls | Meaning |
|---|---|---:|---|
| `offer_id` | text, PK | 0 | For example `O-G1-01` |
| `client_id` | text | 0 | Refers to `clients` |
| `location_ids` | text[] | 0 | Refers to `locations_truth`; not enforced |
| `title` | text | 0 | Offer or notice title |
| `details` | text | 0 | Terms, discounts and day limits as free text |
| `start_date`, `end_date` | date | 0 | Assumed inclusive; no time zone given |

## `train_labels.t5_listing_issues` (17 rows)

| Column | Type | Nulls | Meaning |
|---|---|---:|---|
| `listing_id` | text | 1 | Null when no listing exists |
| `location_id` | text | 0 | Refers to `locations_truth` |
| `issue_type` | text | 0 | 12 issue types plus `no_issue` |
| `field` | text | 0 | Affected field, or `listing` for the whole record |
| `correct_value` | text | 0 | A value, a description or an instruction |
| `severity` | text | 0 | `high` (6), `medium` (6), `low` (2), `none` (3) |

## `train_labels.t5_review_labels` (200 rows)

| Column | Type | Nulls | Meaning |
|---|---|---:|---|
| `review_id` | text | 0 | Refers to `reviews`; unique |
| `decision` | text | 0 | `auto_approve`, `needs_human`, `escalate_now` or `flag_fake` |
| `is_fake` | boolean | 0 | True exactly when the decision is `flag_fake` |
| `theme` | text | 0 | One of 18 themes |
