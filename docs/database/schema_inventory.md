# Schema inventory

Two schemas are readable and relevant: `t5_gmb` (source data) and `train_labels` (labels). Full metadata is in [exports/schema_metadata.json](exports/schema_metadata.json).

## Relations

| Relation | Kind | Rows | Columns | Primary key |
|---|---|---:|---:|---|
| `t5_gmb.clients` | table | 3 | 5 | `client_id` |
| `t5_gmb.locations_truth` | table | 25 | 9 | `location_id` |
| `t5_gmb.gbp_listings` | table | 26 | 11 | `listing_id` |
| `t5_gmb.reviews` | table | 300 | 7 | `review_id` |
| `t5_gmb.offers_calendar` | table | 7 | 7 | `offer_id` |
| `train_labels.t5_listing_issues` | view | 17 | 6 | none |
| `train_labels.t5_review_labels` | view | 200 | 4 | none |

Column definitions are in [data_dictionary.md](data_dictionary.md).

## Constraints and indexes

- Each base table has a primary key and its matching unique B-tree index. There are no other indexes.
- There are no foreign keys, unique constraints or check constraints.
- Only primary key columns are `NOT NULL`. Every other column allows nulls.
- There are no triggers, enum types, or table and column comments.

The database therefore does not enforce valid ratings, statuses, date order or relationships. The data currently satisfies them, but the application must validate them itself.

## Extensions

| Extension | State | Relevance |
|---|---|---|
| `plpgsql` | installed | Default |
| `pg_stat_statements`, `pgcrypto`, `uuid-ossp`, `supabase_vault` | installed, in schemas this role cannot use | None for this work |
| `pg_trgm`, `fuzzystrmatch`, `unaccent` | available, not installed | Could support fuzzy name and address matching |
| `vector` | available, not installed | Could support similarity search |
| `pgmq`, `pg_cron` | available, not installed | Could support queues and schedules |

This role cannot install extensions. The application needs its own database for anything it writes, such as drafts, approvals and audit logs.
