"""The models a gateway sells: each one's runner app, how it is reached, and its price, in one file.

`GATEWAY_CATALOG_FILE` names it, and it is read once, at startup. It holds no secrets, so errors may
name what is wrong in it.
"""

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from inference_gateway.config import ModelRoute
from inference_gateway.core.accounting import DEFAULT_HOLD, Price


class CatalogError(ValueError):
    pass


class CatalogPrice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    version: str = Field(min_length=1)
    currency: str = Field(default="usd", pattern=r"^[A-Za-z]{3}$")
    input_per_million: Decimal | None = Field(default=None, ge=0)
    cached_input_per_million: Decimal | None = Field(default=None, ge=0)
    output_per_million: Decimal | None = Field(default=None, ge=0)
    per_minute: Decimal | None = Field(default=None, ge=0)
    per_million_characters: Decimal | None = Field(default=None, ge=0)
    per_image: Decimal | None = Field(default=None, ge=0)
    hold: Decimal | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def one_unit(self) -> "CatalogPrice":
        tokens = (self.input_per_million, self.output_per_million)
        others = {
            name: rate
            for name in ("per_minute", "per_million_characters", "per_image")
            if (rate := getattr(self, name)) is not None
        }
        if not others:
            if None in tokens:
                raise ValueError(
                    "give input_per_million and output_per_million, per_minute, "
                    "per_million_characters or per_image"
                )
        elif len(others) > 1:
            raise ValueError(f"give only one of {', '.join(others)}")
        elif (*tokens, self.cached_input_per_million) != (None, None, None):
            raise ValueError(f"{next(iter(others))} replaces the token rates")
        elif self.hold is not None and self.per_minute is None:
            raise ValueError("speech and images hold their whole charge, so they take no hold")
        return self

    def of(self, model: str) -> Price:
        if self.per_minute is not None:
            hold = DEFAULT_HOLD if self.hold is None else self.hold
            return Price.by_minute(
                self.version, model, self.currency.lower(), self.per_minute, hold
            )
        if self.per_million_characters is not None:
            return Price.by_character(
                self.version, model, self.currency.lower(), self.per_million_characters
            )
        if self.per_image is not None:
            return Price.by_image(self.version, model, self.currency.lower(), self.per_image)
        assert self.input_per_million is not None and self.output_per_million is not None
        return Price(
            self.version,
            model,
            self.currency.lower(),
            self.input_per_million,
            self.output_per_million,
            self.cached_input_per_million,
            hold=DEFAULT_HOLD if self.hold is None else self.hold,
        )


@dataclass(frozen=True)
class Catalog:
    routes: tuple[ModelRoute, ...]
    prices: tuple[Price, ...]


def load_catalog(path: str) -> Catalog:
    try:
        document = json.loads(Path(path).read_text("utf-8"), object_pairs_hook=_members)
    except (OSError, ValueError, RecursionError) as exc:
        raise CatalogError(f"GATEWAY_CATALOG_FILE {path} can't be read as JSON: {exc}") from None
    models = document.get("models") if isinstance(document, dict) else None
    if not isinstance(models, list) or not models or document.keys() != {"models"}:
        raise CatalogError(f'{path} must be {{"models": [...]}} with at least one model')
    routes: list[ModelRoute] = []
    prices: dict[str, Price] = {}
    versions: dict[str, str] = {}
    for position, entry in enumerate(models, 1):
        name = entry.get("name") if isinstance(entry, dict) else None
        where = f"{path}: model {name!r}" if isinstance(name, str) else f"{path}: model {position}"
        if not isinstance(entry, dict):
            raise CatalogError(f"{where} must be an object")
        try:
            route = ModelRoute.model_validate({k: v for k, v in entry.items() if k != "price"})
            price = (
                CatalogPrice.model_validate(entry["price"]).of(route.name)
                if entry.get("price") is not None
                else None
            )
        except ValidationError as exc:
            raise CatalogError(f"{where}: {_problems(exc)}") from None
        except ValueError as exc:
            raise CatalogError(f"{where}: {exc}") from None
        if price is not None:
            if route.mode == "realtime" and price.unit != "minute":
                raise CatalogError(f"{where}: a realtime model is priced per_minute")
            if route.mode == "realtime" and entry["price"].get("hold") is not None:
                raise CatalogError(f"{where}: a session holds its next minute, so it takes no hold")
            if route.mode == "validated" and price.unit != "token":
                raise CatalogError(f"{where}: a validated model is priced by tokens")
            # Two apps may serve one model, at one price.
            if prices.setdefault(route.name, price) != price:
                raise CatalogError(f"{where} has two prices")
            if versions.setdefault(price.version, route.name) != route.name:
                raise CatalogError(f"{where}: price version {price.version!r} is used twice")
        routes.append(route)
    return Catalog(tuple(routes), tuple(prices.values()))


def _members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("a setting is given twice")
    return value


def _problems(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(part) for part in e['loc']) or 'it'}: {e['msg']}" for e in exc.errors()
    )
