"""Evaluation suites. This package is the only code that may read labels."""

import hashlib
from collections import Counter, defaultdict
from collections.abc import Callable, MutableMapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from decimal import Decimal as Money
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from localops.content.facts import Facts, check_post, facts_for
from localops.content.offers import expected_special_hours, parse_offer
from localops.content.schedule import posting_days
from localops.db.models import EvalLabel, EvalResult, EvalRun
from localops.domain.enums import Decision, EvalStage, Workflow, WorkItemType
from localops.evaluation.metrics import Gate, Scored, classification_metrics, review_gates
from localops.exports import build_exports, items_with_text
from localops.ingest.snapshot import Snapshot
from localops.listings.audit import audit
from localops.listings.match import match_all
from localops.llm.gateway import Budget, CallContext, CallRecord, Gateway, Transport
from localops.reviews.classify import analyse
from localops.reviews.reply import shared_phones
from localops.settings import load_config
from localops.validation.text import brand_rules, check_reply, find_repeats


# What a reader has to know about each set of labels.
NOTES = {
    "practice": "These texts were visible during development, so this is a check for regressions, not a blind test.",
    "challenge": "The same author wrote the rules and these texts. The labels were made with help from GPT.",
    "blind": "Claude wrote these texts and their labels, knowing the rules, before the system had read any of them.",
}


class NotReady(Exception):
    """The suite cannot run yet, with the reason."""


@dataclass
class Report:
    suite: str
    dataset_version: str
    metrics: dict[str, Any]
    gates: list[Gate]
    results: list[Scored] = field(default_factory=list)
    models: dict[str, str] = field(default_factory=dict)
    prompt_versions: dict[str, str] = field(default_factory=dict)
    cost_usd: Money = Money(0)
    notes: list[str] = field(default_factory=list)
    label_version: str | None = None

    @property
    def passed(self) -> bool:
        return all(gate.passed for gate in self.gates)


def version_of(rows: list[Any]) -> str:
    """A short fingerprint of the data a score was measured on."""
    return hashlib.sha256(repr(sorted(map(str, rows))).encode()).hexdigest()[:12]


# --- Listings -------------------------------------------------------------------------------------


def listings_suite(session: Session) -> Report:
    """Our audit against the practice labels. No model is involved."""
    labels = session.scalars(select(EvalLabel).where(EvalLabel.dataset == "listing_issues")).all()
    if not labels:
        raise NotReady("No practice labels. Run `localops ingest --with-labels` first")
    limits = load_config("evaluation")["listings"]
    snapshot = Snapshot(session)
    special = expected_special_hours([parse_offer(o) for o in snapshot.offers])
    findings = audit(snapshot.listings, snapshot.locations, snapshot.reviews, special, limits["as_of"]).findings
    ours = defaultdict(set)
    for f in findings:
        ours[f.listing_id or f.location_id].add((f.issue_type.value, f.severity.value))

    expected = {row.item_id: row.data for row in labels}
    missed, wrong_on_clean = [], []
    issues = {k: v for k, v in expected.items() if v["issue_type"] != "no_issue"}
    for item_id, label in issues.items():
        if (label["issue_type"], label["severity"]) not in ours[item_id]:
            missed.append(item_id)
    for item_id in expected.keys() - issues.keys():
        wrong_on_clean += [f"{item_id}: {issue}" for issue, _ in ours[item_id]]
    extra_on_labelled = [
        f"{item_id}: {issue}"
        for item_id, label in issues.items()
        for issue, _ in ours[item_id]
        if issue != label["issue_type"]
    ]
    unlabelled = [
        f"{item_id}: {issue}" for item_id in sorted(ours.keys() - expected.keys()) for issue, _ in ours[item_id]
    ]
    known = {f"{listing}: {issue}" for listing, issue in limits["known_unlabelled"].items()}
    surprises = [difference for difference in unlabelled if difference not in known]
    found = len(issues) - len(missed)
    false_alarms = wrong_on_clean + extra_on_labelled + surprises
    return Report(
        suite="listings",
        dataset_version=version_of([(k, sorted(v.items(), key=str)) for k, v in expected.items()]),
        metrics={
            "labelled_issues": len(issues),
            "found": found,
            "missed": missed,
            "clean_listings": len(expected) - len(issues),
            "false_alarms": false_alarms,
            "unlabelled_differences": unlabelled,
        },
        gates=[
            Gate(
                "Labelled issues found",
                found >= limits["labelled_issues_found"] * len(issues),
                f"{found} of {len(issues)}",
                "all",
            ),
            Gate("False alarms", len(false_alarms) <= limits["false_alarms"], str(len(false_alarms)), "0"),
        ],
        notes=["Differences without a label are observations to confirm with the client, not verified issues."],
    )


