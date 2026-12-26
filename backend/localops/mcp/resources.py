"""The same information as in the reading tools, for assistants that attach documents to a conversation."""

import functools
from collections.abc import Awaitable, Callable
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError

from localops.mcp import tools
from localops.mcp.bridge import ask


async def clients() -> dict[str, Any]:
    """The clients you may work with."""
    return await tools.list_clients()


async def client(client_id: str) -> dict[str, Any]:
    """One client and its Google connection."""
    return await tools.get_client_details(client_id)


async def locations(client_id: str) -> dict[str, Any]:
    """A client's locations with their official details."""
    return await tools.get_locations(client_id)


async def brand_guidelines(client_id: str) -> dict[str, Any]:
    """How a client's texts should sound, and what they may never say."""
    found = await tools.get_client_details(client_id)
    return {name: found[name] for name in ("client_name", "brand_voice", "never_say", "rules")}


async def review_policy() -> dict[str, Any]:
    """What each kind of review leads to, and how serious it is."""
    return await ask("GET", "/review-policy")


async def pending_approvals() -> dict[str, Any]:
    """The 25 most urgent proposals that wait for a person."""
    return await tools.get_pending_approvals()


async def dashboard() -> dict[str, Any]:
    """Counts and scores for every client."""
    return await tools.get_dashboard_metrics()


ALL = {
    "localops://clients": clients,
    "localops://clients/{client_id}": client,
    "localops://clients/{client_id}/locations": locations,
    "localops://clients/{client_id}/brand-guidelines": brand_guidelines,
    "localops://review-policy": review_policy,
    "localops://approvals/pending": pending_approvals,
    "localops://dashboard": dashboard,
}


def _said_plainly(read: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
    """A refusal reaches the assistant in words. Anything else stays a crash, which says nothing."""

    @functools.wraps(read)
    async def read_or_refuse(*args: Any, **kwargs: Any) -> Any:
        try:
            return await read(*args, **kwargs)
        except ToolError as refused:
            raise ResourceError(str(refused)) from None

    return read_or_refuse


def add_to(server: MCPServer) -> None:
    for uri, read in ALL.items():
        server.resource(uri, mime_type="application/json")(_said_plainly(read))
