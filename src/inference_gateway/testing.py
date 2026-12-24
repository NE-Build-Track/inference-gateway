"""Deterministic protocol fixtures. No model inference, media fetching or tool execution."""

import asyncio
import base64
import io
import json
import wave
from collections.abc import AsyncGenerator, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any, Literal

from inference_gateway.core.accounting import Conflict
from inference_gateway.core.backend import BackendUnavailable
from inference_gateway.core.models import (
    JSON,
    BlockEnd,
    BlockStart,
    Citation,
    Delta,
    Document,
    Event,
    Finished,
    Generate,
    HostedResult,
    Media,
    NamedTool,
    Output,
    Reasoning,
    Text,
    ToolCall,
    ToolResult,
)
from inference_gateway.core.realtime import Dialect, Frame, RealtimeRequest
from inference_gateway.core.structured import schema_example, validate_value
from inference_gateway.core.supply import Allowance, Found, FoundRunner, ModelSupply

# One transparent pixel, not generated image content.
PIXEL = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def silence(fmt: str) -> str:
    pcm = b"\0\0" * 240
    if fmt == "pcm16":
        return base64.b64encode(pcm).decode()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(pcm)
    return base64.b64encode(buffer.getvalue()).decode()


class FakeBackend:
    """Echo text, deterministic schema examples, and synthetic feature fixtures.

    Sampling values are carried in the command; only stop sequences affect this
    non-probabilistic backend. Tool and structured fixtures can be injected.
    """

    def __init__(
        self,
        tool_arguments: Mapping[str, dict[str, JSON]] | None = None,
        *,
        structured_output: dict[str, JSON] | None = None,
    ) -> None:
        self._arguments = dict(tool_arguments or {})
        self._structured = structured_output

    def blocks(self, request: Generate) -> tuple[list[Output], Finished]:
        last = request.messages[-1]
        results = [part for part in last.content if isinstance(part, ToolResult)]
        prompt = " ".join(p.text for p in last.content if isinstance(p, Text))
        blocks: list[Output] = []
        if request.reasoning:
            blocks.append(Reasoning("Synthetic reasoning fixture.", "fake-signature"))
        use_tool = request.tool_choice != "none" and (not results or request.tool_choice != "auto")
        reason: Literal["stop", "length", "tool_calls"] = "stop"
        number = sum(isinstance(p, ToolCall) for m in request.messages for p in m.content)
        hosted = (
            request.hosted_search
            and use_tool
            and (
                not isinstance(request.tool_choice, NamedTool)
                or request.tool_choice.name == "web_search"
            )
        )
        if hosted:
            call_id = f"srv_fake_{number}"
            source = Citation(
                "Synthetic search fixture", "Synthetic search result.", "https://example.com/fake"
            )
            blocks.extend(
                [
                    ToolCall(call_id, "web_search", '{"query":"synthetic fixture"}', True),
                    HostedResult(call_id, (source,)),
                ]
            )
        tools = [
            t
            for t in request.tools
            if not isinstance(request.tool_choice, NamedTool) or t.name == request.tool_choice.name
        ]
        if tools and use_tool and not hosted:
            selected = tools if request.parallel_tools else tools[:1]
            blocks.extend(
                ToolCall(
                    f"call_fake_{number + i}",
                    t.name,
                    json.dumps(
                        self._arguments[t.name]
                        if t.name in self._arguments
                        else schema_example(t.schema)
                        if t.strict
                        else {},
                        separators=(",", ":"),
                    ),
                )
                for i, t in enumerate(selected)
            )
            reason = "tool_calls"
        else:
            citations = list(request.sources)
            docs = [p for m in request.messages for p in m.content if isinstance(p, Document)]
            citations.extend(
                Citation(d.title, d.text, document_index=i, end=len(d.text))
                for i, d in enumerate(docs)
                if d.cite
            )
            if hosted:
                citations.append(source)
            text = (
                "Tool result: " + " ".join(r.text for r in results)
                if results
                else "Echo: " + prompt
            )
            media = [p.kind for p in last.content if isinstance(p, Media)]
            if media:
                text += " [fake received: " + ", ".join(media) + "]"
            if request.output_format is not None:
                schema = request.output_format.schema
                value = (
                    self._structured
                    if self._structured is not None
                    else schema_example(schema)
                    if schema
                    else {}
                )
                if schema:
                    validate_value(value, schema)
                text = json.dumps(value, separators=(",", ":"))
            if citations:
                text = " ".join(c.text for c in citations)
                offset = 0
                located = []
                for c in citations:
                    located.append(
                        replace(c, start=offset, end=offset + len(c.text)) if c.url else c
                    )
                    offset += len(c.text) + 1
                citations = located
            stop_sequence = None
            stops = [
                (text.index(s), i, s) for i, s in enumerate(request.sampling.stop) if s in text
            ]
            if stops:
                offset, _, stop_sequence = min(stops)
                text = text[:offset]
            if len(text) > request.max_tokens:
                text, reason, stop_sequence = text[: request.max_tokens], "length", None
            # Citations describe complete quoted spans; omit those cut by stop/length.
            if stops or reason == "length":
                citations = []
            if request.output_text:
                blocks.append(Text(text, tuple(citations)))
            for kind in request.output_media:
                blocks.append(
                    Media(
                        kind,
                        PIXEL if kind == "image" else silence(request.audio_format),
                        "image/png" if kind == "image" else "audio/" + request.audio_format,
                    )
                )
            return blocks, Finished(
                reason,
                0,
                sum(len(p.text) for p in blocks if isinstance(p, (Text, Reasoning))),
                stop_sequence=stop_sequence,
            )
        return blocks, Finished(
            reason,
            0,
            sum(
                len(p.arguments)
                if isinstance(p, ToolCall)
                else len(p.text)
                if isinstance(p, Reasoning)
                else 0
                for p in blocks
            ),
        )

    async def stream(self, request: Generate) -> AsyncGenerator[Event, None]:
        blocks, finish = self.blocks(request)
        index = 0
        while index < len(blocks):
            block = blocks[index]
            # Open every adjacent client call before round-robin deltas.
            if isinstance(block, ToolCall) and not block.hosted and request.parallel_tools:
                group = []
                while index < len(blocks) and isinstance(blocks[index], ToolCall):
                    call = blocks[index]
                    assert isinstance(call, ToolCall)
                    group.append((index, call.arguments))
                    yield BlockStart(index, replace(call, arguments=""))
                    index += 1
                for offset in range(0, max(len(t) for _, t in group), 4):
                    for i, text in group:
                        if offset < len(text):
                            await asyncio.sleep(0)
                            yield Delta(i, text[offset : offset + 4])
                for i, _ in group:
                    yield BlockEnd(i)
                continue
            if isinstance(block, ToolCall):
                yield BlockStart(index, replace(block, arguments=""))
                text = block.arguments
            elif isinstance(block, (Text, Reasoning)):
                yield BlockStart(index, block=replace(block, text=""))
                text = block.text
            else:
                yield BlockStart(index, block=block)
                text = ""
            for offset in range(0, len(text), 4):
                await asyncio.sleep(0)
                yield Delta(index, text[offset : offset + 4])
            yield BlockEnd(index)
            index += 1
        yield finish


