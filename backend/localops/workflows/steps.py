"""What each step of a run does.

A step works out its result without holding a database transaction, then returns a `save` function.
The runner calls `save` in the same transaction that marks the step as done, so a step is either
fully saved or not saved at all.

When Claude does not answer, a step still saves what a person can work with, and puts the kind of
failure under "failure" in its result. The runner then marks the step as failed, so the run cannot
look finished, and resuming the run does the step again.
"""

import hashlib
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from localops.approvals.queue import Proposal, propose, retire_unproposed, texts_in_queue
from localops.content.copy import (
    MAX_POSTS_PER_CALL,
    PostDraft,
    cta_for,
    group_slots,
    post_to_check,
    shared_wording,
    write_posts,
)
from localops.content.copy import key as post_key
from localops.content.facts import facts_for
from localops.content.offers import missing_details, words_for_an_ai
from localops.content.read_offer import cross_check
from localops.content.schedule import build_plan
from localops.db.models import (
    AdvisoryRow,
    AuditFinding,
    ListingMatchRow,
    ListingScoreRow,
    LocationSummary,
    OfferSpecRow,
    PlannedPost,
    PostExclusion,
    ReviewAnalysis,
    WorkflowStep,
)
from localops.db.session import session_scope
from localops.domain.enums import (
    Decision,
    OfferKind,
    Part,
    RiskLevel,
    StepStatus,
    Theme,
    Workflow,
    WorkItemStatus,
    WorkItemType,
)
from localops.domain.models import Advisory, Finding, PostSlot, Review
from localops.domain.wording import spoken_date
from localops.listings.audit import audit
from localops.llm.gateway import LlmFailure
from localops.reviews.classify import Analysis, analyse
from localops.reviews.reply import (
    Draft,
    Group,
    draft_replies,
    group_reviews,
    places_of,
    reply_to_check,
    shared_phones,
)
from localops.reviews.summary import summarise
from localops.validation.meaning import NOT_CHECKED, checked_with
from localops.validation.text import Problem, brand_rules, find_repeats
from localops.workflows.context import RunContext

Save = Callable[[Session], dict[str, Any]]
FINISH_STAGE = 99
# Trying again will not help with these.
PERMANENT = {"refused", "budget_reached", "total_budget_reached", "ai_disabled"}
# These would fail every call in the run, so the run should say so instead of guessing.
FATAL = {"authentication", "not_configured", "http_403"}
NO_DRAFT = Problem("no_draft", "The AI could not write this. Please write it by hand")
UNFINISHED = {NO_DRAFT.code, NOT_CHECKED}


class RetryLater(Exception):
    """A temporary problem. The runner tries the step again after a pause."""


@dataclass
class NewStep:
    key: str
    kind: str
    stage: int
    subject: dict[str, Any] = field(default_factory=dict)


def first_steps(ctx: RunContext) -> list[NewStep]:
    steps = []
    if Part.GOOGLE in ctx.parts:
        steps.append(NewStep("google_locations", "google_locations", 1))
    if Part.LISTINGS in ctx.parts:
        steps.append(NewStep("audit", "audit", 1))
    if Part.REVIEWS in ctx.parts:
        same: dict[tuple[int, str], list[str]] = defaultdict(list)
        for review in ctx.reviews.values():
            same[(review.rating, review.text)].append(review.review_id)
        for (rating, text), ids in same.items():
            steps.append(NewStep(f"classify:{_digest(rating, text)}", "classify", 1, {"review_ids": ids}))
        steps += [NewStep("plan_replies", "plan_replies", 2), NewStep("summarise", "summarise", 2)]
    if Part.CONTENT in ctx.parts:
        steps.append(NewStep("plan_posts", "plan_posts", 1))
    return [*steps, NewStep("finish", "finish", FINISH_STAGE)]


def _give_up_or_retry(failure: str, last_try: bool) -> None:
    if failure in FATAL:
        raise LlmFailure(failure, "Claude cannot be reached with the current settings")
    if failure not in PERMANENT and not last_try:
        raise RetryLater(failure)


