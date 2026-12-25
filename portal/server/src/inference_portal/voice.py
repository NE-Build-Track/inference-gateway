"""A live conversation from the playground: its frames pass between the browser and the gateway.

A browser can't read why a socket was refused. So the portal takes the call first, and says what
went wrong as an `error` event, in the form that OpenAI's own protocol has for it.
"""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import HTTPConnection
from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException

from inference_portal.gateway import Unreachable
from inference_portal.settings import Settings
from inference_portal.store import Session

PATH = "/api/playground/v1/realtime"
MOST_FRAME = 1024 * 1024  # Of what a browser says at once. A second of sound is 64 KB.
MOST_ANSWER = 16 * 1024 * 1024  # The gateway's own limit.
SETUP_SECONDS = 60  # The gateway gives up on a runner sooner, and says why.
AWAY = "The gateway isn't answering. Try again in a minute"
# These only say that there was no code, so they can't be sent.
UNSENDABLE = frozenset({1005, 1006, 1015})


class Refused(Exception):
    """Why a call can't start. The page shows the message."""


def attach_voice(
    app: FastAPI,
    settings: Settings,
    person: Callable[[HTTPConnection], tuple[Session, Any]],
) -> None:
    address = (settings.gateway_api_url or "").replace("http", "ws", 1) + "/v1/realtime?"

    async def reach(model: str, customer: str) -> ClientConnection:
        try:
            return await connect(
                address + urlencode({"model": model}),
                additional_headers={
                    "Authorization": f"Bearer {settings.gateway_key}",
                    "X-Gateway-Customer": customer,
                },
                open_timeout=SETUP_SECONDS,
                max_size=MOST_ANSWER,
                compression=None,  # Sound doesn't get smaller.
                proxy=None,  # The key must go to the gateway only.
            )
        except InvalidStatus as exc:
            status, body = exc.response.status_code, exc.response.body
            if status not in (401, 403):  # Those are about the portal's key, not the person.
                with suppress(ValueError, KeyError, TypeError):
                    raise Refused(str(json.loads(body or b"")["error"]["message"])) from None
            away(f"voice refused with {status}")
        except (OSError, TimeoutError, WebSocketException) as exc:
            away(type(exc).__name__)
        raise Refused(AWAY)

    @app.websocket(PATH)
    async def voice(socket: WebSocket) -> None:
        # A browser sends its cookies with a socket that any website opens, and names that website.
        if socket.headers.get("origin") != settings.public_url:
            await socket.close()  # Before it is accepted, this is a 403.
            return
        offered = socket.scope.get("subprotocols") or ()
        await socket.accept("realtime" if "realtime" in offered else None)
        try:
            who = (await run_in_threadpool(person, socket))[0].user_id or ""
            await hold(socket, lambda: reach(socket.query_params.get("model", ""), who))
            return
        except HTTPException as exc:
            message = str(exc.detail)
        except Refused as exc:
            message = str(exc)
        except Unreachable as exc:
            away(str(exc))
            message = AWAY
        with suppress(RuntimeError, WebSocketDisconnect):  # They may have left already.
            error = {"type": "invalid_request_error", "message": message}
            await socket.send_json({"type": "error", "error": error})
            await socket.close(1008)


def away(reason: str) -> None:
    logging.getLogger("inference_portal").info(
        json.dumps({"event": "gateway_unreachable", "reason": reason})
    )


async def hold(socket: WebSocket, reach: Callable[[], Awaitable[ClientConnection]]) -> None:
    """Passes frames both ways until either side hangs up, and then hangs up on the other."""
    # One frame at a time, so that a browser can't fill the portal's memory.
    said: asyncio.Queue[str] = asyncio.Queue(1)
    listening = asyncio.create_task(listen(socket, said))
    calling = asyncio.create_task(call(socket, reach, said))
    try:
        await asyncio.wait({listening, calling}, return_when=asyncio.FIRST_COMPLETED)
        if calling.done():
            with suppress(RuntimeError, WebSocketDisconnect):  # They left in the same moment.
                await socket.close(*calling.result())
        elif socket.client_state is WebSocketState.CONNECTED:  # They sent what can't be passed on.
            await socket.close(*listening.result())
    finally:
        for task in (listening, calling):
            task.cancel()
        await asyncio.gather(listening, calling, return_exceptions=True)


async def listen(socket: WebSocket, said: asyncio.Queue[str]) -> tuple[int, str]:
    """Hears the browser until it hangs up, also while the call is still being set up."""
    while True:
        try:
            text = await socket.receive_text()
        except WebSocketDisconnect:
            return 1000, ""
        except KeyError:
            return 1003, "Send events as text"
        if len(text) > MOST_FRAME:
            return 1009, "That is too much to send at once"
        await said.put(text)


async def call(
    socket: WebSocket, reach: Callable[[], Awaitable[ClientConnection]], said: asyncio.Queue[str]
) -> tuple[int, str]:
    """Gives how the gateway ended the call."""
    gateway = await reach()

    async def pass_on() -> None:
        with suppress(ConnectionClosed):
            while True:
                await gateway.send(await said.get())

    speaking = asyncio.create_task(pass_on())
    try:
        # The page finds the charge by this. A browser doesn't show it a socket's headers.
        answer = gateway.response
        request_id = answer.headers.get("x-request-id") if answer else None
        await socket.send_json({"type": "playground.started", "request_id": request_id})
        with suppress(ConnectionClosed):
            async for frame in gateway:
                await socket.send_text(frame if isinstance(frame, str) else frame.decode())
        code = gateway.close_code
        return 1011 if code is None or code in UNSENDABLE else code, gateway.close_reason or ""
    finally:
        speaking.cancel()
        await asyncio.gather(speaking, return_exceptions=True)
        await gateway.close()
