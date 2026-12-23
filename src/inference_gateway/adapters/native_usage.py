"""Bounded read-only usage extraction. No generation content is reconstructed."""

import json
from typing import Any

from inference_gateway.backends.sse import SSEDecoder
from inference_gateway.core.backend import BackendError
from inference_gateway.core.models import Characters, Finished, Usage


def _count(value: Any) -> int:
    if type(value) is not int or value < 0:
        raise BackendError("Invalid native usage")
    return value


def _optional(value: Any) -> int:
    """Anthropic's cache counts may be null, which means the same as leaving them out."""
    return 0 if value is None else _count(value)


def _cached(details: Any) -> int:
    if details is None:
        return 0
    if not isinstance(details, dict):
        raise BackendError("Invalid native usage details")
    return _count(details.get("cached_tokens", 0))


REPORTS_LIKE_RESPONSES = frozenset({"responses", "responses_compact", "systemone", "decisions"})
FREE = frozenset({"responses_input_tokens", "messages_count_tokens"})


def usage(endpoint: str, data: dict[str, Any]) -> Finished:
    if endpoint in FREE:
        _count(data["input_tokens"])  # The answer itself, and nothing a customer is charged for.
        return Finished("stop", 0, 0)
    u = data["usage"]
    if endpoint == "embeddings":
        return Finished("stop", _count(u["prompt_tokens"]), 0)
    if endpoint == "chat_completions":
        i, o = _count(u["prompt_tokens"]), _count(u["completion_tokens"])
        cached = _cached(u.get("prompt_tokens_details"))
    elif endpoint in REPORTS_LIKE_RESPONSES:
        i, o = _count(u["input_tokens"]), _count(u["output_tokens"])
        cached = _cached(u.get("input_tokens_details"))
    else:
        cached = _optional(u.get("cache_read_input_tokens"))
        i = _count(u["input_tokens"]) + cached + _optional(u.get("cache_creation_input_tokens"))
        o = _count(u["output_tokens"])
    if cached > i:
        raise BackendError("Invalid cached native usage")
    return Finished("stop", i, o, cached)


class UsageObserver:
    def __init__(self, endpoint: str, streaming: bool, limit: int = 1048576) -> None:
        if endpoint == "completions":
            endpoint = "chat_completions"  # The older endpoint reports and streams usage alike.
        known = REPORTS_LIKE_RESPONSES | FREE | {"chat_completions", "messages", "embeddings"}
        if endpoint not in known:
            raise ValueError("Unknown endpoint")
        self.endpoint = endpoint
        self.streaming = streaming
        self.limit = limit
        self.sse = SSEDecoder(limit)
        self.buffer = bytearray()
        self.measured: Finished | None = None
        self.terminal = False
        self.failed = False
        self.initial: dict[str, Any] | None = None
        self.message_delta = False

    def feed(self, chunk: bytes) -> bytes:
        """Return the original object; unknown events remain untouched in delivery."""
        try:
            if not self.streaming:
                if len(self.buffer) + len(chunk) > self.limit:
                    raise BackendError("Native response exceeds observation limit")
                self.buffer.extend(chunk)
            else:
                for frame in self.sse.feed(chunk):
                    self._event(frame)
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
            raise BackendError("Invalid native usage framing") from exc
        return chunk

    def _event(self, frame: str) -> None:
        if self.terminal:
            raise BackendError("Data after native terminal event")
        if self.endpoint == "chat_completions" and frame == "[DONE]":
            self.terminal = True
            return
        data = json.loads(frame)
        if not isinstance(data, dict):
            raise BackendError("Invalid native event")
        if self.endpoint == "chat_completions":
            if data.get("error") is not None:
                self.failed = True
            if data.get("usage") is not None:
                self._measure(usage(self.endpoint, data))
        elif self.endpoint == "responses":
            if data.get("type") in {"response.completed", "response.incomplete", "response.failed"}:
                response = data["response"]
                if response.get("usage") is not None:
                    self._measure(usage(self.endpoint, response))
                self.failed = data["type"] != "response.completed"
                self.terminal = True
            elif data.get("type") == "error":
                self.failed = True
        else:
            kind = data.get("type")
            if kind == "message_start":
                if self.initial is not None:
                    raise BackendError("Duplicate message start")
                self.initial = data["message"]["usage"]
            elif kind == "message_delta" and data.get("usage") is not None:
                if self.initial is None or self.message_delta:
                    raise BackendError("Invalid message usage sequence")
                # Counts are cumulative. Some runtimes finalize input/cache counts
                # in message_delta; retain start fields only when not updated. Null updates nothing.
                self._measure(
                    usage(
                        "messages",
                        {
                            "usage": {
                                **self.initial,
                                **{k: v for k, v in data["usage"].items() if v is not None},
                                "output_tokens": data["usage"]["output_tokens"],
                            }
                        },
                    )
                )
                self.message_delta = True
            elif kind == "message_stop":
                self.terminal = True
            elif kind == "error":
                self.failed = True

    def _measure(self, value: Finished) -> None:
        """Chat usage may arrive on every chunk, each a running total, so the last one counts."""
        last = self.measured
        if last is not None and (
            self.endpoint != "chat_completions"
            or value.input_tokens < last.input_tokens
            or value.output_tokens < last.output_tokens
            or value.cached_input_tokens < last.cached_input_tokens
        ):
            raise BackendError("Duplicate or contradictory native usage")
        self.measured = value

    def so_far(self) -> Finished | None:
        """What a client that left early used: the last total, or a message's reported input."""
        if self.measured is not None or self.endpoint != "messages" or self.initial is None:
            return self.measured
        try:
            started = {**self.initial, "output_tokens": self.initial.get("output_tokens") or 0}
            value = usage("messages", {"usage": started})
        except (BackendError, TypeError, KeyError, AttributeError):
            return None
        return value if value.input_tokens else None  # Zero means not counted yet.

    def finish(
        self, *, require_success: bool = True, require_usage: bool = True
    ) -> Finished | None:
        try:
            if self.streaming:
                self.sse.finish()
            else:
                data = json.loads(self.buffer)
                if self.endpoint == "responses":
                    if data.get("status") not in {"completed", "incomplete", "failed", "cancelled"}:
                        raise BackendError("Unexpected stateless response status")
                    self.failed = data["status"] != "completed"
                if not self.failed or data.get("usage") is not None:
                    self._measure(usage(self.endpoint, data))
                self.terminal = True
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
            raise BackendError("Invalid native usage framing") from exc
        if (
            not self.terminal
            or (require_usage and self.measured is None and not self.failed)
            or (require_success and self.failed)
        ):
            raise BackendError("Native response lacks successful terminal usage")
        return self.measured


