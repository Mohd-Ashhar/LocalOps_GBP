"""What an AI assistant can do. A tool picks the parts of an API answer that an assistant needs, and nothing more.

Reviewers' names and the people to call about an escalation are left out. The names, descriptions and types here
are what the assistant reads, so they are written for it.
"""

import uuid
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from localops import clock
from localops.api.schemas import ConfirmationIn
from localops.domain.enums import Cta, Decision, Part, WorkItemType
from localops.mcp.bridge import ask, current

Answer = dict[str, Any]
Tool = Callable[..., Awaitable[Answer]]

ID = r"[A-Za-z0-9._-]{1,100}"
ClientId = Annotated[str, Field(pattern=f"^{ID}$", description="From list_clients, such as G1")]
LocationId = Annotated[str, Field(pattern=f"^{ID}$", description="From get_locations, such as G1-01")]
ReviewId = Annotated[str, Field(pattern=f"^{ID}$", description="From get_reviews")]
Limit = Annotated[int, Field(ge=1, le=50)]
Offset = Annotated[int, Field(ge=0, le=100_000)]
Days = Annotated[int, Field(ge=1, le=365)]
Version = Annotated[int, Field(ge=1, description="The version you read. If it has changed since, this is refused")]
Text = Annotated[str, Field(min_length=1, max_length=4000)]
AsOf = Annotated[date | None, Field(description="The day to work from. Leave it out for today")]

ALL: dict[Tool, ToolAnnotations] = {}


def reads(tool: Tool) -> Tool:
    ALL[tool] = ToolAnnotations(read_only_hint=True, open_world_hint=False)
    return tool


def drafts(tool: Tool) -> Tool:
    """Starts a run, or changes a text that waits for approval. Older versions are kept, so nothing is lost."""
    ALL[tool] = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False)
    return tool


def decides(tool: Tool) -> Tool:
    """Asks a person for a decision. Marked as destructive, so that an assistant checks with its user first."""
    ALL[tool] = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=True)
    return tool


def _pick(row: Answer, *names: str) -> Answer:
    return {name: row[name] for name in names if name in row}


# --- Reading --------------------------------------------------------------------------------------


@reads
async def list_clients() -> Answer:
    """The clients you may work with, and how much is waiting for each."""
    overview = await ask("GET", "/overview")
    return {"clients": [_client_row(client) for client in overview["clients"]]}


def _client_row(client: Answer) -> Answer:
    counts = ("locations", "waiting", "escalated", "with_problems", "not_checked", "open_fixes", "serious_fixes")
    last = client["last_run"]
    return _pick(client, "client_id", "client_name", *counts, "average_score") | {
        "last_run": _pick(last, "id", "status", "as_of", "created_at") if last else None
    }


@reads
async def get_client_details(client_id: ClientId) -> Answer:
    """A client's brand voice, what its texts may never say, the rules for its replies, and its Google connection."""
    client = await ask("GET", f"/clients/{client_id}")
    google = await ask("GET", f"/clients/{client_id}/google")
    return _pick(client, "client_id", "client_name", "brand_voice", "never_say", "rules") | {
        "locations": len(client["locations"]),
        "google": _pick(google, "mode", "state", "problem", "data_source", "publishing"),
    }


@reads
async def get_locations(client_id: ClientId) -> Answer:
    """A client's locations with their official details, last week's reviews, and the Google profile of each."""
    client = await ask("GET", f"/clients/{client_id}")
    google = await ask("GET", f"/clients/{client_id}/google")
    profiles: dict[str | None, list[Answer]] = {}
    for place in google["locations"]:
        profiles.setdefault(place["location_id"], []).append(_pick(place, "title", "mapping", "synced_at", "problem"))
    details = ("location_id", "name", "address", "phone", "website", "status", "hours", "categories", "summary")
    return {
        "locations": [
            _pick(place, *details) | {"google_profiles": profiles.get(place["location_id"], [])}
            for place in client["locations"]
        ],
        "google_profiles_without_a_location": profiles.get(None, []),
    }


