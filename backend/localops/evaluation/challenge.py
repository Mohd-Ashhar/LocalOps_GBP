"""Reviews the classifier had never seen, and the record of its first contact with them. There are two such sets.

A set of texts can surprise a classifier only once. That first score is kept in a file under version
control, so it survives a lost database and no later run can take its place.
"""

import csv
import json
from collections import Counter
from datetime import datetime
from decimal import Decimal as Money
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from localops.db.models import EvalResult, EvalRun
from localops.domain.enums import Decision, EvalStage
from localops.evaluation.suites import Example, NotReady, version_of
from localops.settings import ROOT

FOLDER = ROOT / "evals" / "challenge"
SETS = {"challenge": FOLDER, "blind": ROOT / "evals" / "blind"}
REVIEWS, LABELS, MANIFEST, FIRST_CONTACT = "reviews.csv", "labels_to_fill.csv", "manifest.yaml", "first_contact.json"

NO_TEXT = "(no text, rating only)"  # what the person labelling saw for a review without words


# --- The data -------------------------------------------------------------------------------------


def load_examples(folder: Path = FOLDER) -> list[Example]:
    """Every review with its label, or a refusal that lists what is wrong. Nothing is ever skipped."""
    reviews, labels = _read(folder / REVIEWS), _read(folder / LABELS)
    if wrong := _what_is_wrong(reviews, labels, folder):
        shown = "; ".join(wrong[:5]) + (f"; and {len(wrong) - 5} more" if len(wrong) > 5 else "")
        raise NotReady(f"The {folder.name} set is not complete: {shown}")
    unlabelled = [row["challenge_id"] for row in labels if not row["decision"].strip()]
    if unlabelled:
        done = len(labels) - len(unlabelled)
        raise NotReady(f"{done} of {len(labels)} challenge reviews are labelled. Fill in {LABELS} first")
    decisions = {row["challenge_id"]: _decision(row) for row in labels}
    return [
        Example(
            item_id=row["challenge_id"],
            client_id=row["client_id"],
            rating=int(row["rating"]),
            text=row["text"],
            expected=Decision(decisions[row["challenge_id"]]),
        )
        for row in reviews
    ]


def _read(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise NotReady(f"{path.name} is missing from {path.parent}")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _decision(row: dict[str, str]) -> str:
    return row["decision"].strip().casefold()


def _what_is_wrong(reviews: list[dict[str, str]], labels: list[dict[str, str]], folder: Path) -> list[str]:
    path = folder / MANIFEST
    if not path.exists():
        return [f"{MANIFEST} is missing"]
    manifest = yaml.safe_load(path.read_text())
    wrong = []
    if len(reviews) != manifest["reviews"]:
        wrong.append(f"{REVIEWS} has {len(reviews)} reviews instead of {manifest['reviews']}")
    if (found := content_version(reviews)) != manifest["reviews_version"]:
        wrong.append(f"{REVIEWS} was changed ({found} instead of {manifest['reviews_version']})")
    for name, rows in ((REVIEWS, reviews), (LABELS, labels)):
        counts = Counter(row["challenge_id"] for row in rows)
        wrong += [f"{item} is in {name} {count} times" for item, count in counts.items() if count > 1]
    source = {row["challenge_id"]: row for row in reviews}
    labelled = {row["challenge_id"]: row for row in labels}
    wrong += [f"{item} has no row in {LABELS}" for item in source if item not in labelled]
    wrong += [f"{item} in {LABELS} is not a known review" for item in labelled if item not in source]
    known = {decision.value for decision in Decision} | {""}  # an empty label gets its own message
    for item in labelled.keys() & source.keys():
        if _decision(labelled[item]) not in known:
            wrong.append(f"{item} has the unknown label '{labelled[item]['decision'].strip()}'")
        # Sorting one column in a spreadsheet moves labels to other reviews without any other trace.
        shown = (source[item]["rating"], source[item]["text"] or NO_TEXT)
        if (labelled[item]["rating"], labelled[item]["text"]) != shown:
            wrong.append(f"{item} shows a different review in {LABELS}")
    return sorted(wrong)


def content_version(reviews: list[dict[str, str]]) -> str:
    """Changes when any review does. Labels are not part of it."""
    return version_of([(row["challenge_id"], row["client_id"], row["rating"], row["text"]) for row in reviews])


# --- First contact --------------------------------------------------------------------------------


def has_first_contact(suite: str) -> bool:
    return (SETS[suite] / FIRST_CONTACT).exists()


def write_first_contact(session: Session, run: EvalRun, folder: Path = FOLDER) -> Path:
    """Saves the run and every single prediction, so the score can be worked out again from the file."""
    results = session.scalars(select(EvalResult).where(EvalResult.eval_run_id == run.id).order_by(EvalResult.item_id))
    record = {
        "run_id": str(run.id),
        "recorded_at": run.created_at.isoformat(),
        "dataset_version": run.dataset_version,
        "label_version": run.label_version,
        "models": run.models,
        "prompt_versions": run.prompt_versions,
        "cost_usd": str(run.cost_usd),
        "passed": run.passed,
        "gates": run.gates,
        "metrics": run.metrics,
        "results": [
            {"id": r.item_id, "expected": r.expected, "actual": r.actual, "detail": _without_the_review(r.detail)}
            for r in results
        ],
    }
    path = folder / FIRST_CONTACT
    if path.exists():
        raise FileExistsError(f"{path.name} already holds the first contact and is never replaced")
    path.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _without_the_review(detail: dict[str, Any]) -> dict[str, Any]:
    return {key: detail.get(key) for key in ("reason", "decided_by", "theme")}


def restore_first_contact(session: Session, folder: Path = FOLDER, suite: str = "challenge") -> None:
    """Makes the database agree with the file. Does nothing if there is no file yet."""
    path = folder / FIRST_CONTACT
    if not path.exists():
        return
    record = json.loads(path.read_text(encoding="utf-8"))
    first = (EvalRun.suite == suite) & (EvalRun.stage == EvalStage.FIRST_CONTACT)
    others = first & (EvalRun.id != record["run_id"])
    session.execute(update(EvalRun).where(others).values(stage=EvalStage.REGRESSION))
    if run := session.get(EvalRun, record["run_id"]):
        run.stage, run.metrics = EvalStage.FIRST_CONTACT, record["metrics"]
        return
    session.add(
        EvalRun(
            id=record["run_id"],
            created_at=datetime.fromisoformat(record["recorded_at"]),
            suite=suite,
            stage=EvalStage.FIRST_CONTACT,
            cost_usd=Money(record["cost_usd"]),
            **{
                key: record[key]
                for key in (
                    "dataset_version",
                    "label_version",
                    "models",
                    "prompt_versions",
                    "metrics",
                    "gates",
                    "passed",
                )
            },
        )
    )
    session.flush()
    reviews = {row["challenge_id"]: row for row in _read(folder / REVIEWS)}
    for result in record["results"]:
        review = reviews[result["id"]]
        shown = {"text": review["text"], "rating": int(review["rating"]), "client_id": review["client_id"]}
        session.add(
            EvalResult(
                eval_run_id=record["run_id"],
                item_id=result["id"],
                expected=result["expected"],
                actual=result["actual"],
                correct=result["expected"] == result["actual"],
                detail=shown | result["detail"],
            )
        )
