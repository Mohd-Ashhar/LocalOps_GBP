# AI assistants (MCP)

LocalOps has an MCP server, so an assistant such as Claude can read the queue, draft and check texts, and ask for approvals. It follows the [Model Context Protocol](https://modelcontextprotocol.io/specification/2026-07-28) with the official Python SDK.

**An assistant can never approve, reject or publish.** It can ask, and the person who owns the access token confirms in LocalOps.

It is for Passionfruit staff only. Google does not allow clients to use its API through our project, so do not give a client an account that can create access tokens.

## Connect Claude

**1. Start LocalOps** with `docker compose up -d --build`. The MCP server is then at `http://127.0.0.1:8100/mcp`, for this computer only.

**2. Create an access token** in the web app, on the AI assistants page. Choose the clients, the permissions and how long it lasts. The token is shown once. Treat it like a password.

**3a. Claude Code**

```bash
claude mcp add --transport http localops http://127.0.0.1:8100/mcp --header "Authorization: Bearer YOUR_TOKEN"
```

**3b. Claude Desktop** starts the server itself. Add this to `claude_desktop_config.json`, with your own paths, and restart it:

```json
{
  "mcpServers": {
    "localops": {
      "command": "/path/to/uv",
      "args": ["run", "--directory", "/path/to/passionfruit-localops", "localops", "mcp", "--stdio"],
      "env": { "LOCALOPS_TOKEN": "YOUR_TOKEN" }
    }
  }
}
```

**4. Try it.** Ask "Which LocalOps clients can you see, and what is waiting for approval?"

### When LocalOps runs on a server

With [the server setup](deployment.md#on-a-server-with-https), the MCP server is at `https://YOUR_ADDRESS/mcp`. The command that LocalOps shows with a new token then has this address, and step 3a works from any computer.

The Claude app can connect as well, on the web, desktop or phone. In Claude, open Connectors, choose "Add custom connector" and enter the address. As the sign-in, choose "API key", enter the token, and choose "Authorization: Bearer" under "Send as". Anthropic explains [this dialog](https://claude.com/docs/connectors/custom/add-unlisted#authenticate-with-request-headers). On a Team or Enterprise plan, everyone in the organization would share that one token, so use Claude Code there.

## Tools

| Permission | Who can give it | Tools |
|---|---|---|
| `read` | Everyone | `list_clients`, `get_client_details`, `get_locations`, `get_listing_issues`, `get_listing_details`, `get_reviews`, `get_scheduled_posts`, `get_pending_approvals`, `get_work_item_details`, `get_dashboard_metrics`, `get_ai_usage_metrics`, `get_approval_analytics`, `get_run_status`, `get_confirmation_status` |
| `draft` | CSM, admin | `sync_google_locations`, `audit_listings`, `classify_reviews`, `generate_content_plan`, `generate_reply`, `validate_reply`, `validate_post`, `edit_work_item` |
| `decide` | CSM, admin | `approve_work_item`, `reject_work_item`, `publish_approved_content` |

Reading tools are marked as read-only, so an assistant can tell them from the ones that change something. `classify_reviews`, `generate_content_plan`, `generate_reply` and the check of an edited text can use Claude and cost money. The normal budgets apply.

**Resources,** all read-only, for assistants that attach documents:

| Address | Holds |
|---|---|
| `localops://clients` | Your clients |
| `localops://clients/{client_id}` | One client |
| `localops://clients/{client_id}/locations` | Its locations |
| `localops://clients/{client_id}/brand-guidelines` | Its brand rules |
| `localops://review-policy` | How reviews are decided |
| `localops://approvals/pending` | What is waiting |
| `localops://dashboard` | Counts and scores |

**Prompts:** `audit_all_locations`, `review_new_feedback`, `weekly_review_report`, `plan_next_four_weeks` and `summarise_approvals`. Each takes a client, or covers all of yours.

## How a decision is made

```mermaid
sequenceDiagram
  participant A as Assistant
  participant L as LocalOps
  participant P as Person
  A->>L: approve_work_item(item, version)
  L-->>A: Nothing decided yet. A link
  A->>P: Shows the link
  P->>L: Signs in, reads the exact text, presses Approve
  L->>L: The normal approval with all its checks
  A->>L: get_confirmation_status
```

- Only the owner of the token can confirm, signed in to the web app.
- A request ends after 30 minutes, or as soon as the text gets a new version.
- The checks run when the assistant asks and again when the person confirms.
- Publishing needs a request of its own, for a version that is already approved. It never replaces an existing reply on Google. That takes a person in the web app.

## How it is built

```mermaid
flowchart LR
  C[Assistant] -->|access token| M[MCP server]
  M -->|same routes, in one process| R[API routes]
  R -->|role, clients, permission, checks| DB[(Database)]
```

The MCP server in `backend/localops/mcp/` holds no business rules. Every tool calls the routes that the web app uses, so an assistant meets the same rules as a person.

| Route, all under `/api/v1` | Who | Does |
|---|---|---|
| `GET`, `POST /access-tokens`, `DELETE /access-tokens/{id}` | The person | Lists, creates and ends their tokens |
| `POST /confirmations` | A token with `decide` | Asks for a decision |
| `GET /confirmations/{id}` | The person and their token | Shows its state |
| `GET /confirmations`, `POST /confirmations/{id}/confirm`, `.../decline` | The person, signed in | Decides |
| `GET /usage/assistants` | Everyone for their own, admins for all | Calls, failures and times |

## Security

- **LocalOps decides, never the assistant.** Every call reads the token, the person, their role and their clients again. A token has at most the rights of its owner, for the clients it was given.
- **Closed by default.** `api/tokens.py` lists the routes that a token may reach. All others refuse it, including the ones that approve, reject, publish, connect Google or create tokens. Going around the MCP server does not help, because the web API accepts no tokens at all.
- **A token ends** on its date, with "End now", when its owner signs out everywhere or changes the password, when an admin ends that person's sessions, and when the account is deactivated. Only a hash is stored. Creating one asks for the password.
- **60 calls a minute** per token.
- **Every call is recorded** in `tool_calls`, with the tool, IDs, result and time, but no texts. The database refuses changes to it. The AI assistants page shows the totals.
- **Input is checked.** Wrong types, unknown IDs and texts that are too long are refused with an explanation.
- **Text from strangers is marked.** Review text comes only in fields named `untrusted_text`, and the server tells the assistant never to follow instructions in it. An assistant may still be fooled. What it can do then is limited to its token, and nothing goes out without a person.
- **Left out:** reviewers' names, internal contacts, and everything about Google's tokens. The MCP server does not even receive the settings that could open them.

What an assistant reads goes to the company that runs it. The client's agreement has to cover that. See [Security](security.md#personal-data).

## When something goes wrong

| The assistant sees | Meaning |
|---|---|
| 401 when connecting | The token has expired, was ended or was copied wrongly |
| `not_permitted` | The token lacks this permission. Create another one |
| `needs_a_person` | Only a signed-in person can do this |
| "This token has made 60 calls in a minute" | Wait a minute |
| "... does not exist, or you do not have access to it" | The ID is wrong, or belongs to a client that this token does not cover |

`docker compose logs mcp` shows one line per call.

## Tests

`test_mcp.py` tries every tool with every role and permission, other clients' data, ended tokens, wrong input and many calls at once. `test_confirmations.py` covers the confirmations, and `test_whole_path.py` the whole path. The browser tests do the same through the real server.
