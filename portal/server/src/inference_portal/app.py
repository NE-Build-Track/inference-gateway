"""Signs people in, passes their calls to the gateway, and serves the pages."""

import json
import logging
import mimetypes
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

import httpx2
from fastapi import BackgroundTasks, Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
)
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect, HTTPConnection
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from inference_portal import models
from inference_portal.addresses import email_address, network
from inference_portal.calls import CALLS, PRICES, Call
from inference_portal.gateway import Gateway, UnknownId, Unreachable
from inference_portal.mail import Mailer, MailError
from inference_portal.playground import attach_playground
from inference_portal.settings import Settings
from inference_portal.store import CODE_SECONDS, Session, Store, TooMany
from inference_portal.voice import attach_voice

MOST_BODY = 64 * 1024
PRICES_SECONDS = 60  # Anyone can ask for the prices, so the gateway is asked only this often.
SHARED = {"Cache-Control": f"public, max-age={PRICES_SECONDS}"}
# The customer portal's only page for search engines, and the icon they show with it.
INDEXED = frozenset({"/models", "/icon.png"})
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
    "img-src 'self' data:; media-src blob:; connect-src 'self'; manifest-src 'self'; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)
WRONG_CODE = "That code is wrong or has ended. Check it, or ask for a new one"
logger = logging.getLogger("inference_portal")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AskForCode(Body):
    email: str = Field(max_length=254)


class Code(Body):
    code: str = Field(pattern=r"^[0-9]{6}$")


class Done(BaseModel):
    ok: Literal[True] = True


class SignedIn(BaseModel):
    """Who is signed in. Staff have an address only."""

    email: str
    name: str | None


class Connection(BaseModel):
    """Where a customer's own programs reach the gateway."""

    api_url: str


def log(event: str, **more: str) -> None:
    """Never an address, a code, a token or a key."""
    logger.warning(json.dumps({"event": event, **more}))


def refusal(status: int, message: str) -> JSONResponse:
    kinds = {401: "authentication_error", 403: "permission_error", 404: "not_found_error"}
    kind = kinds.get(status, "api_error" if status >= 500 else "invalid_request_error")
    return JSONResponse(
        {"error": {"type": kind, "message": message}}, status, {"Cache-Control": "no-store"}
    )


def body_of(most: int) -> Callable[[Request], Awaitable[bytes]]:
    async def body(request: Request) -> bytes:
        """What is over the limit is read and dropped, up to a point: a browser that is still
        sending wouldn't see the answer. After that point, the connection ends."""
        read, size = bytearray(), 0
        too_much = "That is too much to send"
        async for part in request.stream():
            size += len(part)
            if size <= most:
                read += part
            elif size > 4 * most:
                raise HTTPException(413, too_much, {"Connection": "close"})
        if size > most:
            raise HTTPException(413, too_much)
        return bytes(read)

    return body