# --- Reviews --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Example:
    item_id: str
    client_id: str
    rating: int
    text: str
    expected: Decision
    weight: int = 1
    theme: str | None = None


def practice_examples(session: Session) -> list[Example]:
    """The 200 labelled reviews, reduced to one example per distinct text."""
    labels = {r.item_id: r.data for r in session.scalars(select(EvalLabel).where(EvalLabel.dataset == "reviews"))}
    if not labels:
        raise NotReady("No practice labels. Run `localops ingest --with-labels` first")
    snapshot = Snapshot(session)
    special = expected_special_hours([parse_offer(o) for o in snapshot.offers])
    owner = {m.listing_id: m.client_id for m in match_all(snapshot.listings, snapshot.locations, special)}
    groups: dict[str, list[Any]] = defaultdict(list)
    for review in snapshot.reviews:
        if review.review_id in labels:
            groups[" ".join(review.text.casefold().split())].append(review)
    examples = []
    for number, reviews in enumerate(groups.values(), start=1):
        decisions = Counter(labels[r.review_id]["decision"] for r in reviews)
        if len(decisions) > 1:
            raise ValueError("The same text has different labels, so it cannot be scored as one example")
        first = reviews[0]
        examples.append(
            Example(
                item_id=f"text-{number:02}",
                client_id=owner[first.listing_id] or "default",
                rating=first.rating,
                text=first.text,
                expected=Decision(next(iter(decisions))),
                weight=len(reviews),
                theme=labels[first.review_id]["theme"],
            )
        )
    return examples


def reviews_suite(
    dataset: str,
    examples: list[Example],
    transport: Transport,
    cache: MutableMapping[str, dict[str, Any]],
    overrides: dict[str, str] | None = None,
    *,
    names: dict[str, str],
    budget: Budget,
    record: Callable[[CallRecord], None] | None = None,
) -> Report:
    records: list[CallRecord] = []

    def keep(call: CallRecord) -> None:
        records.append(call)
        if record:
            # Evaluation is our own cost, so it is saved without a client.
            record(
                replace(call, context=CallContext(subject_id=call.context.subject_id, workflow=Workflow.EVALUATION))
            )

    gateway = Gateway(transport, keep, budget, overrides)

    def read(example: Example):
        return analyse(
            business={"name": names[example.client_id], "type": brand_rules(example.client_id)["business_type"]},
            rating=example.rating,
            text=example.text,
            gateway=gateway,
            context=CallContext(client_id=example.client_id, subject_id=example.item_id),
            cache=cache,
        )

    with ThreadPoolExecutor(max_workers=load_config("models")["concurrency"]) as pool:
        readings = list(pool.map(read, examples))
    results = [
        Scored(
            item_id=e.item_id,
            expected=e.expected,
            actual=r.decision,
            weight=e.weight,
            detail={
                "text": e.text,
                "rating": e.rating,
                "client_id": e.client_id,
                "reason": r.reason,
                "decided_by": r.decided_by,
                "theme": r.primary_theme,
                "expected_theme": e.theme,
                "risk_level": r.risk_level,
                "conflict": r.trace.get("conflict"),
            },
        )
        for e, r in zip(examples, readings, strict=True)
    ]
    metrics = classification_metrics(results)
    metrics["second_opinions"] = sum(r.decided_by == "second_opinion" for r in readings)
    metrics["disagreements"] = sum(bool(r.trace.get("conflict")) for r in readings)
    metrics["model_failures"] = sum(r.failure is not None for r in readings)
    if any(e.theme for e in examples):
        metrics["themes_right"] = sum(r.primary_theme == e.theme for e, r in zip(examples, readings, strict=True))
    notes = [NOTES[dataset]]
    # Taken from the readings themselves, so a score made from saved readings still says what produced it.
    used = {reading["task"]: reading for r in readings for reading in r.trace.get("readings", [])}
    return Report(
        suite=dataset,
        dataset_version=version_of([(e.item_id, e.rating, e.text, e.expected.value) for e in examples]),
        metrics=metrics,
        gates=review_gates(metrics, load_config("evaluation")["reviews"], dataset),
        results=results,
        models={task: reading["model"] for task, reading in used.items()},
        prompt_versions={task: reading["prompt_version"] for task, reading in used.items()},
        cost_usd=sum((r.cost_usd for r in records), Money(0)),
        notes=notes,
        label_version=version_of([(e.item_id, e.expected.value) for e in examples]),
    )


# --- Finished output ------------------------------------------------------------------------------


