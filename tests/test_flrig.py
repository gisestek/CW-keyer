"""Radio control through Flrig (FR-CORE-12), against a fake Flrig XML-RPC server."""
import threading
from xmlrpc.server import SimpleXMLRPCRequestHandler, SimpleXMLRPCServer

import pytest

from test_rig import FakeRigctld, wait

from cwstation.core.bus import Bus
from cwstation.core.rig import FlrigConnection, RigClient, _hz, probe_connection, zero_beat_target
from cwstation.core.settings import Settings


class Handler(SimpleXMLRPCRequestHandler):
    protocol_version = "HTTP/1.1"          # keeps the connection open between calls
    rpc_paths = ()


class FakeFlrig:
    """The methods CW Station uses, with the argument and answer types of Flrig's manual."""

    def __init__(self, port=0):
        self.freq, self.mode, self.bw = 14_025_000, "CW", ["500", ""]
        self.bws = [["Bandwidth", "50", "250", "350", "500", "2400"]]
        self.sets = []
        self.srv = SimpleXMLRPCServer(("127.0.0.1", port), Handler, logRequests=False)
        self.port = self.srv.server_address[1]
        for name, fn in {"rig.get_xcvr": lambda: "FT-TEST", "rig.get_vfo": self.get_vfo,
                         "rig.get_mode": lambda: self.mode, "rig.get_bw": lambda: self.bw,
                         "rig.get_bws": lambda: self.bws, "rig.set_vfo": self.set_vfo,
                         "rig.set_mode": self.set_mode, "rig.set_bandwidth": self.set_bandwidth}.items():
            self.srv.register_function(fn, name)
        self.broken = False
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def get_vfo(self):
        if self.broken:
            raise RuntimeError("no radio")
        return str(self.freq)

    def set_vfo(self, hz):
        assert type(hz) is float
        self.sets.append(("vfo", hz))
        self.freq = int(hz)
        return hz

    def set_mode(self, mode):
        self.sets.append(("mode", mode))
        self.mode = mode
        return 1

    def set_bandwidth(self, hz):
        assert type(hz) is int
        self.sets.append(("bw", hz))
        self.bw = [min(self.bws[0][1:], key=lambda w: abs(int(w) - hz)), ""]
        return 1

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def flrig():
    srv = FakeFlrig()
    yield srv
    srv.close()


@pytest.fixture
def client(flrig, tmp_path, monkeypatch):
    import cwstation.core.rig as rigmod

    monkeypatch.setattr(rigmod, "RETRY_S", 0.2)
    st = Settings(tmp_path / "s.json")
    for k, v in {"enabled": True, "type": "flrig", "port": flrig.port, "poll_ms": 100}.items():
        st.set(f"rig.{k}", v)
    bus = Bus()
    msgs = []
    bus.subscribe("rig.*", msgs.append)
    c = RigClient(bus, st)
    c.start()
    assert wait(lambda: c.connected and c.state)
    yield c, bus, msgs
    c.stop()


def test_follows_and_tunes(flrig, client):
    c, bus, _ = client
    assert c.state == {"freq_hz": 14_025_000, "mode": "CW", "passband_hz": 500}
    flrig.freq = 7_012_340
    assert wait(lambda: c.state.get("freq_hz") == 7_012_340)
    bus.publish("rig.set", freq_hz=7_030_000)
    assert wait(lambda: c.state.get("freq_hz") == 7_030_000)
    assert flrig.sets == [("vfo", 7_030_000.0)]


def test_narrow_and_back(flrig, client):
    c, bus, _ = client
    flrig.bw = ["2400", ""]
    assert wait(lambda: c.state.get("passband_hz") == 2400)
    bus.publish("rig.set", passband_hz=300)          # 350 is as near as 250, but not narrow enough
    assert wait(lambda: c.state.get("passband_hz") == 250)
    bus.publish("rig.set", passband_hz=300)          # again: the earlier width is still remembered
    bus.publish("rig.set", passband_hz=0)
    assert wait(lambda: c.state.get("passband_hz") == 2400)
    assert not [s for s in flrig.sets if s[0] == "mode"]


