"""Radio control through rigctld (FR-CORE-12), against a fake rigctld server."""
import os
import socket
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cwstation.core.bus import Bus  # noqa: E402
from cwstation.core.rig import RigClient, probe_connection, zero_beat_target  # noqa: E402
from cwstation.core.settings import Settings  # noqa: E402


class FakeRigctld:
    """Answers f, m, F, M like `rigctld` (plain protocol). Records the set commands."""

    def __init__(self, freq=14_025_000, mode="CW", pb=500):
        self.freq, self.mode, self.pb = freq, mode, pb
        self.sets: list[str] = []
        self.refuse_mode = False
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen()
        self.port = self.srv.getsockname()[1]
        self.clients: list[socket.socket] = []
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            self.clients.append(c)
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    def _serve(self, c):
        buf = b""
        while True:
            try:
                data = c.recv(1024)
            except OSError:
                return
            if not data:
                return
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    c.sendall(self._answer(line.decode().strip()).encode())
                except OSError:
                    return

    def _answer(self, cmd):
        if cmd == "f":
            return f"{self.freq}\n"
        if cmd == "m":
            return f"{self.mode}\n{self.pb}\n"
        if cmd.startswith("F "):
            self.sets.append(cmd)
            self.freq = int(cmd.split()[1])
            return "RPRT 0\n"
        if cmd.startswith("M "):
            self.sets.append(cmd)
            if self.refuse_mode:
                return "RPRT -11\n"
            _, mode, pb = cmd.split()
            self.mode = mode
            if int(pb) >= 0:
                self.pb = int(pb) or 500
            return "RPRT 0\n"
        return "RPRT -4\n"

    def drop_clients(self):
        for c in self.clients:
            try:
                c.shutdown(socket.SHUT_RDWR)
                c.close()
            except OSError:
                pass
        self.clients.clear()

    def close(self):
        self.srv.close()
        self.drop_clients()


def wait(pred, secs=5):
    end = time.time() + secs
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def rig(tmp_path, monkeypatch):
    import cwstation.core.rig as rigmod

    monkeypatch.setattr(rigmod, "RETRY_S", 0.2)
    srv = FakeRigctld()
    st = Settings(tmp_path / "s.json")
    st.set("rig.enabled", True)
    st.set("rig.port", srv.port)
    st.set("rig.poll_ms", 100)
    bus = Bus()
    msgs = []
    bus.subscribe("rig.*", msgs.append)
    client = RigClient(bus, st)
    client.start()
    yield srv, bus, client, msgs
    client.stop()
    srv.close()


def test_polls_frequency_and_mode(rig):
    srv, bus, client, msgs = rig
    assert wait(lambda: client.state.get("freq_hz") == 14_025_000)
    assert client.state == {"freq_hz": 14_025_000, "mode": "CW", "passband_hz": 500}
    assert any(m["type"] == "rig.status" and m["state"] == "connected" for m in msgs)
    srv.freq = 7_012_340                                   # VFO turned on the radio
    assert wait(lambda: client.state.get("freq_hz") == 7_012_340)


def test_set_frequency_and_passband(rig):
    srv, bus, client, msgs = rig
    assert wait(lambda: client.connected and client.state)
    bus.publish("rig.set", freq_hz=14_030_500)
    assert wait(lambda: client.state.get("freq_hz") == 14_030_500)
    bus.publish("rig.set", passband_hz=300)
    assert wait(lambda: client.state.get("passband_hz") == 300)
    assert srv.sets == ["F 14030500", "M CW 300"]


def test_refused_command_is_reported(rig):
    srv, bus, client, msgs = rig
    assert wait(lambda: client.connected and client.state)
    srv.refuse_mode = True
    bus.publish("rig.set", passband_hz=300)
    assert wait(lambda: any(m["type"] == "rig.error" for m in msgs))
    assert client.connected                                # a refusal does not drop the connection


