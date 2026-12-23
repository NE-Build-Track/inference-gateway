"""A runner without a model: it checks requests and answers as the real endpoints do.

Requests are checked against the parameters, and answers against the response types, of the OpenAI
SDK, so a mistake here or in the gateway shows as an error rather than as a passing test. Words in
double brackets in the prompt make it misbehave, for example `[[fail]]`; see `README.md`.
"""

import asyncio
import base64
import json
import random
import re
import struct
import time
import zlib
from email import message_from_bytes
from typing import Any, get_type_hints

from openai.types import (
    ImagesResponse,
    image_create_variation_params,
    image_edit_params,
    image_generate_params,
)
from pydantic import TypeAdapter, ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route

from inference_gateway.adapters.runner_metadata import PROFILES

# Each mock model's app, and the endpoints its runner declares.
MODELS: dict[str, tuple[str, tuple[str, ...]]] = {
    "mock-image": ("mock/image", ("image_generations", "image_edits", "image_variations")),
    # Takes and answers what the network's FLUX.2 klein runner documented on 23 December 2026.
    "mock-flux": ("mock/flux", ("image_generations",)),
}


class Refused(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def error(message: str, status: int) -> JSONResponse:
    kind = "invalid_request_error" if status < 500 else "server_error"
    body = {"message": message, "type": kind, "param": None, "code": None}
    return JSONResponse({"error": body}, status_code=status)


def told(text: Any) -> dict[str, str]:
    """What the prompt asks the mock to do: `[[slow 2]]` is `{"slow": "2"}`."""
    return dict(re.findall(r"\[\[(\w+) ?(\w*)\]\]", text if isinstance(text, str) else str(text)))


def checked(data: Any, shape: Any) -> dict[str, Any]:
    """The request, if the real endpoint has every field in it and each has the right type."""
    if not isinstance(data, dict):
        raise Refused("The body must be an object")
    if unknown := data.keys() - get_type_hints(shape).keys():
        raise Refused(f"Unknown parameter: {sorted(unknown)[0]}")
    try:
        TypeAdapter(shape).validate_python(data, strict=True)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise Refused(f"{'.'.join(map(str, first['loc']))}: {first['msg']}") from None
    return data


async def body_of(request: Request, shape: Any) -> dict[str, Any]:
    if request.headers.get("content-type") != "application/json":
        raise Refused("Send application/json", 415)
    return checked(await request.json(), shape)


async def form_of(request: Request, shape: Any) -> tuple[dict[str, str], dict[str, list[bytes]]]:
    """A form's fields and files, read by the standard library and not by the gateway's reader."""
    kind = request.headers.get("content-type", "")
    message = message_from_bytes(
        b"Content-Type: " + kind.encode() + b"\r\n\r\n" + await request.body()
    )
    if not kind.startswith("multipart/form-data") or not message.is_multipart():
        raise Refused("Send multipart/form-data", 415)
    text: dict[str, str] = {}
    files: dict[str, list[bytes]] = {}
    for part in message.get_payload():
        name = str(part.get_param("name", header="content-disposition"))
        value = part.get_payload(decode=True)
        if part.get_filename() is None:
            text[name] = value.decode()
        else:
            files.setdefault(name.removesuffix("[]"), []).append(value)
    if unknown := (text.keys() | files.keys()) - get_type_hints(shape).keys():
        raise Refused(f"Unknown parameter: {sorted(unknown)[0]}")
    return text, files


def picture(size: str, noisy: bool = False) -> bytes:
    """A real PNG. A noisy one doesn't compress, so it is as large as a detailed picture."""
    width, height = map(int, size.split("x"))
    source = random.Random(1)
    row = b"\0" + bytes([90, 140, 200]) * width
    rows = b"".join(b"\0" + source.randbytes(3 * width) if noisy else row for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        whole = kind + data
        return struct.pack(">I", len(data)) + whole + struct.pack(">I", zlib.crc32(whole))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows, 1))
        + chunk(b"IEND", b"")
    )


