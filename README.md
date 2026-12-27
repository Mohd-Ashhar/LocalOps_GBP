# Passionfruit LocalOps

LocalOps looks after Google Business Profiles for clients with many locations. It audits listings, triages reviews and drafts replies, and plans four weeks of posts. A person approves everything.

It can also read from Google Business Profile and publish there, and AI assistants such as Claude can work with it through MCP. **The Google connection was tested against a mock only,** because Google has to approve access first. It is off by default, and publishing is then simulated.

The rule behind the design: **code compares, counts, scores and handles dates. Claude reads reviews and writes text. A person decides.**

## Run it

You need Docker, [uv](https://docs.astral.sh/uv/) and, for reviews and posts, a Claude API key. The listing audit runs without a key.

```bash
cp .env.example .env                 # add SOURCE_DATABASE_URL, ANTHROPIC_API_KEY and three demo passwords
docker compose up -d --build         # database, API, worker and web app
uv run localops ingest --with-labels # copies the read-only source data (run it on your machine, not in Docker)
uv run localops seed-users           # admin@, csm@ and viewer@localops.example
```

Open http://localhost:3000 and sign in with one of the demo users.

## Produce the deliverables

```bash
uv run localops run --client all --as-of 2026-12-24   # prints the estimated AI cost at the end
uv run localops export --out outputs
uv run localops evaluate --suite all
```

A full run costs about $0.20. No call is made once total spending reaches `total_budget_usd` in [models.yaml](backend/config/models.yaml), which is $1.50 for testing, so raise it before regular use.

`--as-of` is the date to treat as today. It is always explicit, so the same data gives the same audit on any day.

| File | Part | Contents |
|---|---|---|
| `listing_audit.csv` | A | One row per listing issue |
| `listing_scores.csv` | A | Completeness score and points per listing, and the serious fault that limits it |
| `review_replies.csv` | B | Decision, draft reply and reason for every unreplied review |
| `weekly_summary.csv` | B | Rating trend and top three themes per location |
| `post_plan.csv` | C | Four weeks of posts |
| `accepted_differences.csv`, `audit_advisories.csv`, `post_exclusions.csv`, `review_decisions_all.csv` | | What we accepted, asked, left out and decided, with reasons |

Part D is the web app, shown in [this two-minute video](docs/demo.mp4). The video still shows the design from before December 2026. The steps are the same. To record it again, run `sh scripts/record_demo.sh`. [Architecture](docs/architecture.md#after-approval) explains what happens after approval.

To run one part only, add `--parts listings`, `reviews` or `content`.

## Google and AI assistants

```bash
(cd frontend && npm ci && npm run build)
sh scripts/demo_google.sh   # a mock Google, an invented client and a database of its own
```

[This video](docs/demo_google.mp4) shows the whole path: connect, audit, draft, approve and publish, first by a person and then with an assistant that has to ask. The demo costs about 1.5 cents of AI.

- [Google Business Profile](docs/google_business_profile.md) explains how to connect the real one.
- [AI assistants](docs/mcp.md) explains how to connect Claude Code or Claude Desktop.

## Test it

```bash
sh scripts/check.sh                                          # lint and backend tests, about 50 seconds
cd frontend && npm ci && npx playwright install chromium     # once
npm run build && npm run test:e2e                            # browser tests, about a minute
```

Tests use invented clients and a scripted model. They never touch the source database, your data or the Claude API.

## Find your way around

```
backend/localops/
  listings/    matching, comparison, audit, score        (code only)
  reviews/     risk rules, reading, policy, replies, weekly summary
  content/     offers, schedule, facts, post copy
  validation/  brand, privacy and claims checks
  llm/         the one place that calls Claude, and the prompts
  approvals/   the queue, the allowed actions, the request for Google
  google/      sign-in, reading, publishing, figures      (client.py is the one place that calls Google)
  mcp/         tools, resources and prompts for AI assistants
  workflows/   runs and their steps
  evaluation/  the only code that may read labels
  api/  db/  ingest/  cli.py
backend/mock_google/  the test server that stands in for Google
backend/config/   every threshold and rule, in YAML
frontend/         the web app (Next.js)
evals/challenge/  the challenge reviews and labelling guide
evals/blind/      120 harder reviews, written later
evals/alarming_words.json  14 reviews that try the one exception to a strong rule
```

| Document | Read it for |
|---|---|
| [Technical note](docs/technical_note.md) | The one-page summary |
| [Feature status](docs/feature_status.md) | What is tested, simulated or not built |
| [Architecture](docs/architecture.md) | How the parts fit |
| [Google Business Profile](docs/google_business_profile.md) | Connecting, reading, publishing, and Google's limits |
| [AI assistants](docs/mcp.md) | Connecting Claude, the tools, and what they may do |
| [Database design](docs/database_design.md) | Tables and constraints |
| [AI workflows](docs/ai_workflows.md) | What Claude does, and how it is checked |
| [Evaluation](docs/evaluation.md) | How quality is measured, and the results |
| [Cost analysis](docs/cost_analysis.md) | What a run costs, and why |
| [Security](docs/security.md) | Access, personal data and untrusted text |
| [Data retention](docs/data_retention.md) | What is kept, for how long, and how to remove it |
| [Deployment](docs/deployment.md) | Running it elsewhere, reading the logs, and fixing common problems |
| [Known limitations](docs/known_limitations.md) | What blocks real use, and what it does not do yet |
| [Hardening register](docs/hardening.md) | What four audits found, and what was done |
| [Source data discovery](docs/database/discovery_report.md) | What the source data contains |
