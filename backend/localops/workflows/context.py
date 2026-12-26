"""Everything a run's steps share: the data, the matches, and access to the model."""

import logging
import uuid
from collections.abc import Iterator, MutableMapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from localops import logs
from localops.content.offers import expected_special_hours, parse_offer
from localops.db.models import AnalysisCache, LlmCall, WorkflowRun
from localops.db.session import session_scope
from localops.domain.enums import Workflow
from localops.domain.models import Client, Location, OfferSpec, Review
from localops.ingest.snapshot import Snapshot
from localops.listings.match import match_all
from localops.llm.gateway import Budget, CallContext, CallRecord, Gateway, Transport
from localops.settings import load_config


class StoredAnswers(MutableMapping[str, dict[str, Any]]):
    """The model's earlier answers, kept in the database and shared by all runs.

    An answer about a review from Google quotes it, so it is marked and later deleted: see google/expiry.py.
    """

    def __init__(self, google_client_id: str | None = None) -> None:
        self.google_client_id = google_client_id

    def __getitem__(self, key: str) -> dict[str, Any]:
        with session_scope() as session:
            row = session.get(AnalysisCache, key)
            if row is None:
                raise KeyError(key)
            return row.payload

    def __setitem__(self, key: str, value: dict[str, Any]) -> None:
        with session_scope() as session:
            row = {"key": key, "payload": value, "google_client_id": self.google_client_id}
            session.execute(insert(AnalysisCache).values(row).on_conflict_do_nothing())

    def __delitem__(self, key: str) -> None:
        with session_scope() as session:
            session.execute(delete(AnalysisCache).where(AnalysisCache.key == key))

    def __iter__(self) -> Iterator[str]:
        with session_scope() as session:
            return iter(session.scalars(select(AnalysisCache.key)).all())

    def __len__(self) -> int:
        with session_scope() as session:
            return session.scalar(select(func.count()).select_from(AnalysisCache)) or 0


def record_call(call: CallRecord) -> None:
    """Saved straight away in its own transaction, so a step that fails later still shows its cost."""
    logs.event(
        "ai_call",
        logging.INFO if call.success else logging.WARNING,
        client_id=call.context.client_id,
        run_id=call.context.run_id,
        task=call.task,
        model=call.model,
        prompt=call.prompt_version,
        ms=call.latency_ms,
        attempt=call.attempt,
        retries=call.sdk_retries,
        input_tokens=call.usage.input_tokens,
        output_tokens=call.usage.output_tokens,
        cost_usd=float(call.cost_usd),
        error=call.error_type,
    )
    with session_scope() as session:
        session.add(
            LlmCall(
                run_id=call.context.run_id,
                client_id=call.context.client_id,
                location_id=call.context.location_id,
                subject_id=call.context.subject_id,
                workflow=call.context.workflow,
                is_rewrite=call.context.is_rewrite,
                task=call.task,
                provider=call.provider,
                model=call.model,
                prompt_version=call.prompt_version,
                provider_request_id=call.request_id,
                input_tokens=call.usage.input_tokens,
                output_tokens=call.usage.output_tokens,
                cache_read_tokens=call.usage.cache_read_tokens,
                cache_write_tokens=call.usage.cache_write_tokens,
                estimated_cost_usd=call.cost_usd,
                latency_ms=call.latency_ms,
                attempt=call.attempt,
                sdk_retries=call.sdk_retries,
                success=call.success,
                error_type=call.error_type,
            )
        )


def total_left() -> Decimal:
    """What is left of the limit on all AI spending, across every run, edit and evaluation, right now."""
    with session_scope() as session:
        spent = session.scalar(select(func.sum(LlmCall.estimated_cost_usd))) or Decimal(0)
    return Decimal(str(load_config("models")["total_budget_usd"])) - spent


@dataclass
class RunContext:
    run_id: uuid.UUID
    client: Client
    as_of: date
    parts: list[str]
    snapshot: Snapshot
    gateway: Gateway | None
    answers: MutableMapping[str, dict[str, Any]] | None = None

    def __post_init__(self) -> None:
        if self.answers is None:
            self.answers = StoredAnswers(self.client.client_id if self.snapshot.google else None)
        self.specs: dict[str, OfferSpec] = {o.offer_id: parse_offer(o) for o in self.snapshot.offers}
        self.special_hours = expected_special_hours(list(self.specs.values()))
        # Matching looks at every client's locations, so a listing cannot be claimed by the wrong one.
        google = self.snapshot.google
        self.matches = match_all(
            self.snapshot.listings, self.snapshot.locations, self.special_hours, google.confirmed if google else None
        )
        self.locations: dict[str, Location] = {
            loc.location_id: loc for loc in self.snapshot.locations if loc.client_id == self.client.client_id
        }
        self.location_of = {m.listing_id: m.location_id for m in self.matches if m.location_id in self.locations}
        self.reviews: dict[str, Review] = {
            r.review_id: r for r in self.snapshot.reviews if r.listing_id in self.location_of
        }

    @property
    def ai(self) -> Gateway:
        if self.gateway is None:
            raise RuntimeError("This run was started without AI access")
        return self.gateway

    def call(self, workflow: Workflow, subject_id: str, location_id: str | None = None) -> CallContext:
        return CallContext(self.run_id, self.client.client_id, location_id, subject_id, workflow)


def load_context(run_id: uuid.UUID, transport: Transport | None) -> RunContext:
    with session_scope() as session:
        run = session.get_one(WorkflowRun, run_id)
        snapshot = Snapshot(session, run.client_id)
        spent = session.scalar(select(func.sum(LlmCall.estimated_cost_usd)).where(LlmCall.run_id == run_id))
        gateway = None
        if transport is not None:
            gateway = Gateway(transport, record_call, Budget(run.budget_usd - (spent or 0), total_left))
        return RunContext(run_id, snapshot.clients[run.client_id], run.as_of, run.parts, snapshot, gateway)
