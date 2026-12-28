"""Logged QSOs to GridTracker2 as ADIF over UDP (FR-CORE-13).

GridTracker2: Settings -> General -> "Receive ADIF UDP Broadcasts For Logging", port 2333.
One datagram holds one ADIF record.

CW contacts seldom include a locator, and without one GridTracker cannot place the station on the
map. A missing locator is therefore looked up on QRZ.com first. It goes only into the GridTracker
message: the ADIF log and Wavelog keep what was received or typed. If no locator is found in
LOOKUP_S, the QSO is sent without it.

UDP gives no receipt, so "sent" does not prove that GridTracker was running.
"""
from __future__ import annotations

import logging
import queue
import socket
import threading
import time

from . import adif
from .bus import Bus
from .geo import grid_to_latlon

log = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 2333
LOOKUP_S = 25                                      # a slow QRZ answer must not hold the QSO longer
ROUGH_SOURCES = {"state", "dxcc", "none"}          # QRZ "geoloc": the middle of a state or country


def home_call(call: str) -> str:
    """The call to look up, or "" when its QRZ locator would be wrong: OH2BH/P and DL/OH2BH are
    not at the home address. /QRP says nothing about the place."""
    call = (call or "").strip().upper()
    if call.endswith("/QRP"):
        call = call[:-4]
    return "" if "/" in call else call


def locator_from(result: dict | None) -> str:
    """A usable locator from a qrz.result message, or ""."""
    data = (result or {}).get("data") or {}
    grid = (data.get("grid") or "").strip()[:6]
    if grid_to_latlon(grid) is None or (data.get("geoloc") or "").lower() in ROUGH_SOURCES:
        return ""
    return grid[:4].upper() + grid[4:].lower()


class GridTrackerClient:
    def __init__(self, bus: Bus, settings, qrz):
        self.bus = bus
        self.settings = settings
        self.qrz = qrz
        self._lock = threading.Lock()
        self._waiting: list[tuple[float, str, dict]] = []      # (deadline, looked-up call, QSO)
        self._queue: queue.Queue[tuple[dict, str] | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        bus.subscribe("qrz.result", self._on_qrz)

    def enabled(self) -> bool:
        return bool(self.settings.get("gridtracker.enabled", False))

    def send(self, qso: dict) -> None:
        """Send one QSO (the dict given to adif.qso_to_adif). Never blocks the caller."""
        self._ensure_thread()
        call = home_call(qso.get("call", ""))
        if (qso.get("gridsquare") or not call or not self.settings.get("gridtracker.qrz_grid", True)
                or not self.qrz.enabled()):
            self._queue.put((dict(qso), ""))
            return
        hit = self.qrz.cached(call)
        if hit is not None:
            self._queue.put((dict(qso), locator_from(hit)))
            return
        with self._lock:
            self._waiting.append((time.monotonic() + LOOKUP_S, call, dict(qso)))
        self.qrz.lookup(call, quiet=True)

    def stop(self) -> None:
        """Send what is still waiting for a locator, then end the worker."""
        self._release(lambda _deadline, _call: True)
        if self._thread and self._thread.is_alive():
            self._queue.put(None)
            self._thread.join(timeout=2)

    # -- locator --
    def _on_qrz(self, msg: dict) -> None:
        if msg.get("state") != "busy":
            self._release(lambda _deadline, call: call == msg.get("call"), locator_from(msg))

    def _release(self, ready, grid: str = "") -> None:
        with self._lock:
            out = [w for w in self._waiting if ready(w[0], w[1])]
            self._waiting = [w for w in self._waiting if w not in out]
        for _deadline, _call, qso in out:
            self._queue.put((qso, grid))

    # -- worker --
    def _ensure_thread(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="gridtracker", daemon=True)
            self._thread.start()

    def _run(self) -> None:
        while True:
            try:
                item = self._queue.get(timeout=1.0)
            except queue.Empty:
                now = time.monotonic()
                self._release(lambda deadline, _call: deadline <= now)
                continue
            if item is None:
                return
            self._transmit(*item)

    def _transmit(self, qso: dict, grid: str) -> None:
        if grid:
            qso["gridsquare"] = grid
        call = qso.get("call", "")
        try:
            host = (self.settings.get("gridtracker.host") or "").strip() or DEFAULT_HOST
            port = int(self.settings.get("gridtracker.port") or DEFAULT_PORT)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)    # e.g. 192.168.1.255
                s.sendto((adif.qso_to_adif(qso) + "\n").encode("utf-8"), (host, port))
        except Exception as e:  # noqa: BLE001  (network, unknown host, bad port): the QSO is in the ADIF log
            log.warning("sending %s to GridTracker failed: %s", call, e)
            self.bus.publish("gridtracker.status", state="error", call=call, msg=str(e))
            return
        self.bus.publish("gridtracker.status", state="sent", call=call, gridsquare=qso.get("gridsquare", ""),
                         grid_source="qrz" if grid else "qso" if qso.get("gridsquare") else "")