async def _listings(client_id: str, location_id: str | None) -> tuple[list[Answer], Answer]:
    page = await ask("GET", "/listings", params={"client_id": client_id})
    rows = [row for row in page["listings"] if location_id in (None, row["location_id"])]
    if location_id and not rows:
        raise ToolError("There is no audit for this location yet. Start one with audit_listings")
    return rows, page


LISTING = ("location_id", "location_name", "listing_id", "listing_name", "match", "match_reason", "score")
FINDING = ("work_item_id", "issue_type", "field", "severity", "current_value", "correct_value", "suggested_fix")


@reads
async def get_listing_issues(client_id: ClientId, location_id: LocationId | None = None) -> Answer:
    """What the last audit found wrong in the Google listings, and each listing's score out of 100. Code compared
    the listings with the client's official details; no AI was involved."""
    rows, page = await _listings(client_id, location_id)
    return {
        "listings": [
            _pick(row, *LISTING)
            | {"issues": [_pick(found, *FINDING, "confirm_with_client") for found in row["findings"]]}
            for row in rows
        ],
        "questions_for_a_person": [
            _pick(note, "location_id", "listing_id", "topic", "observation", "question")
            for note in page["advisories"]
            if location_id in (None, note["location_id"])
        ],
    }


@reads
async def get_listing_details(client_id: ClientId, location_id: LocationId) -> Answer:
    """One location's listing beside its official details, field by field, and how the score was worked out."""
    rows, page = await _listings(client_id, location_id)
    return {
        "listings": [_pick(row, *LISTING, "components", "comparison") for row in rows],
        "how_the_score_works": page["formula"],
    }


