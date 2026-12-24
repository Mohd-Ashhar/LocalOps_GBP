"""Access to Claude for the check that runs when someone saves an edit."""

from decimal import Decimal
from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from localops.llm.gateway import AnthropicTransport, Budget, Gateway, Transport
from localops.settings import load_config
from localops.workflows.context import record_call, total_left
from localops.workflows.runner import ai_is_ready


@lru_cache
def _claude() -> Transport:
    return AnthropicTransport(**load_config("models")["edit_check"])


def transport() -> Transport | None:
    """None without an API key. The edit is then saved as not checked."""
    return _claude() if ai_is_ready() else None


def gateway(claude: Annotated[Transport | None, Depends(transport)]) -> Gateway | None:
    limit = Decimal(str(load_config("models")["run_budget_usd"]))  # far more than the check of one edit costs
    return Gateway(claude, record_call, Budget(limit, total_left)) if claude else None


Ai = Annotated[Gateway | None, Depends(gateway)]
