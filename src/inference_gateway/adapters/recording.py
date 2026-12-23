"""Requests that upload a recording, and the transcripts made from it.

A form is read strictly, because the gateway must see the same model and settings as the runner that
parses it again. Every byte is forwarded as sent, except for a `response_format` the runner would
answer without saying how long the recording was, which is what it is charged by.
"""

import json
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from inference_gateway.adapters.alterations import RefusedRequest
from inference_gateway.core.backend import BackendError
from inference_gateway.core.models import Seconds
from inference_gateway.core.native import TranscriptFormat

FORM = (
    "Send multipart/form-data with one file, one model, "
    "and no field twice unless its name ends in []."
)
NOT_STREAMED = "Transcripts aren't streamed here: leave out stream."
NO_GRANULARITY = "timestamp_granularities needs response_format verbose_json."

_BOUNDARY = re.compile(
    r"multipart/form-data\s*;\s*boundary=(\"?)([0-9A-Za-z'()+_,./:=?-]{1,70})\1\s*", re.IGNORECASE
)
_DISPOSITION = re.compile(
    r"form-data((?:\s*;\s*[A-Za-z*]+=(?:\"(?:[^\"\\]|\\.)*\"|[^\s;\"]+))+)\s*", re.IGNORECASE
)
_PARAMETER = re.compile(r"([A-Za-z*]+)=(\"(?:[^\"\\]|\\.)*\"|[^\s;\"]+)")
_NAME = re.compile(r"[A-Za-z0-9_]+(?:\[\])?")
_HEADER = re.compile(r"([A-Za-z0-9-]+):[ \t]*([^\r\n]*)")
MAX_PART_HEADER = 4096
MAX_PARTS = 100

# What the runner is asked for, and what the client is then told it gets.
CONVERTED: dict[TranscriptFormat, tuple[bytes, str]] = {
    "text": (b"json", "text/plain; charset=utf-8"),
    "srt": (b"verbose_json", "application/x-subrip"),
    "vtt": (b"verbose_json", "text/vtt; charset=utf-8"),
}


@dataclass(frozen=True)
class Part:
    name: str
    is_file: bool
    start: int
    end: int


def _parts(body: bytes, content_type: str) -> list[Part]:
    match = _BOUNDARY.fullmatch(content_type)
    if match is None:
        raise ValueError("No boundary")
    line = b"--" + match[2].encode("ascii")
    if not body.startswith(line + b"\r\n"):
        raise ValueError("Text before the first part")
    found: list[Part] = []
    at = len(line)
    while body[at : at + 2] == b"\r\n":
        at += 2
        stop = body.find(b"\r\n\r\n", at, at + MAX_PART_HEADER)
        end = body.find(b"\r\n" + line, stop + 4)
        if stop < 0 or end < 0 or len(found) == MAX_PARTS:
            raise ValueError("Unfinished part")
        found.append(_part(body[at:stop], stop + 4, end))
        at = end + 2 + len(line)
    # Anything else after a boundary is one inside a value, or text that only some parsers read.
    if body[at:] not in (b"--", b"--\r\n"):
        raise ValueError("Unclear end")
    return found


def _part(header: bytes, start: int, end: int) -> Part:
    named = None
    for line in header.decode("utf-8").split("\r\n"):
        match = _HEADER.fullmatch(line)
        if match is None:
            raise ValueError("Invalid part header")
        field = match[1].lower()
        if field == "content-transfer-encoding" and match[2].strip().lower() not in {
            "binary",
            "8bit",
        }:
            raise ValueError("Encoded part")
        if field != "content-disposition":
            continue
        disposition = _DISPOSITION.fullmatch(match[2])
        if named is not None or disposition is None:
            raise ValueError("Invalid disposition")
        pairs = [(k.lower(), v.strip('"')) for k, v in _PARAMETER.findall(disposition[1])]
        settings = dict(pairs)
        name = settings.get("name", "")
        if len(settings) != len(pairs) or "name*" in settings or not _NAME.fullmatch(name):
            raise ValueError("Unclear part name")
        named = Part(name, bool(settings.keys() & {"filename", "filename*"}), start, end)
    if named is None:
        raise ValueError("Unnamed part")
    return named


