# Security

## Secrets

Secrets live in `.env`, which git ignores, as it does every PDF, because the assignment PDF contains the source database password. The Docker containers never receive the source database address. The API never returns secrets, and error messages leave out the rejected input.

**Access to Google.** The tokens are encrypted with `GOOGLE_TOKEN_KEY`, which is only in the environment. Each encrypted box names its client, so it does not open for another one. The tokens never reach the browser, the logs, Claude or an AI assistant, and the MCP server does not get the key. The sign-in is tied to the admin's own session, works once and ends after 10 minutes. Disconnecting ends the access at Google and deletes the tokens.

**Before this leaves your machine, ask Passionfruit to change the source database password,** because it was shared in a document.

## Access

| Role | Can do |
|---|---|
| Viewer | Read their clients |
| CSM | Edit, approve, reject, publish and start runs for their clients |
| Admin | Everything for all clients, connect them to Google, confirm their profiles, switch publishing on, decide on escalated items, accept a text that Claude could not check, see evaluation and settings |

Nobody can approve a text that failed a check. A test holds the full table of roles, statuses and check results, so a change of rights cannot go unnoticed.

- Every API route goes through one access check. A test calls every route as someone from another client and expects a refusal. Another client's item looks the same as one that does not exist.
- Requests that change something are refused when they come from another website.
- Text with hidden control characters and requests over 1 MB are refused with a clear message.
- A content security policy lets the browser run only the scripts of LocalOps itself, so text that ends up in a page by mistake cannot act.

**AI assistants** work with an access token that a person creates, with at most that person's rights. They can ask for a decision and never make one. The web API accepts no tokens. See [AI assistants](mcp.md#security).

**Sessions.** Passwords are hashed with Argon2. The session cookie is HTTP-only, and only a hash of its token is stored. A session ends after 12 hours, after two hours without use, on sign-out, or when someone ends it. A person can sign out everywhere, and an admin can end anyone's sessions. A new password ends every other session.

**Guessing passwords.** Wrong passwords are counted over 15 minutes:

| Who is trying | Limit |
|---|---|
| A browser this person has signed in with before | 5, counted apart from everyone else |
| Anyone else, for one email from one network | 5 |
| Anyone else, from one network, for any email | 30 |
| Anyone else, for one email, from any network | 50 |

So a stranger who keeps guessing is stopped, and the real person can still sign in from their usual browser. The answer says how long to wait. An unknown email gets the same answer as a wrong password. The web server's own address is what the API sees, unless `FORWARDED_ALLOW_IPS` names it as a trusted proxy. Set it as described in [Deployment](deployment.md#somewhere-else).

## Publishing

- Only the exact version that a person approved can be sent, and only after a person presses Publish.
- The worker checks the approval, the text, the facts and the client's consent again just before it sends.
- A queue in the database allows one publication per item at a time. After a lost answer, LocalOps looks at Google before it does anything else.
- Another reply on Google is replaced only if a person ticks that option.
- A failed or unclear request is never shown as published.

## Text that tries to give orders

**Reviews.** A review is written by a stranger and may contain instructions. These protections stack up:

1. The text is sent as marked data, separate from the instructions, and cannot close its own block.
2. Claude has no tools, and its answer must fit a fixed structure.
3. An attempt to steer the system is its own category and goes to a person.
4. Claude cannot lower a risk level set by a strong rule, except for clear praise that two readings agree on. A review that may be speaking to the system never gets this exception.
5. Code checks every reply before a person sees it.
6. A person approves everything, and publishing is a separate step.

**Offers.** The wording of an offer goes into posts word for word. An offer that contains instructions for an AI is never sent to Claude and gets no posts. It becomes a question for the client.

**Edited replies and posts.** A text could tell the checker that it is fine. The same patterns stop it in code, before Claude reads it.

These patterns know common English phrases only, so they are one layer. The fixed answer structure, the missing tools and the person who approves do not depend on them.

**AI assistants.** Review text reaches an assistant in fields named `untrusted_text`. If an instruction in it still fools the assistant, it can only do what its token allows, and a person confirms every decision.

The web app shows review text as plain text. In CSV files downloaded from the web app, a cell that starts with `=` or a similar sign is escaped, so it cannot run as a formula in Excel. Files from `localops export` hold the exact text.

## Personal data

| Data | Where it goes |
|---|---|
| Review text and rating | To Claude, for clients with AI switched on |
| Review text and rating, for people who connect an AI assistant | Also to the company that runs the assistant |
| Reviewer names | Stay in our database. Never sent to Claude, to an assistant or to the logs |
| Internal escalation contacts | Shown to CSMs and admins only. A check blocks any reply that contains one |
| Credentials | Never sent to Claude or an assistant, and never logged |

The logs hold IDs, states, counts and times. An unexpected error is logged by its type and place in the code, because its message could repeat a review. Tests search what a full run sends to Claude, and what it writes to the logs, for names, contacts, private text and secrets.

For a dental client, a reply that confirms someone is a patient is a privacy problem by itself. Nova Dental's replies are checked for that wording.

## Audit trail

Every decision records who, when, which version and why. Sign-ins, sign-outs, wrong passwords, new passwords, runs, downloads, Google connections, confirmed profiles, publications, access tokens, refused access and every text that an admin accepted unchecked are recorded as well. When someone asks for another client's data, they see the same answer as for something that does not exist, and the trail notes the attempt.

The application only adds to this history, and the database refuses any change to `work_item_versions`, `work_item_events`, `audit_events`, `publish_attempts` and `tool_calls`. There is one exception: a version that waits for its check may receive the result, once. The owner of the database can still switch that protection off, so keep that login apart from the one the application uses, and copy the trail to a separate place if it has to stand up as evidence.

Network addresses are stored as a hash. That keeps them out of sight, but it does not make them anonymous, because there are few enough addresses to try them all.

## Before real use

- Serve it over HTTPS and set `COOKIE_SECURE=true`. The API does not start with an `https` address in `ALLOWED_ORIGINS` and an insecure cookie.
- Use single sign-on, or at least add password reset by email and a second factor.
- Give the application a database login that does not own the tables.
- Agree data processing terms with Anthropic, with Resend if email alerts are on, and with each client.
- Agree how long to keep reviews. Only content from Google is deleted automatically. See [Data retention](data_retention.md).
- Change the local database password in `docker-compose.yml`.
- Keep the MCP server on the same machine, or put it behind HTTPS and set `MCP_HOSTS`.
- Do [the live check](google_business_profile.md#the-live-check) before a client's profile is connected.
