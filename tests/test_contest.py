"""Contest mode (FR-CORE-11), macro editing and the keyer page link."""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cwstation.core import adif, macros  # noqa: E402
from cwstation.core.bus import Bus  # noqa: E402
from cwstation.core.contest import ContestSession, cut, parse_exchange, uncut  # noqa: E402
from cwstation.core.qso import QsoSession  # noqa: E402
from cwstation.core.settings import Settings  # noqa: E402


# ---------------------------------------------------------------- pure helpers
def test_cut_numbers():
    assert cut("009") == "TTN" and cut("190") == "1NT"
    assert uncut("TTN") == "009" and uncut("1T5") == "105" and uncut("5NN") == "599" and uncut("KP20") == "KP20"


@pytest.mark.parametrize("text,rcvd,expected", [
    ("OH1ABC OH1ABC TU 5NN 012", "RST NR", {"rst": "599", "nr": "12", "exch": "12"}),
    ("CQ TEST OH9X OH9X OH1ME 5NN TT7", "RST NR", {"rst": "599", "nr": "7", "exch": "7"}),
    ("OH9X 599 145 145", "RST NR", {"rst": "599", "nr": "145", "exch": "145"}),   # 145 looks like a report
    ("5NN 123 5NN 123", "RST NR", {"rst": "599", "nr": "123", "exch": "123"}),
    ("DL1ABC 5NN 14", "RST ZONE", {"rst": "599", "exch": "14"}),
    ("R 5NN 001 KP20", "RST NR LOC", {"rst": "599", "nr": "1", "exch": "1 KP20"}),
    ("OH1ABC OH1ABC", "RST NR", {}),
    ("OH1ME 579 NR 23 K", "RST NR", {"rst": "579", "nr": "23", "exch": "23"}),
])
def test_parse_exchange(text, rcvd, expected):
    assert parse_exchange(text, rcvd, ("OH1ME", "OH1ABC")) == expected


def test_expand_known_keeps_unknown_variables():
    assert macros.expand_known("{CALL} DE {MYCALL} K", {"MYCALL": "OH1ME", "CALL": ""}) == "{CALL} DE OH1ME K"
    assert macros.macro_keys(["F10", "F2", "F1"]) == ["F1", "F2", "F10"]


def test_adif_contest_fields():
    rec = adif.qso_to_adif({"call": "OH1ABC", "qso_date": "20261128", "time_on": "120000", "freq_mhz": 14.03,
                            "contest_id": "CQ-WW-CW", "stx": 5, "srx": "12", "srx_string": "12"})
    assert "<CONTEST_ID:8>CQ-WW-CW" in rec and "<STX:1>5" in rec and "<SRX:2>12" in rec


# ---------------------------------------------------------------- session with a fake keyer
class FakeKeyer:
    connected = True

    def __init__(self):
        self.sent = []
        self.initial_set = {}

    def send(self, cmd):
        if cmd.get("cmd") == "send":
            self.sent.append(cmd["text"].strip())
        return True

    def stop_now(self):
        return True

    def shutdown(self):
        pass


@pytest.fixture
def station(tmp_path, monkeypatch):
    from cwstation.app import Station

    monkeypatch.setenv("HOME", str(tmp_path))
    st = Settings(tmp_path / "s.json")
    st.set("station.callsign", "OH1ME")
    st.set("log.folder", str(tmp_path / "logs"))
    st.set("qso.freq_mhz", 14.03)
    st.set("contest.enabled", True)
    st.set("contest.name", "TEST-CW")
    s = Station(st)
    s.keyer = s.tx.client = FakeKeyer()
    return s


def rx(station, text):
    t = time.time()
    station.bus.publish("rx.text", text=text, t_start=t, t_end=t + 1, own_tx=False, station=0)


def test_run_enter_sequence(station):
    c, k = station.contest, station.keyer
    assert c.log_path().name.startswith("contest-TEST-CW-") and c.next_serial() == 1
    assert station.contest_enter() == "cq" and k.sent[-1] == "CQ TEST OH1ME OH1ME"
    rx(station, "OH1ABC OH1ABC")
    assert station.contest_enter() == "exch" and k.sent[-1] == "OH1ABC 5NN TT1"
    assert station.contest_enter() == "agn"                     # nothing received yet
    rx(station, "TU 5NN 23")
    assert station.qso.fields()["exch"] == "23"
    assert station.contest_enter() == "tu_log" and k.sent[-1] == "TU OH1ME"
    rec = adif.read_records(c.log_path())[0]
    assert rec["call"] == "OH1ABC" and rec["contest_id"] == "TEST-CW" and rec["stx"] == "1"
    assert rec["srx"] == "23" and rec["rst_sent"] == "599" and rec["stx_string"] == "001"
    assert station.qso.fields()["call"] == "" and c.next_serial() == 2 and c.nr_text() == "TT2"
    assert c.next_action() == "cq"
    # normal log untouched
    assert not station.normal_adif_path().exists()


def test_sp_sequence_and_dupe(station):
    c, k = station.contest, station.keyer
    c.set_mode("sp")
    assert station.contest_enter() == "no_call" and not k.sent
    rx(station, "CQ TEST OH9X OH9X")
    assert station.contest_enter() == "mycall" and k.sent[-1] == "OH1ME"
    rx(station, "OH1ME 5NN 456")
    assert station.contest_enter() == "sp_log" and k.sent[-1] == "TU 5NN TT1"
    assert c.is_dupe("OH9X") and c.is_dupe("OH9X/P") and not c.is_dupe("OH9X", "40m")
    # the same station again: first Enter only warns, second calls anyway
    station.qso.set_field("call", "OH9X")
    n = len(k.sent)
    assert station.contest_enter() == "dupe" and len(k.sent) == n
    assert station.contest_enter() == "mycall"


