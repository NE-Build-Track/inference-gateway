"""The public page of models: the built page, with today's prices written into it.

Whoever reads it runs no script, so a search engine sees what a person sees.
"""

from decimal import Decimal
from html import escape
from typing import Any

ADDRESS, MODELS = "<!--address-->", "<!--models-->"
SIGNS = {"usd": "$", "eur": "\u20ac", "gbp": "\u00a3"}
TABLES = (
    (
        "token",
        "Price per million tokens",
        (
            ("Input", "input_per_million"),
            ("Cached input", "cached_input_per_million"),
            ("Output", "output_per_million"),
        ),
    ),
    ("minute", "Price per minute", (("Price", "per_minute"),)),
    ("character", "Price per million characters", (("Price", "per_million_characters"),)),
    ("image", "Price per image", (("Price", "per_image"),)),
)


def money(amount: str, currency: str) -> str:
    """Every digit of a price, and at least the cents."""
    whole, _, part = format(Decimal(amount), ",f").partition(".")
    number = f"{whole}.{part.rstrip('0').ljust(2, '0')}"
    sign = SIGNS.get(currency)
    return f"{sign}{number}" if sign else f"{number}\u00a0{escape(currency.upper())}"


def _row(price: dict[str, Any], rates: tuple[tuple[str, str], ...]) -> str:
    # Cached input without a price of its own costs what other input costs.
    usual = {"cached_input_per_million": price["input_per_million"]}
    cells = "".join(
        f'<td class="number">{money(price[rate] or usual[rate], price["currency"])}</td>'
        for _, rate in rates
    )
    return f'<tr><th scope="row">{escape(price["model"])}</th>{cells}</tr>'


def _table(unit: str, title: str, rates: tuple[tuple[str, str], ...], rows: list[str]) -> str:
    heads = "".join(f'<th scope="col" class="number">{name}</th>' for name, _ in rates)
    return (
        f'<h2 id="{unit}">{title}</h2>'
        f'<section class="scroller" aria-labelledby="{unit}" tabindex="0">'
        f'<table aria-labelledby="{unit}">'
        f'<thead><tr><th scope="col">Model</th>{heads}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></section>"
    )


def page(frame: str, address: str, prices: list[dict[str, Any]] | None) -> str:
    """`prices` is None if they can't be had now."""
    if prices is None:
        filled = "<p>The prices can't be shown now. Try again in a minute.</p>"
    else:
        found = sorted(prices, key=lambda price: price["model"].lower())
        rows = {
            unit: [_row(price, rates) for price in found if price["unit"] == unit]
            for unit, _, rates in TABLES
        }
        filled = "".join(
            _table(unit, title, rates, rows[unit]) for unit, title, rates in TABLES if rows[unit]
        )
        filled = filled or "<p>No model is for sale yet.</p>"
    link = f'<link rel="canonical" href="{escape(address)}" />'
    return frame.replace(ADDRESS, link).replace(MODELS, filled)
