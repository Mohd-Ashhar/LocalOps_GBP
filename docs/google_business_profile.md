# Google Business Profile

LocalOps can read listings, reviews and performance figures from Google, and publish approved replies and posts there.

**Everything on this page was tested against a mock of Google, not against Google itself.** The real API needs Google's approval first. [The live check](#the-live-check) lists what is still to be done.

## Three modes

`GOOGLE_MODE` decides where requests go.

| Mode | What happens |
|---|---|
| `off` (default) | Nothing calls Google. Listings and reviews come from the import, and publishing only records the request |
| `mock` | Every request goes to a test server on your own machine. Results carry a "Mock" label |
| `live` | Requests go to Google |

A connection belongs to the mode it was made in and never works in the other one.

## Try it on the mock

```bash
docker compose up -d db
(cd frontend && npm ci && npm run build)
sh scripts/demo_google.sh
```

This starts LocalOps, a mock Google and the MCP server with an invented client. They use a database of their own, which is deleted when you press Ctrl+C. [This video](demo_google.mp4) shows the whole path. The demo asks Claude to read a few reviews and write some texts, which costs about 1.5 cents.

## Set it up for real

**1. Get access from Google.** Apply with the [Business Profile API contact form](https://developers.google.com/my-business/content/prereqs), "Application for Basic API Access". Google asks for a verified profile that has been active for at least 60 days, and a website that matches the business. A quota of 0 requests per minute means not approved, and 300 means approved.

**2. Create a Google Cloud project** and switch on these APIs:

- My Business Account Management API
- My Business Business Information API
- Business Profile Performance API
- Google My Business API, which holds reviews, replies, posts and photos. It may appear only after approval

**3. Create an OAuth client** of the type "Web application". Add this redirect address, with your own domain once LocalOps is hosted:

```
http://localhost:3000/api/v1/google/callback
```

LocalOps asks for one permission, `https://www.googleapis.com/auth/business.manage`. Google has no narrower one for this. While the Google app is in "Testing", a connection ends after 7 days and only the test users you list can connect.

**4. Fill in `.env`.** Never put these values anywhere else.

| Setting | Value |
|---|---|
| `GOOGLE_MODE` | `live` |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | From the OAuth client |
| `GOOGLE_TOKEN_KEY` | Encrypts the saved access. `.env.example` has the command that makes one. If you lose it, every client has to connect again |
| `GOOGLE_REDIRECT_URL` | Only if it is not the address above |

Then run `docker compose up -d`.

To change the key, put the new one in front of the old one with a comma between them. The daily reading saves every connection with the new key, so you can remove the old one after two days.

Request speed, waiting times and retention are in [google.yaml](../backend/config/google.yaml).

**5. Add the client,** if it is not in the Passionfruit data. Copy [demo_client.yaml](../backend/mock_google/demo_client.yaml) to the `private/` folder, which git ignores, fill in the official details and run:

```bash
uv run localops add-client private/my_client.yaml
```

**6. Connect it.** As an admin, open Google Business Profile and choose the client. The page marks the step to do next:

1. **Connect to Google.** The owner or a manager of the profiles signs in at Google and agrees.
2. **Read from Google.** This lists the profiles by name only.
3. **Confirm which profile is which location.** LocalOps proposes a match and shows how many details agree. Mark any others as "Not this client's location".
4. **Read from Google again.** Now it reads the confirmed listings, reviews and figures, and audits the listings.
5. **Switch publishing on,** with a note of who agreed for the client. Leave it off if you only want to read.

## How it works

```mermaid
flowchart LR
  A[Admin] -->|connects| API[API]
  API -->|encrypted tokens| DB[(LocalOps database)]
  W[Worker] --> DB
  W --> C[google/client.py]
  API --> C
  C -->|live| G[Google]
  C -->|mock| M[Mock Google]
```

| File in `backend/localops/google/` | Job |
|---|---|
| `client.py` | The only code that calls Google. Timeouts, retries, and what each error means |
| `oauth.py`, `vault.py` | Sign-in, renewal and disconnecting. Encryption of the tokens |
| `sync.py`, `translate.py` | Reading, and turning Google's format into ours |
| `publish.py` | Sending approved replies and posts |
| `figures.py` | Performance figures |
| `expiry.py` | Deleting what is older than 30 days |

The audit, review, content, checking and approval code is the same as for imported data.

### Reading

- **The client's official details are never changed.** What Google shows is stored as a listing and compared with them by code.
- A client has one source. After the first confirmed profile, its listings and reviews come from Google, and the import no longer updates them.
- Every connected client is read once a day. A CSM can start a reading at any time. It uses no AI.
- Listings are read as customers see them. If Google changed a value itself, the audit says so and asks for the client's view, because Google does not allow changing it back automatically.
- Normally only new and changed reviews are read. Once a week all are read, which shows the ones that were deleted.
- A profile that leaves the account is marked as gone.
- A review that already has a reply on Google gets no draft.

### Publishing a reply or post

1. A person approves the text, then presses Publish. These stay two separate actions.
2. The worker checks everything again: the approval, the exact version, the text check, the client's details, the connection and the client's consent.
3. It looks at Google. A changed review stops it. Another reply stops it too, unless the person chose to replace that one.
4. It saves that it is about to send, sends, and saves the answer.
5. It asks Google until the text is live or refused. **Only then does LocalOps say "Published".**

A post waits until 10:00 on its date and goes through the same checks then. A person can withdraw it until it is sent.

| What goes wrong | What LocalOps does |
|---|---|
| Google is busy | Tries again after 1, 5, 15 and 60 minutes, then stops and tells a person |
| Google refuses the request or the sign-in | Stops at once. Nothing is repeated |
| The answer is lost | Looks at Google first. A missing reply is sent again, because a reply replaces itself. A missing post is not, because Google would show it twice. A person decides |
| The worker stops halfway | Another worker takes over after five minutes and looks at Google first |
| Google's moderation turns it down | "Not published", with Google's reason |

Every step is kept in `publish_attempts`, which the database refuses to change.

### Performance

Google reports figures per day. LocalOps shows impressions, website clicks, calls, direction requests, messages and bookings for 28 days, next to the 28 days before. SQL adds them up.

"0" means that Google reported zero. "Not available" means that Google sent no figure. The newest days arrive late, so the period ends on the last day Google has reported.

### Google's rules

These come from [Google's policies](https://developers.google.com/my-business/content/policies), read in December 2026.

| Rule | How LocalOps follows it |
|---|---|
| Keep Google content for 30 days at most | The worker deletes what Google has not confirmed for 30 days. See [Data retention](data_retention.md#google-content) |
| Do not combine or store totals of Google content | Totals are worked out when shown and never saved. **Ask Google whether that is enough** |
| Reply only with the client's consent | Publishing is off until an admin records it |
| Do not undo Google's changes automatically | Such findings go to the client as a question |
| Clients may not use the API through our project | [MCP](mcp.md) is for Passionfruit staff only |
| Ending the connection must be easy | One button. It ends the access at Google and deletes the tokens and all Google content |

Ending one connection can also end other connections of the same Google account to LocalOps. Those clients then show that an admin has to connect again.

## API

| Route | Who | Does |
|---|---|---|
| `GET /clients/{id}/google` | Everyone with this client | State and profiles |
| `POST /clients/{id}/google` | Admin | Starts the sign-in at Google |
| `DELETE /clients/{id}/google` | Admin | Disconnects |
| `PUT /clients/{id}/google/locations/{profile}` | Admin | Confirms or ignores a profile |
| `PUT /clients/{id}/google/publishing` | Admin | Switches publishing on or off |
| `POST /runs` with the part `google` | CSM, admin | Reads from Google |
| `POST /work-items/{id}/publish` | CSM, admin | Publishes the approved version |
| `GET /performance` | Everyone with this client | Performance figures |
| `GET /usage/google` | Everyone, for their clients | Requests, errors and waiting times |

All of them start with `/api/v1`. No route returns a token.

## What Google's API cannot do

- There is no test system, which is why the mock exists.
- Replies need a verified profile and can hold 4,096 bytes.
- A reply cannot be added beside another one. It always replaces it.
- There are no results per post, no product posts, no questions and answers, and no "profile views". Impressions come closest.
- Reviews, replies, posts and photos exist only in the old version 4 of the API. Google publishes no definition file for it, so our mock follows the written reference.

LocalOps does not send listing fixes to Google. It prepares the exact request, and a person makes the change.

## Tests

All tests use the mock and invented data. None needs an account.

- For the newer APIs, our requests and the mock's answers are checked against Google's published definitions. `uv run python scripts/google_definitions.py` fetches them again.
- The tests cover paging, limits, lost answers before and after Google saved something, moderation, revoked access, forged sign-ins, tokens moved to another client, and two workers at once.
- One test walks the whole path, from connecting to a published reply and post, through the web app's routes and again through MCP.

## The live check

Do this on a profile you own before any client uses it. If something behaves differently, `client.py` and `translate.py` are the places to change.

1. Connect, wait until the access has been renewed once, disconnect, and connect again.
2. Compare the listing, reviews, photos and figures with Business Profile Manager.
3. Publish one reply that you chose, then check it on Google. Publish it again, and see that nothing is doubled.
4. Do the same with one post.
5. Remove the access in the Google account, and see that LocalOps asks to reconnect.