def test_already_narrow_goes_to_500(flrig):
    flrig.bw = ["250", ""]
    c = FlrigConnection("127.0.0.1", flrig.port)
    c.set_mode("CW", 0)
    assert flrig.bw[0] == "500"
    c.set_mode("CW-R")
    assert flrig.mode == "CW-R" and flrig.bw[0] == "500"
    c.close()


def test_two_filter_controls_are_left_alone(flrig, client):
    c, bus, msgs = client
    flrig.bw = ["2800", "200"]
    bus.publish("rig.set", passband_hz=300)
    assert wait(lambda: any(m["type"] == "rig.error" for m in msgs))
    assert c.connected and not flrig.sets and c.state["passband_hz"] in (0, 500)


def test_radio_error_and_restart(flrig, client):
    c, _, msgs = client
    flrig.broken = True
    assert wait(lambda: any(m["type"] == "rig.status" and m["state"] == "disconnected" for m in msgs))
    flrig.broken = False
    assert wait(lambda: c.connected and c.state)


def test_rigctld_radio_off_recovers(tmp_path, monkeypatch):
    """An "RPRT -n" answer to the frequency query ended the radio thread for good."""
    import cwstation.core.rig as rigmod

    monkeypatch.setattr(rigmod, "RETRY_S", 0.2)
    srv = FakeRigctld()
    answer, off = srv._answer, [True]
    srv._answer = lambda cmd: "RPRT -5\n" if off[0] else answer(cmd)
    st = Settings(tmp_path / "s.json")
    st.set("rig.port", srv.port)
    bus, msgs = Bus(), []
    bus.subscribe("rig.status", msgs.append)
    c = RigClient(bus, st)
    c.start()
    try:
        assert wait(lambda: any(m["state"] == "disconnected" for m in msgs))
        off[0] = False
        assert wait(lambda: c.state.get("freq_hz") == 14_025_000)
    finally:
        c.stop()
        srv.close()


def test_probe(flrig):
    assert probe_connection("127.0.0.1", flrig.port, "flrig") == (True, "14.02500 MHz CW 500 Hz")
    flrig.broken = True
    assert not probe_connection("127.0.0.1", flrig.port, "flrig")[0]
    other = FakeRigctld()                            # not Flrig, does not speak HTTP
    try:
        ok, msg = probe_connection("127.0.0.1", other.port, "flrig")
        assert not ok and msg
    finally:
        other.close()


@pytest.mark.parametrize("text, hz", [("500", 500), ("2.4k", 2400), ("500 Hz", 500), ("NONE", 0), ("FILT-1", 0), ("", 0)])
def test_width_labels(text, hz):
    assert _hz(text) == hz


@pytest.mark.parametrize("mode, sign", [("CW", 1), ("CW-U", 1), ("CW-USB", 1), ("CW-N", 1),
                                        ("CWR", -1), ("CW-R", -1), ("CW-L", -1), ("CW-LSB", -1)])
def test_zero_beat_mode_names(mode, sign):
    assert zero_beat_target(14_025_000, mode, 80) == 14_025_000 + sign * 80


def test_settings_dialog(flrig, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from cwstation.core import i18n
    from cwstation.gui.settings_dialog import SettingsDialog

    app = QApplication.instance() or QApplication([])
    i18n.load("en")
    st = Settings(tmp_path / "s.json")
    dlg = SettingsDialog(st, None, tab="rig")
    assert dlg.rig_type.currentData() == "rigctld" and dlg.rig_port.value() == 4532
    dlg.rig_type.setCurrentIndex(1)
    assert dlg.rig_port.value() == 12345 and "Flrig" in dlg.rig_note.text()
    dlg.rig_port.setValue(flrig.port)
    dlg._test_rig()
    assert "14.02500 MHz CW" in dlg.rig_result.text()
    dlg.rig_type.setCurrentIndex(0)
    assert dlg.rig_port.value() == flrig.port        # own port kept
    dlg.rig_type.setCurrentIndex(1)
    dlg.apply()
    assert st.get("rig.type") == "flrig" and st.get("rig.port") == flrig.port
    assert app
