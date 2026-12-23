"""Inspect only the routing/accounting envelope; change only what `alterations` documents."""

import base64
import json
import re
from collections.abc import Iterable
from typing import Any

from inference_gateway.adapters.alterations import (
    DEFAULTS,
    Alterations,
    RefusedRequest,
    refuse_stored_state,
    with_stream_usage,
    without_storage,
)
from inference_gateway.adapters.pictures import images_asked, read_pictures
from inference_gateway.adapters.recording import read_recording
from inference_gateway.adapters.runner_metadata import PROFILES
from inference_gateway.core.native import NativeRequest, StreamUsage

# The Anthropic SDK's `beta.messages` client adds exactly this to every call.
ANTHROPIC_BETA_QUERY = b"beta=true"

# Backends ignore or fetch these depending on the backend and model. An ignored field still returns
# an answer and a charge, so a decision would silently not use the media it was sent.
SYSTEM_ONE_UNSUPPORTED = ("videos", "audio", "files", "assets", "media_kwargs")
DATA_IMAGE = re.compile(r"data:image/[a-z0-9.+-]+;base64,")
IMAGE_SIGNATURES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a")


def _inline_image(value: Any) -> bool:
    """Bytes in the request, never a location: some backends open paths and fetch URLs in `images`.

    Which inline form works is the backend's call, so both forms pass. Base64 text cannot contain
    `.`, so even a bare JPEG, which SGLang reads as a path under `/9j/`, cannot reach a real file.
    """
    if not isinstance(value, str):
        return False
    prefix = DATA_IMAGE.match(value)
    try:
        raw = base64.b64decode(value[prefix.end() :] if prefix else value, validate=True)
    except ValueError:
        return False
    return raw.startswith(IMAGE_SIGNATURES) or (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")


def _inline_images(images: Any) -> bool:
    if not isinstance(images, list):
        return False
    for image in images:
        if isinstance(image, dict):
            if not image.keys() <= {"url", "detail"} or not isinstance(
                image.get("detail", ""), str
            ):
                return False
            image = image.get("url")
        if not _inline_image(image):
            return False
    return True


MAX_BODY_BYTES = 8 * 1024 * 1024  # Builder Core's own limit.
RECORDINGS = frozenset({"transcriptions", "translations"})
PICTURES = frozenset({"image_generations", "image_edits", "image_variations"})
FORMS = RECORDINGS | PICTURES - {"image_generations"}

# OpenAI's own limit. It also bounds what one request can cost.
MAX_SPEECH_CHARACTERS = 4096
SPEECH_INPUT = f"input must be text of 1 to {MAX_SPEECH_CHARACTERS} characters."
SPEECH_EVENTS = (
    "Speech is returned as audio only here: leave out stream_format, or set it to audio."
)


def _speech_characters(data: dict[str, Any]) -> int:
    """The characters to charge. A runner may answer a request for events with plain audio."""
    text = data.get("input")
    if not isinstance(text, str) or not 1 <= len(text) <= MAX_SPEECH_CHARACTERS:
        raise RefusedRequest(SPEECH_INPUT)
    if data.get("stream_format") not in (None, "audio"):
        raise RefusedRequest(SPEECH_EVENTS)
    return len(text)


# These answer whole. `systemone` too, but it has its own checks.
WHOLE = frozenset(
    {
        "embeddings",
        "decisions",
        "responses_compact",
        "moderations",
        "responses_input_tokens",
        "messages_count_tokens",
    }
)
STATELESS = frozenset({"responses", "responses_compact", "responses_input_tokens"})
NOT_STREAMED = "This endpoint isn't streamed: leave out stream."
INLINE_IMAGES = "Send each image inside the request, as a data URL. Links aren't fetched here."
MODERATED = "input must be text, or a list of texts. Images can't be moderated here."


def _linked_image(value: Any) -> bool:
    """Whether an image part anywhere in a decision is a location rather than an image."""
    if isinstance(value, list):
        return any(map(_linked_image, value))
    if not isinstance(value, dict):
        return False
    if value.get("type") == "input_image":
        url = value.get("image_url")
        return not (isinstance(url, str) and url.startswith("data:") and _inline_image(url))
    return any(map(_linked_image, value.values()))


def _moderated_characters(data: dict[str, Any]) -> int:
    """The characters to charge: a moderation answer reports no usage."""
    sent = data.get("input")
    texts = [
        part["text"] if isinstance(part, dict) and part.keys() == {"type", "text"} else part
        for part in (sent if isinstance(sent, list) else [sent])
    ]
    count = sum(len(text) for text in texts if isinstance(text, str))
    if not texts or not all(isinstance(text, str) and text for text in texts):
        raise RefusedRequest(MODERATED)
    return count


class InvalidNativeRequest(ValueError):
    pass


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise InvalidNativeRequest("Duplicate JSON keys are ambiguous")
        value[key] = item
    return value


def _invalid_constant(value: str) -> None:
    raise InvalidNativeRequest("Non-finite JSON number")


def envelope(
    body: bytes,
    *,
    path: str,
    request_id: str,
    headers: Iterable[tuple[str, str]] = (),
    query: bytes = b"",
    max_bytes: int = MAX_BODY_BYTES,
    alterations: Alterations = DEFAULTS,
    metered: bool = True,
) -> NativeRequest:
    endpoint = next((k for k, v in PROFILES.items() if v["path"] == path), None)
    if endpoint is None or endpoint in FORMS or len(body) > max_bytes:
        raise InvalidNativeRequest("Unsupported endpoint or oversized request")
    stream_usage: StreamUsage = "deliver"
    characters: int | None = None
    images: int | None = None
    try:
        sent = text = body.decode("utf-8")
        data = json.loads(
            text,
            object_pairs_hook=_object,
            parse_constant=_invalid_constant,
        )
        if not isinstance(data, dict):
            raise ValueError()
        model = data.get("model")
        streaming = data.get("stream", False)
        if not isinstance(model, str) or not model or model.strip() != model:
            raise ValueError()
        if type(streaming) is not bool:
            raise ValueError()
        if endpoint in WHOLE and streaming:
            raise RefusedRequest(NOT_STREAMED)
        if endpoint in STATELESS:
            refuse_stored_state(data)
        if endpoint == "systemone":
            # Decisions have no stream: some backends ignore the flag and answer with plain JSON.
            if streaming or any(field in data for field in SYSTEM_ONE_UNSUPPORTED):
                raise ValueError()
            if "images" in data and not _inline_images(data["images"]):
                raise ValueError()
        if endpoint == "speech":
            characters = _speech_characters(data)
            streaming = True  # Long audio is larger than an answer the gateway would keep.
        if endpoint == "moderations":
            characters = _moderated_characters(data)
        if endpoint == "decisions" and _linked_image(data):
            raise RefusedRequest(INLINE_IMAGES)
        if endpoint in PICTURES:
            images = images_asked(data)
        if endpoint in {"chat_completions", "completions"} and streaming:
            text, stream_usage = with_stream_usage(data, text, alterations, metered=metered)
        text = without_storage(endpoint, data, text, alterations)
        if text is not sent:
            body = text.encode("utf-8")
    except (ValueError, TypeError, RecursionError):
        raise InvalidNativeRequest("Invalid native routing or accounting envelope") from None
    return NativeRequest(
        request_id,
        model,
        endpoint,
        path,
        b"",
        _forwarded(headers, query, endpoint),
        body,
        streaming,
        stream_usage,
        characters,
        images=images,
    )


def form_envelope(
    body: bytes,
    *,
    path: str,
    request_id: str,
    headers: Iterable[tuple[str, str]] = (),
    query: bytes = b"",
) -> NativeRequest:
    """As `envelope`, for a form with an upload. Raises `RefusedRequest` for one it can't read."""
    endpoint = next((k for k, v in PROFILES.items() if v["path"] == path), None)
    if endpoint not in FORMS:
        raise InvalidNativeRequest("Unsupported endpoint")
    forwarded = _forwarded(headers, query, endpoint)
    types = [v for k, v in forwarded if k == "content-type"]
    content_type = types[0] if len(types) == 1 else ""
    if endpoint in PICTURES:
        model, images = read_pictures(body, content_type)
        return NativeRequest(
            request_id,
            model,
            endpoint,
            path,
            b"",
            forwarded,
            body,
            streaming=False,
            images=images,
        )
    form = read_recording(body, content_type)
    return NativeRequest(
        request_id,
        form.model,
        endpoint,
        path,
        b"",
        forwarded,
        form.body,
        streaming=False,
        recording=True,
        transcript=form.transcript,
    )


def _forwarded(
    headers: Iterable[tuple[str, str]], query: bytes, endpoint: str
) -> tuple[tuple[str, str], ...]:
    # Allowlist prevents credentials, Livepeer control headers and hop-by-hop fields leaking.
    allowed = {"content-type", "accept", "anthropic-version", "anthropic-beta"}
    entries = [(k.lower(), v) for k, v in headers]
    connection = {
        part.strip().lower() for k, v in entries if k == "connection" for part in v.split(",")
    }
    forwarded = tuple((k, v) for k, v in entries if k in allowed and k not in connection)
    if any("\r" in v or "\n" in v for _, v in forwarded):
        raise InvalidNativeRequest("Invalid protocol headers")
    if any(k == "content-encoding" and v.lower() != "identity" for k, v in entries):
        raise InvalidNativeRequest("Encoded request bodies are unsupported")
    beta = endpoint in {"messages", "messages_count_tokens"} and query == ANTHROPIC_BETA_QUERY
    if query and not beta:
        # Never forward an alternative auth/model source.
        raise InvalidNativeRequest("Query parameters require an admitted profile")
    # Dropped: a job goes to the entry's own path, and `anthropic-beta`, which is forwarded, is what
    # names the features.
    return forwarded
