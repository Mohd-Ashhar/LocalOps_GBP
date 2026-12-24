import re
from decimal import Decimal
from pathlib import Path

import pytest

import localops
from localops.domain.enums import Decision, Intent, Theme
from localops.evaluation import suites
from localops.evaluation.metrics import Scored, classification_metrics, review_gates
from localops.evaluation.suites import Example, NotReady, challenge_examples, reviews_suite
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


def test_the_suite_scores_what_the_pipeline_decides():
    answer = {
        "evidence": [],
        "intents": [Intent.PRAISE],
        "primary_theme": Theme.STAFF,
        "tone": "positive",
        "language": "english",
        "certainty": "clear",
        "uncertainty_reason": None,
        "summary": "Kind words.",
    }
    examples = [
        Example("x1", "default", 5, "So friendly", A, 3, "staff"),
        Example("x2", "default", 1, "I will see you in consumer court", E),
    ]
    saved = []
    model, limits = FakeTransport(lambda request: answer), {"budget": Budget(Decimal(1)), "record": saved.append}
    report = reviews_suite("practice", examples, model, {}, names={"default": "Crumb"}, **limits)
    assert [r.correct for r in report.results] == [True, True]
    assert report.metrics["themes_right"] == 1
    assert report.cost_usd == sum(call.cost_usd for call in saved) > 0
    assert {call.context.client_id for call in saved} == {None}  # evaluation is not a client's cost
    assert report.prompt_versions["classify_review"].startswith("classify_review.v2+")


def test_unlabelled_challenge_reviews_are_not_scored(tmp_path, monkeypatch):
    (tmp_path / "reviews.csv").write_text("challenge_id,client_id,rating,text\nC-1,G1,5,Nice\n")
    labels = tmp_path / "labels_to_fill.csv"
    labels.write_text("challenge_id,decision\nC-1,\n")
    monkeypatch.setattr(suites, "CHALLENGE", labels)
    with pytest.raises(NotReady, match="0 of 1"):
        challenge_examples()
    labels.write_text("challenge_id,decision\nC-1, Auto_Approve \n")
    assert challenge_examples()[0].expected is A


# --- Leakage --------------------------------------------------------------------------------------


def test_only_the_evaluation_package_reads_labels():
    root = Path(localops.__file__).parent
    may_mention = {root / "db" / "models.py", root / "ingest" / "snapshot.py"}  # defines and stores them
    for path in root.rglob("*.py"):
        if path in may_mention or "evaluation" in path.parts:
            continue
        assert not re.search(r"EvalLabel|eval\.labels", path.read_text()), f"{path} reads labels"
    engines = [root / name for name in ("listings", "reviews", "content", "validation", "llm", "workflows")]
    for path in (p for engine in engines for p in engine.rglob("*.py")):
        assert "localops.evaluation" not in path.read_text(), f"{path} imports the evaluation code"


def test_no_challenge_text_appears_in_a_prompt():
    prompts = " ".join(p.read_text() for p in (Path(localops.__file__).parent / "llm" / "prompts").glob("*.md"))
    import csv

    with (suites.CHALLENGE.parent / "reviews.csv").open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            text = row["text"].strip()
            if len(text) > 15:
                assert text.casefold() not in prompts.casefold()
