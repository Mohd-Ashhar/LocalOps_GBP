# Security

## Secrets

Secrets live in `.env`, which git ignores, as it does every PDF, because the assignment PDF contains the source database password. The Docker containers never receive the source database address. The API never returns secrets, and error messages leave out the rejected input.

**Before this leaves your machine, ask Passionfruit to change the source database password,** because it was shared in a document.

## Access

| Role | Can do |
|---|---|
| Viewer | Read their clients |
| CSM | Edit, approve, reject, publish (simulated) and start runs for their clients |
| Admin | Everything for all clients, decide on escalated items, see evaluation and settings |

- Every API route goes through one access check. A test calls every route as someone from another client and expects a refusal. Another client's item looks the same as one that does not exist.
- Passwords are hashed with Argon2. The session cookie is HTTP-only, and only a hash of its token is stored. Sessions last 12 hours.
- Five wrong passwords lock that email for 15 minutes. An unknown email gets the same answer as a wrong password.
- Requests that change something are refused when they come from another website.

## Untrusted review text

A review is written by a stranger and may contain instructions. These protections stack up:

1. The text is sent as marked data, separate from the instructions, and cannot close its own block.
2. Claude has no tools, and its answer must fit a fixed structure.
3. An attempt to steer the system is its own category and goes to a person.
4. Claude cannot lower a risk level set by a strong rule.
5. Code checks every reply before a person sees it.
6. A person approves everything, and publishing is a separate step.

The web app shows review text as plain text. In CSV files downloaded from the web app, a cell that starts with `=` or a similar sign is escaped, so it cannot run as a formula in Excel. Files from `localops export` hold the exact text.

## Personal data

| Data | Where it goes |
|---|---|
| Review text and rating | To Claude, for clients with AI switched on |
| Reviewer names | Stay in our database. Never sent to Claude or written to logs |
| Internal escalation contacts | Shown to CSMs and admins only. A check blocks any reply that contains one |
| Credentials | Never sent to Claude or logged |

For a dental client, a reply that confirms someone is a patient is a privacy problem by itself. Nova Dental's replies are checked for that wording.

## Audit trail

Every decision records who, when, which version and why. Sign-ins, runs and downloads are recorded as well. The application only adds to this history. It has no way to edit it.

## Before real use

- Serve it over HTTPS and set `COOKIE_SECURE=true`.
- Use single sign-on, or at least add password reset and a second factor.
- Agree data processing terms with Anthropic and with each client.
- Decide how long to keep reviews. Nothing is deleted automatically yet.
- Change the local database password in `docker-compose.yml`.