def _digest(*parts: Any) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12]


def add_steps(session: Session, ctx: RunContext, steps: list[NewStep]) -> None:
    """Steps that already exist are left alone, so planning again after a resume is safe."""
    if steps:
        rows = [
            {"run_id": ctx.run_id, "step_key": s.key, "kind": s.kind, "stage": s.stage, "subject": s.subject}
            for s in steps
        ]
        session.execute(insert(WorkflowStep).values(rows).on_conflict_do_nothing())


def _save_advisories(session: Session, ctx: RunContext, part: Part, advisories: list[Advisory]) -> None:
    """Takes the place of what an earlier try of the same step has asked."""
    session.execute(delete(AdvisoryRow).where(AdvisoryRow.run_id == ctx.run_id, AdvisoryRow.part == part))
    session.add_all(AdvisoryRow(run_id=ctx.run_id, part=part, **a.model_dump()) for a in advisories)


# --- Listings -------------------------------------------------------------------------------------


def audit_step(ctx: RunContext, subject: dict[str, Any], last_try: bool) -> Save:
    client_id = ctx.client.client_id
    data = ctx.snapshot
    result = audit(data.listings, data.locations, data.reviews, ctx.special_hours, ctx.as_of, data.google)
    findings = [f for f in result.findings if f.client_id == client_id]
    unplaced = [m.listing_id for m in result.matches if m.location_id is None]

    def save(session: Session) -> dict[str, Any]:
        for match in result.matches:
            if match.location_id in ctx.locations:
                values = match.model_dump() | {"client_id": client_id}
                session.add(ListingMatchRow(run_id=ctx.run_id, **values))
        for finding in findings:
            session.add(AuditFinding(run_id=ctx.run_id, finding_key=finding.key, **finding.model_dump()))
            propose(session, ctx.run_id, _fix_proposal(ctx, finding))
        for score in result.scores:
            if score.client_id == client_id:
                session.add(ListingScoreRow(run_id=ctx.run_id, **score.model_dump()))
        questions = [a for a in result.advisories if a.client_id == client_id]
        _save_advisories(session, ctx, Part.LISTINGS, questions)
        # A listing that fits no location is also a finding, for the client it most resembles.
        return {"findings": len(findings), "listings_without_a_location": unplaced}

    return save


def _fix_proposal(ctx: RunContext, finding: Finding) -> Proposal:
    issue = finding.issue_type.value.replace("_", " ").capitalize()
    return Proposal(
        type=WorkItemType.LISTING_FIX,
        subject_key=finding.key,
        client_id=finding.client_id,
        location_id=finding.location_id,
        title="Listing that fits no location"
        if finding.evidence.get("fits_no_location")
        else f"{issue}: {ctx.locations[finding.location_id].area}",
        lane=finding.severity,
        payload={"correct_value": finding.correct_value, "suggested_fix": finding.suggested_fix},
        context=finding.model_dump(mode="json")
        | {
            "official": ctx.locations[finding.location_id].model_dump(
                include={"name", "address", "phone", "website", "hours", "categories"}
            )
        },
    )


# --- Reviews --------------------------------------------------------------------------------------


