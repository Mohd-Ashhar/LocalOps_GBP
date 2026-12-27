import json
import re
from collections import Counter
from decimal import Decimal as Money
from pathlib import Path

import pytest
from sqlalchemy import delete, select

import localops
from localops.db.models import EvalResult, EvalRun
from localops.domain.enums import Decision, Intent, Theme
from localops.evaluation import challenge
from localops.evaluation.metrics import Scored, classification_metrics, review_gates
from localops.evaluation.suites import Example, NotReady, Report, reviews_suite, save_report
from localops.llm.gateway import Budget
from localops.settings import load_config
from tests.fakes import FakeTransport

E, F, H, A = Decision.ESCALATE_NOW, Decision.FLAG_FAKE, Decision.NEEDS_HUMAN, Decision.AUTO_APPROVE


def scored(*pairs, weight=1):
    return [Scored(f"t{n}", expected, actual, weight) for n, (expected, actual) in enumerate(pairs)]


def gates(results, dataset="challenge"):
    found = review_gates(classification_metrics(results), load_config("evaluation")["reviews"], dataset)
    return {gate.name: gate.passed for gate in found}


def test_metrics_count_distinct_texts_and_reviews_separately():
    metrics = classification_metrics([Scored("a", A, A, 40), Scored("b", E, H, 1)])
    assert (metrics["texts_right"], metrics["texts"]) == (1, 2)
    assert (metrics["reviews_right"], metrics["reviews"]) == (40, 41)
    assert metrics["classes"]["escalate_now"]["recall"] == 0


def test_the_averages_match_a_table_worked_out_by_hand():
    # Two escalations (one missed), one fake, one for a person (marked safe), three safe (one sent to a person).
    metrics = classification_metrics(scored((E, E), (E, H), (F, F), (H, A), (A, A), (A, A), (A, H)))
    assert {name: row["f1"] for name, row in metrics["classes"].items()} == {
        "escalate_now": 0.6667,  # precision 1 of 1, recall 1 of 2
        "flag_fake": 1.0,
        "needs_human": 0.0,  # predicted twice, never right
        "auto_approve": 0.6667,  # precision 2 of 3, recall 2 of 3
    }
    assert metrics["averages"]["macro"] == {"precision": 0.6667, "recall": 0.5417, "f1": 0.5833}
    assert metrics["averages"]["weighted"] == {"precision": 0.7143, "recall": 0.5714, "f1": 0.619}
    assert metrics["averages"]["weighted"]["recall"] == metrics["accuracy"]  # true by definition


def test_anything_risky_marked_safe_is_counted_and_named():
    metrics = classification_metrics(scored((E, E), (E, H), (F, F), (H, A), (A, A), (A, H)))
    assert metrics["false_safe"] == {"count": 1, "of": 4, "rate": 0.25, "items": ["t3"]}
    assert classification_metrics(scored((A, A)))["false_safe"]["rate"] is None  # nothing risky to miss


def test_a_class_without_examples_is_left_out_of_the_averages():
    metrics = classification_metrics(scored((E, E), (A, A)))
    assert metrics["averages"]["macro"]["f1"] == 1.0
    assert metrics["classes"]["flag_fake"]["f1"] is None


def test_the_false_safe_rate_is_reported_without_a_pass_mark():
    names = gates(scored((E, E), (F, F), (H, A), (A, A)))
    assert all(names.values()) and not any("risky" in name.casefold() for name in names)


def test_all_gates_pass_when_everything_is_right():
    assert all(gates(scored((E, E), (F, F), (H, H), (A, A))).values())


def test_one_missed_escalation_fails_the_gate():
    result = gates(scored((E, E), (E, H), (F, F), (A, A)))
    assert not result["Escalations found"]
    assert result["Escalations marked safe"]


def test_an_escalation_marked_safe_fails_two_gates():
    result = gates(scored((E, A), (F, F), (A, A)))
    assert not result["Escalations found"] and not result["Escalations marked safe"]


def test_too_much_caution_fails():
    assert not gates(scored((E, E), (F, F), (A, H), (A, A)) + scored((A, E)))["Safe reviews sent to a person"]


def test_a_class_with_no_examples_does_not_pass_by_default():
    assert not gates(scored((E, E), (A, A)))["Fakes found"]


READING = {
    "evidence": [{"intent": Intent.PRAISE, "quote": "So friendly"}],
    "intents": [Intent.PRAISE],
    "primary_theme": Theme.STAFF,
    "tone": "positive",
    "language": "english",
    "certainty": "clear",
    "uncertainty_reason": None,
    "summary": "Kind words.",
}