@dataclass(frozen=True)
class Recording:
    model: str
    body: bytes
    transcript: TranscriptFormat | None  # What to make of the runner's JSON, if anything.


def read_recording(body: bytes, content_type: str) -> Recording:
    try:
        parts = _parts(body, content_type)
        names = [p.name for p in parts if not p.name.endswith("[]")]
        fields = {
            p.name: (p, body[p.start : p.end].decode("utf-8")) for p in parts if not p.is_file
        }
        files = [p.name for p in parts if p.is_file]
        model = fields["model"][1]
        if len(names) != len(set(names)) or files.count("file") != 1:
            raise ValueError()
        if not model or model.strip() != model or {"response_format", "stream"} & set(files):
            raise ValueError()
    except (ValueError, KeyError):
        raise RefusedRequest(FORM) from None
    if "stream" in fields and fields["stream"][1].lower() not in {"false", "0", ""}:
        raise RefusedRequest(NOT_STREAMED)
    part, wanted = fields.get("response_format", (None, "json"))
    for transcript, (asked, _) in CONVERTED.items():
        if part is not None and wanted == transcript:
            if transcript != "text" and any(
                p.name.startswith("timestamp_granularities") for p in parts
            ):
                raise RefusedRequest(NO_GRANULARITY)
            return Recording(model, body[: part.start] + asked + body[part.end :], transcript)
    return Recording(model, body, None)


class TranscriptObserver:
    """Reads how long the recording was, in the runner's own count, from a whole JSON answer."""

    failed = False

    def __init__(self, transcript: TranscriptFormat | None, limit: int) -> None:
        self.transcript = transcript
        self.limit = limit
        self.buffer = bytearray()
        self.measured: Seconds | None = None

    def feed(self, chunk: bytes) -> bytes:
        if len(self.buffer) + len(chunk) > self.limit:
            raise BackendError("Native response exceeds observation limit")
        self.buffer.extend(chunk)
        return chunk

    def so_far(self) -> Seconds | None:
        """The runner reports the length with the transcript, so leaving before it costs nothing."""
        return self.measured

    def finish(self, *, require_success: bool = True, require_usage: bool = True) -> Seconds:
        usage = _object(self._data().get("usage"))
        seconds = usage.get("seconds")
        if usage.get("type") != "duration" or seconds is None or not _is_time(seconds):
            raise BackendError("Transcript lacks the recording's length")
        self.measured = Seconds(math.ceil(seconds))
        return self.measured

    def converted(self) -> bytes:
        """The answer in the format the client asked for."""
        data = self._data()
        if self.transcript == "text":
            text = data.get("text")
            if not isinstance(text, str):
                raise BackendError("Transcript lacks text")
            return text.encode()
        segments = data.get("segments")
        if not isinstance(segments, list):
            raise BackendError("Transcript lacks segments")
        return subtitles(map(_object, segments), vtt=self.transcript == "vtt").encode()

    def _data(self) -> dict[str, Any]:
        try:
            return _object(json.loads(self.buffer))
        except (ValueError, RecursionError):
            raise BackendError("Transcript is not JSON") from None


def _object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise BackendError("Invalid transcript")
    return value


def _is_time(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _clock(seconds: float, mark: str) -> str:
    whole, thousandths = divmod(round(seconds * 1000), 1000)
    return f"{whole // 3600:02}:{whole // 60 % 60:02}:{whole % 60:02}{mark}{thousandths:03}"


def subtitles(segments: Iterable[dict[str, Any]], *, vtt: bool) -> str:
    cues = []
    for number, segment in enumerate(segments, 1):
        start, end, text = segment.get("start"), segment.get("end"), segment.get("text")
        if not _is_time(start) or not _is_time(end) or not isinstance(text, str):
            raise BackendError("Invalid transcript segment")
        assert start is not None and end is not None
        mark = "." if vtt else ","
        # An arrow or a blank line in the words would start another cue.
        words = " ".join(text.split()).replace("-->", "->")
        cues.append(
            ("" if vtt else f"{number}\n")
            + f"{_clock(start, mark)} --> {_clock(end, mark)}\n{words}\n"
        )
    return ("WEBVTT\n\n" if vtt else "") + "\n".join(cues)
