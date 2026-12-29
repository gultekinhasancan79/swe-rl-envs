"""The line format shared by the journal and the snapshot.

A line is the CRC-32 of the body as eight hex digits, a space, the body as
compact JSON, and a newline::

    da31215d {"job":17,"op":"done"}
"""

from __future__ import annotations

import json
import zlib
from typing import Any


class BadLine(ValueError):
    """The bytes are not a complete, undamaged line."""


def encode(body: dict[str, Any]) -> bytes:
    text = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return b"%08x %s\n" % (zlib.crc32(text), text)


def decode(line: bytes) -> dict[str, Any]:
    if not line.endswith(b"\n"):
        raise BadLine("line is not terminated")
    checksum, separator, text = line[:-1].partition(b" ")
    if not separator or len(checksum) != 8:
        raise BadLine("line has no checksum")
    try:
        expected = int(checksum, 16)
    except ValueError:
        raise BadLine("checksum is not a number") from None
    if zlib.crc32(text) != expected:
        raise BadLine("checksum does not match")
    body = json.loads(text)
    if not isinstance(body, dict):
        raise BadLine("body is not an object")
    return body