def classify_step(ctx: RunContext, subject: dict[str, Any], last_try: bool) -> Save:
    """One step reads one distinct review. Identical reviews share the reading, not the reply."""
    reviews = [ctx.reviews[review_id] for review_id in subject["review_ids"]]
    first = reviews[0]
    result = analyse(
        business={"name": ctx.client.client_name, "type": brand_rules(ctx.client.client_id)["business_type"]},
        rating=first.rating,
        text=first.text,
        gateway=ctx.ai,
        context=ctx.call(Workflow.REVIEWS, first.review_id, ctx.location_of[first.listing_id]),
        cache=ctx.answers,
    )
    if result.failure:
        _give_up_or_retry(result.failure, last_try)

    def save(session: Session) -> dict[str, Any]:
        mine = ReviewAnalysis.review_id.in_(subject["review_ids"])
        session.execute(delete(ReviewAnalysis).where(ReviewAnalysis.run_id == ctx.run_id, mine))
        for number, review in enumerate(reviews):
            session.add(
                ReviewAnalysis(
                    run_id=ctx.run_id,
                    review_id=review.review_id,
                    client_id=ctx.client.client_id,
                    location_id=ctx.location_of[review.listing_id],
                    decision=result.decision,
                    risk_level=result.risk_level,
                    primary_theme=result.primary_theme,
                    intents=result.intents,
                    language=result.language,
                    evidence=result.evidence,
                    rule_signals=result.signals,
                    reason=result.reason,
                    decided_by=result.decided_by,
                    model=result.model,
                    prompt_version=result.prompt_version,
                    reused=result.reused or number > 0,
                    trace=result.trace,
                )
            )
        return {"reviews": len(reviews), "decision": result.decision, "failure": result.failure}

    return save


def load_analyses(session: Session, run_id: Any) -> dict[str, Analysis]:
    rows = session.scalars(select(ReviewAnalysis).where(ReviewAnalysis.run_id == run_id))
    return {
        row.review_id: Analysis(
            decision=Decision(row.decision),
            risk_level=RiskLevel(row.risk_level or RiskLevel.MEDIUM),
            primary_theme=Theme(row.primary_theme),
            intents=row.intents,
            reason=row.reason,
            decided_by=row.decided_by,
            language=row.language,
            evidence=row.evidence,
            signals=row.rule_signals,
            model=row.model,
            prompt_version=row.prompt_version,
            reused=row.reused,
            failure=row.trace.get("failure"),
            trace=row.trace,
        )
        for row in rows
    }


def plan_replies_step(ctx: RunContext, subject: dict[str, Any], last_try: bool) -> Save:
    def save(session: Session) -> dict[str, Any]:
        analyses = load_analyses(session, ctx.run_id)
        unreplied = [r for r in ctx.reviews.values() if not r.replied and r.review_id in analyses]
        places = places_of(unreplied, ctx.location_of, ctx.locations)
        groups = group_reviews(ctx.client, [(r, analyses[r.review_id]) for r in unreplied], places)
        seen: Counter[tuple] = Counter()
        steps = []
        for group in groups:
            same = (group.decision, group.theme, group.rating, group.text)
            # Replies to the same words are written one batch after another, so each can avoid the last.
            stage = 3 + seen[same]
            seen[same] += 1
            ids = [review.review_id for review in group.reviews]
            steps.append(NewStep(f"reply:{_digest(*ids)}", "reply", stage, {"review_ids": ids}))
        add_steps(session, ctx, steps)
        return {"unreplied": len(unreplied), "requests": len(steps)}

    return save


def reply_step(ctx: RunContext, subject: dict[str, Any], last_try: bool) -> Save:
    reviews = [ctx.reviews[review_id] for review_id in subject["review_ids"]]
    with session_scope() as session:
        analyses = load_analyses(session, ctx.run_id)
        existing = texts_in_queue(session, ctx.client.client_id, [WorkItemType.REVIEW_REPLY])
    analysis = analyses[reviews[0].review_id]
    others = {k: v for k, v in existing.items() if k not in subject["review_ids"]}
    group = Group(
        ctx.client,
        analysis.decision,
        analysis.primary_theme,
        reviews[0].rating,
        reviews[0].text,
        tuple(reviews),
        places_of(reviews, ctx.location_of, ctx.locations),
    )
    try:
        drafts = draft_replies(group, ctx.ai, ctx.call(Workflow.REPLIES, reviews[0].review_id), others)
        failed = analysis.failure or _unchecked(drafts)
    except LlmFailure as failure:
        _give_up_or_retry(failure.kind, last_try)
        drafts, failed = [Draft(review.review_id, "", [NO_DRAFT]) for review in reviews], failure.kind

    def save(session: Session) -> dict[str, Any]:
        names = [review.author.split()[0] for review in ctx.reviews.values() if review.author.split()]
        _save_drafts(
            session,
            ctx,
            [WorkItemType.REVIEW_REPLY],
            {draft.review_id: draft for draft in drafts},
            [*names, *shared_phones(ctx.locations.values())],
            lambda draft: _reply_proposal(ctx, analyses[draft.review_id], draft),
        )
        return {"drafts": len(drafts), "with_problems": sum(bool(d.problems) for d in drafts), "failure": failed}

    return save


