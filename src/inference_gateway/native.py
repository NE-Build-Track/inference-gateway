"""Native forwarding lifecycle, reusable by an HTTP adapter with a raw transport."""

import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass

import anyio

from inference_gateway.adapters.alterations import StreamUsageFilter
from inference_gateway.adapters.native_usage import (
    ModerationObserver,
    SpeechObserver,
    UsageObserver,
    WholeAnswerObserver,
)
from inference_gateway.adapters.pictures import ImagesObserver
from inference_gateway.adapters.recording import CONVERTED, TranscriptObserver
from inference_gateway.core.accounting import believable
from inference_gateway.core.backend import BackendError
from inference_gateway.core.models import Usage
from inference_gateway.core.native import NativeBackend, NativeRequest


@dataclass(frozen=True)
class NativeDelivery:
    status_code: int
    headers: tuple[tuple[str, str], ...]
    body: AsyncGenerator[bytes, None]


def response_headers(headers: tuple[tuple[str, str], ...]) -> tuple[tuple[str, str], ...]:
    # Explicit public headers, never cookies, internal credentials, or payment control fields.
    allowed = {"content-type", "retry-after", "anthropic-version", "x-request-id", "request-id"}
    connection = {
        p.strip().lower() for k, v in headers if k.lower() == "connection" for p in v.split(",")
    }
    return tuple((k, v) for k, v in headers if k.lower() in allowed - connection)


@asynccontextmanager
async def forward(
    backend: NativeBackend,
    request: NativeRequest,
    *,
    bind_job: Callable[[str, str], None],
    record_usage: Callable[[str, Usage], None],
    record_outcome: Callable[[str, str], None],
    deadline_seconds: float = 300,
) -> AsyncIterator[NativeDelivery]:
    """Caller authenticates/begins accounting first and owns this context through send.

    Includes open, consumption and downstream backpressure in one deadline. Errors
    after headers abort delivery; never invent provider SSE error events. No retries.
    """
    outcome = "failed"
    stream = None
    body = None
    iterator = None
    recorded = whole = left = False
    limit = request.answer_limit
    observer: UsageObserver | SpeechObserver | TranscriptObserver | WholeAnswerObserver
    if request.endpoint == "moderations":
        observer = ModerationObserver(request.count, limit)
    elif request.endpoint == "speech":
        observer = SpeechObserver(request.count)
    elif request.images is not None:
        observer = ImagesObserver(request.images, limit)
    elif request.recording:
        observer = TranscriptObserver(request.transcript, limit)
    else:
        observer = UsageObserver(request.endpoint, request.streaming, limit)

    def persist() -> None:
        """Record the last measurement once: at the end, or when the delivery is cut short."""
        nonlocal recorded
        measured = observer.so_far() if outcome == "disconnected" else observer.measured
        if measured is not None and not recorded:
            recorded = True
            if not believable(measured):
                logging.getLogger("inference_gateway").warning(
                    "impossible_token_count request_id=%s", request.request_id
                )
                return
            record_usage(request.request_id, measured)

    try:
        async with asyncio.timeout(deadline_seconds):
            stream = await backend.open(request)
            bind_job(request.request_id, stream.job_id)
            if any(
                k.lower() == "content-encoding" and v.lower() not in {"identity", ""}
                for k, v in stream.headers
            ):
                raise BackendError("Encoded native responses require an admitted decoding profile")
            if (
                request.endpoint == "speech"
                and 200 <= stream.status_code < 300
                and any(
                    k.lower() == "content-type" and "json" in v.lower() for k, v in stream.headers
                )
            ):
                raise BackendError("Speech answer is not audio")  # So it isn't charged.
            iterator = stream.__aiter__()

            async def chunks() -> AsyncGenerator[bytes, None]:
                nonlocal outcome, whole
                assert stream is not None and iterator is not None
                answered = 200 <= stream.status_code < 300
                hidden = (
                    StreamUsageFilter(keep_total=request.stream_usage == "final")
                    if request.stream_usage in {"hide", "final"}
                    else None
                )
                async for raw in iterator:
                    if answered:
                        observer.feed(raw)
                        if hidden is not None:
                            raw = hidden.feed(raw)
                        if request.transcript is not None:
                            raw = b""  # Sent whole below, in the format the client asked for.
                    if raw:
                        yield raw
                    whole = isinstance(observer, UsageObserver) and observer.terminal
                if answered:
                    if hidden is not None and (rest := hidden.finish()):
                        yield rest
                    if isinstance(observer, TranscriptObserver) and request.transcript is not None:
                        yield observer.converted()
                    try:
                        observer.finish(
                            require_success=False, require_usage=request.stream_usage != "absent"
                        )
                    finally:
                        persist()
                    await stream.complete()
                    outcome = "failed" if observer.failed else "succeeded"
                    try:
                        if observer.measured is not None and believable(observer.measured):
                            await asyncio.wait_for(
                                backend.report_usage(stream.job_id, observer.measured), 5
                            )
                    except Exception:
                        logging.getLogger("inference_gateway").warning(
                            "native_usage_report_failed request_id=%s", request.request_id
                        )
                # Non-2xx bytes are passed through; transport owns paid failure settlement.

            body = chunks()
            answer = response_headers(stream.headers)
            if request.transcript is not None and 200 <= stream.status_code < 300:
                kept = tuple((k, v) for k, v in answer if k.lower() != "content-type")
                answer = (*kept, ("content-type", CONVERTED[request.transcript][1]))
            yield NativeDelivery(stream.status_code, answer, body)
    except (asyncio.CancelledError, GeneratorExit):
        outcome, left = "disconnected", True
        if whole:  # SDKs hang up at the end marker, often before the runner closes its stream.
            outcome = "failed"
            with suppress(BackendError):
                observer.finish(require_usage=request.stream_usage != "absent")
                outcome = "succeeded"
        raise
    finally:
        with anyio.CancelScope(shield=True):
            try:
                if stream is not None:
                    try:
                        try:
                            persist()  # Before any wait, and before the outcome.
                        finally:
                            if outcome != "succeeded":
                                await stream.disconnected()
                            elif left:
                                await stream.complete()
                    finally:
                        try:
                            if body is not None:
                                await body.aclose()
                        finally:
                            try:
                                if iterator is not None:
                                    await iterator.aclose()
                            finally:
                                await stream.aclose()
            finally:
                record_outcome(request.request_id, outcome)