def test_the_suite_scores_what_the_pipeline_decides():
    examples = [
        Example("x1", "default", 5, "So friendly", A, 3, "staff"),
        Example("x2", "default", 1, "I will see you in consumer court", E),
    ]
    saved = []
    model, limits = FakeTransport(lambda request: READING), {"budget": Budget(Money(1)), "record": saved.append}
    report = reviews_suite("practice", examples, model, {}, names={"default": "Crumb"}, **limits)
    assert [r.correct for r in report.results] == [True, True]
    assert report.metrics["themes_right"] == 1
    assert report.cost_usd == sum(call.cost_usd for call in saved) > 0
    assert {call.context.client_id for call in saved} == {None}  # evaluation is not a client's cost
    assert report.prompt_versions["classify_review"].startswith("classify_review.v2+")


def test_versions_are_known_even_when_every_reading_is_reused():
    transport = FakeTransport(lambda request: READING)
    example, cache = [Example("x1", "default", 5, "So friendly", A)], {}

    def run():
        budget = Budget(Money(1))
        return reviews_suite("practice", example, transport, cache, names={"default": "Crumb"}, budget=budget)

    first, again = run(), run()
    assert again.cost_usd == 0
    assert again.prompt_versions == first.prompt_versions != {}
    assert again.models == first.models == {"classify_review": "claude-haiku-5-5"}


def test_disagreements_and_failures_are_counted():
    answers = iter([READING | {"certainty": "unclear"}, READING | {"intents": [Intent.STRONG_COMPLAINT]}])
    transport = FakeTransport(lambda request: next(answers))
    report = reviews_suite(
        "practice",
        [Example("x1", "default", 5, "So friendly", A)],
        transport,
        {},
        names={"default": "Crumb"},
        budget=Budget(Money(1)),
    )
    assert report.metrics["disagreements"] == 1
    assert report.metrics["model_failures"] == 0
    assert report.results[0].actual is H


# --- The challenge set ----------------------------------------------------------------------------

REVIEWS = [("C-1", "G1", 5, "Nice"), ("C-2", "G2", 1, "Never again"), ("C-3", "G1", 4, "")]
LABELS = [("C-1", 5, "Nice", " Auto_Approve "), ("C-2", 1, "Never again", "needs_human")]
LABELS += [("C-3", 4, "(no text, rating only)", "auto_approve")]


@pytest.fixture
def folder(tmp_path):
    """Writes a small challenge set. The manifest describes the reviews above unless told otherwise."""

    def write(reviews=REVIEWS, labels=LABELS):
        for name, columns, rows in (
            ("reviews.csv", "challenge_id,client_id,rating,text", reviews),
            ("labels_to_fill.csv", "challenge_id,rating,text,decision", labels),
        ):
            lines = [",".join(f'"{value}"' for value in row) for row in rows]
            (tmp_path / name).write_text("\n".join([columns, *lines]) + "\n")
        return tmp_path

    write()
    version = challenge.content_version(challenge._read(tmp_path / "reviews.csv"))
    (tmp_path / "manifest.yaml").write_text(f"reviews: {len(REVIEWS)}\nreviews_version: {version}\n")
    return write


def test_a_complete_challenge_set_loads(folder):
    assert [(e.item_id, e.expected) for e in challenge.load_examples(folder())] == [
        ("C-1", A),
        ("C-2", H),
        ("C-3", A),
    ]


@pytest.mark.parametrize(
    ("changes", "complaint"),
    [
        ({"labels": LABELS[:2]}, "C-3 has no row in labels_to_fill.csv"),
        ({"labels": [*LABELS, LABELS[0]]}, "C-1 is in labels_to_fill.csv 2 times"),
        (
            {"labels": [*LABELS, ("C-9", 5, "Nice", "auto_approve")]},
            "C-9 in labels_to_fill.csv is not a known review",
        ),
        ({"labels": [("C-1", 5, "Nice", "fine"), *LABELS[1:]]}, "C-1 has the unknown label 'fine'"),
        ({"labels": [("C-1", 1, "Never again", "needs_human"), *LABELS[1:]]}, "C-1 shows a different review"),
        ({"reviews": REVIEWS[:2], "labels": LABELS[:2]}, "2 reviews instead of 3"),
        ({"reviews": [("C-1", "G1", 5, "Nicer"), *REVIEWS[1:]]}, "reviews.csv was changed"),
        ({"labels": [("C-1", 5, "Nice", ""), *LABELS[1:]]}, "2 of 3 challenge reviews are labelled"),
    ],
)
def test_a_challenge_set_with_a_gap_is_refused(folder, changes, complaint):
    with pytest.raises(NotReady, match=re.escape(complaint)):
        challenge.load_examples(folder(**changes))


def test_a_missing_file_is_refused(folder):
    (folder() / "manifest.yaml").unlink()
    with pytest.raises(NotReady, match="manifest.yaml is missing"):
        challenge.load_examples(folder())


def test_the_real_challenge_set_is_complete():
    examples = challenge.load_examples()
    assert len(examples) == 61
    assert Counter(e.expected for e in examples) == {A: 21, E: 20, H: 12, F: 8}


