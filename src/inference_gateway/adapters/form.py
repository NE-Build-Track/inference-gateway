"""Reads an uploaded form strictly, because the gateway must see the same model and settings as the
runner that parses it again. The form's own bytes are what is forwarded.
"""

import re
from collections.abc import Collection
from dataclasses import dataclass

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


@dataclass(frozen=True)
class Part:
    name: str
    is_file: bool
    start: int
    end: int


def parts(body: bytes, content_type: str) -> list[Part]:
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


def fields(found: list[Part], body: bytes, not_files: Collection[str]) -> dict[str, str]:
    """The text fields. Raises for a name used twice, or a setting sent as a file."""
    names = [p.name for p in found if not p.name.endswith("[]")]
    if len(names) != len(set(names)) or {p.name for p in found if p.is_file} & set(not_files):
        raise ValueError("Unclear fields")
    return {p.name: body[p.start : p.end].decode("utf-8") for p in found if not p.is_file}


def model_of(values: dict[str, str]) -> str:
    model = values.get("model", "")
    if not model or model.strip() != model:
        raise ValueError("Unclear model")
    return model


def is_streamed(values: dict[str, str]) -> bool:
    return values.get("stream", "").lower() not in {"false", "0", ""}
