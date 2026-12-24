"""A runner without a model: it checks requests and answers as the real endpoints do.

Requests are checked against the parameters, and answers against the response types, of the OpenAI
and Anthropic SDKs, so a mistake here or in the gateway shows as an error rather than as a passing
test. Words in double brackets in the prompt make it misbehave, for example `[[fail]]`; see
`README.md`.
"""

import asyncio
import base64
import io
import json
import math
import random
import re
import struct
import time
import wave
import zlib
from collections.abc import AsyncIterator, Iterable, Mapping
from email import message_from_bytes
from functools import cache
from typing import Any, get_type_hints

from anthropic.types import (
    Message,
    MessageTokensCount,
    RawMessageStreamEvent,
    message_count_tokens_params,
    message_create_params,
)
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
from openai.types.audio import (
    Transcription,
    TranscriptionVerbose,
    Translation,
    TranslationVerbose,
    speech_create_params,
    transcription_create_params,
    translation_create_params,
)
from openai.types.chat import ChatCompletion, ChatCompletionChunk
from openai.types.chat import completion_create_params as chat
from openai.types.moderation import Categories
from openai.types.responses import (
    CompactedResponse,
    InputTokenCountResponse,
    ResponseStreamEvent,
    input_token_count_params,
    response_compact_params,
    response_create_params,
)
from openai.types.responses import Response as WholeResponse
from pydantic import TypeAdapter, ValidationError
from pydantic_core import SchemaValidator
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from typesafe_sdk import Answer, QuestionModel

from inference_gateway.adapters.runner_metadata import PROFILES

# A chat's connection stays open this many seconds after its end marker. OpenAI's SDKs don't wait.
CLOSING = 0.3