def test_hand_pressed_macro_moves_sequence(station):
    station.qso.set_field("call", "OH1ABC")
    assert station.contest.next_action() == "exch"
    station.send_macro("F2")
    assert station.contest.next_action() == "agn"
    station.qso.set_field("call", "OH1ABD")          # corrected call: send the exchange again
    assert station.contest.next_action() == "exch"


def test_exchange_template_and_variables(station):
    station.settings.set("contest.exchange", "5NN {NR} {MYLOC}")
    station.settings.set("contest.cut_numbers", False)
    station.settings.set("station.locator", "kp20le")
    assert station.tx.prepare("{CALL} {EXCH}")["error"] == "no_call"
    station.qso.set_field("call", "OH1ABC")
    assert station.tx.prepare("{CALL} {EXCH}")["text"] == "OH1ABC 5NN 001 KP20LE"


def test_contest_off_uses_normal_macros_and_log(station):
    station.contest.set_enabled(False)
    assert macros.active_macros(station.settings)["F1"]["text"].startswith("CQ CQ CQ")
    station.qso.set_field("call", "OH1ABC")
    station.log_qso()
    assert station.normal_adif_path().exists() and not station.contest.log_path().exists()
    assert "contest_id" not in adif.read_records(station.normal_adif_path())[0]


def test_rate_counts_last_hour(tmp_path):
    st = Settings(tmp_path / "s.json")
    st.set("log.folder", str(tmp_path))
    st.set("contest.enabled", True)
    now = 1_795_000_000.0
    bus = Bus()
    c = ContestSession(bus, st, QsoSession(bus, st), clock=lambda: now)
    for ago in (100, 1000, 4000):
        t = time.gmtime(now - ago)
        adif.append_qso(c.log_path(), {"call": f"OH{ago}A", "qso_date": time.strftime("%Y%m%d", t),
                                       "time_on": time.strftime("%H%M%S", t), "freq_mhz": 7.01})
    assert c.next_serial() == 4 and c.rate() == 2


# ---------------------------------------------------------------- GUI
@pytest.fixture
def gui(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from cwstation.app import Station
    from cwstation.core import i18n
    from cwstation.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    i18n.load("en")
    monkeypatch.setenv("HOME", str(tmp_path))
    st = Settings(tmp_path / "s.json")
    st.set("station.callsign", "OH1ME")
    st.set("log.folder", str(tmp_path / "logs"))
    st.set("keyer.url", "ws://cwkeyer.local:81/")
    station = Station(st)
    station.keyer = station.tx.client = FakeKeyer()
    win = MainWindow(station)
    win.show()
    app.processEvents()
    yield app, station, win
    win.close()


def test_right_click_macro_copies_to_input(gui):
    app, station, win = gui
    station.qso.set_field("call", "OH1ABC")
    btn = win.macro_buttons["F4"]
    btn.customContextMenuRequested.emit(btn.rect().center())
    assert win.input.text() == "OH1ABC DE OH1ME OH1ME K"
    assert win.input.cursorPosition() == len("OH1ABC")          # ready for "GM" before DE
    assert not station.keyer.sent                                # nothing sent yet
    win._edit_macro("F2")                                        # inserted at the cursor, typed text kept
    assert win.input.text().startswith("OH1ABC OH1ME DE OH1ME")


def test_right_click_keeps_unknown_call_variable(gui):
    app, station, win = gui
    win._edit_macro("F4")
    assert win.input.text() == "{CALL} DE OH1ME OH1ME K"


def test_keyer_chip_opens_web_page(gui, monkeypatch):
    from PySide6.QtGui import QDesktopServices

    app, station, win = gui
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    station.bus.publish("keyer.status", state="connected", url="ws://192.168.1.50:81/", host="192.168.1.50",
                        fw="cwkeyer-esp8266-human", version="0.2.0", simulated=False)
    app.processEvents()
    assert "http://192.168.1.50/" in win.keyer_label.toolTip()
    win.keyer_label.clicked.emit()
    assert opened == ["http://192.168.1.50/"]


def test_contest_toggle_shows_contest_row(gui):
    app, station, win = gui
    assert not win.contest_mode_btn.isVisible() and not win.qso_fields["exch"].isVisible()
    station.settings.set("contest.name", "TEST-CW")
    win.contest_action.setChecked(True)
    app.processEvents()
    assert station.contest.enabled() and win.contest_mode_btn.text() == "RUN"
    assert win.qso_fields["exch"].isVisible() and not win.qso_fields["name"].isVisible()
    assert win.macro_buttons["F8"].isVisible() and "CQ TEST" in win.macro_buttons["F1"].toolTip()
    assert win.macro_buttons["F6"].text() == "F6  S&&P Exch"
    assert win.input.placeholderText().startswith("Enter = CQ")
    win._send_input()                                            # Enter on an empty line
    assert station.keyer.sent[-1] == "CQ TEST OH1ME OH1ME"
    win._toggle_contest_mode()
    app.processEvents()
    assert win.contest_mode_btn.text() == "S&&P"          # && = a literal & on a button
    win.contest_action.setChecked(False)
    app.processEvents()
    assert not win.macro_buttons["F8"].isVisible() and win.qso_fields["name"].isVisible()
