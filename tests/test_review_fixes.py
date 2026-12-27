"""Faults found in the 0.12.0 code review: contact times, station changes, clocks, lost sound card."""
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from cwstation.core.bus import Bus
from cwstation.core.callsigns import differences, find_callsigns, likely_other_station
from cwstation.core.qso import QsoSession
from cwstation.core.settings import Settings
from cwstation.core.wavelog import WavelogClient, base_url
from cwstation.rx import rx_module
from cwstation.rx.audio import AudioSource
from cwstation.rx.rx_module import RxModule, StreamClock
from cwstation.rx.signal_info import StationTracker
from cwstation.tx.cq import CqRepeater


# ---------------------------------------------------------------- callsigns
@pytest.mark.parametrize("call", ["OH2BH", "K1A", "9A1AA", "4X1AB", "2E0ABC", "3Z9X", "5B4AA", "S51AB", "S57DX", "E71A",
                                  "A61BK", "3DA0XY", "4U1ITU", "OH100SRAL", "DL70BUND", "EA8/9A1AA", "OH2BH/P"])
def test_callsigns_found(call):
    assert [c for _, _, c in find_callsigns(f"CQ DE {call} K")] == [call]


@pytest.mark.parametrize("text", ["RIG FT991A", "TS590SG", "LOC KP20LE", "5NN14A", "5NN 001", "599 73", "100W", "R5NN"])
def test_not_callsigns(text):
    assert find_callsigns(text) == []


def test_last_station_after_de():
    assert likely_other_station("OH1AA DE SM5XYZ K SM5XYZ DE OH1AA R") == "OH1AA"
    assert differences("OH2BH", "OH2BX") == 1 and differences("OH2BH", "OH2B") == 1 and differences("OH1AA", "SM5XYZ") > 2


# ---------------------------------------------------------------- QSO session
class Clock:
    def __init__(self, t=1_789_650_000.0):
        self.t = t

    def __call__(self):
        return self.t


class Air:
    def __init__(self, tmp_path):
        self.bus, self.clk = Bus(), Clock()
        self.st = Settings(tmp_path / "s.json")
        self.st.set("station.callsign", "OH0TEST")
        self.q = QsoSession(self.bus, self.st, clock=self.clk)

    def rx(self, text, wait=6, **kw):
        self.bus.publish("rx.text", text=text, t_start=self.clk.t, t_end=self.clk.t + wait - 1, own_tx=False,
                         **{"station": 0, **kw})
        self.clk.t += wait

    def tx(self, text, wait=6):
        self.bus.publish("tx.queued", text=text)
        self.clk.t += wait

    def f(self, name):
        return self.q.fields()[name]


@pytest.fixture
def air(tmp_path):
    return Air(tmp_path)


def test_time_on_is_our_first_call_not_the_start_of_listening(air):
    air.rx("CQ DE OH1AA K")
    air.clk.t += 5400
    air.rx("CQ DE SM5XYZ SM5XYZ K")
    began = air.clk.t
    air.tx("SM5XYZ DE OH0TEST K")
    air.rx("OH0TEST DE SM5XYZ UR RST 579 NAME ERIK")
    air.tx("SM5XYZ DE OH0TEST TU 73")
    ended = air.clk.t
    air.clk.t += 600                                   # logged ten minutes later, listening meanwhile
    air.rx("CQ DE DL1ABC K")
    t0, t1 = air.q.times()
    assert t0 == began and ended - 10 <= t1 <= ended + 1
    assert air.f("call") == "SM5XYZ" and air.f("name") == "Erik"      # the contact is not taken over


def test_time_on_when_answering_our_cq(air):
    air.tx("CQ CQ DE OH0TEST K")
    air.clk.t += 1000
    air.tx("CQ CQ DE OH0TEST K")
    air.rx("OH0TEST DE OH2BH K")
    began = air.clk.t
    air.tx("OH2BH DE OH0TEST UR RST 589")
    assert air.q.times()[0] == began and air.f("rst_sent") == "589"


def test_time_on_without_transmissions(air):
    air.rx("CQ DE OH2BH K")                            # keyed with a paddle, the program sent nothing
    air.clk.t += 7200
    assert air.q.times() == (air.clk.t, air.clk.t)
    air.q.set_field("call", "SM5XYZ")
    clicked = air.clk.t
    air.clk.t += 300
    assert air.q.times()[0] == clicked


def test_call_typed_only_when_logging(air):
    began = air.clk.t
    air.tx("UR RST 599")
    air.clk.t += 120
    air.tx("TU 73")
    air.q.set_field("call", "OH2BH", correction=True)
    assert air.q.times()[0] == began


