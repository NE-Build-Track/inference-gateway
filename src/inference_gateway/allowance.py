"""Warns the operator before the gateway's allowance runs out, which stops every paid request."""

import asyncio
import json
import logging

from inference_gateway.core.accounting import plain
from inference_gateway.core.supply import Supply

EVERY_SECONDS = 60
logger = logging.getLogger("inference_gateway")


async def look(supply: Supply, before: str = "enough") -> str:
    """Logs what changed since `before`, so one shortage is a few lines and not one a minute."""
    try:
        found = await supply.allowance()
    except Exception:
        if before != "unreadable":
            logger.warning(json.dumps({"event": "allowance_unreadable"}))
        return "unreadable"
    now = f"low {found.status}" if found.low else "enough"
    if now != before and (found.low or before.startswith("low")):
        level = logging.WARNING if found.low else logging.INFO
        record = {
            "event": "allowance_low" if found.low else "allowance_enough",
            "status": found.status,
            "available": None if found.available is None else plain(found.available),
            "warn_below": plain(found.warn_below),
            "currency": found.currency,
        }
        logger.log(level, json.dumps(record))
    return now


async def watch(supply: Supply) -> None:
    state = "enough"
    while True:
        state = await look(supply, state)
        await asyncio.sleep(EVERY_SECONDS)