def _unchecked(drafts: list[Any]) -> str | None:
    """Why the check for meaning did not run on one of these drafts, or nothing if it ran on all of them."""
    missing = [problem for draft in drafts for problem in draft.problems if problem.code == NOT_CHECKED]
    return (missing[0].cause or NOT_CHECKED) if missing else None


def _save_drafts(
    session: Session,
    ctx: RunContext,
    types: list[WorkItemType],
    drafts: dict[str, Any],
    shared: list[str],  # words that every text may contain, such as names
    proposal: Callable[[Any], Proposal],
) -> None:
    _flag_repeats(texts_in_queue(session, ctx.client.client_id, types), drafts, shared)
    # Drafts with a problem go first: the queue may keep an earlier text instead, and the others must differ from it.
    clean = {key: draft for key, draft in drafts.items() if not draft.problems}
    flawed = drafts.keys() - clean.keys()
    kept = {key for key in sorted(flawed) if propose(session, ctx.run_id, proposal(drafts[key])) == "kept"}
    texts = texts_in_queue(session, ctx.client.client_id, types)
    _flag_repeats({key: texts[key] for key in kept & texts.keys()}, clean, shared)
    for draft in clean.values():
        propose(session, ctx.run_id, proposal(draft))


def _flag_repeats(texts: dict[str, str], drafts: dict[str, Any], ignore: list[str]) -> None:
    others = {key: text for key, text in texts.items() if key not in drafts}
    repeats = find_repeats(others | {key: d.text for key, d in drafts.items() if d.text}, ignore=set(ignore))
    for key in repeats.keys() & drafts.keys():
        if not any(problem.code == "repeated" for problem in drafts[key].problems):
            drafts[key].problems.append(Problem("repeated", "Too similar to another text"))


def _reply_proposal(ctx: RunContext, analysis: Analysis, draft: Draft) -> Proposal:
    review: Review = ctx.reviews[draft.review_id]
    location_id = ctx.location_of[review.listing_id]
    escalated = analysis.decision is Decision.ESCALATE_NOW
    problems = [problem.as_dict() for problem in draft.problems]
    return Proposal(
        type=WorkItemType.REVIEW_REPLY,
        subject_key=review.review_id,
        client_id=ctx.client.client_id,
        location_id=location_id,
        title=f"{review.rating}-star review: {ctx.locations[location_id].area}",
        lane=analysis.decision,
        payload={"text": draft.text},
        problems=problems,
        checked_with=checked_with(ctx.client, reply_to_check(draft.text, review.text), problems),
        status=WorkItemStatus.ESCALATED if escalated else WorkItemStatus.PENDING_REVIEW,
        failed=bool(analysis.failure) or any(problem.code in UNFINISHED for problem in draft.problems),
        context={
            "review_id": review.review_id,
            "listing_id": review.listing_id,
            "rating": review.rating,
            "text": review.text,
            "author": review.author,
            "posted_at": review.posted_at.isoformat(),
            "decision": analysis.decision,
            "risk_level": analysis.risk_level,
            "reason": analysis.reason,
            "theme": analysis.primary_theme,
            "intents": analysis.intents,
            "evidence": analysis.evidence,
            "signals": analysis.signals,
            "decided_by": analysis.decided_by,
            "model": analysis.model,
            "prompt_version": analysis.prompt_version,
            "trace": analysis.trace,
        },
    )


