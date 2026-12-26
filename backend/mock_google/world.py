"""What the mock Google knows, and how it answers. No network: `handle` takes a request and gives a response."""

import base64
import hashlib
import json
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from html import escape
from typing import Any
from urllib.parse import parse_qs, urlencode

import httpx

SCOPE = "https://www.googleapis.com/auth/business.manage"
STARS = ("ONE", "TWO", "THREE", "FOUR", "FIVE")
POST_FIELDS = {"languageCode", "summary", "callToAction", "scheduledTime", "event", "topicType", "offer", "media"}
TOPICS = {"STANDARD", "EVENT", "OFFER", "ALERT"}
BUTTONS = {"BOOK", "ORDER", "SHOP", "LEARN_MORE", "SIGN_UP", "CALL"}
INTERVAL = {"startDate", "startTime", "endDate", "endTime"}
LONGEST_REPLY = 4096


class Refusal(Exception):
    def __init__(self, status: int, code: str, message: str = "", details: list[dict] | None = None) -> None:
        self.status, self.code, self.message, self.details = status, code, message, details or []


@dataclass
class Place:
    """One Business Profile."""

    data: dict[str, Any]
    google_updates: dict[str, Any] = field(default_factory=dict)  # what Google changed for customers
    reviews: list[dict[str, Any]] = field(default_factory=list)
    photos: list[str] = field(default_factory=list)  # when each was added
    posts: list[dict[str, Any]] = field(default_factory=list)
    metrics: dict[str, dict[str, int | None]] = field(default_factory=dict)  # metric: {day: figure}

    @property
    def verified(self) -> bool:
        return bool(self.data["metadata"].get("hasVoiceOfMerchant"))


@dataclass
class Fault:
    """Goes wrong on purpose. With `after`, Google makes the change and only the answer is lost."""

    path: str
    status: int | None  # None: no answer at all
    times: int
    after: bool = False
    skip: int = 0  # this many requests go well first
    method: str | None = None
    code: str = "UNAVAILABLE"
    details: list[dict] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)


