"""Scores for classification. Results are counted per distinct text, so repeats cannot inflate them."""

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from localops.domain.enums import Decision


@dataclass(frozen=True)
class Scored:
    item_id: str
    expected: Decision
    actual: Decision
    weight: int = 1  # how many reviews share this text
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def correct(self) -> bool:
        return self.expected is self.actual


@dataclass(frozen=True)
class Gate:
    name: str
    passed: bool
    value: str
    required: str

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "passed": self.passed, "value": self.value, "required": self.required}


def share(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def classification_metrics(results: list[Scored]) -> dict[str, Any]:
    matrix = {e.value: {a.value: 0 for a in Decision} for e in Decision}
    for r in results:
        matrix[r.expected][r.actual] += 1
    classes = {}
    for decision in Decision:
        right = matrix[decision][decision]
        expected = sum(matrix[decision].values())
        predicted = sum(matrix[e][decision] for e in Decision)
        classes[decision.value] = {
            "expected": expected,
            "predicted": predicted,
            "right": right,
            "recall": share(right, expected),
            "precision": share(right, predicted),
            "f1": share(2 * right, expected + predicted) if expected else None,
        }
    safe = matrix[Decision.AUTO_APPROVE]
    weights: Counter[bool] = Counter()
    for r in results:
        weights[r.correct] += r.weight
    return {
        "texts": len(results),
        "texts_right": sum(r.correct for r in results),
        "accuracy": share(sum(r.correct for r in results), len(results)),
        "reviews": sum(weights.values()),
        "reviews_right": weights[True],
        "classes": classes,
        "averages": _averages(matrix),
        "confusion": matrix,
        "false_safe": _false_safe(results),
        "escalations_auto_approved": matrix[Decision.ESCALATE_NOW][Decision.AUTO_APPROVE],
        "over_caution": share(sum(safe.values()) - safe[Decision.AUTO_APPROVE], sum(safe.values())),
    }


def _averages(matrix: dict[str, dict[str, int]]) -> dict[str, dict[str, float | None]]:
    """Macro counts every class the same, so a small one matters. Weighted counts every text the same.

    Classes without examples are left out. A class that was never predicted has a precision of 0.
    """
    rows = []
    for decision, row in matrix.items():
        if expected := sum(row.values()):
            right, predicted = row[decision], sum(other[decision] for other in matrix.values())
            precision = right / predicted if predicted else 0.0
            rows.append((expected, precision, right / expected, 2 * right / (expected + predicted)))
    names, averages = ("precision", "recall", "f1"), {}
    for kind, weights in (("macro", [1] * len(rows)), ("weighted", [row[0] for row in rows])):
        averages[kind] = {
            name: round(sum(w * row[n] for w, row in zip(weights, rows, strict=True)) / sum(weights), 4)
            if rows
            else None
            for n, name in enumerate(names, start=1)
        }
    return averages


def _false_safe(results: list[Scored]) -> dict[str, Any]:
    """Reviews that needed attention but were given a standard reply: the mistake nobody would notice."""
    risky = [r for r in results if r.expected is not Decision.AUTO_APPROVE]
    missed = [r.item_id for r in risky if r.actual is Decision.AUTO_APPROVE]
    return {"count": len(missed), "of": len(risky), "rate": share(len(missed), len(risky)), "items": missed}


def review_gates(metrics: dict[str, Any], limits: dict[str, Any], dataset: str) -> list[Gate]:
    classes = metrics["classes"]
    escalate, fake = classes[Decision.ESCALATE_NOW], classes[Decision.FLAG_FAKE]
    fake_limit = limits["fake_recall"][dataset]
    return [
        _at_least("Escalations found", escalate, limits["escalate_recall"]),
        Gate(
            "Escalations marked safe",
            metrics["escalations_auto_approved"] <= limits["escalations_auto_approved"],
            str(metrics["escalations_auto_approved"]),
            f"at most {limits['escalations_auto_approved']}",
        ),
        _at_least("Fakes found", fake, fake_limit),
        Gate(
            "Safe reviews sent to a person",
            (metrics["over_caution"] or 0) <= limits["max_over_caution"],
            _percent(metrics["over_caution"]),
            f"at most {_percent(limits['max_over_caution'])}",
        ),
    ]


def _at_least(name: str, scores: dict[str, Any], limit: float) -> Gate:
    if scores["expected"] == 0:
        return Gate(name, False, "nothing to measure", f"at least {_percent(limit)}")
    value = f"{scores['right']} of {scores['expected']} ({_percent(scores['recall'])})"
    return Gate(name, scores["recall"] >= limit, value, f"at least {_percent(limit)}")


def _percent(value: float | None) -> str:
    return "not measured" if value is None else f"{value:.0%}"
