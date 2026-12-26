"""Sends approved replies and posts to Google. No other code changes anything there.

A person has approved the text and has asked for it to be published. Everything is checked once more here, just before
it goes out. Each step is saved before the next one starts, so a crash or a lost answer never hides what may have
happened. After either of them this first looks at Google. If a reply is missing there, it is sent again, because a
reply replaces itself. A post is not: Google would show it twice, so then a person decides.
"""

import logging
import re
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from localops import clock, logs
from localops.approvals.actions import Refused, check_ready, lock_item, was_approved
from localops.approvals.checks import POSTS
from localops.approvals.publisher import REVIEWS_AND_POSTS, build_request
from localops.approvals.queue import current_version
from localops.approvals.target import digest, find_target
from localops.db.models import AuditEvent, PublishAttempt, PublishJob, WorkItem, WorkItemEvent, WorkItemVersion
from localops.db.session import session_scope
from localops.domain.enums import PublishState, WorkItemStatus
from localops.google.client import EXPLAINED, Google, GoogleError, Trouble
from localops.google.oauth import google_for
from localops.google.sync import keep_reviews
from localops.google.translate import to_review, without_account
from localops.settings import get_settings, load_config

P = PublishState
LEASE = timedelta(minutes=5)
STEPS = {P.WAITING: "check", P.SENDING: "send", P.SENT: "follow"}
# A reply without a state is one that customers see. A post without one is not.
REPLIES = {"PENDING": P.SENT, "REJECTED": P.REFUSED}
POST_STATES = {"LIVE": P.LIVE, "REJECTED": P.REFUSED}
UNEXPECTED = "Something unexpected went wrong in LocalOps. The logs say where"
UNSURE = "Google's answer was lost, so this may be on the profile or not. Look there before you publish it again"
GONE = "Google took it, but it is not there any more. Someone may have changed or deleted it on Google"


class Stop(Exception):
    """This must not be sent. The message tells a person why."""


class LeaseLost(Exception):
    """Another worker took over this job, or a person withdrew it."""


@dataclass(frozen=True)
class Claim:
    """The right to work on a job. A worker that takes it over gets another owner ID."""

    job_id: uuid.UUID
    owner: uuid.UUID
    state: PublishState


@dataclass(frozen=True)
class Order:
    """What has to be on Google in the end."""

    client_id: str
    where: str  # accounts/1/locations/2/reviews/3 for a reply, accounts/1/locations/2 for a post
    body: dict[str, Any]
    is_post: bool
    context: dict[str, Any]
    replaces: str | None
    google_name: str | None
    earlier: list[str] = field(default_factory=list)  # other texts of this item that may have reached Google

    @property
    def text(self) -> str:
        return self.body["summary" if self.is_post else "comment"]


@dataclass(frozen=True)
class Found:
    """Our text, on Google."""

    state: PublishState
    name: str
    why: str | None = None


# --- The queue ------------------------------------------------------------------------------------