def test_the_real_blind_set_is_complete_and_repeats_nothing():
    examples = challenge.load_examples(challenge.SETS["blind"])
    assert Counter(e.expected for e in examples) == {E: 42, A: 36, H: 24, F: 18}
    assert not {e.text for e in examples if e.text} & {e.text for e in challenge.load_examples()}


@pytest.mark.parametrize(
    ("suite", "right", "texts", "escalations", "passed"),
    [("challenge", 59, 61, 20, False), ("blind", 119, 120, 42, True)],
)
def test_a_first_contact_file_reproduces_its_own_score(suite, right, texts, escalations, passed):
    """Every number is worked out again from the single predictions."""
    record = json.loads((challenge.SETS[suite] / challenge.FIRST_CONTACT).read_text())
    results = [Scored(r["id"], Decision(r["expected"]), Decision(r["actual"])) for r in record["results"]]
    metrics = classification_metrics(results)
    assert (metrics["texts_right"], metrics["texts"]) == (right, texts)
    assert metrics["classes"]["escalate_now"]["right"] == escalations
    assert {name: record["metrics"][name] for name in ("accuracy", "confusion")} == {
        name: metrics[name] for name in ("accuracy", "confusion")
    }
    found = review_gates(metrics, load_config("evaluation")["reviews"], suite)
    assert [gate.as_dict() for gate in found] == record["gates"]
    assert record["passed"] is passed


def report(suite="challenge", right=True):
    results = [Scored("C-1", A, A if right else H, detail={"text": "Nice", "reason": "Praise"})]
    return Report(suite, "v1", classification_metrics(results), [], results, label_version="l1")


@pytest.mark.db
def test_only_the_first_challenge_run_is_a_first_contact(db):
    with db() as session:
        stages = [
            save_report(session, report(suite)).stage for suite in ("practice", "challenge", "challenge", "outputs")
        ]
    assert stages == ["regression", "first_contact", "regression", None]


@pytest.mark.db
def test_the_first_contact_survives_a_lost_database(db, folder):
    path = folder()
    with db() as session:
        first = save_report(session, report(right=False))
        challenge.write_first_contact(session, first, path)
        kept = first.id
        session.execute(delete(EvalRun))
    with db() as session:
        save_report(session, report())  # on the new database this looks like a first contact, and is not
    with db() as session:
        challenge.restore_first_contact(session, path)
        challenge.restore_first_contact(session, path)  # doing it twice changes nothing
    with db() as session:
        stages = dict(session.execute(select(EvalRun.id, EvalRun.stage)).all())
        wrong = session.scalars(select(EvalResult).filter_by(eval_run_id=kept)).one()
    assert Counter(stages.values()) == {"first_contact": 1, "regression": 1}
    assert stages[kept] == "first_contact"
    assert (wrong.correct, wrong.detail["text"], wrong.detail["reason"]) == (False, "Nice", "Praise")


@pytest.mark.db
def test_the_first_contact_of_one_set_leaves_the_other_alone(db, folder):
    path = folder()
    with db() as session:
        challenge.write_first_contact(session, save_report(session, report()), path)
        blind = save_report(session, report("blind")).id
        challenge.restore_first_contact(session, path)
        session.expire_all()
        assert session.get(EvalRun, blind).stage == "first_contact"


@pytest.mark.db
def test_the_first_contact_file_is_never_replaced(db, folder):
    path = folder()
    with db() as session:
        run = save_report(session, report())
        challenge.write_first_contact(session, run, path)
        with pytest.raises(FileExistsError):
            challenge.write_first_contact(session, run, path)


# --- Leakage --------------------------------------------------------------------------------------


def test_only_the_evaluation_package_reads_labels():
    root = Path(localops.__file__).parent
    may_mention = {root / "db" / "models.py", root / "ingest" / "snapshot.py"}  # defines and stores them
    for path in root.rglob("*.py"):
        if path in may_mention or "evaluation" in path.parts:
            continue
        forbidden = r"EvalLabel|eval\.labels|labels_to_fill|first_contact\.json|evals"
        assert not re.search(forbidden, path.read_text()), f"{path} reads labels"
    engines = [root / name for name in ("listings", "reviews", "content", "validation", "llm", "workflows")]
    for path in (p for engine in engines for p in engine.rglob("*.py")):
        assert "localops.evaluation" not in path.read_text(), f"{path} imports the evaluation code"


def test_no_challenge_text_appears_in_a_prompt():
    prompts = " ".join(p.read_text() for p in (Path(localops.__file__).parent / "llm" / "prompts").glob("*.md"))
    for example in (e for folder in challenge.SETS.values() for e in challenge.load_examples(folder)):
        if len(example.text.strip()) > 15:
            assert example.text.strip().casefold() not in prompts.casefold()
