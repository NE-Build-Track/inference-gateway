"""One thread for ledger writes, so their disk waits never stall the event loop."""

import asyncio
import json
import logging
import sqlite3
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, TypeVar

from inference_gateway.core.accounting import LedgerUnavailable

T = TypeVar("T")


class LedgerWriter:
    """Applies writes on one thread, in the order they were queued.

    A write is queued before its caller first awaits, so cancelling the caller never drops it, and
    one thread keeps a request's writes in order: begin, job, usage, then outcome.

    What a request owes must not be lost to a locked database or a full disk. `send` and `keep` set
    such a write aside, and it goes in before any `write` does. So no request is admitted while a
    charge waits, and only the requests that already run can add to what waits. A write may be tried
    again after it went in, so each one given to them must do nothing the second time.
    """

    def __init__(self) -> None:
        self._pool: ThreadPoolExecutor | None = None
        # Oldest first. Only the writer's thread touches it.
        self._waiting: deque[tuple[Callable[..., object], tuple[Any, ...]]] = deque()

    def _submit(self, write: Callable[..., T], *args: Any) -> Future[T]:
        if self._pool is None:
            self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ledger-writer")
        return self._pool.submit(write, *args)

    def send(self, write: Callable[..., object], *args: Any) -> None:
        """Queue a write that must not be lost. A failure is logged by name and request ID."""
        self._submit(self._apply_or_set_aside, write, args).add_done_callback(_logged(write, args))

    async def keep(self, write: Callable[..., object], *args: Any) -> None:
        """Like `send`, but wait until the write is applied or set aside, and raise its error."""
        await self._wait(self._submit(self._apply_or_set_aside, write, args), write, args)

    async def write(self, write: Callable[..., T], *args: Any) -> T:
        """Queue a write, wait for it, and raise its error. Cancelling the wait keeps the write.

        `LedgerUnavailable`: it wasn't applied and won't be, because the database can't be written.
        """
        return await self._wait(self._submit(self._apply_in_turn, write, args), write, args)

    async def catch_up(self) -> None:
        """Apply what was set aside, or raise `LedgerUnavailable`."""
        await self.write(_nothing)

    async def flush(self) -> None:
        """Wait until every write queued so far has been applied or set aside."""
        await self._wait(self._submit(_nothing), _nothing, ())

    def close(self) -> None:
        """Apply queued writes, then stop the thread. A later write starts a new one."""
        pool, self._pool = self._pool, None
        if pool is not None:
            pool.submit(self._finish)
            pool.shutdown(wait=True)

    async def _wait(
        self, applied: Future[T], write: Callable[..., object], args: tuple[Any, ...]
    ) -> T:
        try:
            return await asyncio.shield(asyncio.wrap_future(applied))
        except asyncio.CancelledError:
            applied.add_done_callback(_logged(write, args))
            raise

    # --- On the writer's thread ---

    def _apply_or_set_aside(self, write: Callable[..., object], args: tuple[Any, ...]) -> None:
        # Behind others it only joins them, so a locked database is waited for once, not for each.
        if not self._waiting:
            try:
                write(*args)
                return
            except sqlite3.OperationalError as exc:
                if not _may_pass(exc):
                    raise
            _log("ledger_write_delayed", write, args)
        self._waiting.append((write, args))

    def _apply_in_turn(self, write: Callable[..., T], args: tuple[Any, ...]) -> T:
        self._apply_waiting()
        try:
            return write(*args)
        except sqlite3.OperationalError as exc:
            if _may_pass(exc):
                raise LedgerUnavailable from None
            raise

    def _apply_waiting(self) -> None:
        count = len(self._waiting)
        while self._waiting:
            write, args = self._waiting[0]
            try:
                write(*args)
            except Exception as exc:
                if _may_pass(exc):
                    raise LedgerUnavailable from None
                _log("ledger_write_failed", write, args)
            self._waiting.popleft()
        if count:
            logging.getLogger("inference_gateway").warning(
                json.dumps({"event": "ledger_caught_up", "writes": count})
            )

    def _finish(self) -> None:
        try:
            self._apply_waiting()
        except LedgerUnavailable:
            for write, args in self._waiting:
                _log("ledger_write_failed", write, args)
            self._waiting.clear()


def _nothing() -> None:
    return None


def _may_pass(exc: Exception) -> bool:
    """Locked, full or out of reach: the same write can work later. A mistake in it can't."""
    code = getattr(exc, "sqlite_errorcode", sqlite3.SQLITE_ERROR)
    return isinstance(exc, sqlite3.OperationalError) and code & 0xFF != sqlite3.SQLITE_ERROR


def _log(event: str, write: Callable[..., object], args: tuple[Any, ...]) -> None:
    """Names the write and the request only: an exception may quote ledger values."""
    logging.getLogger("inference_gateway").warning(
        json.dumps(
            {
                "event": event,
                "write": getattr(write, "__name__", "write"),
                "request_id": args[0] if args and isinstance(args[0], str) else None,
            }
        )
    )


def _logged(write: Callable[..., object], args: tuple[Any, ...]) -> Callable[[Any], None]:
    def check(future: Any) -> None:
        if not future.cancelled() and future.exception() is not None:
            _log("ledger_write_failed", write, args)

    return check
