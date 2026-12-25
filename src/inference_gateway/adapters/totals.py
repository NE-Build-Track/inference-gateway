"""Totals over any number of requests, added up inside the database."""

import sqlite3
from collections import defaultdict
from decimal import Context, Decimal
from typing import Any, Literal

from inference_gateway.adapters.answers import Amount, Total, TotalRow, Totals
from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.core.accounting import plain

By = Literal["day", "model", "user"]
DAY = 86400
LONGEST = 366 * DAY
EXACT = Context(prec=60)
GROUPS = {
    "day": "CAST((r.created-:start)/86400 AS INTEGER)",
    "model": "r.model",
    "user": "r.user_id",
}
COUNTS = ("requests", "failed", "input_tokens", "output_tokens", "seconds", "characters", "images")
UNKNOWN = ("charge_unknown", "cost_unknown", "margin_unknown")
# The same rules as for one request: what isn't billable is a charge of nothing, and a request that
# made no network job cost nothing. A margin needs both amounts, in one currency.
CHARGED = (
    "(r.billing_status='not_billable' OR EXISTS(SELECT 1 FROM entries k WHERE k.request_id=r.id))"
)
COST = "CASE WHEN r.wholesale_status='none' THEN '0' ELSE r.wholesale_amount END"
COST_IN = "CASE WHEN r.wholesale_status='none' THEN p.currency ELSE r.wholesale_currency END"
COMPARABLE = f"({COST} IS NOT NULL AND {COST_IN}=p.currency AND {CHARGED})"


class _Sum:
    """Adds decimals exactly. SQLite's own `sum` would turn them into binary fractions."""

    def __init__(self) -> None:
        self.total: Decimal | None = None

    def step(self, amount: str | None) -> None:
        if amount is not None:
            self.total = EXACT.add(self.total or Decimal(0), Decimal(amount))

    def finalize(self) -> str | None:
        return None if self.total is None else plain(self.total)


class _Tally:
    """What is counted so far for one group, or for everything."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = dict.fromkeys((*COUNTS, *UNKNOWN), 0)
        self.charges, self.costs = (
            defaultdict[str, Decimal](Decimal),
            defaultdict[str, Decimal](Decimal),
        )
        self.margins = defaultdict[str, Decimal](Decimal)

    def add(self, row: sqlite3.Row) -> None:
        for name in self.counts:
            self.counts[name] += row[name] or 0
        if row["cost"] is not None:
            _add(self.costs, row["cost_in"], row["cost"])
        if row["comparable_cost"] is not None:
            _add(self.margins, row["currency"], "-" + row["comparable_cost"])

    def charge(self, row: sqlite3.Row) -> None:
        _add(self.charges, row["currency"], row["charge"])
        if row["comparable_charge"] is not None:
            _add(self.margins, row["currency"], row["comparable_charge"])

    @property
    def fields(self) -> dict[str, Any]:
        return self.counts | {
            name: [Amount(amount=plain(a), currency=c) for c, a in sorted(amounts.items())]
            for name, amounts in (
                ("charges", self.charges),
                ("costs", self.costs),
                ("margins", self.margins),
            )
        }


def _add(amounts: dict[str, Decimal], currency: str, amount: str) -> None:
    amounts[currency] = EXACT.add(amounts[currency], Decimal(amount))


def totals(
    ledger: SQLiteLedger, start: float, end: float, by: By, limit: int, user: str | None = None
) -> Totals:
    """Everything between two times, and its parts: the newest day first, or the largest charge.

    With `user`, only what that user asked for.
    """
    if not 0 <= start < end or end - start > LONGEST:
        raise ValueError("Use a positive window of at most 366 days")
    group, given = GROUPS[by], {"start": start, "end": end, "user": user}
    wanted = "r.created>=:start AND r.created<:end" + (" AND r.user_id=:user" if user else "")
    everything, parts = _Tally(), defaultdict[Any, _Tally](_Tally)
    with ledger.connection() as db:
        db.create_aggregate("exact", 1, _Sum)  # type: ignore[arg-type]
        db.execute("BEGIN")  # One view of the requests and of their entries.
        for row in db.execute(
            f"SELECT {group} AS part,p.currency,{COST_IN} AS cost_in,count(*) AS requests,"
            "sum(r.outcome IN ('failed','interrupted')) AS failed,"
            + ",".join(f"sum(r.{name}) AS {name}" for name in COUNTS[2:])
            + f",sum(NOT {CHARGED}) AS charge_unknown,sum({COST} IS NULL) AS cost_unknown,"
            f"sum(NOT {COMPARABLE}) AS margin_unknown,exact({COST}) AS cost,"
            f"exact(CASE WHEN {COMPARABLE} THEN {COST} END) AS comparable_cost "
            f"FROM requests r JOIN prices p ON p.version=r.price_version WHERE {wanted} "
            "GROUP BY part,p.currency,cost_in",
            given,
        ):
            for tally in (everything, parts[row["part"]]):
                tally.add(row)
        for row in db.execute(
            f"SELECT {group} AS part,p.currency,exact(e.amount) AS charge,"
            f"exact(CASE WHEN {COMPARABLE} THEN e.amount END) AS comparable_charge "
            "FROM requests r JOIN prices p ON p.version=r.price_version "
            f"JOIN entries e ON e.request_id=r.id WHERE {wanted} GROUP BY part,p.currency",
            given,
        ):
            for tally in (everything, parts[row["part"]]):
                tally.charge(row)

    def place(part: Any) -> tuple[Any, ...]:
        if by == "day":
            return (-part,)
        return (-sum(parts[part].charges.values()), -parts[part].counts["requests"], part)

    rows = [
        TotalRow(
            start_time=int(start) + part * DAY if by == "day" else None,
            model=part if by == "model" else None,
            user_id=part if by == "user" else None,
            **parts[part].fields,
        )
        for part in sorted(parts, key=place)[:limit]
    ]
    return Totals(total=Total(**everything.fields), data=rows, has_more=len(parts) > limit)
