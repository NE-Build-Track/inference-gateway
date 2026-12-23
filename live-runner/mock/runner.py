"""A runner without a model: it checks requests and answers as the real endpoints do.

Requests are checked against the parameters, and answers against the response types, of the OpenAI
and Anthropic SDKs, so a mistake here or in the gateway shows as an error rather than as a passing
test. Words in double brackets in the prompt make it misbehave, for example `[[fail]]`; see
`README.md`.
"""

import asyncio
import base64
import json
import random
import re
import struct
import time
import zlib
from collections.abc import AsyncIterator, Iterable, Mapping
from email import message_from_bytes
from functools import cache
from typing import Any, get_type_hints

from anthropic.types import MessageTokensCount, message_count_tokens_params
from openai.types import (
    Completion,
    CreateEmbeddingResponse,
    Decision,
    ImagesResponse,
    ModerationCreateResponse,
    completion_create_params,
    decision_create_params,
    embedding_create_params,
    image_create_variation_params,
    image_edit_params,
    image_generate_params,
    moderation_create_params,
)
from openai.types.moderation import Categories
from openai.types.responses import (
    CompactedResponse,
    InputTokenCountResponse,
    input_token_count_params,
    response_compact_params,
)
from pydantic import TypeAdapter, ValidationError
from pydantic_core import SchemaValidator
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route

from inference_gateway.adapters.runner_metadata import PROFILES

