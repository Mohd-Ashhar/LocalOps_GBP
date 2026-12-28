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
| `worker` | Does the runs, publishes to Google, reads from Google once a day, deletes old Google content, and sends email alerts | |
| `mcp` | For AI assistants on this machine | http://127.0.0.1:8100/mcp |
| `web` | Next.js | http://localhost:3000 |

Ingest runs on your own machine with `uv run localops ingest`, because the source database only has an IPv6 address and Docker usually has no IPv6. With an IPv4 address for the source, such as a connection pooler, it can run anywhere. It names every review and offer it had to set aside, and every client without an entry in `brands.yaml`. **For a new clinic, add an entry with `healthcare: true` before the first run.** Without it, the stricter rules for patients do not apply.

**Before an update, back up the database** with the command [below](#when-something-goes-wrong). `migrate` then updates the tables.

After you add or change `ANTHROPIC_API_KEY`, `RESEND_API_KEY`, or an `ALERT_` or `GOOGLE_` setting, run `docker compose up -d` again so the containers receive it.

## On a server, with HTTPS

[deploy/server.yml](../deploy/server.yml) adds Caddy, which gets a certificate by itself. It keeps the database and the API private. [AI assistants](mcp.md#when-localops-runs-on-a-server) connect at `/mcp` and need an access token for every call. The server needs Docker, open ports 80 and 443, and a name that points to it.

1. Put `SITE_ADDRESS`, `DB_PASSWORD` (a long random one, letters and digits only) and `ANTHROPIC_API_KEY` in `.env` on the server. Leave `SOURCE_DATABASE_URL` out, because only `localops ingest` needs it. Without `ALERT_TO`, no emails are sent.
2. Start it:

   ```bash
   docker compose -f docker-compose.yml -f deploy/server.yml up -d --build
   ```

3. To bring your data along, stop `api`, `worker` and `web`, restore a [backup](#when-something-goes-wrong) and start them again.
4. Set new demo passwords. The data you copied still has the old ones.

`DB_PASSWORD` only counts when the database is first created. Changing it later needs `ALTER USER` as well.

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
| `GOOGLE_MODE` | API, worker and MCP server. `off`, `mock` or `live` |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_TOKEN_KEY`, `GOOGLE_REDIRECT_URL` | API and worker only. See [Google Business Profile](google_business_profile.md#set-it-up-for-real) |
| `ALERT_TO` | API, worker and MCP server. Who gets [email alerts](#email-alerts), separated by commas. Empty means off |
| `RESEND_API_KEY`, `ALERT_FROM` | Worker only. The key, and the sender on a domain that is verified at Resend |
| `WEB_URL` | API, worker and MCP server. Where people open LocalOps, for the links in alerts and those that an assistant shows |
| `MCP_URL` | API. The address of the MCP server, shown with a new access token |
| `MCP_HOSTS` | MCP server. The host names it answers to, as a JSON list. Only this machine unless you set it |
| `API_DOCS=true` | API. Shows a description of the API at `/api/v1/docs`. Off unless you set it |

Run `alembic upgrade head` before starting a new version. Keep the API private and expose only the web app. Read [Security](security.md#before-real-use) first.

One worker is enough for this volume. More can run side by side, because each run is claimed by one worker.

## Email alerts

LocalOps sends an email when a review or a text is escalated, by a run or by a person. A run sends one email for everything it found. [Resend](https://resend.com) delivers it.

1. Set `ALERT_TO` and `RESEND_API_KEY` in `.env`.
2. Run `uv run localops test-alert`. It sends one test email, or says why it cannot.
3. Run `docker compose up -d`.

**Without a verified domain, Resend only delivers to the address that owns the Resend account.** To reach a team, verify a domain there and set `ALERT_FROM` to an address on it.

Everyone in `ALERT_TO` hears about every client. The contacts in the client records are never written to. An email that fails is tried again for about 13 hours. The Settings page shows whether the latest one went out.

## Without Docker for the app

```bash
docker compose up -d db
uv run alembic upgrade head
uv run uvicorn localops.api.app:app --port 8000
uv run localops worker
uv run localops mcp                 # only for AI assistants
cd frontend && npm ci && npm run dev
```

Start the last four in separate terminals. If the Docker web app is already running, stop it first, because both use port 3000.

## Reading the logs

The API and the worker write one JSON line per event. Every answer of the API carries its request ID in the `X-Request-ID` header. The lines that start and end a run name its run ID.

```bash
docker compose logs -f --no-log-prefix api worker                                       # follow everything
docker compose logs --no-log-prefix api worker | grep '"level": "error"'                # unexpected errors
docker compose logs --no-log-prefix api worker | grep run_ended                         # finished runs, with their IDs
docker compose logs --no-log-prefix api worker | grep RUN_OR_REQUEST_ID                 # one run or request
docker compose logs --no-log-prefix api worker | grep '"state": "not_checked"'          # texts Claude could not read
```

| Event | Written when |
|---|---|
| `request`, `request_failed` | A request was answered, or failed unexpectedly |
| `decision` | Someone edited, approved, rejected, accepted or published something |
| `text_checked` | A check ended, with its state and the kinds of problem |
| `ai_call` | Claude answered or failed, with tokens, cost and time |
| `run_requested`, `run_started`, `run_ended`, `run_resumed`, `run_taken_over` | A run changed its state |
| `step_started`, `step_ended`, `step_retry`, `step_error` | A step of a run |
| `ingested` | The source data was copied |
| `google_request` | Google answered or failed, with the kind of request, the cause and the time |
| `google_connected`, `google_disconnected`, `google_reconnect_needed` | A connection changed |
| `publishing` | A step of a publication, with its result |
| `google_content_deleted` | Old Google content was removed |
| `alert` | An email alert was sent, failed, or was not needed any more |
| `tool_call`, `tool_call_refused` | An AI assistant used a tool, or was over its limit |

Docker keeps the logs until the container is replaced. For real use, send them to a place that keeps them and warns someone about errors.

## When something goes wrong

| You see | Do this |
|---|---|
| "ANTHROPIC_API_KEY is empty" | Add the key to `.env`, or use `--parts listings` |
| Ingest cannot connect | Check that your network has IPv6, or ask for a pooler address |
| A run is "Partial" | Open it in Workflow runs to see which steps failed, then press Resume |
| "A run is already in progress" | Wait for it, or cancel it in Workflow runs. If a worker died, the next one to start takes over within two minutes |
| The run reached its budget | Raise `run_budget_usd` in `models.yaml`, or pass `--budget`, then resume. If the whole system reached its total, raise `total_budget_usd` instead |
| "Not checked by AI" on many items | Look for `ai_call` lines with an `error` in the logs. Once Claude answers again, press "Check again" on each item |
| "The rules have changed since this text was checked" | Expected after a change of a brand rule, an offer, the check prompt or its model. Press "Check again" |
| "Google is not set up on this server yet" | Fill in the four `GOOGLE_` settings, then `docker compose up -d` |
| "Google no longer accepts this connection" | An admin presses "Connect again". It happens when someone removed the access at Google, and every 7 days while the Google app is in "Testing" |
| "Google has not approved this Google Cloud project" | [Apply for access](google_business_profile.md#set-it-up-for-real) |
| An item is "Not published" | The item says why. If it is unclear whether Google has it, look at the profile first |
| No email alert arrives | Look at Email alerts on the Settings page, then run `uv run localops test-alert` |
| An assistant gets 401 | Its token ended. Create a new one under your name in the web app |
| A browser test says the browser is missing | `npx playwright install chromium` |

Back up with `docker compose exec db pg_dump -U localops localops > backup.sql`. Everything except human decisions can be rebuilt from the source and a new run, so the decisions are what the backup protects.

To reset the demo passwords, change them in `.env` and run `uv run localops seed-users`. It also signs those people out everywhere.

## Changing it safely

1. Change a rule in `backend/config`, a prompt in `llm/prompts`, or code.
2. Run `sh scripts/check.sh`.
3. If you changed a prompt, a model or a review rule, run `localops evaluate --suite practice`, `--suite challenge` and `--suite blind`.
4. If you changed an API route, run `sh scripts/types.sh`. A test fails if you forget.
5. GitHub runs the same checks, the type check, the build and the browser tests on every push. They need no secrets. See [checks.yml](../.github/workflows/checks.yml).