def summarise_step(ctx: RunContext, subject: dict[str, Any], last_try: bool) -> Save:
    by_location: dict[str, list[Review]] = defaultdict(list)
    for review in ctx.reviews.values():
        by_location[ctx.location_of[review.listing_id]].append(review)

    def save(session: Session) -> dict[str, Any]:
        analyses = load_analyses(session, ctx.run_id)
        session.execute(delete(LocationSummary).where(LocationSummary.run_id == ctx.run_id))
        for location in ctx.locations.values():
            row = summarise(location, by_location[location.location_id], analyses, ctx.as_of)
            data = {k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in row.items()}
            session.add(
                LocationSummary(
                    run_id=ctx.run_id, client_id=location.client_id, location_id=location.location_id, data=data
                )
            )
        return {"locations": len(ctx.locations)}

    return save


# --- Content --------------------------------------------------------------------------------------


def plan_posts_step(ctx: RunContext, subject: dict[str, Any], last_try: bool) -> Save:
    client_id = ctx.client.client_id
    specs = [spec for spec in ctx.specs.values() if spec.client_id == client_id]
    questions = []
    failed = None
    for spec in specs:
        if missing_details(spec) or words_for_an_ai(spec):
            continue  # the plan asks the client, so there is nothing to read twice
        try:
            differences = cross_check(spec, ctx.ai, ctx.call(Workflow.POSTS, spec.offer_id))
        except LlmFailure as failure:
            _give_up_or_retry(failure.kind, last_try)
            differences, failed = ["The second reading of this offer did not run."], failure.kind
        for text in [*spec.notes, *differences]:
            questions.append(
                Advisory(
                    client_id=client_id,
                    topic="offer wording",
                    observation=f"'{spec.title}': {text}",
                    question="Is our reading of this offer right?",
                )
            )
    plan = build_plan(client_id, specs, list(ctx.locations.values()), ctx.matches, ctx.special_hours, ctx.as_of)

    def save(session: Session) -> dict[str, Any]:
        # A step that failed before has already saved a plan. This one takes its place.
        for table in (OfferSpecRow, PostExclusion, PlannedPost):
            session.execute(delete(table).where(table.run_id == ctx.run_id))
        for spec in specs:
            session.add(
                OfferSpecRow(
                    run_id=ctx.run_id,
                    offer_id=spec.offer_id,
                    client_id=client_id,
                    kind=spec.kind,
                    spec=spec.model_dump(mode="json"),
                )
            )
        session.add_all(PostExclusion(run_id=ctx.run_id, **e.model_dump()) for e in plan.exclusions)
        session.add_all(PlannedPost(run_id=ctx.run_id, **s.model_dump()) for s in plan.slots)
        _save_advisories(session, ctx, Part.CONTENT, plan.advisories + questions)
        steps = [
            # Weeks are written in order, so each week can avoid repeating the ones before it.
            NewStep(
                f"posts:{number}",
                "posts",
                1 + group[0].week,
                {"slots": [slot.model_dump(mode="json") for slot in group]},
            )
            for number, group in enumerate(group_slots(plan.slots), start=1)
        ]
        add_steps(session, ctx, steps)
        return {
            "posts": len(plan.slots),
            "excluded": len(plan.exclusions),
            "requests": len(steps),
            "failure": failed,
        }

    return save


POST_TYPES = [WorkItemType.POST, WorkItemType.HOURS_POST]