# Each mock model's app, and the endpoints its runner declares.
MODELS: dict[str, tuple[str, tuple[str, ...]]] = {
    "mock-image": ("mock/image", ("image_generations", "image_edits", "image_variations")),
    "mock-text": (
        "mock/text",
        ("completions", "responses_compact", "responses_input_tokens", "messages_count_tokens"),
    ),
    "mock-embedding": ("mock/embedding", ("embeddings",)),
    "mock-decision": ("mock/decision", ("decisions",)),
    "mock-moderation": ("mock/moderation", ("moderations",)),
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


def eager(schema: Any) -> Any:
    """The SDK says `Iterable`, which Pydantic checks only when read. A list is checked whole."""
    if isinstance(schema, Mapping):
        found = {key: eager(value) for key, value in schema.items()}
        return found | {"type": "list"} if found.get("type") == "generator" else found
    return type(schema)(map(eager, schema)) if isinstance(schema, list | tuple) else schema


@cache
def validator(shape: Any) -> SchemaValidator:
    return SchemaValidator(eager(TypeAdapter(shape).core_schema))


def checked(data: Any, shape: Any) -> dict[str, Any]:
    """The request, if the real endpoint has every field in it and each has the right type."""
    if not isinstance(data, dict):
        raise Refused("The body must be an object")
    if unknown := data.keys() - get_type_hints(shape).keys():
        raise Refused(f"Unknown parameter: {sorted(unknown)[0]}")
    try:
        validator(shape).validate_python(data, strict=True)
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


def words(value: Any) -> int:
    """What the mock counts as tokens: the words in every text of a request."""
    if isinstance(value, str):
        return len(value.split())
    if isinstance(value, Mapping):
        value = value.values()
    return sum(map(words, value)) if isinstance(value, Iterable) else 0


async def behaves(request: Any) -> dict[str, str]:
    asked = told(request)
    if "slow" in asked:
        await asyncio.sleep(float(asked["slow"]))
    if "fail" in asked:
        raise Refused("The model failed", 500)
    return asked


def answered(answer: dict[str, Any], shape: Any, asked: dict[str, str], key: str) -> Response:
    """The answer, if it matches the SDK's type. `[[none]]` takes out what it is charged by."""
    shape.model_validate_json(json.dumps(answer), strict=True)
    if "none" in asked:
        del answer[key]
    return JSONResponse(answer)


def responses_usage(into: int, out: int) -> dict[str, Any]:
    return {
        "input_tokens": into,
        "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
        "output_tokens": out,
        "output_tokens_details": {"reasoning_tokens": 0},
        "total_tokens": into + out,
    }


async def embeddings(request: Request) -> Response:
    data = await body_of(request, embedding_create_params.EmbeddingCreateParams)
    asked = await behaves(data["input"])
    texts = data["input"] if isinstance(data["input"], list) else [data["input"]]
    if texts and isinstance(texts[0], int):
        texts = [texts]
    size = data.get("dimensions", 1024)
    vector: Any = [0.5] * size
    if data.get("encoding_format") == "base64":
        vector = base64.b64encode(struct.pack(f"<{size}f", *vector)).decode()
    count = sum(len(text) if isinstance(text, list) else words(text) for text in texts)
    answer = {
        "object": "list",
        "model": data["model"],
        "data": [
            {"object": "embedding", "index": i, "embedding": vector} for i in range(len(texts))
        ],
        "usage": {"prompt_tokens": count, "total_tokens": count},
    }
    if isinstance(vector, list):
        CreateEmbeddingResponse.model_validate(answer, strict=True)
    if "none" in asked:
        del answer["usage"]
    return JSONResponse(answer)


def _answer(question: dict[str, Any]) -> dict[str, Any]:
    name = {"name": question["name"]} if "name" in question else {}
    if "[[refuse]]" in str(question["instructions"]):
        return {"type": "refusal", **name}
    if question["type"] == "predicate":
        return {"type": "predicate", "probability": 0.9, **name}
    if question["type"] == "choice":
        values = [choice["value"] for choice in question["choices"]]
        odds = [{"value": v, "probability": 1 / len(values)} for v in values]
        return {
            "type": "choice",
            "choice": values[0],
            "confidence": 1 / len(values),
            "probabilities": odds,
            **name,
        }
    levels = [level["label"] for level in question["levels"]]
    return {
        "type": "score",
        "score": 0.0,
        "confidence": 1 / len(levels),
        "probabilities": [
            {"label": label, "value": i, "probability": 1 / len(levels)}
            for i, label in enumerate(levels)
        ],
        **name,
    }


async def decisions(request: Request) -> Response:
    data = await body_of(request, decision_create_params.DecisionCreateParams)
    asked = await behaves(data["input"])
    if not data["questions"]:
        raise Refused("questions must not be empty")
    answer = {
        "model": data["model"],
        "answers": [_answer(question) for question in data["questions"]],
        "usage": responses_usage(words(data["input"]), len(data["questions"])),
    }
    return answered(answer, Decision, asked, "usage")


async def moderations(request: Request) -> Response:
    data = await body_of(request, moderation_create_params.ModerationCreateParams)
    asked = await behaves(data["input"])
    names = [f.alias or n for n, f in Categories.model_fields.items()]
    texts = data["input"] if isinstance(data["input"], list) else [data["input"]]
    results = [
        {
            "flagged": "kill" in str(text),
            "categories": dict.fromkeys(names, False) | {"violence": "kill" in str(text)},
            "category_scores": dict.fromkeys(names, 0.01),
            "category_applied_input_types": dict.fromkeys(names, ["text"]),
        }
        for text in texts
    ]
    answer = {"id": "modr-1", "model": data["model"], "results": results}
    return answered(answer, ModerationCreateResponse, asked, "results")


async def completions(request: Request) -> Response:
    """Three words. Streamed, one to an event, with usage as vLLM reports it."""
    streamed = b'"stream":true' in (await request.body()).replace(b" ", b"")
    data = await body_of(
        request,
        completion_create_params.CompletionCreateParamsStreaming
        if streamed
        else completion_create_params.CompletionCreateParamsNonStreaming,
    )
    asked = told(data["prompt"])
    if "fail" in asked:
        raise Refused("The model failed", 500)
    into = words(data["prompt"])
    reply = ["All", " is", " well"]

    def event(text: str | None, count: int, done: bool, usage: bool) -> dict[str, Any]:
        choice = {"index": 0, "text": text, "logprobs": None}
        value: dict[str, Any] = {
            "id": "cmpl-1",
            "object": "text_completion",
            "created": int(time.time()),
            "model": data["model"],
            "choices": []
            if text is None
            else [{**choice, "finish_reason": "stop" if done else None}],
        }
        if usage:
            value["usage"] = {
                "prompt_tokens": into,
                "completion_tokens": count,
                "total_tokens": into + count,
            }
        return value

    if not streamed:
        return answered(event("".join(reply), 3, True, True), Completion, asked, "usage")
    options = data.get("stream_options") or {}

    async def events() -> AsyncIterator[str]:
        running = bool(options.get("continuous_usage_stats"))
        for i, word in enumerate(reply, 1):
            yield f"data: {json.dumps(event(word, i, i == 3, running))}\n\n"
            await asyncio.sleep(float(asked.get("slow", 0)))
        if options.get("include_usage"):
            yield f"data: {json.dumps(event(None, 3, True, True))}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


async def responses_compact(request: Request) -> Response:
    data = await body_of(request, response_compact_params.ResponseCompactParams)
    asked = await behaves(data.get("input"))
    answer = {
        "id": "resp_1",
        "object": "response.compaction",
        "created_at": int(time.time()),
        "output": [{"id": "cmp_1", "type": "compaction", "encrypted_content": "c2hvcnQ="}],
        "usage": responses_usage(words(data.get("input")), 2),
    }
    return answered(answer, CompactedResponse, asked, "usage")


async def responses_input_tokens(request: Request) -> Response:
    data = await body_of(request, input_token_count_params.InputTokenCountParams)
    asked = await behaves(data.get("input"))
    answer = {"object": "response.input_tokens", "input_tokens": words(data.get("input"))}
    return answered(answer, InputTokenCountResponse, asked, "input_tokens")


async def messages_count_tokens(request: Request) -> Response:
    if not request.headers.get("anthropic-version"):
        raise Refused("anthropic-version is required")
    data = await body_of(request, message_count_tokens_params.MessageCountTokensParams)
    asked = await behaves(data["messages"])
    count = sum(words(message["content"]) for message in data["messages"])
    return answered({"input_tokens": count}, MessageTokensCount, asked, "input_tokens")


ANSWERS = {
    "embeddings": embeddings,
    "decisions": decisions,
    "moderations": moderations,
    "completions": completions,
    "responses_compact": responses_compact,
    "responses_input_tokens": responses_input_tokens,
    "messages_count_tokens": messages_count_tokens,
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
