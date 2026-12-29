# fieldlink

Gateway side of the link protocol spoken by our field devices: boiler
controllers, door units, meters. A device keeps one connection to its gateway,
over TCP or a serial line, and pushes short text messages through it.

```python
from fieldlink import Router, Session

router = Router()
router.register("boiler/*", store_reading)
router.register("door/events", notify_janitor)

session = Session(router, transport.write)
while data := transport.read():
    session.receive(data)
    if session.closed:
        break
```

`python -m fieldlink replay FILE --topic TOPIC ...` feeds a capture to a new
session and prints what the gateway makes of every read.

## Layout

| Path                        | What it does                                     |
| --------------------------- | ------------------------------------------------ |
| `src/fieldlink/frames.py`   | Frame types, encoding                            |
| `src/fieldlink/deframer.py` | Byte stream to frames                            |
| `src/fieldlink/messages.py` | Frames to messages                               |
| `src/fieldlink/window.py`   | Flow control                                     |
| `src/fieldlink/router.py`   | Topics and handlers                              |
| `src/fieldlink/session.py`  | Ties these together for one connection           |
| `src/fieldlink/capture.py`, `cli.py` | Captures and the `replay` command       |

## The protocol

This section is the contract with the firmware team. Firmware in the field is
updated once a year at best, so the gateway has to follow it to the letter.

### Frames

    7E | type (1) | flags (1) | channel (2) | payload (0..n) | checksum (2) | 7E

Numbers are big-endian. Between the delimiters, `7E` and `7D` are sent as `7D`
followed by the byte xor `20`. The checksum is CRC-16/CCITT, initial value
`FFFF`, over everything from the type to the end of the payload before escaping.
One delimiter is enough between two frames, and several in a row mean nothing.

| Type | Name   | Sent by | Channel | Payload                         |
| ---: | ------ | ------- | ------- | ------------------------------- |
|    1 | OPEN   | device  | 1-65535 | topic                           |
|    2 | DATA   | device  | 1-65535 | piece of the text               |
|    3 | ABORT  | device  | 1-65535 | none                            |
|    4 | PING   | device  | 0       | anything                        |
|    5 | CREDIT | gateway | 0       | number of bytes (4)             |
|    6 | REJECT | gateway | 1-65535 | code                            |
|    7 | PONG   | gateway | 0       | payload of the PING it answers  |
|    8 | CLOSE  | gateway | 0       | code                            |

The only flag is END (`01`), on DATA.

A frame takes effect when the delimiter after it arrives. What the gateway does
depends on the bytes a device sends and never on how the transport splits them
into reads: one read can hold half an escape sequence or twenty frames.

### Messages

A message is one OPEN with its topic, then one or more DATA frames. The last of
them has the END flag, and with it the message is complete. Instead of
completing a message the device can give up on it with ABORT. It is then
dropped without a reply.

A channel carries one message at a time and is free again after END or ABORT.
Messages on different channels can be interleaved frame by frame.

The text is UTF-8. A device cuts it into DATA frames wherever its buffer ends,
which can be in the middle of a character.

Every complete message is passed to the handler for its topic once, in the order
in which the messages were completed. A handler that raises is logged, and the
message counts as handled.

### Rejected messages

| Code              | The message is rejected because                             |
| ----------------- | ----------------------------------------------------------- |
| `frame-too-big`   | an OPEN or DATA frame has more than `max_frame` bytes of payload |
| `unknown-topic`   | nobody handles its topic                                    |
| `busy`            | `max_open` messages are open already                        |
| `message-too-big` | its text is longer than `max_message` bytes                 |
| `bad-text`        | its text is not valid UTF-8                                 |

- The gateway sends one REJECT, with the channel and the code, at the first frame
  that shows the problem. If a frame shows several, the first in the table counts.
- The device learns about it late and has usually sent more by then. The rest of
  the message is discarded without another reply, whatever is in it. Nothing of it
  is kept, not even until a frame is complete.
- The channel stays taken until the device has ended the message with END or
  ABORT, as it has to for any other message. After that it is free.
- A rejected message no longer counts towards `max_open`.
- Nothing else is affected: not the other channels, and not later messages on the
  same one.

### Connection errors

| Code             | The connection is closed because                                |
| ---------------- | --------------------------------------------------------------- |
| `damaged`        | a frame is incomplete or its checksum does not match            |
| `bad-frame`      | a frame has a type that devices do not send, or a PING has more than `max_frame` bytes |
| `channel-in-use` | OPEN on a channel that is not free                              |
| `no-message`     | DATA or ABORT on a channel that is free                         |
| `flow-control`   | a DATA frame has more payload than the device has credit left   |

The gateway sends CLOSE with the code and ignores everything after the frame that
caused it. Messages that were complete by then are handled as usual.

### Flow control

Credit is counted in bytes of DATA payload, before escaping. A device starts with
`window` bytes. Every byte of DATA payload it sends uses up one, no matter what
becomes of the message.

The gateway returns every one of these bytes, exactly once, when it is done with
it. For the bytes of a message that is handled, that is when the handler has
returned, and not earlier: credit is what keeps a device from filling the
gateway's memory. For the bytes of a message that is aborted or rejected, and for
those that are discarded, it is at once.

Returned bytes are collected and sent in one CREDIT frame as soon as they come to
at least half the window. The device can use them from then on.

`Session.hold()` stops the calls to handlers, for example while the database is
down. Complete messages then wait, in order, until `Session.resume()`.

`Session.buffered` is the number of payload bytes the gateway holds for a device:
those of messages that wait for a handler, of open messages, and of the frame that
is just coming in. A gateway serves thousands of devices from little memory, and its
watchdog goes by this number.

## Tests

```
PYTHONPATH=src python -m pytest
```
