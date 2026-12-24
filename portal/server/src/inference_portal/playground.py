"""The playground: a signed-in customer calls the models from a page, with the SDKs' own requests.

The page has no key. The portal sends each request on with its own key and the customer's ID, and
the gateway charges that customer, as it does for a request from their own programs.
"""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Annotated, Any
from urllib.parse import quote

import anyio
import httpx2
from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import StreamingResponse
from starlette.requests import ClientDisconnect
from starlette.types import Receive, Scope, Send

from inference_portal.gateway import Unreachable
from inference_portal.settings import Settings
from inference_portal.store import Session

# Under this, the paths are the ones that the SDKs call.
ROOT = "/api/playground"
MOST_BODY = 8 * 1024 * 1024  # The gateway's own limit.
CALLS = (
    ("GET", "/v1/models"),
    ("GET", "/v1/models/{model:path}"),
    ("POST", "/v1/chat/completions"),
    ("POST", "/v1/completions"),
    ("POST", "/v1/responses"),
    ("POST", "/v1/responses/compact"),
    ("POST", "/v1/responses/input_tokens"),
    ("POST", "/v1/embeddings"),
    ("POST", "/v1/moderations"),
    ("POST", "/v1/decisions"),
    ("POST", "/v1/messages"),
    ("POST", "/v1/messages/count_tokens"),
    ("POST", "/v1/systemone"),
    ("POST", "/v1/images/generations"),
    ("POST", "/v1/images/edits"),
    ("POST", "/v1/images/variations"),
    ("POST", "/v1/audio/speech"),
    ("POST", "/v1/audio/transcriptions"),
    ("POST", "/v1/audio/translations"),
)
# The SDKs send more, such as the key that the page makes up. None of it goes further.
ASKED = ("content-type", "accept", "anthropic-version", "anthropic-beta", "x-typesafe-sdk")
ANSWERED = ("content-type", "request-id", "retry-after", "x-request-id", "x-should-retry")
logger = logging.getLogger("inference_portal")


async def while_connected[T](request: Request, work: Awaitable[T]) -> T:
    """Drops the work when the browser leaves, so that a customer can stop what they pay for."""

    async def gone() -> None:
        while True:
            if (await request.receive())["type"] == "http.disconnect":
                return

    doing, leaving = asyncio.ensure_future(work), asyncio.ensure_future(gone())
    try:
        await asyncio.wait({doing, leaving}, return_when=asyncio.FIRST_COMPLETED)
        if not doing.done():
            raise ClientDisconnect
        return await doing
    finally:
        doing.cancel()
        leaving.cancel()
        await asyncio.gather(doing, leaving, return_exceptions=True)


class PassedOn(StreamingResponse):
    """An answer as it arrives. The browser sees one that breaks off as broken, not as whole."""

    def __init__(self, found: httpx2.Response) -> None:
        kept = {name: found.headers[name] for name in ANSWERED if name in found.headers}
        # A proxy that gathers an answer before it passes it on would hide that it streams.
        kept |= {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
        super().__init__(found.aiter_raw(), found.status_code, kept)
        self._found = found

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        except httpx2.HTTPError as exc:
            reason = {"event": "playground_answer_broke_off", "reason": type(exc).__name__}
            # Without its end, the server drops the connection, and the browser sees an error.
            logger.warning(json.dumps(reason))
        finally:
            # Also when the browser left before the first part, so that the gateway stops too.
            with anyio.CancelScope(shield=True):
                await self._found.aclose()


def attach_playground(
    app: FastAPI,
    settings: Settings,
    person: Callable[..., tuple[Session, Any]],
    body_of: Callable[[int], Callable[..., Awaitable[bytes]]],
) -> httpx2.AsyncClient:
    client = httpx2.AsyncClient(
        base_url=settings.gateway_api_url or "",
        headers={
            "Authorization": f"Bearer {settings.gateway_key}",
            "Accept-Encoding": "identity",
        },
        # The gateway ends a request that takes too long. How long that is, only it knows.
        timeout=httpx2.Timeout(None, connect=5),
        limits=httpx2.Limits(max_connections=None, max_keepalive_connections=20),
        trust_env=False,
        follow_redirects=False,
    )

    def passing(method: str, path: str) -> Callable[..., Awaitable[Response]]:
        async def endpoint(
            request: Request,
            who: Annotated[tuple[Session, Any], Depends(person)],
            body: Annotated[bytes, Depends(body_of(MOST_BODY))],
        ) -> Response:
            model = quote(request.path_params.get("model", ""), safe="")
            headers = {name: request.headers[name] for name in ASKED if name in request.headers}
            asked = client.build_request(
                method,
                path.replace("{model:path}", model),
                content=body,
                headers=headers | {"X-Gateway-Customer": who[0].user_id or ""},
            )
            try:
                found = await while_connected(request, client.send(asked, stream=True))
            except httpx2.HTTPError as exc:
                raise Unreachable(type(exc).__name__) from None
            if found.status_code in (401, 403):  # About the portal's key, not about the person.
                await found.aclose()
                raise Unreachable(f"key refused with {found.status_code}")
            return PassedOn(found)

        return endpoint

    for method, path in CALLS:
        app.add_api_route(
            ROOT + path, passing(method, path), methods=[method], include_in_schema=False
        )
    return client
