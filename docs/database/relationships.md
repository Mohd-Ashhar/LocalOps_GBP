# Relationships

The database declares no foreign keys. The relationships below were inferred from column names and then checked against every row.

```mermaid
erDiagram
    clients ||--o{ locations_truth : "client_id"
    clients ||--o{ offers_calendar : "client_id"
    locations_truth }o--o{ offers_calendar : "location_ids array"
    locations_truth ||--o{ gbp_listings : "no column, must be matched"
    gbp_listings ||--o{ reviews : "listing_id"
    reviews ||--o| t5_review_labels : "review_id"
    gbp_listings ||--o| t5_listing_issues : "listing_id"
    locations_truth ||--o| t5_listing_issues : "location_id"
```

## Integrity results

| From | To | Broken references |
|---|---|---:|
| `locations_truth.client_id` | `clients` | 0 of 25 |
| `offers_calendar.client_id` | `clients` | 0 of 7 |
| `offers_calendar.location_ids` | `locations_truth` | 0 unknown, 0 from another client |
| `reviews.listing_id` | `gbp_listings` | 0 of 300 |
| `t5_review_labels.review_id` | `reviews` | 0 of 200 |
| `t5_listing_issues.location_id` | `locations_truth` | 0 of 17 |
| `t5_listing_issues.listing_id` | `gbp_listings` | 1 null, expected: it is the `missing_listing` row for G1-07 |

## The missing link: listings to locations

`gbp_listings` has no `location_id` or `client_id`. The IDs do encode the answer (`L-G1-02` belongs to `G1-02`, and a `b` suffix marks a duplicate), but real Google listing IDs would not. **The matcher should not use the ID pattern.** It would score perfectly here and fail in production.

Matching works without it. Four signals were compared after normalisation: name, address, phone and website.

| Signals agreeing with the correct location | Listings |
|---|---:|
| 4 of 4 | 19 |
| 3 of 4 | 7 |
| Fewer than 3 | 0 |

No listing shared a signal with any other location, so all 26 match unambiguously. The normalisation was lower-casing, removing punctuation, expanding "Rd" to "Road", and comparing the last 10 phone digits.

## Cardinality

- 25 locations: G1 has 10, G2 has 8, G3 has 7.
- 26 listings cover 24 locations. G1-01 and G3-01 have two listings each, and G1-07 has none.
- All 26 listings have reviews, between 5 and 19 each. G1-07 cannot have any.
- To find a review's client, go from review to listing to matched location to client. A wrong match would apply the wrong brand voice and escalation contact.