class FakeRealtimeBackend:
    """Speaks enough of OpenAI's Realtime protocol, in both dialects, for an SDK to hold a session.

    A text turn is answered with `Echo: ...`, as speech and transcript. Text that names an offered
    tool calls it, and its output is echoed. Audio with sound in it is a turn once silence follows.
    """

    def __init__(
        self,
        model: str = "fake-realtime",
        *,
        dialects: frozenset[Dialect] = frozenset({"current", "beta"}),
        max_seconds: int = 3600,
        allow_mcp: bool = False,
        capacity: int = 16,
    ) -> None:
        self.model, self._dialects = model, dialects
        self._max_seconds, self._allow_mcp, self.capacity = max_seconds, allow_mcp, capacity
        self.sessions: list[FakeRealtimeSession] = []

    @property
    def open_sessions(self) -> int:
        return sum(not s.closed for s in self.sessions)

    def accepts(self, model: str) -> bool:
        return model == self.model

    def dialects(self, model: str) -> frozenset[Dialect]:
        return self._dialects

    def models(self) -> tuple[str, ...]:
        return (self.model,) if self.open_sessions < self.capacity else ()

    async def open(self, request: RealtimeRequest) -> "FakeRealtimeSession":
        if self.open_sessions >= self.capacity:
            raise BackendUnavailable("busy")
        session = FakeRealtimeSession(
            request, max_seconds=self._max_seconds, allow_mcp=self._allow_mcp
        )
        self.sessions.append(session)
        return session