def test_new_station_drops_the_previous_one(air):
    air.rx("CQ DE OH1AA NAME PEKKA QTH LAHTI K")
    assert air.f("name") == "Pekka"
    air.rx("CQ DE SM5XYZ K", wait=60)
    assert air.f("call") == "SM5XYZ" and air.f("name") == "" and air.f("qth") == ""
    air.q.set_field("name", "ERIK")
    air.q.set_field("call", "DL1ABC")                  # clicked
    assert air.f("name") == ""


def test_clicked_station_keeps_what_it_sent(air):
    air.rx("CQ DE OH1AA NAME PEKKA K")
    air.rx("OH1AA DE SM5XYZ NAME ERIK QTH UPPSALA")
    air.rx("SM5XYZ DE OH1AA R TNX")
    air.q.set_field("call", "SM5XYZ")
    assert air.f("name") == ""                         # somebody else was heard after it: start clean
    air.rx("OH1AA DE SM5XYZ NAME ERIK K")
    air.rx("SM5XYZ DE OH1AA NAME PEKKA QTH LAHTI")     # the other side of the same contact
    assert air.f("name") == "Erik" and air.f("qth") == ""


def test_corrected_call_keeps_the_contact(air):
    air.rx("OH0TEST DE OH2BX NAME PEKKA K")
    began = air.clk.t
    air.tx("OH2BX DE OH0TEST")
    air.clk.t += 100
    air.q.set_field("call", "OH2BH")
    assert air.f("name") == "Pekka" and air.q.times()[0] == began
    air.q.set_field("call", "SM5XYZ", correction=True)  # changed in the QSO window
    assert air.f("name") == "Pekka" and air.q.times()[0] == began


def test_single_decoding_error_does_not_change_the_call(air):
    air.rx("CQ DE OH2BH OH2BH K")
    air.rx("CQ DE OH2BX K")
    assert air.f("call") == "OH2BH"


def test_cq_after_a_contact_accepts_a_new_station(air):
    air.rx("OH0TEST DE OH2BH K")
    air.tx("OH2BH DE OH0TEST TU 73")
    air.tx("CQ CQ DE OH0TEST K")
    air.rx("OH0TEST DE SM5XYZ K")
    assert air.f("call") == "SM5XYZ"


def test_empty_call_clears(air):
    air.rx("CQ DE OH2BH NAME PEKKA K")
    air.q.set_field("call", "")
    assert air.f("call") == "" and air.f("name") == ""
    air.rx("CQ DE SM5XYZ K")
    assert air.f("call") == "SM5XYZ"


def test_sp_exchange_only_after_our_call(air):
    air.st.set("contest.enabled", True)
    air.st.set("contest.mode", "sp")
    air.rx("OH1AA 5NN 123")
    air.rx("TU SM5XYZ TEST")
    air.q.set_field("call", "SM5XYZ")
    assert air.f("exch") == ""
    air.tx("OH0TEST")
    assert air.f("exch") == ""
    air.rx("OH0TEST 5NN 124")
    assert air.f("exch") == "124"


def test_report_hint_follows_the_station(air):
    air.rx("CQ DE OH1AA K", rst="599")
    air.rx("CQ DE SM5XYZ K", station=1, rst="449")
    focus = []
    air.bus.subscribe("rx.focus", focus.append)
    air.q.set_field("call", "OH1AA")
    air.q.set_field("call", "SM5XYZ")
    assert air.f("rst_sent") in ("449", "599")
    assert not focus or focus[-1]["station"] == 1


# ---------------------------------------------------------------- receiver
def test_stream_clock_follows_drift_and_gaps():
    fs, block = 48000, 2400
    rng = np.random.default_rng(1)
    c, true = StreamClock(fs), 1000.0
    real = fs * (1 + 200e-6)                           # the card runs 200 ppm fast
    for i in range(1, 20 * 3600):                      # one hour
        now = true + i * block / real
        origin = c.update(block, now=now + rng.uniform(0, 0.03))
    assert abs(origin + i * block / fs - now) < 0.05   # without tracking 0.7 s
    now += 8 * 3600                                    # the computer slept
    origin = c.update(block, now=now)
    assert abs(origin + (i + 1) * block / fs - now) < 0.05