def outputs_suite(session: Session) -> Report:
    """Checks the text that would be delivered, independently of the checks made while writing it."""
    snapshot = Snapshot(session)
    clients = snapshot.clients
    files = build_exports(session, list(clients))
    if not files.get("review_replies.csv") or not files.get("post_plan.csv"):
        raise NotReady("No finished run with replies and posts yet")
    limits = load_config("evaluation")["outputs"]
    specs = {o.offer_id: parse_offer(o) for o in snapshot.offers}
    special = expected_special_hours(list(specs.values()))
    places = {loc.location_id: loc for loc in snapshot.locations}

    replies = items_with_text(session, list(clients), [WorkItemType.REVIEW_REPLY])
    wanted = {row["review_id"] for row in files["review_replies.csv"]}
    reply_problems, repeated = [], []
    texts: dict[str, dict[str, str]] = defaultdict(dict)
    for key in sorted(wanted):
        item, version = replies[key]
        text = version.payload["text"]
        texts[f"reply:{item.client_id}"][key] = text
        context, place = item.context, places[item.location_id]
        for problem in check_reply(text, clients[item.client_id], context["theme"], context["decision"], place):
            reply_problems.append(f"{key}: {problem.message}")
    names = {r.author.split()[0] for r in snapshot.reviews if r.author.split()} | {*shared_phones(places.values())}

    post_problems = []
    hidden: dict[str, set[str]] = defaultdict(set)
    for row in files["post_plan.csv"]:
        place, spec = places[row["location_id"]], specs.get(row["source_offer"])
        key = f"{place.location_id} {row['post_date']}"
        if spec is None:
            post_problems.append(f"{key}: the client has withdrawn offer {row['source_offer']}")
            continue
        hours = special.get(place.location_id, {})
        facts: Facts = facts_for(spec, place, hours)
        texts[f"post:{place.client_id}"][f"{key} {spec.offer_id}"] = row["post_text"]
        hidden[f"post:{place.client_id}"] |= {*facts.placeholders().values(), spec.terms.rstrip(".")}
        for problem in check_post(row["post_text"], clients[place.client_id], spec, facts):
            post_problems.append(f"{key}: {problem.message}")
        if not any(str(day) == row["post_date"] for day in posting_days(spec, place, hours)):
            post_problems.append(f"{key}: the date is outside the offer or on a closed day")
    for group, items in texts.items():
        ignore = names if group.startswith("reply") else hidden[group]
        repeated += [f"{a} copies {b}" for a, b in find_repeats(items, ignore=ignore).items()]

    counts = Counter(row["decision"] for row in files["review_replies.csv"])
    offers = [row["source_offer"] for row in files["post_plan.csv"]]
    kinds = Counter(specs[offer].kind.value if offer in specs else "withdrawn" for offer in offers)
    return Report(
        suite="outputs",
        dataset_version=version_of([*files["review_replies.csv"], *files["post_plan.csv"]]),
        metrics={
            "replies": len(wanted),
            "decisions": dict(counts),
            "posts": len(files["post_plan.csv"]),
            "post_kinds": dict(kinds),
            "reply_problems": reply_problems,
            "post_problems": post_problems,
            "repeated": repeated,
        },
        gates=[
            _none_allowed("Reply rule violations", reply_problems, limits["reply_violations"]),
            _none_allowed("Post fact or rule violations", post_problems, limits["post_violations"]),
            _none_allowed("Repeated texts", repeated, limits["repeated_texts"]),
        ],
    )


def _none_allowed(name: str, found: list[str], limit: int) -> Gate:
    return Gate(name, len(found) <= limit, str(len(found)), f"at most {limit}")


# --- Storage --------------------------------------------------------------------------------------


def _stage(session: Session, suite: str) -> EvalStage | None:
    """The practice texts were always visible. Each other set was new exactly once."""
    if suite not in NOTES:
        return None
    seen = suite == "practice" or session.scalar(select(EvalRun.id).where(EvalRun.suite == suite).limit(1))
    return EvalStage.REGRESSION if seen else EvalStage.FIRST_CONTACT


def save_report(session: Session, report: Report) -> EvalRun:
    run = EvalRun(
        suite=report.suite,
        stage=_stage(session, report.suite),
        dataset_version=report.dataset_version,
        label_version=report.label_version,
        models=report.models,
        prompt_versions=report.prompt_versions,
        metrics=report.metrics | {"notes": report.notes},
        gates=[gate.as_dict() for gate in report.gates],
        passed=report.passed,
        cost_usd=report.cost_usd,
    )
    session.add(run)
    session.flush()
    session.add_all(
        EvalResult(
            eval_run_id=run.id,
            item_id=r.item_id,
            expected=r.expected,
            actual=r.actual,
            correct=r.correct,
            weight=r.weight,
            detail=r.detail,
        )
        for r in report.results
    )
    return run
