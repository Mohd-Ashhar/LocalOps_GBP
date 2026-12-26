"""From a tool to the web API. The API runs inside this process, so nothing goes over a network and no token is
passed on: the call only says which access token it is for, and the API reads that token's rights again."""

import json
import uuid
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError
from starlette.types import Receive, Scope, Send

from localops.api.app import app
from localops.api.tokens import ON_BEHALF


@dataclass
class Call:
    """One request from an assistant. `problem` is the code of what went wrong, for the record."""

    token_id: uuid.UUID
    problem: str | None = None


current: ContextVar[Call] = ContextVar("current_call")


async def ask(method: str, path: str, *, params: dict[str, Any] | None = None, body: Any = None) -> Any:
    """The API's answer, or a ToolError that says why there is none."""
    call = current.get()

    async def on_behalf(scope: Scope, receive: Receive, send: Send) -> None:
        await app({**scope, ON_BEHALF: call.token_id}, receive, send)

    inside = httpx.ASGITransport(on_behalf, raise_app_exceptions=False)
    given = {name: value for name, value in (params or {}).items() if value is not None}
    async with httpx.AsyncClient(transport=inside, base_url="http://localops", trust_env=False) as client:
        answer = await client.request(method, f"/api/v1{path}", params=given, json=body)
    if answer.is_success:
        return answer.json()
    error = answer.json()
    call.problem = error["code"]
    raise ToolError(_said(error, answer.status_code))


def _said(error: dict[str, Any], status: int) -> str:
    """The same words as in the web app, and what a person or a model needs to do better next time."""
    if status >= 500:
        return f"{error['message']} (request {error['request_id']})"
    details = f" {json.dumps(error['details'], ensure_ascii=False)}" if error["details"] else ""
    return f"{error['message']} [{error['code']}]{details}"
