# Database design

PostgreSQL 17, changed only through the Alembic migrations in `backend/migrations`. The tables are defined in [models.py](../backend/localops/db/models.py).

The source database is separate. LocalOps opens it with `default_transaction_read_only=on` and runs only the SELECT statements listed in [source.py](../backend/localops/ingest/source.py).

| Area | Tables |
|---|---|
| Access | `users`, `user_clients`, `sessions`, `audit_events` |
| Source copy | `ingest_runs`, `clients`, `locations`, `listings`, `reviews`, `offers` |
| Listings | `listing_matches`, `audit_findings`, `listing_scores` |
| Reviews | `review_analyses`, `analysis_cache`, `location_summaries` |
| Content | `offer_specs`, `planned_posts`, `post_exclusions` |
| Questions for clients | `advisories` |
| Approval | `work_items`, `work_item_versions`, `work_item_events`, `publish_jobs`, `publish_attempts`, `escalation_alerts` |
| Google | `google_sign_ins`, `google_connections`, `google_locations`, `google_metrics`, `google_calls` |
| AI assistants | `access_tokens`, `confirmations`, `tool_calls` |
| Runs and AI | `workflow_runs`, `workflow_steps`, `llm_calls` |
| Evaluation, in its own `eval` schema | `labels`, `eval_runs`, `eval_results` |

```mermaid
erDiagram
  clients ||--o{ locations : has
  clients ||--o{ workflow_runs : has
  locations ||--o{ work_items : about
  workflow_runs ||--o{ workflow_steps : contains
  workflow_runs ||--o{ llm_calls : pays_for
  work_items ||--|{ work_item_versions : keeps
  work_items ||--|{ work_item_events : records
  work_items ||--o{ publish_jobs : published_by
  publish_jobs ||--o{ publish_attempts : records
  work_items ||--o{ confirmations : asked_about
  clients ||--o| google_connections : connected_by
  clients ||--o{ google_locations : has
  google_locations ||--o| listings : shown_as
  google_locations ||--o{ google_metrics : measured_by
```

## Choices worth knowing

- **One approval model.** Listing fixes, replies, posts and hours notices are all `work_items`, so they share one queue, one history and one set of rules.
- **Text lives in versions.** `work_items` holds the status and evidence. `work_item_versions` holds the text, the state of its check (`validation`), the problems found, and what checked it (`checked_with`). Rows are only added. (`work_item_id`, `version_no`) is unique.
- **History cannot be changed.** Triggers refuse every UPDATE and DELETE on `work_item_versions`, `work_item_events`, `audit_events`, `publish_attempts` and `tool_calls`. The one exception is a version in the state `pending`: it receives its result once, and its words stay as they are. `pending` is the default, so a text that nobody checked can never look like one that passed. A migration that has to correct old rows must switch the trigger `keep_history` off by name.
- **One active run per client,** and one worker per run. A unique index guards the first, and `lease_owner` the second.
- **Clients cannot mix.** Work and result rows carry `client_id`. Rows about a location point to it by (`client_id`, `location_id`) together, so the database itself refuses a row that names another client's location.
- **The database checks the basics:** allowed statuses, ratings from 1 to 5, end dates on or after start dates.
- **Ingest can be repeated.** Rows are compared by key and content hash. A second ingest of the same data changes nothing.
- **Gaps in the source are kept as gaps.** An empty field is stored as empty and becomes a finding or a question. A review or offer that cannot be used is named in `ingest_runs.set_aside`, without its text.
- **Results belong to a run.** Screens and exports read the latest finished run for each part, so an audit alone does not hide last week's posts.
- **Google values never replace official ones.** They go into `listings` and `reviews`, the tables for what Google shows. `locations` holds only what the client told us. `clients.data_source` says whether listings come from the import or from Google.
- **A profile belongs to one client.** A unique index lets only one client confirm a Google location.
- **A missing figure has no row** in `google_metrics`, and zero is stored as 0, so the two cannot be mixed up.
- **Labels are kept apart.** Only `evaluation/` may read the `eval` schema, and a test fails if other code mentions it.
- **`analysis_cache`** holds Claude's own earlier answers, keyed by model, prompt version, business type, rating and text. It never holds labels.

## Migrations for Google and AI assistants

| Migration | Adds |
|---|---|
| `0009` | Connections, profiles and requests to Google, and the source of each client |
| `0010` | The publishing queue, its record of every step, and the states of an item while it is published |
| `0011` | Performance figures |
| `0012` | Access tokens, confirmations and the record of assistant calls |
| `0013` | The serious fault that limits a listing score |
| `0014` | Email alerts |
| `0015` | The rows an import set aside, the part of a run that asked a question, and any word for the status of a location |

They only add tables, columns and allowed values. Existing rows keep their content, and existing publish records count as simulated.