class WholeAnswerObserver:
    """Keeps an answer that reports no usage, and measures it by what it holds."""

    failed = False

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.buffer = bytearray()
        self.measured: Usage | None = None

    def feed(self, chunk: bytes) -> bytes:
        if len(self.buffer) + len(chunk) > self.limit:
            raise BackendError("Native response exceeds observation limit")
        self.buffer.extend(chunk)
        return chunk

    def so_far(self) -> Usage | None:
        """Everything arrives together at the end, so leaving before that costs nothing."""
        return self.measured

    def finish(self, *, require_success: bool = True, require_usage: bool = True) -> Usage | None:
        try:
            data = json.loads(self.buffer)
        except (ValueError, RecursionError):
            raise BackendError("Native answer is not JSON") from None
        self.measured = self.measure(data if isinstance(data, dict) else {})
        return self.measured

    def measure(self, data: dict[str, Any]) -> Usage:
        """Raises `BackendError` for an answer without what was asked for."""
        raise NotImplementedError


class ModerationObserver(WholeAnswerObserver):
    """Charged for its text, which the gateway counted, once there are results."""

    def __init__(self, characters: int, limit: int) -> None:
        super().__init__(limit)
        self.characters = Characters(characters)

    def measure(self, data: dict[str, Any]) -> Usage:
        results = data.get("results")
        if not isinstance(results, list) or not results:
            raise BackendError("Moderation answer has no results")
        return self.characters


class SpeechObserver:
    """Speech reports no usage: whole audio is charged for its text, which the gateway counted."""

    failed = False

    def __init__(self, characters: int) -> None:
        self.characters = Characters(characters)
        self.measured: Usage | None = None
        self.started = False

    def feed(self, chunk: bytes) -> bytes:
        self.started = self.started or bool(chunk)
        return chunk

    def so_far(self) -> Usage | None:
        """The runner has the whole text, so a client that leaves once audio comes pays for it."""
        return self.characters if self.started else None

    def finish(self, *, require_success: bool = True, require_usage: bool = True) -> Usage | None:
        if not self.started:
            raise BackendError("Speech answer has no audio")
        self.measured = self.characters
        return self.measured