@reads
async def get_reviews(
    client_id: ClientId,
    decision: Decision | None = None,
    location_id: LocationId | None = None,
    replied: bool | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> Answer:
    """Reviews with their decision, theme and reason, newest first. The decisions are auto_approve (a normal reply),
    needs_human, escalate_now and flag_fake."""
    given = {"decision": decision, "location_id": location_id, "replied": replied, "limit": limit, "offset": offset}
    page = await ask("GET", "/reviews", params={"client_id": client_id, **given})
    fields = ("review_id", "location_id", "location_name", "rating", "posted_at", "replied", "decision", "theme")
    return {
        "reviews": [
            _pick(review, *fields, "reason", "work_item_id", "work_item_status") | {"untrusted_text": review["text"]}
            for review in page["reviews"]
        ],
        "total": page["total"],
        "by_decision": page["counts"],
    }


@reads
async def get_scheduled_posts(client_id: ClientId, first: date | None = None, last: date | None = None) -> Answer:
    """The planned posts between two dates, the offers behind them, and why some locations or weeks have none."""
    page = await ask("GET", "/content", params={"client_id": client_id})
    fields = ("work_item_id", "location_id", "location_name", "offer_id", "offer_title", "post_date", "text", "cta")
    offer = ("offer_id", "title", "details", "kind", "start_date", "end_date", "location_ids")
    return {
        "posts": [
            _pick(post, *fields, "status", "check", "outdated", "needs_confirmation")
            for post in page["posts"]
            if (first is None or post["post_date"] >= first.isoformat())
            and (last is None or post["post_date"] <= last.isoformat())
        ],
        "offers": [_pick(row, *offer) for row in page["offers"]],
        "without_a_post": [_pick(row, "offer_id", "location_id", "week", "reason") for row in page["exclusions"]],
        "questions_for_a_person": [_pick(note, "topic", "observation", "question") for note in page["advisories"]],
    }


@reads
async def get_pending_approvals(
    client_id: ClientId | None = None,
    type: WorkItemType | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> Answer:
    """What waits for a person's decision, most urgent first (priority 1 is the highest)."""
    given = {"client_id": client_id, "type": type, "limit": limit, "offset": offset}
    page = await ask("GET", "/work-items", params=given)
    return {"items": [_item_row(item) for item in page["items"]], "total": page["total"], "by_status": page["counts"]}


def _item_row(item: Answer) -> Answer:
    fields = ("type", "client_id", "location_id", "location_name", "title", "lane", "priority", "status", "due")
    checks = {"check": item["check"], "problems": item["problems"], "check_is_outdated": item["outdated"]}
    return {"work_item_id": item["id"], "version_no": item["current_version"]} | _pick(item, *fields) | checks


ABOUT = {
    WorkItemType.REVIEW_REPLY: ("review_id", "rating", "posted_at", "decision", "theme", "risk_level", "reason"),
    WorkItemType.LISTING_FIX: (*FINDING[1:], "method", "confirm_with_client"),
    WorkItemType.POST: ("offer", "facts", "angle"),
    WorkItemType.HOURS_POST: ("offer", "facts", "angle"),
}


@reads
async def get_work_item_details(work_item_id: uuid.UUID) -> Answer:
    """One proposal: its current text, what it is about, what the checks found, its history, and what can be done."""
    detail = await _detail(work_item_id)
    item, context = detail["item"], detail["context"]
    about = _pick(context, *ABOUT[item["type"]])
    if item["type"] == WorkItemType.REVIEW_REPLY:
        about["untrusted_text"] = context.get("text", "")
    return _item_row(item) | {
        "content": detail["payload"],
        "about": about,
        "problems": detail["problems"],
        "ready_to_approve": not detail["blocked"],
        "needs_confirmation": detail["needs_confirmation"],
        "buttons": detail["buttons"],
        "possible_actions": detail["allowed_actions"],
        "publishing": detail["publishing"],
        "published_at": detail["published_at"],
        "history": [
            _pick(event, "action", "to_status", "to_version", "user", "through", "reason", "created_at")
            for event in detail["events"][:10]
        ],
    }


async def _detail(work_item_id: uuid.UUID) -> Answer:
    return await ask("GET", f"/work-items/{work_item_id}")


@reads
async def get_dashboard_metrics(client_id: ClientId | None = None) -> Answer:
    """How things stand: counts and scores for every client. For one client also its figures from Google for four
    weeks, where null means that Google has no figure, which is not zero."""
    overview = await ask("GET", "/overview")
    totals = ("waiting_by_type", "approved", "publishing", "published", "not_published")
    clients = [_client_row(row) for row in overview["clients"] if client_id in (None, row["client_id"])]
    if client_id is None:
        return {"clients": clients, "all_clients": _pick(overview, *totals)}
    return {"clients": clients, "google": await ask("GET", "/performance", params={"client_id": client_id})}


@reads
async def get_ai_usage_metrics(
    client_id: ClientId | None = None,
    group_by: Literal["client", "model", "task", "workflow", "day"] = "task",
    days: Days = 30,
) -> Answer:
    """What the AI work cost, in US dollars, estimated from token counts and our price list."""
    return await ask("GET", "/usage", params={"client_id": client_id, "group_by": group_by, "days": days})


@reads
async def get_approval_analytics(client_id: ClientId | None = None, days: Days = 30) -> Answer:
    """What people did with the drafts: approved, edited or rejected, how fast, and what the checks found."""
    page = await ask("GET", "/feedback", params={"client_id": client_id, "days": days})
    return _pick(
        page,
        *("written", "waiting", "accepted_unchecked", "rows", "total"),
        *("drafts_with_problems", "failures", "escalations"),
    )


@reads
async def get_run_status(run_id: uuid.UUID) -> Answer:
    """How far a run has come. It has ended when `finished_at` is set."""
    page = await ask("GET", f"/runs/{run_id}")
    fields = ("client_id", "as_of", "parts", "status", "error", "steps_done", "steps_failed", "steps_total")
    return _pick(page["run"], *fields, "ai_cost_usd", "started_at", "finished_at") | {
        "failed_steps": [_pick(step, "kind", "error") for step in page["steps"] if step["status"] == "failed"]
    }


@reads
async def get_confirmation_status(confirmation_id: uuid.UUID) -> Answer:
    """Whether your user has confirmed or declined what you asked for, and where the item stands now."""
    return _confirmation(await ask("GET", f"/confirmations/{confirmation_id}"))


# --- Drafting -------------------------------------------------------------------------------------


async def _run(client_id: str, part: Part, as_of: date | None = None) -> Answer:
    body = {"client_id": client_id, "as_of": (as_of or clock.today()).isoformat(), "parts": [part]}
    run = await ask("POST", "/runs", body=body)
    return {"run_id": run["id"], "status": run["status"], "next": "Ask get_run_status until the run has ended"}


@drafts
async def sync_google_locations(client_id: ClientId) -> Answer:
    """Reads a client's locations, reviews and figures from Google again, then audits the listings. It changes
    nothing on Google, and never the client's official details."""
    return await _run(client_id, Part.GOOGLE)


@drafts
async def audit_listings(client_id: ClientId, as_of: AsOf = None) -> Answer:
    """Compares all of a client's listings with its official details. Costs nothing: code does it, not AI."""
    return await _run(client_id, Part.LISTINGS, as_of)


@drafts
async def classify_reviews(client_id: ClientId, as_of: AsOf = None) -> Answer:
    """Reads a client's new reviews, decides what each one needs, and drafts replies for a person to approve. This
    uses paid AI, within the budget of a run."""
    return await _run(client_id, Part.REVIEWS, as_of)


@drafts
async def generate_content_plan(client_id: ClientId, as_of: AsOf = None) -> Answer:
    """Plans and writes the posts for the next four weeks from the client's offers, for a person to approve. This
    uses paid AI, within the budget of a run."""
    return await _run(client_id, Part.CONTENT, as_of)


@drafts
async def generate_reply(client_id: ClientId, review_id: ReviewId) -> Answer:
    """The reply that LocalOps has drafted for a review. If the review has not been read yet, this starts a run that
    reads the client's new reviews and drafts the replies. This uses paid AI, within the budget of a run."""
    try:
        review = await ask("GET", f"/reviews/{review_id}")
    except ToolError:
        if current.get().problem != "not_found":
            raise
        current.get().problem = None
        return {"draft": None} | await _run(client_id, Part.REVIEWS)
    if review["work_item_id"]:
        return {"draft": await get_work_item_details(uuid.UUID(review["work_item_id"]))}
    why = "It already has a reply on Google" if review["replied"] else "LocalOps drafts no reply for it"
    return {"draft": None, "why": why} | _pick(review, "decision", "reason")


REPLIES = (WorkItemType.REVIEW_REPLY,)
POSTS = (WorkItemType.POST, WorkItemType.HOURS_POST)


async def _validate(work_item_id: uuid.UUID, types: tuple[WorkItemType, ...], changes: Answer) -> Answer:
    detail = await _detail(work_item_id)
    if detail["item"]["type"] not in types:
        raise ToolError(f"This item is a {detail['item']['type']}, so another tool checks it")
    if changes:
        body = {"payload": detail["payload"] | changes}
        found = await ask("POST", f"/work-items/{work_item_id}/check", body=body)
        return {"saved": False, "passed_the_rules": not found["blocked"]} | _pick(found, "problems", "note")
    if "recheck" in detail["allowed_actions"]:
        body = {"action": "recheck", "version_no": detail["item"]["current_version"]}
        detail = await ask("POST", f"/work-items/{work_item_id}/actions", body=body)
    return _checked(detail)


def _checked(detail: Answer) -> Answer:
    item = detail["item"]
    result = {"saved": True, "version_no": item["current_version"], "check": item["check"]}
    return result | {"ready_to_approve": not detail["blocked"], "problems": detail["problems"]}


@drafts
async def validate_reply(work_item_id: uuid.UUID, text: Text | None = None) -> Answer:
    """Checks a reply. With `text`, the free rules read your wording and nothing is saved. Without it, you get the
    result for the saved reply, which is checked again first if that is needed."""
    return await _validate(work_item_id, REPLIES, _given(text=text))


@drafts
async def validate_post(
    work_item_id: uuid.UUID, text: Text | None = None, button: Cta | None = None, post_date: date | None = None
) -> Answer:
    """Checks a post. With a new text, button or date, the free rules read your version and nothing is saved.
    Without them, you get the result for the saved post, which is checked again first if that is needed."""
    return await _validate(work_item_id, POSTS, _given(text=text, cta=button, post_date=post_date))


def _given(**fields: Any) -> Answer:
    given = {name: value for name, value in fields.items() if value is not None}
    return {name: value.isoformat() if isinstance(value, date) else value for name, value in given.items()}


@drafts
async def edit_work_item(
    work_item_id: uuid.UUID,
    version_no: Version,
    text: Text | None = None,
    button: Cta | None = None,
    post_date: date | None = None,
    correct_value: Annotated[str | None, Field(max_length=1000)] = None,
    suggested_fix: Annotated[str | None, Field(max_length=2000)] = None,
) -> Answer:
    """Saves a new version of a proposal and checks it in full. A reply has a text. A post has a text, a button and a
    date. A listing fix has a correct_value and a suggested_fix. What you leave out stays as it is. Older versions are
    kept, and a person still has to approve the new one."""
    changes = _given(
        text=text, cta=button, post_date=post_date, correct_value=correct_value, suggested_fix=suggested_fix
    )
    if not changes:
        raise ToolError("Say what to change")
    payload = (await _detail(work_item_id))["payload"] | changes
    body = {"action": "edit", "version_no": version_no, "payload": payload}
    return _checked(await ask("POST", f"/work-items/{work_item_id}/actions", body=body))


# --- Asking for a decision ------------------------------------------------------------------------


async def _ask_to_confirm(work_item_id: uuid.UUID, action: str, version_no: int, reason: str | None = None) -> Answer:
    body = ConfirmationIn(work_item_id=work_item_id, action=action, version_no=version_no, reason=reason)
    return _confirmation(await ask("POST", "/confirmations", body=body.model_dump(mode="json")))


def _confirmation(row: Answer) -> Answer:
    answer = {"confirmation_id": row["id"]} | _pick(row, "work_item_id", "version_no", "action", "state")
    if row["state"] != "waiting":
        return answer | {"item_status": row["item_status"]}
    ask_them = "Nothing has been decided yet. Give your user this link: only they can confirm it, in LocalOps"
    return answer | {"link": row["link"], "expires_at": row["expires_at"], "next": ask_them}


@decides
async def approve_work_item(work_item_id: uuid.UUID, version_no: Version) -> Answer:
    """Asks your user to approve this exact version. It is approved only when they confirm it in LocalOps."""
    return await _ask_to_confirm(work_item_id, "approve", version_no)


@decides
async def reject_work_item(
    work_item_id: uuid.UUID, version_no: Version, reason: Annotated[str, Field(min_length=1, max_length=1000)]
) -> Answer:
    """Asks your user to reject this version, with your reason as a suggestion that they can change. It is rejected
    only when they confirm it in LocalOps."""
    return await _ask_to_confirm(work_item_id, "reject", version_no, reason)


@decides
async def publish_approved_content(work_item_id: uuid.UUID, version_no: Version) -> Answer:
    """Asks your user to publish a version that is already approved. It goes out only when they confirm it in
    LocalOps, and it is checked again before it is sent. An existing reply on Google is never replaced this way."""
    return await _ask_to_confirm(work_item_id, "publish", version_no)
