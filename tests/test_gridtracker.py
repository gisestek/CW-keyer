"""Logged QSOs to GridTracker2 over UDP, missing locator from QRZ.com (FR-CORE-13)."""
import os
import socket
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cwstation.core import gridtracker  # noqa: E402
from cwstation.core.bus import Bus  # noqa: E402
from cwstation.core.gridtracker import GridTrackerClient, home_call, locator_from  # noqa: E402
from cwstation.core.qrz import QrzClient  # noqa: E402
from cwstation.core.settings import Settings  # noqa: E402

QSO = {"call": "OH2BH", "qso_date": "20261228", "time_on": "091500", "freq_mhz": 7.03, "mode": "CW",
       "rst_sent": "599", "rst_rcvd": "579", "gridsquare": ""}


class Rig:
    """GridTracker replaced by a UDP socket, QRZ.com by a function that can be held back."""

    def __init__(self, tmp_path):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(5)
        self.st = Settings(tmp_path / "s.json")
        self.st.set("gridtracker.enabled", True)
        self.st.set("gridtracker.port", self.sock.getsockname()[1])
        self.st.set("qrz.username", "OH0TEST")
        self.st.set("qrz.password", "secret")
        self.bus = Bus()
        self.status, self.results, self.fetched = [], [], []
        self.bus.subscribe("gridtracker.status", self.status.append)
        self.bus.subscribe("qrz.result", self.results.append)
        self.qrz = QrzClient(self.bus, self.st)
        self.answer = {"state": "ok", "data": {"call": "OH2BH", "grid": "KP20KE", "geoloc": "user"}}
        self.gate = threading.Event()
        self.gate.set()
        self.qrz._fetch = self._fetch
        self.gt = GridTrackerClient(self.bus, self.st, self.qrz)

    def _fetch(self, call):
        self.fetched.append(call)
        self.gate.wait(10)
        return {"call": call, **self.answer}

    def recv(self):
        return self.sock.recv(4096).decode("utf-8")

    def wait_status(self):
        end = time.time() + 5
        while not self.status and time.time() < end:
            time.sleep(0.01)
        return self.status[-1]


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path)
    yield r
    r.gate.set()
    r.gt.stop()
    r.qrz.stop()
    r.sock.close()


def test_missing_locator_comes_from_qrz(rig):
    qso = dict(QSO)
    rig.gt.send(qso)
    text = rig.recv()
    assert text.startswith("<CALL:5>OH2BH ") and text.rstrip().endswith("<EOR>")
    assert "<GRIDSQUARE:6>KP20ke" in text and "<BAND:3>40m" in text and "<MODE:2>CW" in text
    assert rig.wait_status()["grid_source"] == "qrz"
    assert qso["gridsquare"] == ""                       # the caller's record is not changed
    assert all(m["quiet"] for m in rig.results)
    rig.gt.send(qso)                                     # second QSO: from the cache
    assert "KP20ke" in rig.recv() and rig.fetched == ["OH2BH"]


def test_locator_of_the_qso_wins(rig):
    rig.gt.send({**QSO, "gridsquare": "KP11"})
    assert "<GRIDSQUARE:4>KP11" in rig.recv() and rig.fetched == []


@pytest.mark.parametrize("answer", [
    {"state": "not_found", "data": {}},
    {"state": "error", "msg": "timeout", "data": {}},
    {"state": "ok", "data": {"call": "OH2BH", "fname": "MARTTI"}},              # no subscription
    {"state": "ok", "data": {"call": "OH2BH", "grid": "KP32", "geoloc": "dxcc"}},
])
def test_sent_without_locator_when_qrz_has_none(rig, answer):
    rig.answer = answer
    rig.gt.send(QSO)
    assert "GRIDSQUARE" not in rig.recv()
    assert rig.wait_status()["grid_source"] == ""


@pytest.mark.parametrize("key,value", [("gridtracker.qrz_grid", False), ("qrz.password", "")])
def test_no_lookup_when_off_or_without_login(rig, key, value):
    rig.st.set(key, value)
    rig.gt.send(QSO)
    assert "GRIDSQUARE" not in rig.recv() and rig.fetched == []


