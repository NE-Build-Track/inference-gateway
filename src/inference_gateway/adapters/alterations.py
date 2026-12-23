"""Every change the gateway makes to an SDK request or its answer, and the flags that turn each off.

Documented for operators and clients in docs/product-specs/sdk-alterations.md; change both together.
A change edits its own member of the client's JSON text, so every other byte stays as it was sent.
"""

import json
import re
from dataclasses import dataclass
from typing import Any

from inference_gateway.core.backend import BackendError
from inference_gateway.core.native import StreamUsage

STORED_FOLLOW_UP = (
    "This gateway doesn't store responses, so previous_response_id and conversation can't be used. "
    "Send the whole conversation in input."
)
BACKGROUND = "This gateway doesn't store responses, so background responses aren't available."
USAGE_REQUIRED = (
    "Streamed completions are billed by token usage here: "
    'set stream_options to {"include_usage": true}.'
)

# vLLM and SGLang then report the usage so far on every chunk, not only at the end.
RUNNING_USAGE = "continuous_usage_stats"

_DECODER = json.JSONDecoder()
_SPACE = re.compile(r"[ \t\n\r]*")
_EVENT_END = re.compile(rb"\r\n\r\n|\n\r\n|\n\n|\r\r")


class RefusedRequest(Exception):
    """A request the gateway won't serve. The message is fixed text, safe to show the client."""


@dataclass(frozen=True)
class Alterations:
    add_stream_usage: bool = True
    force_store_false: bool = True
    add_running_usage: bool = True


DEFAULTS = Alterations()


def _members(text: str) -> dict[str, tuple[int, int, int]]:
    """Where each member of a valid JSON object starts, and its value starts and ends."""
    found: dict[str, tuple[int, int, int]] = {}

    def skip(at: int) -> int:
        match = _SPACE.match(text, at)
        assert match is not None
        return match.end()

    at = skip(skip(0) + 1)
    while text[at] != "}":
        start = at
        key, at = _DECODER.raw_decode(text, at)
        value = skip(skip(at) + 1)
        _, end = _DECODER.raw_decode(text, value)
        found[key] = (start, value, end)
        at = skip(end)
        if text[at] == ",":
            at = skip(at + 1)
    return found


def set_member(text: str, key: str, value: str) -> str:
    """The object with one member set to a JSON value, added first when missing."""
    members = _members(text)
    if key in members:
        _, start, end = members[key]
        return text[:start] + value + text[end:]
    at = text.index("{") + 1
    return f"{text[:at]}{json.dumps(key)}:{value}{',' if members else ''}{text[at:]}"


def drop_member(text: str, key: str) -> str:
    members = _members(text)
    if key not in members:
        return text
    start, _, end = members[key]
    following = text.find(",", end, next((s for s, _, _ in members.values() if s > end), end))
    if following >= 0:
        return text[:start] + text[following + 1 :].lstrip(" \t\n\r")
    before = text[:start].rstrip(" \t\n\r")
    return before.removesuffix(",") + text[end:]


def refuse_stored_state(data: dict[str, Any]) -> None:
    """Dropping these fields would answer without the conversation the client refers to."""
    if data.get("previous_response_id") is not None or data.get("conversation") is not None:
        raise RefusedRequest(STORED_FOLLOW_UP)
    if data.get("background") not in (None, False):
        raise RefusedRequest(BACKGROUND)


def without_storage(endpoint: str, data: dict[str, Any], text: str, flags: Alterations) -> str:
    """Responses are stored unless a request says otherwise; chat completions only when asked."""
    if not flags.force_store_false or endpoint not in {"responses", "chat_completions"}:
        return text
    store = data.get("store")
    if store is not None and type(store) is not bool:
        raise ValueError("store must be a boolean")
    if store is True or (endpoint == "responses" and store is None):
        return set_member(text, "store", "false")
    return text