class Guard:
    """Refuses what another website sends, and says how a browser must treat the pages.

    It passes each part of an answer on at once. FastAPI's own wrapper would hold the end back until
    an email is sent, and so show which addresses are known.
    """

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app, self.settings = app, settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def careful(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Content-Security-Policy"] = POLICY
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "same-origin"
                if self.settings.kind == "staff" or scope["path"] not in INDEXED:
                    headers["X-Robots-Tag"] = "noindex"
                if self.settings.secure:
                    headers["Strict-Transport-Security"] = "max-age=31536000"
            await send(message)

        # A browser names the site that a form or script came from, and no script can change it.
        origin = Headers(scope=scope).get("origin")
        if scope["method"] not in ("GET", "HEAD") and origin != self.settings.public_url:
            refused = refusal(403, "This request came from another website")
            await refused(scope, receive, careful)
        else:
            await self.app(scope, receive, careful)


def create_app(settings: Settings) -> FastAPI:
    store, gateway, mailer = Store(settings.database), Gateway(settings), Mailer(settings)
    staff = settings.kind == "staff"
    # The two portals can share a host name behind different ports, and cookies ignore the port.
    prefix = "__Host-" if settings.secure else ""
    session_cookie = f"{prefix}{settings.kind}-session"
    browser_cookie = f"{prefix}{settings.kind}-browser"

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        gateway.close()
        if playground is not None:
            await playground.aclose()

    app = FastAPI(
        title=f"The {settings.kind} portal",
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
        generate_unique_id_function=lambda route: route.name,
    )

    def keep(response: Response, name: str, value: str, seconds: int) -> None:
        response.set_cookie(
            name, value, seconds, secure=settings.secure, httponly=True, samesite="strict"
        )

    app.add_middleware(Guard, settings=settings)

    @app.exception_handler(HTTPException)
    async def refused(_: Request, exc: HTTPException) -> JSONResponse:
        answer = refusal(exc.status_code, str(exc.detail))
        answer.headers.update(exc.headers or {})
        return answer

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        places = {".".join(str(part) for part in e["loc"][1:]) or "body" for e in exc.errors()}
        return refusal(400, f"Check {', '.join(sorted(places))}")

    @app.exception_handler(Unreachable)
    async def unreachable(_: Request, exc: Unreachable) -> JSONResponse:
        log("gateway_unreachable", reason=str(exc))
        return refusal(502, "The gateway isn't answering. Try again in a minute")

    @app.exception_handler(UnknownId)
    async def unknown(_: Request, exc: UnknownId) -> JSONResponse:
        return refusal(404, "Unknown ID")

    @app.exception_handler(ClientDisconnect)
    async def gone(_: Request, exc: ClientDisconnect) -> Response:
        """A browser drops its calls when a person moves on. Nobody reads this answer."""
        return Response(status_code=499)

    # --- Signing in ---

    def known(email: str) -> bool:
        return email in settings.staff if staff else gateway.customer(email=email) is not None

    def send_code(email: str, browser: str) -> None:
        """Runs after the answer, so that how long it takes doesn't tell who is known."""
        try:
            if known(email):
                mailer.send_code(email, store.new_code(email, browser))
        except Unreachable as exc:
            log("gateway_unreachable", reason=str(exc))
        except MailError as exc:
            log("email_failed", reason=str(exc))

    @app.post("/api/sign-in/code", status_code=202)
    def ask_for_code(
        body: AskForCode, request: Request, response: Response, later: BackgroundTasks
    ) -> Done:
        """The answer is the same for an address that nobody has."""
        try:
            email = email_address(body.email)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        try:
            store.count_ask(email, network(request.client.host if request.client else None))
        except TooMany:
            raise HTTPException(429, "Too many codes were asked for. Wait an hour") from None
        browser = secrets.token_urlsafe(32)
        keep(response, browser_cookie, browser, CODE_SECONDS)
        later.add_task(send_code, email, browser)
        return Done()

    @app.post("/api/sign-in")
    def sign_in(body: Code, request: Request, response: Response) -> SignedIn:
        email = store.use_code(request.cookies.get(browser_cookie, ""), body.code)
        person: dict[str, Any] | None = None
        if email is not None:
            if not staff:
                person = gateway.customer(email=email)
            elif email in settings.staff:
                person = {"id": None, "name": None}
        if email is None or person is None:
            raise HTTPException(400, WRONG_CODE)
        token = store.sign_in(email, person["id"], settings.session_seconds)
        keep(response, session_cookie, token, settings.session_seconds)
        response.delete_cookie(
            browser_cookie, secure=settings.secure, httponly=True, samesite="strict"
        )
        return SignedIn(email=email, name=person["name"])

    def signed_in(request: HTTPConnection) -> tuple[Session, SignedIn]:
        """Checked on every call, so that access ends as soon as it is taken away."""
        token = request.cookies.get(session_cookie, "")
        session = store.session(token)
        if session is None:
            raise HTTPException(401, "Sign in first")
        if session.user_id is None:
            if session.email in settings.staff:
                return session, SignedIn(email=session.email, name=None)
        else:
            customer = gateway.customer(user_id=session.user_id)
            # Whoever had the address before must not stay signed in once it is changed.
            if customer is not None and customer["email"] == session.email:
                return session, SignedIn(email=session.email, name=customer["name"])
        store.sign_out(token)
        raise HTTPException(401, "Sign in first")

    Person = Annotated[tuple[Session, SignedIn], Depends(signed_in)]  # noqa: N806 - a type

    @app.get("/api/session")
    def read_session(person: Person, response: Response) -> SignedIn:
        response.headers["Cache-Control"] = "no-store"
        return person[1]

    @app.post("/api/sign-out")
    def sign_out(request: Request, response: Response) -> Done:
        store.sign_out(request.cookies.get(session_cookie, ""))
        response.delete_cookie(
            session_cookie, secure=settings.secure, httponly=True, samesite="strict"
        )
        return Done()

    if (api_url := settings.api_url) is not None:

        @app.get("/api/connection")
        def read_connection(_: Person) -> Connection:
            return Connection(api_url=api_url)

    playground = None if staff else attach_playground(app, settings, signed_in, body_of)
    if not staff:
        attach_voice(app, settings, signed_in)

    if staff:

        @app.post("/api/users/{user_id}/invitation")
        def invite_user(user_id: str, person: Person) -> Done:
            """Sends a user the way to the customers' site. It can be sent again."""
            if settings.customer_url is None:
                raise HTTPException(409, "Set PORTAL_CUSTOMER_URL first, to send invitations")
            found = gateway.send(
                "GET", "/admin/users/{user_id}", {"user_id": user_id}, staff=person[0].email
            )
            if found.status_code == 404:
                raise HTTPException(404, "Unknown user")
            if found.status_code != 200:
                raise Unreachable(f"answered {found.status_code}")
            user = found.json()
            if user["disabled"] or not user["email"]:
                raise HTTPException(409, "Only a user with an email address who isn't disabled")
            try:
                mailer.send_invitation(user["email"], settings.customer_url)
            except MailError as exc:
                log("email_failed", reason=str(exc))
                raise HTTPException(502, "The email couldn't be sent. Try again") from None
            log("invitation_sent", user=user["id"])
            return Done()

    # --- Calls to the gateway ---

    def answer(call: Call, request: Request, body: bytes, session: Session | None) -> Response:
        values = {k: str(v) for k, v in request.path_params.items()}
        if session is not None and session.user_id is not None:
            values["user_id"] = session.user_id
        found = gateway.send(
            call.method,
            call.gateway,
            values,
            query=httpx2.QueryParams(request.url.query),
            body=body,
            staff=session.email if session is not None and staff else None,
        )
        return Response(
            found.content,
            found.status_code,
            {"Cache-Control": "no-store"},
            "application/json",
        )

    def private(call: Call) -> Callable[..., Response]:
        def endpoint(
            request: Request, person: Person, body: Annotated[bytes, Depends(body_of(MOST_BODY))]
        ) -> Response:
            return answer(call, request, body, person[0])

        return endpoint

    kept: dict[str, tuple[float, bytes]] = {}

    def read_public(call: Call) -> bytes:
        until, content = kept.get(call.path, (0.0, b""))
        if until <= time.monotonic():
            found = gateway.send(call.method, call.gateway)
            if found.status_code != 200:
                raise Unreachable(f"answered {found.status_code}")
            content = found.content
            kept[call.path] = (time.monotonic() + PRICES_SECONDS, content)
        return content

    def public(call: Call) -> Callable[..., Response]:
        def endpoint() -> Response:
            return Response(read_public(call), headers=SHARED, media_type="application/json")

        return endpoint

    for call in CALLS[settings.kind]:
        app.add_api_route(
            call.path,
            public(call) if call.public else private(call),
            methods=[call.method],
            name=f"{call.method} {call.path}",
        )

    # --- Pages ---

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    # The list is made once, so a request can only ever name a file of the built site.
    site = settings.site
    files = (
        {"/" + p.relative_to(site).as_posix(): p for p in site.rglob("*") if p.is_file()}
        if site
        else {}
    )

    frame = files.pop("/models/index.html", None)
    if frame is not None and not staff:
        unfilled, address = frame.read_text("utf-8"), f"{settings.public_url}/models"

        @app.api_route("/models", methods=["GET", "HEAD"])
        def models_page() -> Response:
            try:
                prices = json.loads(read_public(PRICES))["data"]
            except Unreachable as exc:
                log("gateway_unreachable", reason=str(exc))
                # A search engine keeps what it has, and comes back.
                later = {"Retry-After": str(PRICES_SECONDS), "Cache-Control": "no-store"}
                return HTMLResponse(models.page(unfilled, address, None), 503, later)
            return HTMLResponse(models.page(unfilled, address, prices), headers=SHARED)

        @app.get("/models/")
        def models_folder() -> Response:
            return RedirectResponse(address, 308)

        @app.get("/robots.txt")
        def robots() -> Response:
            """Pages that aren't for search engines say so themselves, so they must be readable."""
            text = f"User-agent: *\nDisallow:\n\nSitemap: {settings.public_url}/sitemap.xml\n"
            return PlainTextResponse(text)

        @app.get("/sitemap.xml")
        def sitemap() -> Response:
            text = (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                f"<url><loc>{address}</loc></url></urlset>\n"
            )
            return Response(text, media_type="application/xml")

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def page(path: str) -> Response:
        name = "/" + path.rstrip("/")
        if name == "/api" or name.startswith("/api/"):
            return refusal(404, "Not found")
        # A page of the app has no file of its own, unless it was made in advance.
        file = files.get(name) or files.get(f"{name.rstrip('/')}/index.html")
        if file is None and "." not in name.rsplit("/", 1)[1]:
            file = files.get("/index.html")
        if file is None:
            return refusal(404, "Not found")
        forever = name.startswith("/assets/")  # Their names change with their content.
        return FileResponse(
            file,
            media_type=mimetypes.guess_type(file.name)[0] or "application/octet-stream",
            headers={
                "Cache-Control": "public, max-age=31536000, immutable" if forever else "no-cache"
            },
        )

    return app
