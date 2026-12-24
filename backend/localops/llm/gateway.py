"""The only place that talks to a model.

Every request is recorded with its tokens, estimated cost and outcome, including failures.
A failed request raises LlmFailure. It never turns into a made-up result.
"""

import json
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from localops.domain.enums import Workflow
from localops.llm.prompts import Prompt
from localops.settings import get_settings, load_config

Output = TypeVar("Output", bound=BaseModel)
MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass(frozen=True)
class Reply:
    text: str
    stop_reason: str
    usage: Usage
    request_id: str | None = None
    sdk_retries: int = 0


@dataclass(frozen=True)
class CallContext:
    """Who a call is for. Used only for cost reporting, never sent to the model."""

    run_id: uuid.UUID | None = None
    client_id: str | None = None
    location_id: str | None = None
    subject_id: str | None = None
    workflow: Workflow | None = None
    is_rewrite: bool = False  # the model is asked to write again what failed a check


@dataclass(frozen=True)
class CallRecord:
    context: CallContext
    task: str
    provider: str
    model: str
    prompt_version: str
    usage: Usage
    cost_usd: Decimal
    latency_ms: int
    attempt: int
    success: bool
    error_type: str | None
    request_id: str | None
    sdk_retries: int  # repeats inside the SDK, which are not calls of their own


# Said to people, so each one completes the sentence "The AI could not do this: ...".
EXPLANATIONS = {
    "ai_disabled": "AI is switched off for this client",
    "authentication": "the Claude API key was rejected",
    "budget_reached": "the AI budget of this run is used up",
    "connection": "Claude could not be reached",
    "cut_off": "Claude's answer was cut off",
    "not_checked": "the AI check for meaning did not run on a draft",
    "not_configured": "no Claude API key is set",
    "rate_limited": "Claude is rate limited",
    "refused": "Claude declined to answer",
    "timeout": "Claude did not answer in time",
    "total_budget_reached": "the limit on all AI spending is reached",
}


def explain(kind: str) -> str:
    if kind.startswith("http_"):
        return f"Claude returned an error ({kind.removeprefix('http_')})"
    return EXPLANATIONS.get(kind, "Claude gave no usable answer")


class LlmFailure(Exception):
    """No usable answer. `kind` is safe to store and show; it never contains review text."""

    def __init__(self, kind: str, message: str, sdk_retries: int = 0) -> None:
        super().__init__(message)
        self.kind = kind
        self.sdk_retries = sdk_retries


class Transport(Protocol):
    provider: str

    def send(self, *, model: str, effort: str, max_tokens: int, system: str, user: str, schema: dict) -> Reply: ...


class AnthropicTransport:
    provider = "anthropic"

    def __init__(self, timeout_seconds: float | None = None, max_retries: int = 3) -> None:
        key = get_settings().anthropic_api_key
        if key is None or not key.get_secret_value():
            raise LlmFailure("not_configured", "ANTHROPIC_API_KEY is not set in .env")
        # The SDK retries rate limits, overloads and connection errors with increasing delays.
        self._client = anthropic.Anthropic(
            api_key=key.get_secret_value(),
            timeout=timeout_seconds or load_config("models")["timeout_seconds"],
            max_retries=max_retries,
        )

    def send(self, *, model: str, effort: str, max_tokens: int, system: str, user: str, schema: dict) -> Reply:
        try:
            response = self._client.messages.with_raw_response.create(
                model=model,
                max_tokens=max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            )
            message = response.parse()
        except anthropic.APIError as error:
            raise _failure(error) from error
        texts = [block.text for block in message.content if block.type == "text"]
        usage = message.usage
        return Reply(
            text=texts[-1] if texts else "",
            stop_reason=message.stop_reason or "",
            usage=Usage(
                input_tokens=usage.input_tokens or 0,
                output_tokens=usage.output_tokens or 0,
                cache_read_tokens=usage.cache_read_input_tokens or 0,
                cache_write_tokens=usage.cache_creation_input_tokens or 0,
            ),
            request_id=getattr(message, "_request_id", None),
            sdk_retries=response.retries_taken,
        )


def _failure(error: anthropic.APIError) -> LlmFailure:
    match error:
        case anthropic.AuthenticationError():
            kind, message = "authentication", "The Anthropic API key was rejected"
        case anthropic.RateLimitError():
            kind, message = "rate_limited", "Still rate limited after retries"
        case anthropic.APITimeoutError():
            kind, message = "timeout", "No answer in time"
        case anthropic.APIConnectionError():
            kind, message = "connection", "Could not reach the Anthropic API"
        case anthropic.APIStatusError():
            kind, message = f"http_{error.status_code}", f"The API returned {error.status_code}"
        case _:
            kind, message = "bad_output", "The API sent an answer that could not be read"
    # The SDK numbers its attempts in this header, which is the only trace of retries that all failed.
    return LlmFailure(kind, message, int(error.request.headers.get("x-stainless-retry-count", 0)))