async def pictures(prompt: str, n: int, size: str | None, form: str | None) -> Response:
    asked = told(prompt)
    if "slow" in asked:
        await asyncio.sleep(float(asked["slow"]))
    if "fail" in asked:
        raise Refused("The model failed", 500)
    if "none" in asked:
        return JSONResponse({"created": int(time.time()), "data": []})
    made = max(1, n + ("extra" in asked) - ("fewer" in asked))
    if form == "url":
        data = [{"url": f"https://images.example/{i}.png"} for i in range(made)]
    else:
        size = "1024x1024" if size in (None, "auto") else size
        image = base64.b64encode(picture(size, "large" in asked)).decode()
        data = [{"b64_json": image}] * made
    answer = {"created": int(time.time()), "data": data}
    ImagesResponse.model_validate(answer, strict=True)
    return JSONResponse(answer)


FLUX_FIELDS = {"prompt", "seed", "width", "height", "model", "size", "n", "response_format"}


async def image_generations(request: Request) -> Response:
    raw = json.loads(await request.body())
    if raw.get("model") == "mock-flux":
        if unknown := raw.keys() - FLUX_FIELDS:
            raise Refused(f"Unknown parameter: {sorted(unknown)[0]}")
        if raw.get("n", 1) != 1 or raw.get("response_format", "b64_json") != "b64_json":
            raise Refused("n must be 1 and response_format b64_json")
        size = raw.get("size") or f"{raw.get('width', 1024)}x{raw.get('height', 1024)}"
        image = base64.b64encode(picture(size)).decode()
        return JSONResponse(
            {
                "created": int(time.time()),
                "model": raw["model"],
                "data": [{"b64_json": image, "media_type": "image/png"}],
            }
        )
    data = await body_of(request, image_generate_params.ImageGenerateParamsNonStreaming)
    return await pictures(
        data["prompt"], data.get("n") or 1, data.get("size"), data.get("response_format")
    )


def _uploaded(files: dict[str, list[bytes]]) -> None:
    if not files.get("image"):
        raise Refused("image is required")
    for name, contents in files.items():
        if not all(c.startswith(b"\x89PNG\r\n\x1a\n") for c in contents):
            raise Refused(f"{name} is not a PNG")


async def image_edits(request: Request) -> Response:
    text, files = await form_of(request, image_edit_params.ImageEditParamsNonStreaming)
    _uploaded(files)
    if not text.get("prompt"):
        raise Refused("prompt is required")
    n, size = int(text.get("n", "1")), text.get("size")
    return await pictures(text["prompt"], n, size, text.get("response_format"))


async def image_variations(request: Request) -> Response:
    text, files = await form_of(request, image_create_variation_params.ImageCreateVariationParams)
    _uploaded(files)
    if len(files["image"]) != 1:
        raise Refused("Send one image")
    n, size = int(text.get("n", "1")), text.get("size")
    return await pictures("", n, size, text.get("response_format"))


ANSWERS = {
    "image_generations": image_generations,
    "image_edits": image_edits,
    "image_variations": image_variations,
}


def mock_runner() -> Starlette:
    """The mock, at its root and under `/apps/{id}/app`, as a node would serve it.

    `app.state.calls` lists the paths of the requests it received.
    """

    def serve(answer: Any) -> Any:
        async def endpoint(request: Request) -> Response:
            path = "/v1/" + request.url.path.partition("/v1/")[2]
            app.state.calls.append(path)
            try:
                return await answer(request)
            except Refused as exc:
                return error(str(exc), exc.status)

        return endpoint

    async def health(_: Request) -> Response:
        return JSONResponse({"status": "ok"})

    routes = [Route("/health", health)] + [
        Route(PROFILES[name]["path"], serve(answer), methods=["POST"])
        for name, answer in ANSWERS.items()
    ]
    app = Starlette(routes=[*routes, Mount("/apps/{runner_id}/app", routes=routes)])
    app.state.calls = []
    return app