class MockGoogle:
    def __init__(self, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.clock = clock
        self.client_id, self.client_secret = "mock-client", "mock-secret"
        self.accounts: list[dict[str, Any]] = []
        self.places: dict[str, dict[str, Place]] = {}  # account: {location: place}
        self.codes: dict[str, dict[str, str]] = {}
        self.refresh_tokens: set[str] = set()
        self.access_tokens: dict[str, tuple[datetime, str]] = {}  # token: (end, refresh token)
        self.faults: list[Fault] = []
        self.requests: list[httpx.Request] = []
        self.moderation = "APPROVED"  # what happens to a reply after it was read once: APPROVED, REJECTED or PENDING
        self.post_result = "LIVE"
        self.page_size: int | None = None  # smaller pages than asked for, as Google may do
        self._count = 0

    # --- Setting it up ---

    def add_account(self, name: str = "accounts/1", title: str = "Mock owner", kind: str = "PERSONAL") -> None:
        self.accounts.append({"name": name, "accountName": title, "type": kind, "role": "PRIMARY_OWNER"})
        self.places[name] = {}

    def add_place(self, name: str, account: str = "accounts/1", **data: Any) -> Place:
        place = Place({"name": name, "metadata": {"hasVoiceOfMerchant": True}} | data)
        self.places[account][name] = place
        return place

    def add_review(self, place: Place, number: str, stars: int, comment: str = "", **more: Any) -> dict[str, Any]:
        account, location = self._where(place)
        at = more.pop("at", self.clock())
        review = {
            "name": f"{account}/{location}/reviews/{number}",
            "reviewId": number,
            "reviewer": {"displayName": more.pop("author", "Mock Reviewer"), "isAnonymous": False},
            "starRating": STARS[stars - 1],
            "createTime": stamp(at),
            "updateTime": stamp(at),
        }
        review |= {"comment": comment} if comment else {}  # a rating without words has no comment at all
        place.reviews.append(review | more)
        return place.reviews[-1]

    def fail(self, path: str, status: int | None = 503, times: int = 1, **more: Any) -> None:
        self.faults.append(Fault(path, status, times, **more))

    def revoke_everything(self) -> None:
        """As when the owner removes the access in their Google account."""
        self.refresh_tokens.clear()
        self.access_tokens.clear()

    def calls(self, method: str, ending: str) -> int:
        return sum(r.method == method and r.url.path.endswith(ending) for r in self.requests)

    def _where(self, place: Place) -> tuple[str, str]:
        return next((a, n) for a, places in self.places.items() for n, one in places.items() if one is place)

    # --- Answering ---

    def handle(self, request: httpx.Request) -> httpx.Response:
        """The first part of the path is the name of the Google server: /oauth2.googleapis.com/token."""
        self.requests.append(request)
        host, _, path = request.url.path.lstrip("/").partition("/")
        path = "/" + path
        fault = next(
            (f for f in self.faults if f.times > 0 and f.path in path and f.method in (None, request.method)), None
        )
        if fault and fault.skip:
            fault.skip, fault = fault.skip - 1, None
        if fault:
            fault.times -= 1
            if not fault.after:
                return self._broken(fault, request)
        try:
            answer = self._answer(host, path, request)
        except Refusal as refusal:
            return self._refused(host, refusal)
        return self._broken(fault, request) if fault else answer

    def _broken(self, fault: Fault, request: httpx.Request) -> httpx.Response:
        if fault.status is None:
            raise httpx.ReadTimeout("The mock lost this answer on purpose", request=request)
        return self._refused("", Refusal(fault.status, fault.code, "On purpose", fault.details), fault.headers)

    @staticmethod
    def _refused(host: str, refusal: Refusal, headers: dict[str, str] | None = None) -> httpx.Response:
        if host == "oauth2.googleapis.com":
            body: dict[str, Any] = {"error": refusal.code, "error_description": refusal.message}
        else:
            body = {"error": {"code": refusal.status, "message": refusal.message, "status": refusal.code}}
            body["error"] |= {"details": refusal.details} if refusal.details else {}
        return httpx.Response(refusal.status, json=body, headers=headers)

    def _answer(self, host: str, path: str, request: httpx.Request) -> httpx.Response:
        query = {key: values for key, values in parse_qs(request.url.query.decode()).items()}
        if host == "accounts.google.com":
            return self._consent(request, query)
        if host == "oauth2.googleapis.com":
            form = {key: values[0] for key, values in parse_qs(request.content.decode()).items()}
            return self._token(form) if path == "/token" else self._revoke(form)
        self._check_access(request)
        body = json.loads(request.content) if request.content else {}
        for method, pattern, answer in ROUTES[host]:
            if request.method == method and (found := re.fullmatch(pattern, path)):
                return httpx.Response(200, json=answer(self, *found.groups(), query=query, body=body))
        raise Refusal(404, "NOT_FOUND", "No such method in this mock")

    # --- Sign-in ---

    def _consent(self, request: httpx.Request, query: dict[str, list[str]]) -> httpx.Response:
        asked = {key: values[0] for key, values in query.items()}
        for key, value in {
            "client_id": self.client_id,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "code_challenge_method": "S256",
        }.items():
            if asked.get(key) != value:
                raise Refusal(400, "INVALID_ARGUMENT", f"{key} is missing or wrong")
        back, state = asked["redirect_uri"], asked["state"]
        if "decision" not in asked:
            links = [
                (escape(f"{request.url}&decision={choice}"), label)
                for choice, label in (("allow", "Allow access"), ("deny", "Do not allow"))
            ]
            return httpx.Response(200, html=CONSENT_PAGE.format(*(part for link in links for part in link)))
        if asked["decision"] == "deny":
            refused = urlencode({"error": "access_denied", "state": state})
            return httpx.Response(302, headers={"Location": f"{back}?{refused}"})
        code = secrets.token_urlsafe(16)
        self.codes[code] = {"challenge": asked["code_challenge"], "redirect": back}
        answer = urlencode({"code": code, "state": state, "scope": SCOPE})
        return httpx.Response(302, headers={"Location": f"{back}?{answer}"})

    def _token(self, form: dict[str, str]) -> httpx.Response:
        if (form.get("client_id"), form.get("client_secret")) != (self.client_id, self.client_secret):
            raise Refusal(401, "invalid_client")
        if form.get("grant_type") == "authorization_code":
            saved = self.codes.pop(form.get("code", ""), None)
            digest = hashlib.sha256(form.get("code_verifier", "").encode()).digest()
            proof = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            if saved is None or saved["challenge"] != proof or saved["redirect"] != form.get("redirect_uri"):
                raise Refusal(400, "invalid_grant", "Bad code")
            refresh = f"mock-refresh-{secrets.token_urlsafe(12)}"
            self.refresh_tokens.add(refresh)
            return httpx.Response(200, json=self._access(refresh) | {"refresh_token": refresh})
        if form.get("refresh_token") not in self.refresh_tokens:
            raise Refusal(400, "invalid_grant", "Token has been expired or revoked.")
        return httpx.Response(200, json=self._access(form["refresh_token"]))

    def _access(self, refresh: str) -> dict[str, Any]:
        token = f"mock-access-{secrets.token_urlsafe(12)}"
        self.access_tokens[token] = (self.clock() + timedelta(seconds=3599), refresh)
        return {"access_token": token, "expires_in": 3599, "scope": SCOPE, "token_type": "Bearer"}

    def _revoke(self, form: dict[str, str]) -> httpx.Response:
        token = form.get("token", "")
        refresh = self.access_tokens[token][1] if token in self.access_tokens else token
        if refresh not in self.refresh_tokens:
            raise Refusal(400, "invalid_token")
        self.refresh_tokens.discard(refresh)
        self.access_tokens = {t: v for t, v in self.access_tokens.items() if v[1] != refresh}
        return httpx.Response(200, json={})

    def _check_access(self, request: httpx.Request) -> None:
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        end = self.access_tokens.get(token, (datetime.min.replace(tzinfo=UTC), ""))[0]
        if end <= self.clock():
            raise Refusal(401, "UNAUTHENTICATED", "Invalid credentials")

    # --- The APIs ---

    def _page(self, rows: list[dict], key: str, query: dict[str, list[str]], largest: int) -> dict[str, Any]:
        size = min(int(query.get("pageSize", [str(largest)])[0]), self.page_size or largest)
        if not 1 <= size <= largest:
            raise Refusal(400, "INVALID_ARGUMENT", "pageSize")
        start = int(query.get("pageToken", ["0"])[0])
        answer: dict[str, Any] = {key: rows[start : start + size]} if rows else {}
        return answer | ({"nextPageToken": str(start + size)} if start + size < len(rows) else {})

    def place(self, account: str | None, location: str) -> Place:
        for owner, places in self.places.items():
            if account in (None, owner) and location in places:
                return places[location]
        raise Refusal(404, "NOT_FOUND", "Requested entity was not found.")

    def _list_accounts(self, query: dict, body: dict) -> dict:
        return self._page(self.accounts, "accounts", query, 20)

    def _list_locations(self, account: str, query: dict, body: dict) -> dict:
        self._needs_a_mask(query)
        if account not in self.places:
            raise Refusal(404, "NOT_FOUND")
        return self._page([p.data for p in self.places[account].values()], "locations", query, 100)

    def _get_location(self, name: str, query: dict, body: dict) -> dict:
        self._needs_a_mask(query)
        return self.place(None, name).data

    def _google_updated(self, name: str, query: dict, body: dict) -> dict:
        self._needs_a_mask(query)
        place = self.place(None, name)
        return {"location": place.data | place.google_updates, "diffMask": ",".join(place.google_updates)}

    @staticmethod
    def _needs_a_mask(query: dict) -> None:
        if not query.get("readMask"):
            raise Refusal(400, "INVALID_ARGUMENT", "readMask is required")

    def _list_photos(self, account: str, location: str, query: dict, body: dict) -> dict:
        added = self.place(account, location).photos
        rows = [
            {"name": f"{account}/{location}/media/{n}", "mediaFormat": "PHOTO", "createTime": at}
            for n, at in enumerate(added)
        ]
        return self._page(rows, "mediaItems", query, 2500) | {"totalMediaItemCount": len(rows)}

    def _list_reviews(self, account: str, location: str, query: dict, body: dict) -> dict:
        place = self._verified(account, location)
        rows = sorted(place.reviews, key=lambda review: review["updateTime"], reverse=True)
        return self._page([public(r) for r in rows], "reviews", query, 50) | {"totalReviewCount": len(rows)}

    def _find_review(self, account: str, location: str, number: str) -> dict:
        for review in self._verified(account, location).reviews:
            if review["reviewId"] == number:
                return review
        raise Refusal(404, "NOT_FOUND")

    def _get_review(self, account: str, location: str, number: str, query: dict, body: dict) -> dict:
        review = self._find_review(account, location, number)
        seen = public(review)
        self._moderate(review)
        return json.loads(json.dumps(seen))

    def _moderate(self, review: dict) -> None:
        """The first look finds the reply waiting. The next one finds the result."""
        reply = review.get("reviewReply")
        if reply and reply.get("reviewReplyState") == "PENDING":
            reply["reviewReplyState"] = self.moderation
            if self.moderation == "REJECTED":
                reply["policyViolation"] = "ADVERTISING_AND_SOLICITATION"

    def _put_reply(self, account: str, location: str, number: str, query: dict, body: dict) -> dict:
        review = self._find_review(account, location, number)
        if set(body) != {"comment"} or not body["comment"].strip():
            raise Refusal(400, "INVALID_ARGUMENT", "A reply has a comment and nothing else")
        if len(body["comment"].encode()) > LONGEST_REPLY:
            raise Refusal(400, "INVALID_ARGUMENT", "comment is too long")
        review["reviewReply"] = {
            "comment": body["comment"],
            "updateTime": stamp(self.clock()),
            "reviewReplyState": "PENDING",
        }
        return dict(review["reviewReply"])

    def _verified(self, account: str, location: str) -> Place:
        place = self.place(account, location)
        if not place.verified:
            raise Refusal(403, "PERMISSION_DENIED", "The location is not verified")
        return place

    def _list_posts(self, account: str, location: str, query: dict, body: dict) -> dict:
        posts = self.place(account, location).posts
        return self._page([dict(post) for post in reversed(posts)], "localPosts", query, 100)

    def _get_post(self, account: str, location: str, number: str, query: dict, body: dict) -> dict:
        for post in self.place(account, location).posts:
            if post["name"].endswith(f"/{number}"):
                seen = dict(post)
                if post["state"] == "PROCESSING":
                    post["state"] = self.post_result
                return seen
        raise Refusal(404, "NOT_FOUND")

    def _create_post(self, account: str, location: str, query: dict, body: dict) -> dict:
        place = self._verified(account, location)
        check_post(body)
        self._count += 1
        name = f"{account}/{location}/localPosts/{self._count}"
        now = stamp(self.clock())
        post = body | {"name": name, "state": "PROCESSING", "createTime": now, "updateTime": now}
        post["searchUrl"] = f"https://mock.example/posts/{self._count}"
        place.posts.append(post)
        return dict(post)

    def _metrics(self, name: str, query: dict, body: dict) -> dict:
        place = self.place(None, name)
        first, last = (
            date(*(int(query[f"dailyRange.{end}.{part}"][0]) for part in ("year", "month", "day")))
            for end in ("startDate", "endDate")
        )
        series = []
        for metric in query["dailyMetrics"]:
            if metric not in place.metrics:
                continue  # Google has nothing to say about this metric here
            days = []
            for day, figure in sorted(place.metrics[metric].items()):
                at = date.fromisoformat(day)
                if first <= at <= last:
                    dated: dict[str, Any] = {"date": {"year": at.year, "month": at.month, "day": at.day}}
                    # In Google's JSON a zero is left out.
                    days.append(dated | ({"value": str(figure)} if figure else {}))
            series.append({"dailyMetric": metric, "timeSeries": {"datedValues": days}})
        return {"multiDailyMetricTimeSeries": [{"dailyMetricTimeSeries": series}]} if series else {}


def check_post(body: dict[str, Any]) -> None:
    """The rules for a post in Google's reference."""

    def refuse(why: str) -> None:
        raise Refusal(400, "INVALID_ARGUMENT", why)

    if unknown := set(body) - POST_FIELDS:
        refuse(f"unknown: {sorted(unknown)}")
    if body.get("topicType") not in TOPICS:
        refuse("topicType is required")
    if not body.get("summary", "").strip() or len(body["summary"]) > 1500:
        refuse("summary")
    if button := body.get("callToAction"):
        if button.get("actionType") not in BUTTONS:
            refuse("actionType")
        if (button["actionType"] == "CALL") == ("url" in button):
            refuse("url belongs to every button except CALL")
        if "url" in button and not re.fullmatch(r"https?://[^\s{}]+", button["url"]):
            refuse("url")
    if body["topicType"] in ("EVENT", "OFFER"):
        event = body.get("event") or {}
        if not event.get("title") or set(event.get("schedule") or {}) != INTERVAL:
            refuse("an event needs a title, both dates and both times")


def public(review: dict[str, Any]) -> dict[str, Any]:
    return review | ({"reviewReply": dict(review["reviewReply"])} if "reviewReply" in review else {})


def stamp(at: datetime) -> str:
    return at.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


A, L, ID = r"(accounts/[\w-]+)", r"(locations/[\w-]+)", r"([\w=-]+)"
ROUTES: dict[str, list[tuple[str, str, Callable[..., dict]]]] = {
    "mybusinessaccountmanagement.googleapis.com": [("GET", "/v1/accounts", MockGoogle._list_accounts)],
    "mybusinessbusinessinformation.googleapis.com": [
        ("GET", f"/v1/{A}/locations", MockGoogle._list_locations),
        ("GET", f"/v1/{L}", MockGoogle._get_location),
        ("GET", f"/v1/{L}:getGoogleUpdated", MockGoogle._google_updated),
    ],
    "businessprofileperformance.googleapis.com": [
        ("GET", f"/v1/{L}:fetchMultiDailyMetricsTimeSeries", MockGoogle._metrics)
    ],
    "mybusiness.googleapis.com": [
        ("GET", f"/v4/{A}/{L}/media", MockGoogle._list_photos),
        ("GET", f"/v4/{A}/{L}/reviews", MockGoogle._list_reviews),
        ("GET", f"/v4/{A}/{L}/reviews/{ID}", MockGoogle._get_review),
        ("PUT", f"/v4/{A}/{L}/reviews/{ID}/reply", MockGoogle._put_reply),
        ("GET", f"/v4/{A}/{L}/localPosts", MockGoogle._list_posts),
        ("GET", f"/v4/{A}/{L}/localPosts/{ID}", MockGoogle._get_post),
        ("POST", f"/v4/{A}/{L}/localPosts", MockGoogle._create_post),
    ],
}

CONSENT_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Mock sign-in</title>
<body style="font: 16px/1.5 system-ui; max-width: 32rem; margin: 15vh auto; padding: 0 1rem">
<h1>This is a mock, not Google</h1>
<p>LocalOps asks to manage the invented Business Profiles on this test server. Do not enter any real details.</p>
<p><a href="{0}">{1}</a></p><p><a href="{2}">{3}</a></p></body></html>"""