# Each mock model's app, and the endpoints its runner declares.
MODELS: dict[str, tuple[str, tuple[str, ...]]] = {
    "mock-chat": ("mock/chat", ("chat_completions", "responses", "messages")),
    "mock-systemone": ("mock/systemone", ("systemone",)),
    "mock-image": ("mock/image", ("image_generations", "image_edits", "image_variations")),
    "mock-text": (
        "mock/text",
        ("completions", "responses_compact", "responses_input_tokens", "messages_count_tokens"),
    ),
    "mock-embedding": ("mock/embedding", ("embeddings",)),
    "mock-decision": ("mock/decision", ("decisions",)),
    "mock-moderation": ("mock/moderation", ("moderations",)),
    "mock-speech": ("mock/speech", ("speech",)),
    "mock-whisper": ("mock/whisper", ("transcriptions", "translations")),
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


def picture(size: str, of: str = "", noisy: bool = False) -> bytes:
    """A real PNG, which fades between two colours that depend on what it is of. A noisy one doesn't
    compress, so it is as large as a detailed picture."""
    width, height = map(int, size.split("x"))
    source = random.Random(of)
    top, bottom = source.randbytes(3), source.randbytes(3)

    def row(y: int) -> bytes:
        if noisy:
            return source.randbytes(3 * width)
        return bytes(a + (b - a) * y // height for a, b in zip(top, bottom, strict=True)) * width

    rows = b"".join(b"\0" + row(y) for y in range(height))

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
        images = (picture(size, f"{prompt} {i}", "large" in asked) for i in range(made))
        data = [{"b64_json": base64.b64encode(image).decode()} for image in images]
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
        image = base64.b64encode(picture(size, raw["prompt"])).decode()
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


RATE = 24_000
SOUNDS = {"wav": "audio/wav", "pcm": "audio/pcm"}


def spoken_aloud(text: str) -> bytes:
    """A fifth of a second for each word. The same word always has the same note."""
    sound = bytearray()
    for word in text.split():
        note = 220 * 2 ** (zlib.crc32(word.lower().encode()) % 24 / 12)
        for i in range(RATE // 5):
            fade = min(i, RATE // 5 - i, 600) / 600  # Without it, each note would click.
            sound += struct.pack("<h", int(9000 * fade * math.sin(math.tau * note * i / RATE)))
    return bytes(sound)


async def speech(request: Request) -> Response:
    data = await body_of(request, speech_create_params.SpeechCreateParams)
    await behaves(data["input"])
    kind = data.get("response_format", "mp3")
    if kind not in SOUNDS:
        raise Refused("The mock makes only wav and pcm")
    if not 0.25 <= data.get("speed", 1) <= 4:
        raise Refused("speed must be from 0.25 to 4")
    sound = spoken_aloud(data["input"])
    if kind == "wav":
        file = io.BytesIO()
        with wave.open(file, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(RATE)
            out.writeframes(sound)
        sound = file.getvalue()
    return Response(sound, media_type=SOUNDS[kind])


def length_of(recording: bytes) -> float:
    """How many seconds it is. Only a WAV says so plainly; for the rest it is a guess by size."""
    try:
        with wave.open(io.BytesIO(recording)) as sound:
            return sound.getnframes() / sound.getframerate()
    except (wave.Error, EOFError):
        return len(recording) / 4000


async def written_down(request: Request, params: Any, whole: Any, verbose: Any) -> Response:
    text, files = await form_of(request, params)
    if len(files.get("file", ())) != 1:
        raise Refused("file is required")
    asked = await behaves(text.get("prompt", ""))
    seconds = length_of(files["file"][0])
    said = ["This is a mock transcript.", f"The recording is {seconds:.1f} seconds long."]
    usage = {"usage": {"type": "duration", "seconds": math.ceil(seconds)}}
    wanted = text.get("response_format", "json")
    if wanted == "json":
        return answered({"text": " ".join(said), **usage}, whole, asked, "usage")
    if wanted != "verbose_json":
        raise Refused("The gateway asks only for json and verbose_json")
    half = seconds / 2
    part = {"seek": 0, "tokens": [], "temperature": 0.0, "avg_logprob": -0.1}
    segments = [
        {
            "id": i,
            "start": i * half,
            "end": (i + 1) * half,
            "text": line,
            "compression_ratio": 1.0,
            "no_speech_prob": 0.0,
            **part,
        }
        for i, line in enumerate(said)
    ]
    answer = {
        "duration": seconds,
        "language": text.get("language", "english"),
        "text": " ".join(said),
        "segments": segments,
        **usage,
    }
    return answered(answer, verbose, asked, "usage")


async def transcriptions(request: Request) -> Response:
    params = transcription_create_params.TranscriptionCreateParamsNonStreaming
    return await written_down(request, params, Transcription, TranscriptionVerbose)


async def translations(request: Request) -> Response:
    params = translation_create_params.TranslationCreateParams
    return await written_down(request, params, Translation, TranslationVerbose)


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


def meaning(text: str | list[int], size: int) -> list[float]:
    """Numbers for a text. Two texts are as alike as the words that they share."""
    vector = [0.02] * size
    for word in text if isinstance(text, list) else re.findall(r"\w+", text.lower()):
        vector[zlib.crc32(str(word).encode()) % size] += 1
    return vector


async def embeddings(request: Request) -> Response:
    data = await body_of(request, embedding_create_params.EmbeddingCreateParams)
    asked = await behaves(data["input"])
    texts = data["input"] if isinstance(data["input"], list) else [data["input"]]
    if texts and isinstance(texts[0], int):
        texts = [texts]
    size = data.get("dimensions", 1024)
    packed = data.get("encoding_format") == "base64"
    vectors = [meaning(text, size) for text in texts]
    count = sum(len(text) if isinstance(text, list) else words(text) for text in texts)
    answer = {
        "object": "list",
        "model": data["model"],
        "data": [
            {
                "object": "embedding",
                "index": i,
                "embedding": base64.b64encode(struct.pack(f"<{size}f", *vector)).decode()
                if packed
                else vector,
            }
            for i, vector in enumerate(vectors)
        ],
        "usage": {"prompt_tokens": count, "total_tokens": count},
    }
    if not packed:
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


def part_text(content: Any) -> str:
    """The words in a message's content, which is text or a list of parts."""
    if isinstance(content, str):
        return content
    return " ".join(part["text"] for part in content or () if "text" in part)


def reply(messages: list[dict[str, Any]], instructions: str = "") -> list[str]:
    """What the mock says, a few letters at a time. It repeats the last message, in Markdown."""
    said = part_text(messages[-1].get("content"))
    text = "**This is a mock model.** It can only repeat what you send:\n\n> "
    text += said.replace("\n", "\n> ")
    if instructions:
        text += f"\n\nIt was told: *{instructions}*"
    return re.findall(r"\s*\S+", text)


def split(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """The instructions, which OpenAI sends as messages, and the conversation."""
    told_first = [m for m in messages if m["role"] in ("system", "developer")]
    said = [m for m in messages if m not in told_first]
    if not said:
        raise Refused("Send a message")
    return " ".join(part_text(m["content"]) for m in told_first), said


def spoken(messages: list[dict[str, Any]]) -> int:
    """The words in the messages alone, and not in their names or roles."""
    return sum(words(part_text(message.get("content"))) for message in messages)


@cache
def fits(shape: Any) -> TypeAdapter[Any]:
    return TypeAdapter(shape)


def event_stream(events: Iterable[dict[str, Any]], shape: Any, pace: float, named: bool) -> Any:
    """Server-sent events, each checked against the SDK's type and `pace` seconds after the last."""

    async def frames() -> AsyncIterator[str]:
        for event in events:
            text = json.dumps(event)
            fits(shape).validate_json(text, strict=True)
            yield (f"event: {event['type']}\n" if named else "") + f"data: {text}\n\n"
            await asyncio.sleep(pace)
        if not named:
            yield "data: [DONE]\n\n"
            await asyncio.sleep(CLOSING)

    return StreamingResponse(frames(), media_type="text/event-stream")


def pace_of(request: Request, asked: dict[str, str]) -> float:
    return float(asked.get("slow", request.app.state.pace))


def shortened(said: list[str], most: int | None) -> tuple[list[str], bool]:
    """As many of the mock's tokens, which are words, as the request allows."""
    return (said, False) if most is None or most >= len(said) else (said[:most], True)


async def chat_completions(request: Request) -> Response:
    streamed = (await request.json()).get("stream") is True
    kind = (
        chat.CompletionCreateParamsStreaming
        if streamed
        else chat.CompletionCreateParamsNonStreaming
    )
    data = await body_of(request, kind)
    instructions, messages = split(data["messages"])
    asked = told(part_text(messages[-1].get("content")))
    if "fail" in asked:
        raise Refused("The model failed", 500)
    most = data.get("max_completion_tokens") or data.get("max_tokens")
    said, cut = shortened(reply(messages, instructions), most)
    into, finish = spoken(data["messages"]), "length" if cut else "stop"
    base = {"id": "chatcmpl-1", "created": int(time.time()), "model": data["model"]}

    def usage(count: int) -> dict[str, Any]:
        return {
            "usage": {
                "prompt_tokens": into,
                "completion_tokens": count,
                "total_tokens": into + count,
            }
        }

    if not streamed:
        message = {"role": "assistant", "content": "".join(said), "refusal": None}
        choice = {"index": 0, "message": message, "finish_reason": finish, "logprobs": None}
        whole = {**base, "object": "chat.completion", "choices": [choice], **usage(len(said))}
        return answered(whole, ChatCompletion, asked, "usage")
    options = data.get("stream_options") or {}

    def events() -> Iterable[dict[str, Any]]:
        chunk = {**base, "object": "chat.completion.chunk"}

        def step(delta: dict[str, Any], count: int, end: str | None = None) -> dict[str, Any]:
            running = usage(count) if options.get("continuous_usage_stats") else {}
            choice = {"index": 0, "delta": delta, "finish_reason": end}
            return {**chunk, "choices": [choice], **running}

        yield step({"role": "assistant", "content": ""}, 0)
        for count, word in enumerate(said, 1):
            yield step({"content": word}, count)
        yield step({}, len(said), finish)
        if options.get("include_usage"):
            yield {**chunk, "choices": [], **usage(len(said))}

    return event_stream(events(), ChatCompletionChunk, pace_of(request, asked), named=False)


async def responses(request: Request) -> Response:
    streamed = (await request.json()).get("stream") is True
    kind = (
        response_create_params.ResponseCreateParamsStreaming
        if streamed
        else response_create_params.ResponseCreateParamsNonStreaming
    )
    data = await body_of(request, kind)
    sent = data["input"]
    listed = [{"role": "user", "content": sent}] if isinstance(sent, str) else sent
    instructions, messages = split([item for item in listed if "role" in item])
    instructions = data.get("instructions") or instructions
    asked = told(part_text(messages[-1].get("content")))
    if "fail" in asked:
        raise Refused("The model failed", 500)
    said, cut = shortened(reply(messages, instructions), data.get("max_output_tokens"))
    into = spoken(messages) + words(instructions)

    def made(status: str, output: list[dict[str, Any]], usage: Any) -> dict[str, Any]:
        return {
            "id": "resp_1",
            "object": "response",
            "created_at": int(time.time()),
            "status": status,
            "model": data["model"],
            "output": output,
            "usage": usage,
            "error": None,
            "incomplete_details": {"reason": "max_output_tokens"} if cut and usage else None,
            "instructions": data.get("instructions"),
            "metadata": {},
            "parallel_tool_calls": True,
            "temperature": data.get("temperature"),
            "top_p": None,
            "tool_choice": "auto",
            "tools": [],
        }

    def part(text: str) -> dict[str, Any]:
        return {"type": "output_text", "text": text, "annotations": []}

    def message(status: str, content: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "status": status,
            "content": content,
        }

    text = "".join(said)
    ended = "incomplete" if cut else "completed"
    whole = made(ended, [message(ended, [part(text)])], responses_usage(into, len(said)))
    if not streamed:
        return answered(whole, WholeResponse, asked, "usage")
    place = {"item_id": "msg_1", "output_index": 0, "content_index": 0}

    def steps() -> Iterable[dict[str, Any]]:
        started = made("in_progress", [], None)
        yield {"type": "response.created", "response": started}
        item: dict[str, Any] = {"output_index": 0}
        yield {
            "type": "response.output_item.added",
            **item,
            "item": message("in_progress", []),
        }
        yield {"type": "response.content_part.added", **place, "part": part("")}
        for word in said:
            yield {"type": "response.output_text.delta", **place, "delta": word, "logprobs": []}
        yield {"type": "response.output_text.done", **place, "text": text, "logprobs": []}
        yield {"type": "response.content_part.done", **place, "part": part(text)}
        yield {
            "type": "response.output_item.done",
            **item,
            "item": message(ended, [part(text)]),
        }
        yield {"type": f"response.{ended}", "response": whole}

    numbered = ({**step, "sequence_number": i} for i, step in enumerate(steps()))
    return event_stream(numbered, ResponseStreamEvent, pace_of(request, asked), named=True)


async def messages(request: Request) -> Response:
    if not request.headers.get("anthropic-version"):
        raise Refused("anthropic-version is required")
    streamed = (await request.json()).get("stream") is True
    kind = (
        message_create_params.MessageCreateParamsStreaming
        if streamed
        else message_create_params.MessageCreateParamsNonStreaming
    )
    data = await body_of(request, kind)
    instructions = part_text(data.get("system"))
    asked = told(part_text(data["messages"][-1]["content"]))
    if "fail" in asked:
        raise Refused("The model failed", 500)
    said, cut = shortened(reply(data["messages"], instructions), data["max_tokens"])
    into = spoken(data["messages"]) + words(instructions)
    reason = "max_tokens" if cut else "end_turn"

    def made(content: list[dict[str, Any]], stop: str | None, count: int) -> dict[str, Any]:
        return {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": data["model"],
            "content": content,
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": {"input_tokens": into, "output_tokens": count},
        }

    if not streamed:
        whole = made([{"type": "text", "text": "".join(said)}], reason, len(said))
        return answered(whole, Message, asked, "usage")

    def events() -> Iterable[dict[str, Any]]:
        yield {"type": "message_start", "message": made([], None, 0)}
        block = {"type": "text", "text": ""}
        yield {"type": "content_block_start", "index": 0, "content_block": block}
        for word in said:
            delta = {"type": "text_delta", "text": word}
            yield {"type": "content_block_delta", "index": 0, "delta": delta}
        yield {"type": "content_block_stop", "index": 0}
        end = {"stop_reason": reason, "stop_sequence": None}
        yield {"type": "message_delta", "delta": end, "usage": {"output_tokens": len(said)}}
        yield {"type": "message_stop"}

    return event_stream(events(), RawMessageStreamEvent, pace_of(request, asked), named=True)


def _judged(question: dict[str, Any]) -> dict[str, Any]:
    """The first of what can be answered is the likeliest, by a little."""
    if question["type"] == "noul":
        return {"type": "noul", "noul": 0.9}
    labels = list(question["criteria"])
    odds = [2.0] + [1.0] * (len(labels) - 1)
    chances = [value / sum(odds) for value in odds]
    sure = {"confidence": chances[0]}
    if question["type"] == "choice":
        chosen = dict(zip(labels, chances, strict=True))
        return {"type": "choice", "choice": labels[0], "probabilities": chosen, **sure}
    return {
        "type": "score",
        "score": sum(i * chance for i, chance in enumerate(chances)),
        "legend": {str(i): label for i, label in enumerate(labels)},
        "probabilities": {str(i): chance for i, chance in enumerate(chances)},
        **sure,
    }


async def systemone(request: Request) -> Response:
    data = await request.json()
    try:
        fits(dict[str, QuestionModel]).validate_python(data["questions"])
    except (KeyError, ValidationError):
        raise Refused("questions: Give each one a type and its criteria", 422) from None
    asked = await behaves(data["state"])
    answers = {name: _judged(question) for name, question in data["questions"].items()}
    fits(dict[str, Answer]).validate_json(json.dumps(answers), strict=True)
    into = words(data["state"]) + words(data["questions"])
    usage = {} if "none" in asked else {"usage": {"input_tokens": into, "output_tokens": 0}}
    return JSONResponse({"model": data["model"], "answers": answers, **usage})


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
    reply = [" All", " is", " well"]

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
        await asyncio.sleep(CLOSING)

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
    "chat_completions": chat_completions,
    "responses": responses,
    "messages": messages,
    "systemone": systemone,
    "embeddings": embeddings,
    "decisions": decisions,
    "moderations": moderations,
    "completions": completions,
    "responses_compact": responses_compact,
    "responses_input_tokens": responses_input_tokens,
    "messages_count_tokens": messages_count_tokens,
    "speech": speech,
    "transcriptions": transcriptions,
    "translations": translations,
    "image_generations": image_generations,
    "image_edits": image_edits,
    "image_variations": image_variations,
}


def mock_runner(pace: float = 0) -> Starlette:
    """The mock, at its root and under `/apps/{id}/app`, as a node would serve it.

    `app.state.calls` lists the paths of the requests it received. `pace` is how many seconds it
    takes over each word, so that a person can watch an answer arrive.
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
    from voice import voice_routes  # It uses this module.

    calls: list[str] = []
    under = Mount("/apps/{runner_id}/app", routes=routes)
    app = Starlette(routes=[*routes, *voice_routes(calls), under])
    app.state.calls, app.state.pace = calls, pace
    return app
