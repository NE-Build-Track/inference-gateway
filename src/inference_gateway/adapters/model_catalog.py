"""Which models each SDK may see, and the list format that SDK parses."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from inference_gateway.core.accounting import Unit

Family = Literal["openai", "anthropic", "systemone"]

# A native model is listed only if it serves every endpoint the caller's SDK can reach. One OpenAI
# SDK covers chat and Responses, and a list request does not say which the caller will use.
FAMILY_ENDPOINTS: Mapping[Family, tuple[str, ...]] = {
    "openai": ("chat_completions", "responses"),
    "anthropic": ("messages",),
    "systemone": ("systemone",),
}
# OpenAI's SDK also reaches models that do one other thing. Each of these endpoints lists a model by
# itself, if the model has a price in the unit the endpoint is charged by.
OPENAI_ALONE: Mapping[str, Unit] = {
    "speech": "character",
    "transcriptions": "minute",
    "translations": "minute",
    "image_generations": "image",
    "image_edits": "image",
    "image_variations": "image",
    "embeddings": "token",
    "decisions": "token",
    "moderations": "character",
}


def charged_by(endpoint: str) -> Unit:
    """The unit of an endpoint's prices. A model priced in another unit isn't for sale there."""
    return "minute" if endpoint == "realtime" else OPENAI_ALONE.get(endpoint, "token")


# The gateway translates validated routes to these. Nothing translates decisions.
TRANSLATED_ENDPOINTS = frozenset({"chat_completions", "responses", "messages"})

# Matches the catalog's `created: 0`: the date is unknown, not 1970.
UNKNOWN_DATE = "1970-01-01"


@dataclass(frozen=True)
class Listing:
    name: str
    display_name: str
    description: str = ""
    release_date: str = UNKNOWN_DATE


def caller_family(headers: Mapping[str, str]) -> Family:
    """Select a view, never access: a forged header only reshapes what the key may already see."""
    if "anthropic-version" in headers:
        return "anthropic"
    if "x-typesafe-sdk" in headers:
        return "systemone"
    return "openai"


# The SDK's type has these too, and null in them means that there is nothing to say.
ANTHROPIC_UNKNOWN = (
    "capabilities",
    "deprecated_at",
    "line",
    "max_input_tokens",
    "max_tokens",
    "retires_at",
)


def entry(family: Family, listing: Listing, owned_by: str) -> dict[str, Any]:
    """One model, as the caller's SDK reads it in a list or by itself."""
    if family == "systemone":
        return {
            "name": listing.name,
            "description": listing.description,
            "release_date": listing.release_date,
        }
    if family == "anthropic":
        return {
            "type": "model",
            "id": listing.name,
            "display_name": listing.display_name,
            "created_at": f"{listing.release_date}T00:00:00Z",
            # A listed model can be used, and the gateway knows nothing about the rest.
            "lifecycle": "active",
            **dict.fromkeys(ANTHROPIC_UNKNOWN),
        }
    return {"id": listing.name, "object": "model", "created": 0, "owned_by": owned_by}


def render(family: Family, listings: Iterable[Listing], owned_by: str) -> dict[str, Any]:
    rows = tuple(listings)
    entries = [entry(family, row, owned_by) for row in rows]
    if family == "systemone":
        return {"models": entries}
    if family == "anthropic":
        return {
            "data": entries,
            "has_more": False,
            "first_id": rows[0].name if rows else None,
            "last_id": rows[-1].name if rows else None,
        }
    return {"object": "list", "data": entries}
