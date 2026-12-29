from fieldlink.deframer import Deframer
from fieldlink.frames import Frame, FrameType, encode_frame, escape


def test_encoded_frame_matches_the_documented_layout():
    # Taken from the firmware team's test vectors.
    assert encode_frame(FrameType.OPEN, 3, b"door").hex() == "7e01000003646f6f72f9877e"


def test_delimiter_and_escape_are_escaped():
    assert escape(b"a\x7eb\x7dc") == b"a\x7d\x5eb\x7d\x5dc"


def test_a_frame_can_be_split_anywhere():
    frame = Frame(FrameType.DATA, 9, b"~}~ 21 \xc2\xb0C }", end=True)
    wire = encode_frame(FrameType.DATA, 9, frame.payload, end=True)
    for cut in range(len(wire) + 1):
        deframer = Deframer(64)
        frames = [*deframer.feed(wire[:cut]), *deframer.feed(wire[cut:])]
        assert frames == [frame]


def test_frames_can_share_a_delimiter():
    wire = encode_frame(FrameType.PING, 0, b"1")[:-1] + encode_frame(FrameType.PING, 0, b"2")
    assert [frame.payload for frame in Deframer(64).feed(wire)] == [b"1", b"2"]


def test_damaged_frame_is_reported_in_its_place():
    good = encode_frame(FrameType.PING, 0, b"ok")
    data = encode_frame(FrameType.DATA, 2, b"21.5")
    flipped = data[:4] + b"\x55" + data[5:]
    short = data[:-3] + data[-1:]
    dangling_escape = data[:-1] + b"\x7d\x7e"
    for bad in (flipped, short, dangling_escape, b"\x7e\x01\x7e"):
        types = [frame.type for frame in Deframer(64).feed(good + bad + good)]
        assert types == [FrameType.PING, FrameType.DAMAGED, FrameType.PING]


def test_long_payload_is_cut_but_counted():
    wire = encode_frame(FrameType.DATA, 2, b"x" * 100, end=True)
    (frame,) = Deframer(64).feed(wire)
    assert (len(frame.payload), frame.size, frame.end) == (64, 100, True)
