"""A small invented client in the test database, and a model that answers sensibly for it."""

import json
import random
from datetime import UTC, date, datetime, timedelta

from localops.ingest.snapshot import save_snapshot
from localops.llm.gateway import LlmFailure
from tests.factories import AS_OF, client, listing, location, offer, other_location, review
from tests.fakes import FakeTransport

SECOND_CLIENT = {"client_id": "T2", "client_name": "Slate Books", "escalation_contact": "ops2@example.test"}
WORDS = [
    "amber",
    "birch",
    "cedar",
    "delta",
    "ember",
    "fjord",
    "grove",
    "hazel",
    "indigo",
    "juniper",
    "kelp",
    "lilac",
    "maple",
    "nectar",
    "olive",
    "pearl",
]


def source_rows() -> dict[str, list[dict]]:
    day = datetime.combine(AS_OF, datetime.min.time(), UTC)
    shop = location(
        location_id="T2-01",
        client_id="T2",
        name="Slate Books – Lakeside",
        address="7 Park Street, Lakeside, Bengaluru 560903",
        phone="+91 80 5550 0009",
        website="https://slatebooks.example/lakeside",
    )
    reviews = [
        review(review_id="r-praise-1", author="Asha One", posted_at=day - timedelta(days=2)),
        review(review_id="r-praise-2", author="Ravi Two", posted_at=day - timedelta(days=3)),
        review(review_id="r-done", author="Old Friend", posted_at=day - timedelta(days=5), replied=True),
        review(review_id="r-nail", rating=1, text="There was a nail in my roll.", posted_at=day - timedelta(days=1)),
        review(review_id="r-empty", rating=4, text="", posted_at=day - timedelta(days=9)),
        review(review_id="r-other", listing_id="ggl-9b2c", text="Great shelf of maps.", posted_at=day),
    ]
    rows = {
        "clients": [client(), client(**SECOND_CLIENT)],
        "locations": [location(), other_location(), shop],
        "listings": [
            listing(phone="+91 80 5550 7777"),
            listing(
                listing_id="ggl-9b2c", name=shop.name, address=shop.address, phone=shop.phone, website=shop.website
            ),
        ],
        "reviews": reviews,
        "offers": [offer(), offer(offer_id="of-2", client_id="T2", location_ids=["T2-01"], title="Map week")],
    }
    return {name: [item.model_dump() for item in items] for name, items in rows.items()}


def load_world(db) -> None:
    with db() as session:
        save_snapshot(session, source_rows())


class SensibleModel(FakeTransport):
    """Answers every task. `failures` maps a task name to errors to raise first.

    `objections` maps a phrase to the kind of problem the meaning check reports when it sees it.
    The meaning check never answers for a text that contains `no_answer_for`.
    Every text starts with `opening`, so that a later run can be made to choose other words.
    """

    def __init__(self, failures: dict[str, list[str]] | None = None) -> None:
        super().__init__(self._reply)
        self.failures = failures or {}
        self.objections: dict[str, str] = {}
        self.no_answer_for: str | None = None
        self.opening = ""

    def tasks(self) -> list[str]:
        return [self._task(call) for call in self.calls]

    @staticmethod
    def _task(request: dict) -> str:
        properties = request["schema"]["properties"]
        for field, task in {
            "evidence": "classify",
            "verdicts": "check",
            "replies": "reply",
            "posts": "posts",
            "conditions": "offer",
        }.items():
            if field in properties:
                return task
        raise AssertionError("unknown request")

    def _reply(self, request: dict):
        task = self._task(request)
        if self.failures.get(task):
            return LlmFailure(self.failures[task].pop(0), "scripted failure")
        user = request["user"]
        if task == "classify":
            user = user[user.index("<review>") :]
        block = user.split(">\n", 1)[1].split("\n</", 1)[0]
        data = json.loads(block)
        if task == "classify":
            danger = "nail" in data["text"]
            intent = "safety_incident" if danger else "praise"
            return {
                "evidence": [{"quote": data["text"], "intent": intent}],
                "intents": [intent],
                "primary_theme": "safety_legal" if danger else "product_quality",
                "tone": "negative" if danger else "positive",
                "language": "english",
                "certainty": "clear",
                "uncertainty_reason": None,
                "summary": "A summary.",
            }
        if task == "check":
            if self.no_answer_for and any(self.no_answer_for in item["text"] for item in data["items"]):
                return LlmFailure("timeout", "scripted failure")
            return {"verdicts": [self._verdict(item) for item in data["items"]]}
        if task == "offer":
            return {"kind": "promotion", "days": "every_day", "conditions": []}
        if task == "reply":
            return {"replies": [self._unique("Thank you.", f"{n} {user}") for n in range(data["drafts_needed"])]}
        return {
            "posts": [
                {"id": p["id"], "text": self._unique("Hello {area}. {offer_terms} Valid {dates}.", str(p))}
                for p in data["posts"]
            ]
        }

    def _verdict(self, item: dict) -> dict:
        kind = next((kind for phrase, kind in self.objections.items() if phrase in item["text"]), None)
        return {"id": item["id"], "ok": kind is None, "kind": kind, "what_to_change": kind and "Say it differently"}

    def _unique(self, text: str, seed: str) -> str:
        """Words that depend on the request alone, so the order in which threads ask changes nothing."""
        words = random.Random(seed).sample(WORDS, 8)  # noqa: S311  (not a secret)
        return f"{self.opening}{' '.join(words[:4]).capitalize()}. {text} {' '.join(words[4:]).capitalize()}."


EDITED_SALE = "Riverside, look here. Up to 30% off selected rye loaves. Valid 28 December to 10 January."
NEW_YEAR = date(2027, 1, 1)
