"""Radio control through Hamlib's rigctld network protocol (FR-CORE-12).

CW Station talks to one thing only: a rigctld server (TCP, default 127.0.0.1:4532). That can be
Hamlib's own `rigctld` on this PC (any radio Hamlib supports, e.g. Xiegu G90 over its USB/CI-V
interface) or a network CAT box that speaks the same protocol (e.g. an ESP32 on an old Yaesu).

Protocol subset (plain, not extended responses), one command per line:
  f            -> "14025000"              frequency in Hz
  m            -> "CW" "500"              mode and passband (two lines)
  F 14025000   -> "RPRT 0"
  M CW 500     -> "RPRT 0"                passband 0 = the radio's normal width, -1 = no change
  errors       -> "RPRT -n"

Subscribes:
  rig.set     {freq_hz?, mode?, passband_hz?}
Publishes:
  rig.status  {state: connecting|connected|disconnected|off, host, port, msg?}
  rig.state   {freq_hz, mode, passband_hz}      when anything changed (polled)
  rig.error   {cmd, msg}                         a set command was refused
"""
from __future__ import annotations

import logging
import queue
import socket
import threading

from .bus import Bus

log = logging.getLogger(__name__)

RETRY_S = 5.0
TIMEOUT_S = 2.0


class RigError(Exception):
    pass


class RigConnection:
    """One TCP connection to rigctld with line-based request/response. Not thread-safe."""

    def __init__(self, host: str, port: int, timeout: float = TIMEOUT_S):
        self.sock = socket.create_connection((host, int(port)), timeout=timeout)
        self.sock.settimeout(timeout)
        self._buf = b""

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def _line(self) -> str:
        while b"\n" not in self._buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("rigctld closed the connection")
            self._buf += chunk
        line, self._buf = self._buf.split(b"\n", 1)
        return line.decode("ascii", "replace").strip()

    def query(self, cmd: str, lines: int = 1) -> list[str]:
        """Send `cmd`; return `lines` answer lines. An "RPRT -n" answer raises RigError."""
        self.sock.sendall((cmd + "\n").encode("ascii"))
        out = []
        for _ in range(lines):
            line = self._line()
            if line.startswith("RPRT "):
                code = line[5:].strip()
                if code != "0":
                    raise RigError(f"{cmd}: RPRT {code}")
                return out
            out.append(line)
        return out

    def command(self, cmd: str) -> None:
        """A set command: the answer is a single "RPRT n"."""
        self.sock.sendall((cmd + "\n").encode("ascii"))
        line = self._line()
        if line != "RPRT 0":
            raise RigError(f"{cmd}: {line}")

    # -- helpers --
    def get_freq(self) -> int:
        return int(float(self.query("f")[0]))

    def get_mode(self) -> tuple[str, int]:
        ans = self.query("m", 2)
        return ans[0], int(float(ans[1])) if len(ans) > 1 else 0


def probe_connection(host: str, port: int) -> tuple[bool, str]:
    """Settings dialog: connect once and read the frequency and mode."""
    try:
        c = RigConnection(host, port)
    except OSError as e:
        return False, str(e)
    try:
        f = c.get_freq()
        mode, pb = c.get_mode()
        return True, f"{f / 1e6:.5f} MHz {mode} {pb} Hz"
    except (OSError, RigError, ValueError, IndexError) as e:
        return False, str(e)
    finally:
        c.close()


def zero_beat_target(freq_hz: int, mode: str, delta_hz: float) -> int:
    """VFO frequency that puts the other station on our own pitch.

    delta_hz = other station's tone - our pitch. On CW (upper sideband) the station is delta Hz above
    our transmit frequency, on CW-R below it.
    """
    sign = -1 if mode.upper() in ("CWR", "CW-R", "CWLSB") else 1
    return int(round(freq_hz + sign * delta_hz))


class RigClient:
    def __init__(self, bus: Bus, settings, connect=RigConnection):
        self.bus = bus
        self.settings = settings
        self._connect = connect
        self._q: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self.connected = False
        self.state: dict = {}
        bus.subscribe("rig.set", self._on_set)

    def enabled(self) -> bool:
        return bool(self.settings.get("rig.enabled", False))

    def address(self) -> tuple[str, int]:
        return (self.settings.get("rig.host") or "127.0.0.1").strip(), int(self.settings.get("rig.port") or 4532)

    # -- control --
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="rig", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._thread = None

    def restart(self) -> None:
        """Settings changed: reconnect (or stay off)."""
        self.stop()
        self.connected = False
        self.state = {}
        if self.enabled():
            self.start()
        else:
            host, port = self.address()
            self.bus.publish("rig.status", state="off", host=host, port=port)

    def _on_set(self, m: dict) -> None:
        if not self.connected:
            self.bus.publish("rig.error", cmd="set", msg="not connected")
            return
        self._q.put({k: m[k] for k in ("freq_hz", "mode", "passband_hz") if k in m and m[k] is not None})
        self._wake.set()

    # -- worker --
    def _run(self) -> None:
        host, port = self.address()
        while not self._stop.is_set():
            self.bus.publish("rig.status", state="connecting", host=host, port=port)
            try:
                conn = self._connect(host, port)
            except OSError as e:
                self.bus.publish("rig.status", state="disconnected", host=host, port=port, msg=str(e))
                self._stop.wait(RETRY_S)
                continue
            self.connected = True
            self.bus.publish("rig.status", state="connected", host=host, port=port)
            try:
                self._session(conn)
            except (OSError, ConnectionError, ValueError, IndexError) as e:
                log.info("rigctld connection lost: %s", e)
                msg = str(e)
            else:
                msg = ""
            finally:
                conn.close()
                self.connected = False
                self.state = {}
            if not self._stop.is_set():
                self.bus.publish("rig.status", state="disconnected", host=host, port=port, msg=msg)
                self._stop.wait(RETRY_S)
        self.bus.publish("rig.status", state="off", host=host, port=port)

    def _session(self, conn) -> None:
        while not self._stop.is_set():
            while True:
                try:
                    req = self._q.get_nowait()
                except queue.Empty:
                    break
                self._apply(conn, req)
            freq = conn.get_freq()
            try:
                mode, pb = conn.get_mode()
            except RigError:                    # some radios cannot report the mode
                mode, pb = self.state.get("mode", ""), self.state.get("passband_hz", 0)
            state = {"freq_hz": freq, "mode": mode, "passband_hz": pb}
            if state != self.state:
                self.state = state
                self.bus.publish("rig.state", **state)
            poll = max(0.1, float(self.settings.get("rig.poll_ms", 500) or 500) / 1000)
            self._wake.wait(poll)
            self._wake.clear()

    def _apply(self, conn, req: dict) -> None:
        try:
            if "freq_hz" in req:
                conn.command(f"F {int(req['freq_hz'])}")
            if "mode" in req or "passband_hz" in req:
                mode = req.get("mode") or self.state.get("mode") or "CW"
                conn.command(f"M {mode} {int(req.get('passband_hz', -1))}")
        except RigError as e:
            self.bus.publish("rig.error", cmd=str(req), msg=str(e))
