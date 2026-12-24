"""What the two APIs on the private port share: who may call, and how a body and a mistake look."""

import json
import logging
from collections.abc import Callable
from typing import Annotated

from fastapi import FastAPI, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.exceptions import HTTPException

from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.core.accounting import Conflict, Missing, Principal
from inference_gateway.core.supply import SupplyUnavailable, Unconfirmed

NO_SUPPLY = "This gateway's backend has no allowance and no runners"
Id = Annotated[str, Path(max_length=200)]
Text = Annotated[str, Field(min_length=1, max_length=500)]
Name = Annotated[str, Field(min_length=1, max_length=200)]
Start = Annotated[float, Query(allow_inf_nan=False)]
End = Annotated[float | None, Query(allow_inf_nan=False)]
Most = Annotated[int, Query(ge=1, le=1000)]
Email = Annotated[str, Field(max_length=254, examples=["ann@example.com"])]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


def permitted(ledger: SQLiteLedger, permission: str) -> Callable[..., Principal]:
    """A dependency that lets in only a key with `permission`."""

    def caller(request: Request, response: Response) -> Principal:
        key = request.headers.get("x-api-key") or request.headers.get(
            "authorization", ""
        ).removeprefix("Bearer ")
        principal = ledger.authenticate(key)
        if principal is None:
            raise HTTPException(401, "Invalid API key")
        if not principal.permits(permission):
            raise HTTPException(403, f"This API needs a key with the {permission} permission")
        response.headers["Cache-Control"] = "no-store"
        return principal

    return caller


def _error(status: int, message: str) -> JSONResponse:
    kinds = {
        401: "authentication_error",
        403: "permission_error",
        404: "not_found_error",
        500: "api_error",
        503: "api_error",
    }
    return JSONResponse(
        {"error": {"type": kinds.get(status, "invalid_request_error"), "message": message}},
        status_code=status,
        headers={"Cache-Control": "no-store"},
    )


def explain_mistakes(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def refused(_: Request, exc: HTTPException) -> JSONResponse:
        return _error(exc.status_code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Names the setting and the rule, and never repeats the value.
        return _error(
            400,
            "; ".join(
                f"{'.'.join(str(part) for part in e['loc'][1:]) or 'body'}: {e['msg']}"
                for e in exc.errors()
            ),
        )

    @app.exception_handler(ValidationError)
    async def broken(_: Request, exc: ValidationError) -> JSONResponse:
        # Our own answer didn't fit its description. The error repeats the values, so only the
        # places are logged, and the caller gets neither.
        places = sorted({".".join(str(part) for part in e["loc"]) for e in exc.errors()})
        logging.getLogger("inference_gateway").error(
            json.dumps({"event": "answer_not_built", "answer": exc.title, "fields": places})
        )
        return _error(500, "The answer could not be built")

    @app.exception_handler(SupplyUnavailable)
    @app.exception_handler(Unconfirmed)
    async def not_now(_: Request, exc: SupplyUnavailable | Unconfirmed) -> JSONResponse:
        return _error(503, str(exc))  # Fixed text, as below.

    @app.exception_handler(ValueError)
    async def rejected(_: Request, exc: ValueError) -> JSONResponse:
        # The ledger's own messages are fixed text about the request.
        status = 404 if isinstance(exc, Missing) else 409 if isinstance(exc, Conflict) else 400
        return _error(status, str(exc))