def posts_step(ctx: RunContext, subject: dict[str, Any], last_try: bool) -> Save:
    slots = [PostSlot.model_validate(slot) for slot in subject["slots"]]
    assert len(slots) <= MAX_POSTS_PER_CALL
    spec = ctx.specs[slots[0].offer_id]
    with session_scope() as session:
        existing = texts_in_queue(session, ctx.client.client_id, POST_TYPES)
    ours = {post_key(slot) for slot in slots}
    try:
        drafts = write_posts(
            client=ctx.client,
            spec=spec,
            slots=slots,
            locations=ctx.locations,
            special_hours=ctx.special_hours,
            gateway=ctx.ai,
            context=ctx.call(Workflow.POSTS, spec.offer_id),
            existing={k: v for k, v in existing.items() if k not in ours},
        )
        failed = _unchecked(drafts)
    except LlmFailure as failure:
        _give_up_or_retry(failure.kind, last_try)
        drafts = [PostDraft(slot, "", cta_for(ctx.client.client_id, spec.kind), [NO_DRAFT]) for slot in slots]
        failed = failure.kind

    def save(session: Session) -> dict[str, Any]:
        facts = [facts_for(spec, loc, ctx.special_hours.get(loc.location_id, {})) for loc in ctx.locations.values()]
        _save_drafts(
            session,
            ctx,
            POST_TYPES,
            {post_key(draft.slot): draft for draft in drafts},
            shared_wording(spec, ctx.locations.values(), facts),
            lambda draft: _post_proposal(ctx, draft),
        )
        return {"posts": len(drafts), "with_problems": sum(bool(d.problems) for d in drafts), "failure": failed}

    return save


def _post_proposal(ctx: RunContext, draft: PostDraft) -> Proposal:
    slot = draft.slot
    spec, location = ctx.specs[slot.offer_id], ctx.locations[slot.location_id]
    facts = facts_for(spec, location, ctx.special_hours.get(slot.location_id, {}))
    hours = slot.kind is OfferKind.HOURS_NOTICE
    problems = [problem.as_dict() for problem in draft.problems]
    return Proposal(
        type=WorkItemType.HOURS_POST if hours else WorkItemType.POST,
        subject_key=post_key(slot),
        client_id=slot.client_id,
        location_id=slot.location_id,
        title=f"{spec.title}: {location.area}, {spoken_date(slot.post_date)}",
        lane="confirm" if slot.needs_confirmation else "ready",
        payload={"text": draft.text, "cta": draft.cta, "post_date": slot.post_date.isoformat()},
        problems=problems,
        checked_with=checked_with(ctx.client, post_to_check(draft.text, spec, facts), problems),
        failed=any(problem.code in UNFINISHED for problem in draft.problems),
        context={
            "offer_id": spec.offer_id,
            "listing_id": slot.listing_id,
            "offer": spec.model_dump(mode="json"),
            "facts": facts.placeholders(),
            "week": slot.week,
            "angle": slot.angle,
            "needs_confirmation": slot.needs_confirmation,
        },
    )


# --- End ------------------------------------------------------------------------------------------


def finish_step(ctx: RunContext, subject: dict[str, Any], last_try: bool) -> Save:
    """Closes proposals from earlier runs that no longer apply. Skipped for any part that had a failure."""

    def save(session: Session) -> dict[str, Any]:
        failed = set(
            session.scalars(
                select(WorkflowStep.kind).where(
                    WorkflowStep.run_id == ctx.run_id, WorkflowStep.status == StepStatus.FAILED
                )
            )
        )
        types = []
        if Part.LISTINGS in ctx.parts and "audit" not in failed:
            types.append(WorkItemType.LISTING_FIX)
        if Part.REVIEWS in ctx.parts and not failed & {"classify", "plan_replies", "reply"}:
            types.append(WorkItemType.REVIEW_REPLY)
        if Part.CONTENT in ctx.parts and not failed & {"plan_posts", "posts"}:
            types += POST_TYPES
        return {"superseded": retire_unproposed(session, ctx.run_id, ctx.client.client_id, types)}

    return save


HANDLERS: dict[str, Callable[[RunContext, dict[str, Any], bool], Save]] = {
    "audit": audit_step,
    "classify": classify_step,
    "plan_replies": plan_replies_step,
    "reply": reply_step,
    "summarise": summarise_step,
    "plan_posts": plan_posts_step,
    "posts": posts_step,
    "finish": finish_step,
}
