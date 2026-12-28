from fieldlink import Message, Router


def test_most_specific_handler_wins():
    router, calls = Router(), []
    router.register("boiler/*", lambda message: calls.append("boiler"))
    router.register("boiler/cellar/*", lambda message: calls.append("cellar"))
    router.register("boiler/cellar/temp", lambda message: calls.append("temp"))
    for topic in ("boiler/cellar/temp", "boiler/cellar/flow", "boiler/roof"):
        router.dispatch(Message(1, topic, "", 0))
    assert calls == ["temp", "cellar", "boiler"]
    assert not router.knows("boiler")


def test_failing_handler_does_not_disturb_the_caller(caplog):
    router = Router()
    router.register("door/events", lambda message: 1 / 0)
    router.dispatch(Message(1, "door/events", "open", 4))
    assert "door/events" in caplog.text