def claim_next(session: Session) -> Claim | None:
    """Takes the job that is due the longest, or one whose worker stopped before it was done."""
    job = session.scalars(
        select(PublishJob)
        .where(
            PublishJob.mode == get_settings().google_mode,
            PublishJob.next_try_at <= clock.now(),
            or_(PublishJob.lease_until.is_(None), PublishJob.lease_until < clock.now()),
        )
        .order_by(PublishJob.next_try_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).one_or_none()
    if job is None:
        return None
    job.lease_until, job.lease_owner = clock.now() + LEASE, uuid.uuid4()
    return Claim(job.id, job.lease_owner, P(job.status))


@contextmanager
def _as_owner(mine: Claim) -> Iterator[tuple[Session, PublishJob, WorkItem]]:
    """Every save goes through here. The item is locked first and then the job, as when a person acts on them."""
    with session_scope() as session:
        job = session.get(PublishJob, mine.job_id)
        item = lock_item(session, job.work_item_id) if job else None
        if job is None or item is None:
            raise LeaseLost
        session.refresh(job, with_for_update=True)
        if job.lease_owner != mine.owner:
            raise LeaseLost
        yield session, job, item


def work_on(mine: Claim) -> None:
    """Takes a job one step further: send it, look for it after a lost answer, or see what Google decided."""
    work = {P.WAITING: _send, P.SENDING: _look, P.SENT: _follow}[mine.state]
    try:
        try:
            work(mine)
        except (Stop, Refused) as no:
            _end(mine, P.FAILED, str(no))
        except GoogleError as error:
            _google_failed(mine, error.trouble)
        except LeaseLost:
            raise
        except Exception as error:
            logs.unexpected("publish_error", error)
            _try_later(mine, "unexpected", UNEXPECTED)
    except LeaseLost:
        logs.event("publish_taken_over", logging.WARNING)


# --- Sending --------------------------------------------------------------------------------------


def _send(mine: Claim) -> None:
    with _as_owner(mine) as (session, job, item):
        order = _check(session, job, item)
    with google_for(order.client_id) as api:
        found = _find_post(api, order) if order.is_post else _find_reply(api, order, before_sending=True)
        if found is None:
            with _as_owner(mine) as (session, job, item):
                _check(session, job, item)  # again, because Google may have taken a while to answer
                job.status, job.sent_at, job.lease_until = P.SENDING, clock.now(), clock.now() + LEASE
                _note(session, job, "send", "started")
            found = _change(api, order)
    _arrived(mine, found)


def _change(api: Google, order: Order) -> Found:
    if order.is_post:
        return _seen_post(api.create_post(order.where, order.body))
    api.reply(order.where, order.text)
    return Found(P.SENT, without_account(order.where))


def _check(session: Session, job: PublishJob, item: WorkItem) -> Order:
    """The last gate. It trusts nothing that was true when the person pressed Publish."""
    version = current_version(session, item)
    approved = item.status == WorkItemStatus.PUBLISHING and was_approved(session, item, job.version_no)
    if not approved or version.version_no != job.version_no:
        raise Stop("This version is no longer the approved one")
    check_ready(session, item, version)
    target = find_target(session, item)
    if target.problem:
        raise Stop(target.problem)
    request = build_request(item, version, target)
    if any(request[key] != job.request[key] for key in ("method", "url", "body")):
        raise Stop("The client's records have changed since then. Check the request and publish it again")
    if item.type in POSTS and date.fromisoformat(version.payload["post_date"]) != clock.today():
        raise Stop("The day of this post has passed. Reopen it and choose another date")
    return _order(session, job, item)


def _order(session: Session, job: PublishJob, item: WorkItem) -> Order:
    sent = select(PublishJob.version_no).where(PublishJob.work_item_id == item.id, PublishJob.sent_at.is_not(None))
    earlier = select(WorkItemVersion.payload["text"].astext).where(
        WorkItemVersion.work_item_id == item.id,
        WorkItemVersion.version_no.in_(sent),
        WorkItemVersion.version_no != job.version_no,
    )
    return Order(
        client_id=item.client_id,
        where=job.request["url"].removeprefix(f"{REVIEWS_AND_POSTS}/").rpartition("/")[0],
        body=job.request["body"],
        is_post=item.type in POSTS,
        context=item.context,
        replaces=job.replaces,
        google_name=job.google_name,
        earlier=list(session.scalars(earlier)),
    )


# --- Looking at Google ----------------------------------------------------------------------------


def _same(one: str, other: str) -> bool:
    return one.split() == other.split()


def _find_reply(api: Google, order: Order, before_sending: bool = False) -> Found | None:
    data = api.review(order.where)
    seen = to_review(data)
    with session_scope() as session:
        keep_reviews(session, [seen])  # so that the person sees what is on Google now
    if before_sending and (seen["text"], seen["rating"]) != (order.context["text"], order.context["rating"]):
        raise Stop("The reviewer has changed this review. Read from Google again, then decide about the new one")
    reply = seen["reply_text"]
    if reply and _same(reply, order.text):
        why = data["reviewReply"].get("policyViolation")
        return Found(REPLIES.get(seen["reply_state"], P.LIVE), seen["google_name"], why)
    if before_sending and seen["replied"] and digest(reply) != order.replaces:
        raise Stop("There is another reply on Google. Publish again and choose to replace it, or leave it as it is")
    return None


def _find_post(api: Google, order: Order) -> Found | None:
    posts = list(api.posts(order.where))
    if ours := [post for post in posts if _same(post.get("summary", ""), order.text)]:
        shown = [post for post in ours if post.get("state") != "REJECTED"]
        return _seen_post((shown or ours)[0])
    if any(_same(post.get("summary", ""), text) for post in posts for text in order.earlier):
        raise Stop("An earlier version of this post is on Google. Delete it there, or reject this one")
    return None


def _seen_post(post: dict[str, Any]) -> Found:
    return Found(POST_STATES.get(post.get("state"), P.SENT), without_account(post["name"]))


def _look(mine: Claim) -> None:
    """An answer was lost, or a worker stopped halfway. What does Google have?"""
    order = _known(mine)
    with google_for(order.client_id) as api:
        found = _find_post(api, order) if order.is_post else _find_reply(api, order)
    if found:
        return _arrived(mine, found)
    if order.is_post:
        return _try_later(mine, "not_there", EXPLAINED[Trouble.UNCLEAR])
    with _as_owner(mine) as (_, job, _):
        job.status = P.WAITING  # it is certain that Google does not have it, so it may be sent again
    _try_later(mine, "not_there", EXPLAINED[Trouble.BUSY])


def _follow(mine: Claim) -> None:
    """Google has it. Do customers see it?"""
    order = _known(mine)
    with google_for(order.client_id) as api:
        if order.is_post:
            account = order.where.partition("/locations/")[0]
            found = _seen_post(api.post(f"{account}/{order.google_name}"))
        else:
            found = _find_reply(api, order)
    if found is None:
        raise Stop(GONE)
    _arrived(mine, found)


def _known(mine: Claim) -> Order:
    with _as_owner(mine) as (session, job, item):
        return _order(session, job, item)


# --- Saving what happened -------------------------------------------------------------------------


def _arrived(mine: Claim, found: Found) -> None:
    if found.state is P.REFUSED:
        code = found.why if found.why and re.fullmatch(r"[A-Z_]{1,60}", found.why) else None
        because = f" ({code.replace('_', ' ').lower()})" if code else ""
        return _end(mine, P.REFUSED, f"Google checked this and turned it down{because}. Change the text", found.name)
    if found.state is P.LIVE:
        return _end(mine, P.LIVE, None, found.name)
    with _as_owner(mine) as (session, job, item):
        _note(session, job, STEPS[P(job.status)], "not_decided" if job.status == P.SENT else "accepted")
        if job.status != P.SENT:
            job.status, job.sent_at, job.tries = P.SENT, job.sent_at or clock.now(), 0
            _history(session, job, item, "sent", item.status, None)
        job.google_name, job.problem = found.name, None
        _see_result_later(session, job, item)


def _google_failed(mine: Claim, trouble: Trouble) -> None:
    with _as_owner(mine) as (session, job, item):
        status = P(job.status)
        if status is P.SENDING and mine.state is P.WAITING and trouble is not Trouble.UNCLEAR:
            status = job.status = P.WAITING  # Google answered, and did nothing
        if status is P.SENT and trouble is not Trouble.NOT_FOUND:
            _note(session, job, "follow", trouble)
            return _see_result_later(session, job, item)
    if status is P.SENT:
        return _end(mine, P.FAILED, GONE, result=trouble)
    if status is P.WAITING and trouble is not Trouble.BUSY:
        return _end(mine, P.FAILED, EXPLAINED[trouble], result=trouble)
    _try_later(mine, trouble, EXPLAINED[trouble])


def _try_later(mine: Claim, result: str, problem: str) -> None:
    """A few more tries, with longer and longer pauses. Then a person has to look."""
    waits = load_config("google")["publishing"]["try_again_after_minutes"]
    with _as_owner(mine) as (session, job, item):
        if job.status == P.SENT:
            _note(session, job, "follow", result)
            return _see_result_later(session, job, item)
        if job.tries < len(waits):
            _note(session, job, STEPS[P(job.status)], result)
            job.next_try_at, job.problem = clock.now() + timedelta(minutes=waits[job.tries]), problem
            job.tries += 1
            job.lease_until = job.lease_owner = None
            return
        unsure = job.status == P.SENDING
    _end(mine, P.UNCLEAR if unsure else P.FAILED, UNSURE if unsure else problem, result=result)


def _see_result_later(session: Session, job: PublishJob, item: WorkItem) -> None:
    config = load_config("google")["publishing"]
    if clock.now() - job.sent_at > timedelta(days=config["wait_for_result_days"]):
        days = config["wait_for_result_days"]
        return _close(session, job, item, P.UNCLEAR, f"Google has not decided about this for {days} days")
    waits = config["see_result_after_minutes"]
    job.next_try_at = clock.now() + timedelta(minutes=waits[min(job.tries, len(waits) - 1)])
    job.tries += 1
    job.lease_until = job.lease_owner = None


def _end(
    mine: Claim, state: PublishState, problem: str | None, name: str | None = None, result: str | None = None
) -> None:
    with _as_owner(mine) as (session, job, item):
        _note(session, job, STEPS[P(job.status)], result or state)
        job.google_name = name or job.google_name
        _close(session, job, item, state, problem)


def _close(session: Session, job: PublishJob, item: WorkItem, state: PublishState, problem: str | None) -> None:
    before, live = item.status, state is P.LIVE
    job.status, job.problem, job.finished_at = state, problem, clock.now()
    job.next_try_at = job.lease_until = job.lease_owner = None
    if item.status == WorkItemStatus.PUBLISHING:
        item.status = WorkItemStatus.PUBLISHED if live else WorkItemStatus.PUBLISH_FAILED
    _history(session, job, item, "published" if live else "publish_failed", before, problem)
    what = {"work_item": str(item.id), "version": job.version_no, "mode": job.mode, "result": state}
    session.add(AuditEvent(user_id=job.created_by, client_id=item.client_id, action="publish_ended", detail=what))


def _history(session: Session, job: PublishJob, item: WorkItem, action: str, before: str, reason: str | None) -> None:
    """LocalOps did this, so there is no user. Who asked for it is in the event before."""
    session.add(
        WorkItemEvent(
            work_item_id=item.id,
            action=action,
            from_status=before,
            to_status=item.status,
            from_version=job.version_no,
            to_version=job.version_no,
            reason=reason,
            run_id=item.run_id,
        )
    )


def _note(session: Session, job: PublishJob, step: str, result: str) -> None:
    session.add(PublishAttempt(job_id=job.id, step=step, result=result))
    fine = result in ("started", "accepted", "not_decided", P.LIVE)
    logs.once_saved(
        session,
        "publishing",
        logging.INFO if fine else logging.WARNING,
        work_item=job.work_item_id,
        version=job.version_no,
        action=step,
        state=result,
    )


def work_forever(idle_seconds: float = 2.0) -> None:
    """Runs beside the worker's other work, so a long AI run does not hold up a reply."""
    logs.event("publisher_ready")
    while True:
        try:
            with session_scope() as session:
                mine = claim_next(session)
            if mine:
                work_on(mine)
                continue
        except Exception as error:  # this thread must outlive a database that is away for a moment
            logs.unexpected("publisher_error", error)
        time.sleep(idle_seconds)
