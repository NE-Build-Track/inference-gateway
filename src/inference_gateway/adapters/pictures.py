"""Requests for images, and the count of images they are charged by."""

from typing import Any

from inference_gateway.adapters.alterations import RefusedRequest
from inference_gateway.adapters.form import fields, is_streamed, model_of, parts
from inference_gateway.adapters.native_usage import WholeAnswerObserver
from inference_gateway.core.backend import BackendError
from inference_gateway.core.models import Images, Usage

MAX_IMAGES = 10  # OpenAI's own limit. It also bounds what one request can cost.
COUNT = f"n must be a whole number from 1 to {MAX_IMAGES}."
NOT_STREAMED = "Images aren't streamed here: leave out stream."
FORM = (
    "Send multipart/form-data with an image, one model, "
    "and no field twice unless its name ends in []."
)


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


def read_pictures(body: bytes, content_type: str) -> tuple[str, int]:
    """The model a form names, and how many images it asks for."""
    try:
        found = parts(body, content_type)
        values = fields(found, body, {"model", "n", "stream", "response_format"})
        model = model_of(values)
        if not {"image", "image[]"} & {p.name for p in found if p.is_file}:
            raise ValueError("No image")
    except ValueError:
        raise RefusedRequest(FORM) from None
    if is_streamed(values):
        raise RefusedRequest(NOT_STREAMED)
    n = values.get("n", "") or "1"
    return model, _count(int(n) if n.isascii() and n.isdigit() and len(n) < 4 else n)


class ImagesObserver(WholeAnswerObserver):
    """Counts the images in an answer, and never more than were asked for."""

    def __init__(self, asked: int, limit: int) -> None:
        super().__init__(limit)
        self.asked = asked

    def measure(self, data: dict[str, Any]) -> Usage:
        made = data.get("data")
        if not isinstance(made, list) or not made or not all(map(_is_image, made)):
            raise BackendError("Image answer has no images")
        return Images(min(len(made), self.asked))


def _is_image(value: Any) -> bool:
    return isinstance(value, dict) and any(
        isinstance(value.get(key), str) and value[key] for key in ("b64_json", "url")
    )
