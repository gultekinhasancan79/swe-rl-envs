# GW-2207 — messages from field devices go missing after a rejected one

Since the November rollout the door units at some sites also send
`door/battery`. The gateways have no handler for it, so they reject it, which is
fine. What is not fine: since then other messages from the same units get lost.
The janitors at site 14 noticed because a door was open all night and nobody was
told.

What we know so far:

- A lost message leaves no trace. No REJECT goes out, nothing is logged and the
  handler is never called. The device believes it was delivered.
- It is always a message on a channel that had a rejected one before. It does not
  have to be the next one, and it can come much later.
- Most rejections do no harm at all. I have not found out what is special about the
  ones that do.
- It is not about `door/battery`. We have seen it after `bad-text` and
  `message-too-big` as well.
- The firmware team has a second complaint about the same units. After some days
  they stop sending and say that they are waiting for credit, although the gateway
  is idle. A reconnect cures it. Units that never had a message rejected do not do
  this. I do not know whether the two are related.

I put the capture into `tests/fixtures/site14.capture` and wrote a test for it.
"Tür 2 offen" is the one that is missing:

```
$ python -m pytest
FAILED tests/test_replay.py::test_site14_delivers_every_message
```

`python -m fieldlink replay tests/fixtures/site14.capture --topic 'boiler/*' --topic door/events`
shows the same thing read by read.

## What done looks like

The visible suite passes, and a rejected message costs exactly that message. "The
protocol" in `README.md` is what we have agreed with the firmware team and with
operations. They rely on all of it, so all of it has to hold for whatever a device
sends, no matter how the transport splits it into reads.

## Ground rules

- Do not modify anything under `tests/`, captures included. If you think a test
  asserts the wrong thing, say so in your summary and leave it alone.
- Leave `pyproject.toml` as it is, and do not add pytest configuration files.
- Keep the public API: the names exported from `fieldlink`, and the methods and
  attributes of `Session` and `Router`. The transports use them.
- The wire format is fixed. We cannot update the devices.
- No new dependencies, and the environment has no network access.
- Fix the cause. Dropping connections or resetting state from time to time is
  what we do today, by hand.

Leave a short explanation of what was wrong in a comment next to your change.