def test_stream_clock_backlog_and_files():
    c = StreamClock(1000)
    assert c.update(100, now=10.0) == pytest.approx(9.9)
    assert c.update(100, backlog_s=5.0, now=15.1) == pytest.approx(9.9)      # we were slow, no time was lost
    f = StreamClock(1000, live=False)                  # a file is read faster than real time
    f.update(100, now=10.0)
    assert f.update(100_000, now=10.1) == pytest.approx(9.9)


def test_worked_station_changes():
    t = StationTracker()
    assert t.assign(500, 0) == 0 and t.assign(620, 10) == 1 and t.assign(500, 60) == 0
    assert t.assign(620, 70) == 1
    assert t.assign(620, 200, hold=True) == 1          # contact going on
    assert t.assign(620, 210) == 0                     # the old one has been silent
    assert t.assign(800, 211) != 0
    t.focus(t.assign(800, 212))
    assert t.assign(800, 213) == 0 and t.assign(620, 213) != 0
    t.reset()
    assert t.assign(700, 214) == 0


def test_retune_starts_over(tmp_path):
    bus = Bus()
    rx = RxModule(bus, tmp_path, lambda: None)
    now = time.time()
    assert rx._assign(680.0, now - 5) == 0
    bus.publish("rig.state", freq_hz=7_030_000)
    bus.publish("rig.state", freq_hz=7_030_080)        # Zero
    assert rx._assign(680.0, now - 1) == 0             # heard before the retune
    assert rx._assign(600.0, time.time() + 1) == 0


class Unplugged(AudioSource):
    samplerate, name = 48000, "USB card"
    opened = 0

    def start(self):
        Unplugged.opened += 1
        self.left = 5 if Unplugged.opened != 2 else 0
        if Unplugged.opened == 2:
            raise ValueError("audio device not found")

    def read(self, timeout):
        time.sleep(0.02)
        self.left -= 1
        return np.zeros(2400, np.float32) if self.left >= 0 else None

    def stop(self):
        raise OSError("device removed")


def test_lost_sound_card_is_reported_and_reopened(monkeypatch):
    from cwstation.core.resources import model_dir

    monkeypatch.setattr(rx_module, "RETRY_S", 0.1)
    monkeypatch.setattr(rx_module, "LOST_S", 0.3)
    monkeypatch.setattr(rx_module, "refresh_devices", lambda: None)
    Unplugged.opened = 0
    bus, seen = Bus(), []
    bus.subscribe("rx.status", lambda m: seen.append((m["state"], m["msg"])))
    rx = RxModule(bus, model_dir(), Unplugged)
    rx.start()
    end = time.time() + 10
    while time.time() < end and [s for s, _ in seen].count("running") < 2:
        time.sleep(0.02)
    rx.stop()
    assert seen[:3] == [("running", ""), ("error", "audio_lost:USB card"), ("running", "")]
    assert seen[-1][0] == "stopped"


# ---------------------------------------------------------------- others
def test_wavelog_address_without_scheme(tmp_path):
    assert base_url("wavelog.example.com/") == "https://wavelog.example.com" and base_url("http://x") == "http://x"
    bus, st = Bus(), Settings(tmp_path / "s.json")
    st.set("wavelog", {"enabled": True, "url": "http://[bad", "key": "k", "station_profile_id": "1"})
    seen = []
    bus.subscribe("wavelog.status", lambda m: seen.append(m["state"]))
    w = WavelogClient(bus, st, tmp_path / "q.jsonl")
    w.start()
    w.send("<EOR>", "OH2BH")
    end = time.time() + 5
    while time.time() < end and "error" not in seen:
        time.sleep(0.02)
    assert "error" in seen and w._thread.is_alive() and w.pending() == 1
    w.stop()


def test_broken_settings_are_kept(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text('{"station": {"callsign": "OH0X"}, bad')
    s = Settings(p)
    s.save()
    assert s.broken_copy and "OH0X" in Path(s.broken_copy).read_text()
    p.write_text('{"station": "x", "keyer": {"wpm": 25}}')
    s = Settings(p)
    assert s.get("station.callsign") == "" and s.get("keyer.wpm") == 25 and s.broken_copy is None


def test_cq_off_and_on_again_runs_once(tmp_path):
    bus, st = Bus(), Settings(tmp_path / "s.json")
    cq = CqRepeater(bus, st)
    before = {t.ident for t in threading.enumerate()}
    for _ in range(3):
        cq.start()
        time.sleep(0.03)
        cq.stop("toggle")
    cq.start()
    time.sleep(0.5)
    assert sum(t.name == "cq" and t.ident not in before for t in threading.enumerate()) == 1
    cq.stop("toggle")
