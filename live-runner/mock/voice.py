"""A voice runner without a model: it holds a conversation in OpenAI's Realtime protocol.

Every event that arrives and every event it sends is checked against the OpenAI SDK's types. It
hears sound and silence, and no words, so it says how long somebody spoke. It repeats what is typed.
"""

import asyncio
import base64
import json
import struct
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Any
from uuid import uuid4

from openai.types.realtime import RealtimeClientEvent, RealtimeServerEvent
from pydantic import TypeAdapter, ValidationError
from runner import RATE, spoken_aloud, told
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

PCM = {"type": "audio/pcm", "rate": RATE}
SENDS: Any = TypeAdapter(RealtimeServerEvent)
TAKES: Any = TypeAdapter(RealtimeClientEvent)
LOUD = 500  # Of 32,767. Under this, a sample is silence.
QUIET_SECONDS = 0.4  # After this much silence, somebody has finished speaking.


def loudness(sound: bytes) -> int:
    samples = struct.unpack(f"<{len(sound) // 2}h", sound[: len(sound) // 2 * 2])
    return max(map(abs, samples), default=0)


class Conversation:
    def __init__(self, socket: WebSocket, model: str) -> None:
        self.socket, self.model = socket, model
        self.told, self.said = "", ""
        self.heard = self.quiet = 0.0  # Seconds of speech in this turn, and of silence after it.
        self.item = ""
        self.answering: asyncio.Task[None] | None = None

    async def tell(self, kind: str, **fields: Any) -> None:
        event = {"type": kind, "event_id": "event_" + uuid4().hex, **fields}
        SENDS.validate_python(event)
        await self.socket.send_text(json.dumps(event))

    async def refuse(self, message: str) -> None:
        await self.tell("error", error={"type": "invalid_request_error", "message": message})

    def session(self) -> dict[str, Any]:
        audio = {"input": {"format": PCM}, "output": {"format": PCM}}
        settings = {"instructions": self.told, "audio": audio}
        return {"type": "realtime", "object": "realtime.session", "model": self.model, **settings}

    async def hold(self) -> None:
        await self.tell("session.created", session=self.session())
        try:
            while True:
                try:
                    event = json.loads(await self.socket.receive_text())
                    TAKES.validate_python(event)
                except (ValidationError, ValueError):
                    await self.refuse("That is not an event")
                    continue
                await self.take(event)
        except WebSocketDisconnect:
            pass
        finally:
            await self.hush()

    async def take(self, event: dict[str, Any]) -> None:
        kind = event["type"]
        if kind == "session.update":
            self.told = event["session"].get("instructions", self.told)
            await self.tell("session.updated", session=self.session())
        elif kind == "input_audio_buffer.append":
            await self.hear(base64.b64decode(event["audio"]))
        elif kind == "conversation.item.create":
            await self.keep(event["item"])
        elif kind == "response.create":
            await self.answer()
        elif kind == "response.cancel":
            await self.hush()
        elif kind == "conversation.item.truncate":
            fields = {name: event[name] for name in ("item_id", "content_index", "audio_end_ms")}
            await self.tell("conversation.item.truncated", **fields)
        else:
            await self.refuse(f"The mock doesn't know {kind}")

    async def keep(self, item: dict[str, Any]) -> None:
        self.said = " ".join(part.get("text", "") for part in item["content"])
        item = {"id": "item_" + uuid4().hex, "object": "realtime.item", **item}
        await self.tell("conversation.item.added", item=item, previous_item_id=None)
        await self.tell("conversation.item.done", item=item, previous_item_id=None)

    async def hear(self, sound: bytes) -> None:
        seconds = len(sound) / 2 / RATE
        if loudness(sound) >= LOUD:
            if not self.heard:
                self.item = "item_" + uuid4().hex
                started = {"item_id": self.item, "audio_start_ms": 0}
                await self.tell("input_audio_buffer.speech_started", **started)
                await self.hush()  # Whoever is interrupted stops.
            self.heard, self.quiet = self.heard + self.quiet + seconds, 0
        elif self.heard:
            self.quiet += seconds
            if self.quiet >= QUIET_SECONDS:
                await self.understand()

    async def understand(self) -> None:
        self.said = f"{self.heard:.1f} seconds of sound"
        whole = {"item_id": self.item, "audio_end_ms": round(self.heard * 1000)}
        await self.tell("input_audio_buffer.speech_stopped", **whole)
        committed = {"item_id": self.item, "previous_item_id": None}
        await self.tell("input_audio_buffer.committed", **committed)
        await self.tell(
            "conversation.item.input_audio_transcription.completed",
            item_id=self.item,
            content_index=0,
            transcript=self.said,
            usage={"type": "duration", "seconds": self.heard},
        )
        self.heard = self.quiet = 0
        await self.answer()

    async def answer(self) -> None:
        await self.hush()
        if "fail" in told(self.said):
            await self.socket.close(1011)
            raise WebSocketDisconnect(1011)
        self.answering = asyncio.create_task(self.speak())

    async def hush(self) -> None:
        if self.answering is not None:
            self.answering.cancel()
            with suppress(asyncio.CancelledError, WebSocketDisconnect, RuntimeError):
                await self.answering
            self.answering = None

    async def words(self) -> AsyncIterator[str]:
        told = f" I was told: {self.told}" if self.told else ""
        text = f"This is a mock voice. I heard: {self.said}.{told}"
        for place, word in enumerate(text.split()):
            yield word if place == 0 else " " + word

    async def speak(self) -> None:
        answer, item, count = "resp_" + uuid4().hex, "item_" + uuid4().hex, 0
        response = {"id": answer, "object": "realtime.response"}
        where = {"response_id": answer, "item_id": item, "output_index": 0, "content_index": 0}
        await self.tell("response.created", response={**response, "status": "in_progress"})
        status = "completed"
        try:
            async for word in self.words():
                sound = base64.b64encode(spoken_aloud(word)).decode()
                await self.tell("response.output_audio_transcript.delta", **where, delta=word)
                await self.tell("response.output_audio.delta", **where, delta=sound)
                count += 1
                await asyncio.sleep(self.socket.app.state.pace)
            await self.tell("response.output_audio.done", **where)
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        finally:
            into = len(self.said.split())
            usage = {"input_tokens": into, "output_tokens": count, "total_tokens": into + count}
            await self.tell(
                "response.done", response={**response, "status": status, "usage": usage}
            )


def voice_routes(calls: list[str]) -> list[Any]:
    """A session as a node offers it: one call opens it, and the rest is under its own address."""
    held: set[str] = set()

    async def reserve(request: Request) -> Response:
        session = uuid4().hex
        held.add(session)
        base = f"{str(request.url).rstrip('/')}/{session}"
        return JSONResponse({"session_id": session, "app_url": base + "/app", "control_url": base})

    async def stop(request: Request) -> Response:
        held.discard(request.path_params["session"])
        return JSONResponse({"status": "stopped"})

    async def converse(socket: WebSocket) -> None:
        session = socket.path_params.get("session")
        if session is not None and session not in held:
            await socket.close(1008)
            return
        calls.append("/v1/realtime")
        await socket.accept("realtime" if "realtime" in socket.scope["subprotocols"] else None)
        await Conversation(socket, socket.query_params.get("model", "")).hold()

    own = "/apps/{runner_id}/session"
    return [
        WebSocketRoute("/v1/realtime", converse),
        Route(own, reserve, methods=["POST"]),
        Route(own + "/{session}/stop", stop, methods=["POST"]),
        WebSocketRoute(own + "/{session}/app/v1/realtime", converse),
    ]