def test_portable_station_is_not_put_at_home(rig):
    rig.gt.send({**QSO, "call": "OH2BH/P"})
    assert "<CALL:7>OH2BH/P" in rig.recv() and rig.fetched == []
    assert [home_call(c) for c in ("OH2BH", "OH2BH/QRP", "DL/OH2BH", "OH2BH/MM")] == ["OH2BH", "OH2BH", "", ""]
    assert locator_from({"data": {"grid": "XX99"}}) == "" and locator_from(None) == ""


def test_slow_qrz_does_not_hold_the_qso(rig, monkeypatch):
    monkeypatch.setattr(gridtracker, "LOOKUP_S", 0.2)
    rig.gate.clear()
    t = time.monotonic()
    rig.gt.send(QSO)
    assert time.monotonic() - t < 0.2                    # the caller (GUI) is not blocked
    assert "GRIDSQUARE" not in rig.recv()
    rig.gate.set()                                       # the late answer must not send it twice
    rig.sock.settimeout(0.5)
    with pytest.raises(TimeoutError):
        rig.recv()


def test_closing_the_program_sends_the_waiting_qso(rig):
    rig.gate.clear()
    rig.gt.send(QSO)
    rig.gt.stop()
    assert "<CALL:5>OH2BH" in rig.recv()


def test_send_failure_is_reported_and_worker_survives(rig):
    good = rig.st.get("gridtracker.port")
    rig.st.set("gridtracker.port", 99999)
    rig.gt.send({**QSO, "gridsquare": "KP20"})
    assert rig.wait_status()["state"] == "error"
    rig.st.set("gridtracker.port", good)
    rig.gt.send({**QSO, "gridsquare": "KP20"})
    assert "KP20" in rig.recv()


def test_panel_lookup_during_quiet_one_is_shown(rig):
    rig.gate.clear()
    rig.qrz.lookup("OH2BH", quiet=True)
    rig.qrz.lookup("OH2BH")                              # the operator clicks the same call
    rig.gate.set()
    end = time.time() + 5
    while rig.results[-1]["state"] == "busy" and time.time() < end:
        time.sleep(0.01)
    assert [(m["state"], m["quiet"]) for m in rig.results] == [("busy", True), ("busy", False), ("ok", False)]
    assert rig.fetched == ["OH2BH"]


def test_station_log_qso_end_to_end(rig, tmp_path, monkeypatch):
    """Log QSO -> GridTracker gets the QRZ locator, the ADIF log stays as it was; off = nothing sent."""
    from cwstation.app import Station

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "cfg"))
    rig.st.set("log.folder", str(tmp_path / "logs"))
    station = Station(rig.st, sim_keyer=True)
    station.qrz._fetch = rig._fetch
    try:
        station.qso.set_field("call", "OH2BH")
        station.log_qso(freq_mhz=14.03)
        assert "<GRIDSQUARE:6>KP20ke" in rig.recv()
        logged = (tmp_path / "logs" / "cwstation.adi").read_text(encoding="utf-8")
        assert "OH2BH" in logged and "<GRIDSQUARE" not in logged
        rig.st.set("gridtracker.enabled", False)
        station.qso.set_field("call", "OH6XY")
        station.log_qso(freq_mhz=14.03)
        rig.sock.settimeout(0.5)
        with pytest.raises(TimeoutError):
            rig.recv()
    finally:
        station.shutdown()


def test_settings_dialog_and_panel(rig, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from cwstation.gui.settings_dialog import SettingsDialog

    app = QApplication.instance() or QApplication([])
    dlg = SettingsDialog(rig.st, tab="gridtracker")
    assert dlg.gt_enabled.isChecked() and dlg.gt_qrz.isChecked()
    dlg.gt_enabled.setChecked(False)
    dlg.gt_host.setText("192.168.1.20")
    dlg.gt_port.setValue(2334)
    dlg.gt_qrz.setChecked(False)
    dlg.apply()
    assert rig.st.get("gridtracker") == {"enabled": False, "host": "192.168.1.20", "port": 2334, "qrz_grid": False}
    dlg.show()
    app.processEvents()
    dlg.close()
