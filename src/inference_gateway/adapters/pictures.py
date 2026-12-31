"""Requests for images, and the count of images they are charged by."""

import json
from typing import Any

from inference_gateway.adapters.alterations import RefusedRequest
from inference_gateway.core.backend import BackendError
from inference_gateway.core.models import Images

MAX_IMAGES = 10  # OpenAI's own limit. It also bounds what one request can cost.
COUNT = f"n must be a whole number from 1 to {MAX_IMAGES}."
NOT_STREAMED = "Images aren't streamed here: leave out stream."


def _count(value: Any) -> int:
    if type(value) is not int or not 1 <= value <= MAX_IMAGES:
        raise RefusedRequest(COUNT)
    return value


def images_asked(data: dict[str, Any]) -> int:
    """How many images a JSON request asks for."""
    if data.get("stream"):
        raise RefusedRequest(NOT_STREAMED)
    n = data.get("n")
    return 1 if n is None else _count(n)


class ImagesObserver:
    """Counts the images in a whole answer, and never more than were asked for."""

    failed = False

    def __init__(self, asked: int, limit: int) -> None:
        self.asked = asked
        self.limit = limit
        self.buffer = bytearray()
        self.measured: Images | None = None

    def feed(self, chunk: bytes) -> bytes:
        if len(self.buffer) + len(chunk) > self.limit:
            raise BackendError("Native response exceeds observation limit")
        self.buffer.extend(chunk)
        return chunk

    def so_far(self) -> Images | None:
        """Images arrive together at the end, so leaving before that costs nothing."""
        return self.measured

    def finish(self, *, require_success: bool = True, require_usage: bool = True) -> Images:
        try:
            data = json.loads(self.buffer)
        except (ValueError, RecursionError):
            raise BackendError("Image answer is not JSON") from None
        made = data.get("data") if isinstance(data, dict) else None
        if not isinstance(made, list) or not made or not all(map(_is_image, made)):
            raise BackendError("Image answer has no images")
        self.measured = Images(min(len(made), self.asked))
        return self.measured


def _is_image(value: Any) -> bool:
    return isinstance(value, dict) and any(
        isinstance(value.get(key), str) and value[key] for key in ("b64_json", "url")
    )