class FakeRealtimeSession:
    def __init__(
        self, request: RealtimeRequest, *, max_seconds: int = 3600, allow_mcp: bool = False
    ) -> None:
        self.max_seconds, self.allows_mcp = max_seconds, allow_mcp
        self.request, self.job_id = request, "fake-" + request.request_id
        self.received: list[Frame] = []
        self.closed, self.lost = False, False
        self.close_code: int | None = None
        self.reading = asyncio.Event()  # Cleared by a test: the runner stops reading.
        self.reading.set()
        self._out: asyncio.Queue[Frame | None] = asyncio.Queue()
        self._tools: list[dict[str, Any]] = []
        self._said: str | None = None
        self._result: str | None = None
        self._speaking = False
        self._count = 0
        self._emit("session.created", session=self._session())

    # -- the runner's side, for tests

    def hang_up(self, code: int = 1000, *, lost: bool = False) -> None:
        self.close_code, self.lost = code, lost
        self._out.put_nowait(None)

    def push(self, frame: Frame) -> None:
        self._out.put_nowait(frame)

    # -- RealtimeSession

    async def receive(self) -> Frame | None:
        return await self._out.get()

    async def aclose(self) -> None:
        self.closed = True

    async def send(self, frame: Frame) -> None:
        await self.reading.wait()
        self.received.append(frame)
        try:
            event = json.loads(frame)
            kind = event["type"]
        except (ValueError, KeyError, TypeError):
            return self._error("not an event")
        if kind == "session.update":
            self._tools = event.get("session", {}).get("tools", self._tools)
            self._emit("session.updated", session=self._session())
        elif kind == "conversation.item.create":
            self._item(event["item"])
        elif kind == "response.create":
            self._respond()
        elif kind == "input_audio_buffer.append":
            self._hear(any(base64.b64decode(event["audio"])))
        elif kind not in {"response.cancel", "input_audio_buffer.clear"}:
            self._error(f"unsupported event type {kind}")
        return None

    # -- the conversation

    @property
    def _beta(self) -> bool:
        return self.request.dialect == "beta"

    def _id(self, prefix: str) -> str:
        self._count += 1
        return f"{prefix}_{self._count}"

    def _emit(self, kind: str, **fields: Any) -> None:
        self._out.put_nowait(json.dumps({"type": kind, "event_id": self._id("event"), **fields}))

    def _error(self, message: str) -> None:
        error = {"type": "invalid_request_error", "code": "invalid_value", "message": message}
        self._emit("error", error=error)

    def _session(self) -> dict[str, Any]:
        session = {"id": "sess_fake", "object": "realtime.session", "model": self.request.model}
        return session if self._beta else {**session, "type": "realtime"}

    def _item(self, item: dict[str, Any]) -> None:
        if item["type"] == "function_call_output":
            self._result = item["output"]
        else:
            self._said = "".join(part.get("text", "") for part in item["content"])
        stored = {**item, "id": item.get("id") or self._id("item"), "object": "realtime.item"}
        names = (
            ("conversation.item.created",)
            if self._beta
            else ("conversation.item.added", "conversation.item.done")
        )
        for name in names:
            self._emit(name, item=stored, previous_item_id=None)

    def _hear(self, sound: bool) -> None:
        if sound and not self._speaking:
            self._speaking = True
            self._emit("input_audio_buffer.speech_started", audio_start_ms=0, item_id="item_heard")
        elif not sound and self._speaking:
            self._speaking = False
            self._emit("input_audio_buffer.speech_stopped", audio_end_ms=1, item_id="item_heard")
            self._emit("input_audio_buffer.committed", item_id="item_heard", previous_item_id=None)
            self._said = "speech"
            self._emit(
                "conversation.item.input_audio_transcription.completed",
                item_id="item_heard",
                content_index=0,
                transcript=self._said,
            )
            self._respond()

    def _respond(self) -> None:
        answer, item = self._id("resp"), self._id("item")
        self._emit("response.created", response={"id": answer, "object": "realtime.response"})
        where = {"response_id": answer, "item_id": item, "output_index": 0}
        said, result, self._result = self._said or "", self._result, None
        tool = next((t["name"] for t in self._tools if t.get("name", "\0") in said), None)
        if tool is not None and result is None:
            arguments = json.dumps({"city": "Boston"})
            self._emit(
                "response.function_call_arguments.done",
                **where,
                call_id="call_fake",
                name=tool,
                arguments=arguments,
            )
        else:
            audio = "response.audio" if self._beta else "response.output_audio"
            text = f"Echo: {said if result is None else result}"
            part = {**where, "content_index": 0}
            self._emit(audio + "_transcript.delta", **part, delta=text)
            self._emit(audio + ".delta", **part, delta=base64.b64encode(bytes(4800)).decode())
            self._emit(audio + ".done", **part)
        usage = {"input_tokens": len(said), "output_tokens": 5, "total_tokens": len(said) + 5}
        done = {"id": answer, "object": "realtime.response", "status": "completed", "output": []}
        self._emit("response.done", response={**done, "usage": usage})


class FakeSupply:
    """An allowance in memory, and one runner. It pays for nothing."""

    def __init__(self, granted: str = "100", spent: str = "12.5", warn_below: str = "20") -> None:
        self.first, self.spent = Decimal(granted), Decimal(spent)
        self.warn_below, self.status = Decimal(warn_below), "active"
        self.added: dict[str, Decimal] = {}

    async def allowance(self) -> Allowance:
        granted = self.first + sum(self.added.values())
        left = granted - self.spent
        return Allowance(self.status, "usd", granted, self.spent, left, self.warn_below)

    async def add(self, amount: Decimal, operation_id: str) -> None:
        if self.added.setdefault(operation_id, amount) != amount:
            raise Conflict("This operation ID was used for another amount")

    def found(self) -> Found:
        offers = ("chat_completions", "messages", "responses")
        runner = FoundRunner(
            "https://runner.example", offers, 4, 3, Decimal("0.0000139"), "seconds"
        )
        return Found(True, 1_790_000_000, (ModelSupply("fake-model", "fake", "native", (runner,)),))
