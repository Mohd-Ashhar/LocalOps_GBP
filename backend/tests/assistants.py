"""AI assistants in tests: a real MCP client, connected to our server inside the test process."""

import uuid
from datetime import timedelta
from typing import Any

import anyio
from mcp import Client
from mcp.types import CallToolResult
from sqlalchemy import select

from localops.api import tokens
from localops.db.models import ToolCall, User
from localops.domain.enums import Permission
from localops.mcp import server

EVERYTHING = tuple(Permission)


def issue(db, role: str = "csm", clients=("T1",), permissions=EVERYTHING, days: int = 30) -> tuple[uuid.UUID, str]:
    """An access token's ID and secret, for one of the people from people.py."""
    with db() as session:
        user = session.scalars(select(User).where(User.role == role)).one()
        row, secret = tokens.issue(session, user, f"{role}'s Claude", list(clients), set(permissions), days)
        return row.id, secret


def connected(token_id: uuid.UUID) -> Client:
    return Client(server.build(lambda: token_id))


def use(token_id: uuid.UUID, *calls: tuple[str, dict[str, Any]]) -> list[CallToolResult]:
    """Several calls in one conversation."""

    async def talk() -> list[CallToolResult]:
        async with connected(token_id) as client:
            return [await client.call_tool(name, arguments) for name, arguments in calls]

    return anyio.run(talk)


def answer(token_id: uuid.UUID, name: str, **arguments: Any) -> dict[str, Any]:
    result = use(token_id, (name, arguments))[0]
    assert not result.is_error, result.content[0].text
    return result.structured_content


def refusal(token_id: uuid.UUID, name: str, **arguments: Any) -> str:
    result = use(token_id, (name, arguments))[0]
    assert result.is_error, result.structured_content
    return result.content[0].text


def recorded(db) -> list[ToolCall]:
    with db() as session:
        return list(session.scalars(select(ToolCall).order_by(ToolCall.id)))


def older(db, row_type: type, row_id: uuid.UUID, **age: float) -> None:
    """Moves the end of a token or a request into the past."""
    with db() as session:
        session.get_one(row_type, row_id).expires_at -= timedelta(**age)
