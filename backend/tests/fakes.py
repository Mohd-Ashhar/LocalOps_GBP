"""A stand-in for the model. Tests script its answers, so nothing is sent and nothing is spent."""

import json
from collections.abc import Callable
from decimal import Decimal

from pydantic import BaseModel

from localops.llm.gateway import Budget, CallRecord, Gateway, LlmFailure, Reply, Usage

Answer = BaseModel | dict | str | LlmFailure | Reply


class FakeTransport:
    provider = "fake"

    def __init__(self, answer: Callable[[dict], Answer]) -> None:
        self._answer = answer
        self.calls: list[dict] = []

    def send(self, **request) -> Reply:
        self.calls.append(request)
        answer = self._answer(request)
        if isinstance(answer, LlmFailure):
            raise answer
        if isinstance(answer, Reply):
            return answer
        if isinstance(answer, BaseModel):
            answer = answer.model_dump(mode="json")
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return Reply(text=text, stop_reason="end_turn", usage=Usage(input_tokens=100, output_tokens=50))


def fake_gateway(
    answer: Callable[[dict], Answer], budget: str = "1"
) -> tuple[Gateway, FakeTransport, list[CallRecord]]:
    transport, records = FakeTransport(answer), []
    return Gateway(transport, records.append, Budget(Decimal(budget))), transport, records


def script(*answers: Answer) -> Callable[[dict], Answer]:
    """Gives the answers in order and fails the test if more are asked for."""
    remaining = list(answers)
    return lambda request: remaining.pop(0)
