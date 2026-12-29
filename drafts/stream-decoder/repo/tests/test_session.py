import pytest

from fieldlink import Limits
from fieldlink.frames import FrameType, encode_frame

OPEN, DATA, ABORT, PING = FrameType.OPEN, FrameType.DATA, FrameType.ABORT, FrameType.PING

SMALL = Limits(max_frame=32, max_message=100, max_open=2, window=400)


def message(channel, topic, *pieces):
    """All frames of a message, one DATA frame per piece."""
    pieces = [piece.encode() if isinstance(piece, str) else piece for piece in pieces]
    frames = [encode_frame(OPEN, channel, topic.encode())]
    frames += [encode_frame(DATA, channel, piece) for piece in pieces[:-1]]
    frames.append(encode_frame(DATA, channel, pieces[-1], end=True))
    return b"".join(frames)


def test_message_reaches_its_handler(gateway):
    gateway.receive(message(1, "boiler/temp", "21.5 °C"))
    assert gateway.handled == [(1, "boiler/temp", "21.5 °C")]
    assert gateway.replies == []


def test_reads_can_end_anywhere(make_gateway):
    stream = (message(1, "boiler/temp", "~21.5", " °C}") + encode_frame(PING, 0, b"?")
              + message(2, "door/events", "Tür 4 offen"))
    for size in range(1, len(stream) + 1):
        gateway = make_gateway()
        gateway.receive(*(stream[n:n + size] for n in range(0, len(stream), size)))
        assert gateway.handled == [(1, "boiler/temp", "~21.5 °C}"),
                                   (2, "door/events", "Tür 4 offen")]
        assert gateway.replies == ["PONG ?"]


def test_character_split_between_frames_of_interleaved_messages(gateway):
    degree, euro = "°".encode(), "€".encode()
    gateway.receive(
        encode_frame(OPEN, 1, b"boiler/temp"),
        encode_frame(OPEN, 2, b"boiler/cost"),
        encode_frame(DATA, 1, b"21 " + degree[:1]),
        encode_frame(DATA, 2, b"4 " + euro[:2]),
        encode_frame(DATA, 1, degree[1:] + b"C", end=True),
        encode_frame(DATA, 2, euro[2:], end=True),
    )
    assert gateway.handled == [(1, "boiler/temp", "21 °C"), (2, "boiler/cost", "4 €")]


def test_aborted_message_is_dropped_silently(gateway):
    gateway.receive(encode_frame(OPEN, 1, b"boiler/temp") + encode_frame(DATA, 1, b"21")
                    + encode_frame(ABORT, 1) + message(1, "boiler/temp", "22"))
    assert gateway.handled == [(1, "boiler/temp", "22")]
    assert gateway.replies == []


@pytest.mark.parametrize("code, pieces", [
    ("frame-too-big", [b"x" * 33]),
    ("message-too-big", [b"x" * 30, b"x" * 30, b"x" * 30, b"x" * 11]),
    ("bad-text", [b"21 \xb0C"]),
], ids=lambda value: value if isinstance(value, str) else "")
def test_bad_message_is_rejected(make_gateway, code, pieces):
    gateway = make_gateway(limits=SMALL)
    gateway.receive(message(1, "boiler/temp", *pieces))
    assert gateway.handled == []
    assert gateway.replies == [f"REJECT #1 {code}"]


def test_message_of_exactly_the_maximum_size_is_fine(make_gateway):
    gateway = make_gateway(limits=SMALL)
    gateway.receive(message(1, "boiler/log", "ü" * 16, "ü" * 16, "ü" * 16, "ü" * 2))
    assert gateway.handled == [(1, "boiler/log", "ü" * 50)]


def test_rejection_leaves_other_channels_alone(gateway):
    gateway.receive(
        encode_frame(OPEN, 1, b"boiler/temp"),
        encode_frame(OPEN, 2, b"meter/kwh"),
        encode_frame(DATA, 1, b"21"),
        encode_frame(DATA, 2, b"1874"),
        encode_frame(DATA, 1, b".5", end=True),
        encode_frame(DATA, 2, b".2", end=True),
    )
    assert gateway.handled == [(1, "boiler/temp", "21.5")]
    assert gateway.replies == ["REJECT #2 unknown-topic"]


def test_too_many_open_messages(make_gateway):
    gateway = make_gateway(limits=SMALL)
    gateway.receive(*(encode_frame(OPEN, n, b"boiler/temp") for n in (1, 2, 3)))
    assert gateway.replies == ["REJECT #3 busy"]


@pytest.mark.parametrize("code, wire", {
    "no-message": encode_frame(DATA, 1, b"21"),
    "channel-in-use": encode_frame(OPEN, 1, b"boiler/a") + encode_frame(OPEN, 1, b"boiler/b"),
    "bad-frame": encode_frame(FrameType.CREDIT, 0, b"\0\0\0\1"),
    "damaged": encode_frame(DATA, 1, b"21")[:-2] + b"\x7e",
}.items(), ids=lambda value: value if isinstance(value, str) else "")
def test_connection_errors_close_the_session(gateway, code, wire):
    gateway.receive(message(5, "boiler/temp", "21") + wire + message(6, "boiler/temp", "22"))
    gateway.receive(encode_frame(PING))
    assert gateway.session.closed
    assert gateway.handled == [(5, "boiler/temp", "21")]
    assert gateway.replies == [f"CLOSE {code}"]


def test_credit_is_returned_when_half_the_window_is_used(make_gateway):
    gateway = make_gateway(limits=SMALL)
    for _ in range(9):
        gateway.receive(message(1, "boiler/log", "x" * 30))
    assert gateway.replies == ["CREDIT 210"]


def test_credit_waits_for_the_handler(make_gateway):
    gateway = make_gateway(limits=SMALL)
    gateway.session.hold()
    for _ in range(8):
        gateway.receive(message(1, "boiler/log", "x" * 30))
    assert (gateway.handled, gateway.replies, gateway.session.waiting) == ([], [], 8)
    gateway.session.resume()
    assert len(gateway.handled) == 8
    assert gateway.replies == ["CREDIT 210"]


def test_buffered_counts_what_is_held_for_a_device(make_gateway):
    gateway = make_gateway(limits=SMALL)
    gateway.session.hold()
    gateway.receive(message(1, "boiler/log", "x" * 30, "x" * 5))
    gateway.receive(encode_frame(OPEN, 1, b"boiler/log"), encode_frame(DATA, 1, b"x" * 20))
    assert gateway.session.buffered == 55
    gateway.session.resume()
    assert gateway.session.buffered == 20
    gateway.receive(encode_frame(ABORT, 1))
    assert gateway.session.buffered == 0


def test_sending_more_than_the_credit_closes_the_session(make_gateway):
    gateway = make_gateway(limits=SMALL)
    gateway.session.hold()
    for _ in range(14):
        gateway.receive(message(1, "boiler/log", "x" * 30))
    assert gateway.replies == ["CLOSE flow-control"]
    assert gateway.session.waiting == 13
