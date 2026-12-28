from __future__ import annotations

import pytest

from jobspool.codec import BadLine, decode, encode


def test_line_format_is_stable():
    assert encode({"op": "done", "job": 17}) == b'da31215d {"job":17,"op":"done"}\n'


def test_round_trip():
    body = {"op": "submit", "payload": {"to": "Zoë", "n": [1, 2.5, None]}}
    assert decode(encode(body)) == body


def test_bad_lines():
    for line in (
        b'da31215d {"job":17,"op":"done"}',
        b'da31215d {"job":18,"op":"done"}\n',
        b'xxxxxxxx {"job":17,"op":"done"}\n',
        b"\n",
    ):
        with pytest.raises(BadLine):
            decode(line)