def estimate_cost(model: str, usage: Usage) -> Decimal:
    """Our estimate from the price list in config. The provider's bill is the final word."""
    prices = load_config("models")["prices"]
    if model not in prices:
        raise KeyError(f"No price configured for {model}. Add it to backend/config/models.yaml")
    price = {name: Decimal(str(value)) for name, value in prices[model].items()}
    return (
        usage.input_tokens * price["input"]
        + usage.output_tokens * price["output"]
        + usage.cache_read_tokens * price["cache_read"]
        + usage.cache_write_tokens * price["cache_write"]
    ) / MILLION


@dataclass
class Budget:
    """Stops new calls at a limit of its own, and at the limit on all spending.

    `total_left` is asked before every call, so runs side by side see each other's spending.
    Calls already in flight may finish slightly over.
    """

    limit_usd: Decimal
    total_left: Callable[[], Decimal] | None = None
    spent_usd: Decimal = Decimal(0)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def check(self) -> None:
        with self._lock:
            if self.spent_usd >= self.limit_usd:
                raise LlmFailure("budget_reached", "The AI budget is used up")
        if self.total_left and self.total_left() <= 0:
            raise LlmFailure("total_budget_reached", "The limit on all AI spending is reached")

    def add(self, amount: Decimal) -> None:
        with self._lock:
            self.spent_usd += amount


class Gateway:
    MAX_ATTEMPTS = 2

    def __init__(
        self,
        transport: Transport,
        record: Callable[[CallRecord], None],
        budget: Budget,
        model_overrides: dict[str, str] | None = None,
    ) -> None:
        self._transport = transport
        self._record = record
        self._budget = budget
        self._overrides = model_overrides or {}

    def model_for(self, task: str) -> str:
        return self._overrides.get(task, load_config("models")["tasks"][task]["model"])

    def effort_for(self, task: str) -> str:
        return load_config("models")["tasks"][task]["effort"]

    def ask(
        self, task: str, prompt: Prompt, user: str, output: type[Output], context: CallContext | None = None
    ) -> Output:
        context = context or CallContext()
        settings = load_config("models")
        allowed = settings["ai_enabled"]
        if not allowed.get(context.client_id, allowed["default"]):
            raise LlmFailure("ai_disabled", "AI processing is switched off for this client")
        route = settings["tasks"][task]
        model = self.model_for(task)
        max_tokens = route["max_tokens"]
        schema = anthropic.transform_schema(output)

        for attempt in range(1, self.MAX_ATTEMPTS + 1):
            self._budget.check()
            started = time.monotonic()
            reply, answer, failure = None, None, None
            try:
                reply = self._transport.send(
                    model=model,
                    effort=self.effort_for(task),
                    max_tokens=max_tokens,
                    system=prompt.text,
                    user=user,
                    schema=schema,
                )
                answer = _read(reply, output)
            except LlmFailure as error:
                failure = error
            usage = reply.usage if reply else Usage()
            cost = estimate_cost(model, usage)
            self._budget.add(cost)
            self._record(
                CallRecord(
                    context=context,
                    task=task,
                    provider=self._transport.provider,
                    model=model,
                    prompt_version=prompt.version,
                    usage=usage,
                    cost_usd=cost,
                    latency_ms=int((time.monotonic() - started) * 1000),
                    attempt=attempt,
                    success=failure is None,
                    error_type=failure.kind if failure else None,
                    request_id=reply.request_id if reply else None,
                    sdk_retries=reply.sdk_retries if reply else failure.sdk_retries if failure else 0,
                )
            )
            if answer is not None:
                return answer
            assert failure is not None
            if failure.kind not in ("bad_output", "cut_off") or attempt == self.MAX_ATTEMPTS:
                raise failure
            if failure.kind == "cut_off":
                max_tokens *= 2
        raise AssertionError("unreachable")


def _read[Output: BaseModel](reply: Reply, output: type[Output]) -> Output:
    if reply.stop_reason == "refusal":
        raise LlmFailure("refused", "The model declined to answer")
    if reply.stop_reason == "max_tokens":
        raise LlmFailure("cut_off", "The answer was cut off")
    if reply.stop_reason != "end_turn":
        raise LlmFailure("bad_output", f"Unusable answer ({reply.stop_reason})")
    try:
        return output.model_validate(json.loads(reply.text))
    except (json.JSONDecodeError, ValidationError) as error:
        raise LlmFailure("bad_output", "The answer did not match the expected format") from error
