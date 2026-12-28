"""Writes the two captures under repo/tests/fixtures. Not needed for grading.

    PYTHONPATH=repo/src python hidden/make_captures.py repo/tests/fixtures
"""

import sys
from pathlib import Path

from fieldlink.capture import save_capture
from fieldlink.frames import FrameType, encode_frame

OPEN, DATA, PING = FrameType.OPEN, FrameType.DATA, FrameType.PING


def msg(channel, topic, *pieces):
    out = [encode_frame(OPEN, channel, topic.encode())]
    for n, piece in enumerate(pieces, 1):
        piece = piece if isinstance(piece, bytes) else piece.encode()
        out.append(encode_frame(DATA, channel, piece, end=n == len(pieces)))
    return b"".join(out)


def site02():
    a = msg(1, "boiler/temp", b"64.5 \xc2", b"\xb0C")
    return [a[:17], a[17:] + encode_frame(PING, 0, b"17")]


def site14():
    temp1 = msg(1, "boiler/temp", "21.5 °C")
    door1 = msg(3, "door/events", b"T\xc3", b"\xbcr 4 offen")
    flow1 = msg(2, "boiler/flow", "~3.2 l/min")
    battery = msg(3, "door/battery", '{"unit": 4, ', '"mV": 2970}')
    door2 = msg(3, "door/events", "Tür 4 zu")
    temp2 = msg(1, "boiler/temp", "21.6 °C")
    flow2 = msg(2, "boiler/flow", "~3.1 ", "l/min")
    door3 = msg(3, "door/events", "Tür 2 offen")
    temp3 = msg(1, "boiler/temp", "21.4 °C")
    door4 = msg(3, "door/events", "Tür 2 ", "zu")
    flow3 = msg(2, "boiler/flow", "0.0 l/min")
    ping = encode_frame(PING, 0, b"41")
    return [
        temp1,
        door1[:31],
        door1[31:] + flow1[:12],
        flow1[12:] + ping,
        battery + door2 + temp2[:9],
        temp2[9:],
        flow2,
        door3[:40],
        door3[40:] + temp3,
        door4 + flow3[:20],
        flow3[20:],
    ]


if __name__ == "__main__":
    out = Path(sys.argv[1])
    save_capture(out / "site02.capture", site02(), note="site 02, 2026-10-19, gateway gw-1")
    save_capture(out / "site14.capture", site14(), note="site 14, 2026-11-30, gateway gw-3")
