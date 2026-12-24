"""Access to Claude for the check that runs when someone saves an edit."""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from localops.api.access import Db
from localops.llm.gateway import AnthropicTransport, Budget, Gateway, Transport
from localops.settings import load_config
from localops.workflows.context import record_call, remaining_total
from localops.workflows.runner import ai_is_ready


@lru_cache
def _claude() -> Transport:
    return AnthropicTransport(**load_config("models")["edit_check"])


def transport() -> Transport | None:
    """None without an API key. The edit is then saved as not checked."""
    return _claude() if ai_is_ready() else None


def gateway(session: Db, claude: Annotated[Transport | None, Depends(transport)]) -> Gateway | None:
    return Gateway(claude, record_call, Budget(remaining_total(session))) if claude else None


Ai = Annotated[Gateway | None, Depends(gateway)]
