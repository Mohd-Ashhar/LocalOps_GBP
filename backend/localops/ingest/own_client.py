"""A client that is not in the Passionfruit database, described in a YAML file.

The file holds real business details, so it belongs in `private/`, which git ignores.
"""

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from localops.domain.models import DAYS, Client, Location, Offer
from localops.listings.normalize import is_valid_hours


class _Location(Location):
    @field_validator("hours")
    @classmethod
    def _every_day_is_readable(cls, hours: dict[str, str]) -> dict[str, str]:
        if set(hours) != set(DAYS) or not all(is_valid_hours(value) for value in hours.values()):
            raise ValueError(f"give {', '.join(DAYS)}, each as 09:00-18:00 or closed")
        return hours

    @field_validator("status")
    @classmethod
    def _open_or_closed(cls, status: str) -> str:
        if status not in ("open", "closed"):
            raise ValueError("write open or closed")
        return status


class ClientFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client: Client
    locations: list[_Location] = Field(min_length=1)
    offers: list[Offer] = []


def read_client_file(path: Path) -> dict[str, list[dict[str, Any]]]:
    """The same rows that the Passionfruit database would give. Listings and reviews have to come from Google."""
    try:
        given = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise ValueError(f"{path.name} is not valid YAML") from error
    if not isinstance(given, dict) or not isinstance(given.get("client"), dict):
        raise ValueError(f"{path.name} needs a 'client' and its 'locations'")
    client_id = given["client"].get("client_id")
    for row in [*(given.get("locations") or []), *(given.get("offers") or [])]:
        if isinstance(row, dict):
            row["client_id"] = client_id  # so that nobody has to repeat it, and it cannot name another client
    try:
        file = ClientFile.model_validate(given)
    except ValidationError as error:
        problems = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]
        raise ValueError("; ".join(problems)) from None
    return {
        "clients": [file.client.model_dump()],
        "locations": [location.model_dump() for location in file.locations],
        "listings": [],
        "reviews": [],
        "offers": [offer.model_dump() for offer in file.offers],
    }
