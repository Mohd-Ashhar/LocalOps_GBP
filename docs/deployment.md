# Deployment

## On one machine

```bash
docker compose up -d --build
```

| Service | Job | Reachable at |
|---|---|---|
| `db` | PostgreSQL 17 | 127.0.0.1:55432 |
| `migrate` | Updates the tables, then stops | |
| `api` | FastAPI | Only from the web app |
| `worker` | Does the runs started in the web app | |
| `web` | Next.js | http://localhost:3000 |

Ingest runs on your own machine with `uv run localops ingest`, because the source database only has an IPv6 address and Docker usually has no IPv6. With an IPv4 address for the source, such as a connection pooler, it can run anywhere.

After you add or change `ANTHROPIC_API_KEY`, run `docker compose up -d` again so the containers receive it.

## Somewhere else

The two images need a PostgreSQL 17 database and these settings:

| Setting | For |
|---|---|
| `DATABASE_URL` | API and worker |
| `ANTHROPIC_API_KEY` | Worker, and the API so it knows whether AI is available |
| `ALLOWED_ORIGINS` | API. The web address as a JSON list, such as `["https://localops.example.com"]` |
| `COOKIE_SECURE=true` | API, once it is served over HTTPS |
| `API_URL` | Web app. Where the API is. Read when it starts, so one image works everywhere |
| `FORWARDED_ALLOW_IPS` | API. The addresses of the web app and of the proxy in front of it, separated by commas. The API then sees the real network of each visitor, which the sign-in limits need. The proxy has to add the visitor's address to `X-Forwarded-For`. Never use `*`, because a visitor could then choose an address |
| `SESSION_HOURS`, `SESSION_IDLE_MINUTES` | API. How long a session lasts, 12 hours, and how long it may be left alone, 120 minutes |
| `API_DOCS=true` | API. Shows a description of the API at `/api/v1/docs`. Off unless you set it |

Run `alembic upgrade head` before starting a new version. Keep the API private and expose only the web app. Read [Security](security.md#before-real-use) first.

One worker is enough for this volume. More can run side by side, because each run is claimed by one worker.

## Without Docker for the app

```bash
docker compose up -d db
uv run alembic upgrade head
uv run uvicorn localops.api.app:app --port 8000
uv run localops worker
cd frontend && npm ci && npm run dev
```

Start the last three in separate terminals. If the Docker web app is already running, stop it first, because both use port 3000.

## When something goes wrong

| You see | Do this |
|---|---|
| "ANTHROPIC_API_KEY is empty" | Add the key to `.env`, or use `--parts listings` |
| Ingest cannot connect | Check that your network has IPv6, or ask for a pooler address |
| A run is "Partial" | Open it in Operations to see which steps failed, then press Resume |
| "A run is already in progress" | Wait for it, or cancel it in Operations. If a worker died, the next one to start takes over within two minutes |
| The run reached its budget | Raise `run_budget_usd` in `models.yaml`, or pass `--budget`, then resume. If the whole system reached its total, raise `total_budget_usd` instead |
| A browser test says the browser is missing | `npx playwright install chromium` |

Back up with `docker compose exec db pg_dump -U localops localops > backup.sql`. Everything except human decisions can be rebuilt from the source and a new run, so the decisions are what the backup protects.

To reset the demo passwords, change them in `.env` and run `uv run localops seed-users`. It also signs those people out everywhere.

## Changing it safely

1. Change a rule in `backend/config`, a prompt in `llm/prompts`, or code.
2. Run `sh scripts/check.sh`.
3. If you changed a prompt, a model or a review rule, run `localops evaluate --suite practice` and `--suite challenge`.
4. If you changed an API route, run `sh scripts/types.sh`. A test fails if you forget.
5. GitHub runs the same checks, the type check, the build and the browser tests on every push. They need no secrets. See [checks.yml](../.github/workflows/checks.yml).