def with_stream_usage(
    data: dict[str, Any], text: str, flags: Alterations, *, metered: bool
) -> tuple[str, StreamUsage]:
    """A streamed completion's body, and what its answer holds (`StreamUsage`)."""
    options = data.get("stream_options")
    if options is not None and not isinstance(options, dict):
        raise ValueError("stream_options must be an object")
    asked = (options or {}).get("include_usage")
    if asked is not None and type(asked) is not bool:
        raise ValueError("include_usage must be a boolean")
    if not asked and not flags.add_stream_usage:
        if metered:
            raise RefusedRequest(USAGE_REQUIRED)
        return text, "absent"
    shown: StreamUsage = "deliver" if asked else "hide"
    # A client that leaves early is charged for the last running total, so billing asks for them.
    running = metered and flags.add_running_usage and not (options or {}).get(RUNNING_USAGE)
    if asked and not running:
        return text, shown
    if options is None:
        text = set_member(text, "stream_options", "{}")
    _, start, end = _members(text)["stream_options"]
    wanted = text[start:end]
    if not asked:
        wanted = set_member(wanted, "include_usage", "true")
    if running:
        wanted = set_member(wanted, RUNNING_USAGE, "true")
        shown = "final" if asked else "hide"
    return text[:start] + wanted + text[end:], shown


class StreamUsageFilter:
    """Takes the usage the gateway asked for out of a completion stream whose client didn't.

    The chunk that holds only usage goes, and so does a `usage` member on any other chunk. An event
    with neither passes byte for byte. Events are held until they are whole.

    With `keep_total`, the client asked for the usage at the end and only the gateway asked for the
    running totals: those go, and the total stays. A runner may put its only total on the chunk that
    finishes the answer, so that chunk waits for the next one to show which it was.
    """

    def __init__(self, limit: int = 8 * 1024 * 1024, *, keep_total: bool = False) -> None:
        self._limit = limit
        self._keep_total = keep_total
        self._held: tuple[bytes, bytes] | None = None  # The finishing chunk: as sent, and cut.
        self._buffer = bytearray()

    def feed(self, chunk: bytes) -> bytes:
        # An event's end may straddle chunks, so look again from just before the new bytes.
        searched = max(0, len(self._buffer) - 3)
        self._buffer.extend(chunk)
        out = bytearray()
        start = 0
        while match := _EVENT_END.search(self._buffer, max(start, searched)):
            out += self._event(bytes(self._buffer[start : match.end()]))
            start = match.end()
        del self._buffer[:start]
        if len(self._buffer) > self._limit:
            raise BackendError("Runner SSE frame exceeds configured limit")
        return bytes(out)

    def finish(self) -> bytes:
        rest, self._buffer = bytes(self._buffer), bytearray()
        out = self._event(rest)
        return out + self._release(total=True)

    def _release(self, *, total: bool) -> bytes:
        held, self._held = self._held, None
        return b"" if held is None else held[0 if total else 1]

    def _event(self, event: bytes) -> bytes:
        if not self._keep_total:
            return self._cut(event)[0]
        if not any(line.startswith(b"data:") for line in event.splitlines()):
            return event  # A comment says nothing about the chunk held.
        cut, value = self._cut(event)
        if value is None or value["usage"] is None or not value.get("choices"):
            # The total itself, or an event without one. Only the end proves the held one is it.
            ended = value is None and event.partition(b"data:")[2].strip() == b"[DONE]"
            return self._release(total=ended) + event
        before = self._release(total=False)
        if any(isinstance(c, dict) and c.get("finish_reason") for c in value["choices"]):
            self._held = (event, cut)
            return before
        return before + cut

    @staticmethod
    def _cut(event: bytes) -> tuple[bytes, dict[str, Any] | None]:
        """The event without usage, and its data when it had any."""
        if b"usage" not in event:
            return event, None
        lines = event.splitlines(keepends=True)
        data = [i for i, line in enumerate(lines) if line.startswith(b"data:")]
        try:
            text = "\n".join(lines[i][5:].strip(b"\r\n").decode() for i in data)
            value = json.loads(text)
        except ValueError:
            return event, None  # `[DONE]`, or an event the usage observer refuses.
        if not isinstance(value, dict) or "usage" not in value:
            return event, None
        if value["usage"] is not None and value.get("choices") == []:
            return b"", value
        ending = lines[data[-1]][len(lines[data[-1]].rstrip(b"\r\n")) :]
        kept = [
            b"data:" + part.encode() + ending for part in drop_member(text, "usage").split("\n")
        ]
        lines[data[0]] = b"".join(kept)
        return b"".join(line for i, line in enumerate(lines) if i not in data[1:]), value
