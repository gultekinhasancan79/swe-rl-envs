from fieldlink.capture import load_capture, save_capture
from fieldlink.cli import main


def test_capture_round_trip(tmp_path):
    path = tmp_path / "x.capture"
    save_capture(path, [b"\x7e\x01", b"\x02"], note="two reads")
    assert path.read_text() == "# two reads\n7e01\n02\n"
    assert load_capture(path) == [b"\x7e\x01", b"\x02"]


def test_replay_command(capture, capsys):
    code = main(["replay", str(capture("site02")), "--topic", "boiler/*"])
    assert code == 0
    assert capsys.readouterr().out.splitlines() == [
        "read 1, 17 bytes",
        "read 2, 37 bytes",
        "  message #1 boiler/temp: 64.5 °C",
        "  reply   PONG 17",
    ]


def test_replay_reports_a_broken_capture(tmp_path, capsys):
    path = tmp_path / "x.capture"
    path.write_text("7e01\nnot hex\n")
    assert main(["replay", str(path)]) == 2
    assert "x.capture:2" in capsys.readouterr().err


def test_site14_delivers_every_message(gateway, capture):
    gateway.receive(*load_capture(capture("site14")))
    assert gateway.handled == [
        (1, "boiler/temp", "21.5 °C"),
        (3, "door/events", "Tür 4 offen"),
        (2, "boiler/flow", "~3.2 l/min"),
        (3, "door/events", "Tür 4 zu"),
        (1, "boiler/temp", "21.6 °C"),
        (2, "boiler/flow", "~3.1 l/min"),
        (3, "door/events", "Tür 2 offen"),
        (1, "boiler/temp", "21.4 °C"),
        (3, "door/events", "Tür 2 zu"),
        (2, "boiler/flow", "0.0 l/min"),
    ]
    assert gateway.replies == ["PONG 41", "REJECT #3 unknown-topic"]