def test_reconnects_after_rigctld_restart(rig):
    srv, bus, client, msgs = rig
    assert wait(lambda: client.connected)
    srv.drop_clients()
    assert wait(lambda: any(m["type"] == "rig.status" and m["state"] == "disconnected" for m in msgs))
    assert wait(lambda: client.connected and client.state.get("freq_hz"))


def test_no_rigctld(tmp_path):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()                                              # nothing listens here
    ok, msg = probe_connection("127.0.0.1", port)
    assert not ok and msg
    srv = FakeRigctld()
    try:
        ok, msg = probe_connection("127.0.0.1", srv.port)
        assert ok and msg == "14.02500 MHz CW 500 Hz"
    finally:
        srv.close()


def test_zero_beat_direction():
    # other station 80 Hz higher than our pitch: on CW it is 80 Hz above us
    assert zero_beat_target(14_025_000, "CW", 80) == 14_025_080
    assert zero_beat_target(14_025_000, "CWR", 80) == 14_024_920
    assert zero_beat_target(14_025_000, "CW", -35.4) == 14_024_965


# ---------------------------------------------------------------- GUI
@pytest.fixture
def gui(tmp_path, monkeypatch):
    import cwstation.core.rig as rigmod
    from PySide6.QtWidgets import QApplication

    from cwstation.app import Station
    from cwstation.core import i18n
    from cwstation.gui.main_window import MainWindow

    monkeypatch.setattr(rigmod, "RETRY_S", 0.2)
    app = QApplication.instance() or QApplication([])
    i18n.load("en")
    srv = FakeRigctld()
    st = Settings(tmp_path / "s.json")
    st.set("station.callsign", "OH1ME")
    st.set("log.folder", str(tmp_path / "logs"))
    st.set("rig.enabled", True)
    st.set("rig.port", srv.port)
    st.set("rig.poll_ms", 100)
    station = Station(st)
    win = MainWindow(station)
    station.rig.start()
    win.show()

    def pump(pred, secs=5):
        end = time.time() + secs
        while time.time() < end:
            app.processEvents()
            if pred():
                return True
            time.sleep(0.02)
        return False

    yield srv, station, win, pump
    station.rig.stop()
    win.close()
    srv.close()


def test_gui_follows_radio_and_tunes_it(gui):
    srv, station, win, pump = gui
    assert pump(lambda: abs(win.freq.value() - 14.025) < 1e-6)
    assert win.band_label.text() == "20m" and win.rig_mode.text() == "CW 500"
    assert station.settings.get("qso.freq_mhz") == 14.025       # ADIF and dupes use the radio's frequency
    assert not srv.sets                                           # following the radio does not tune it back
    win.freq.setValue(7.0123)                                     # operator types a frequency
    assert pump(lambda: srv.freq == 7_012_300)
    assert pump(lambda: win.band_label.text() == "40m")


def test_gui_narrow_and_zero_beat(gui):
    srv, station, win, pump = gui
    assert pump(lambda: win.narrow_btn.isEnabled())
    win.narrow_btn.click()
    assert pump(lambda: srv.pb == 300 and win.narrow_btn.isChecked())
    win.narrow_btn.click()
    assert pump(lambda: "M CW 0" in srv.sets)
    assert not win.zero_btn.isEnabled()                           # no station heard yet
    station.bus.publish("rx.signal", wpm=22, tone_hz=680.0, delta_hz=80.0, own_tone_hz=600.0, station=0)
    assert pump(lambda: win.zero_btn.isEnabled())
    win.zero_btn.click()
    assert pump(lambda: srv.freq == 14_025_080)
    # sidetone not heard: the CW pitch setting (600 Hz) is the reference
    station.bus.publish("rx.signal", wpm=22, tone_hz=550.0, delta_hz=None, own_tone_hz=None, station=0)
    assert pump(lambda: win.zero_btn.isEnabled() and station.rig.state.get("freq_hz") == 14_025_080)
    win.zero_btn.click()
    assert pump(lambda: srv.freq == 14_025_030)
