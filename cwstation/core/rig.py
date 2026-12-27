"""Radio control through Hamlib's rigctld or through Flrig (FR-CORE-12).

rig.type "rigctld": a rigctld server (TCP, default 127.0.0.1:4532). That can be
Hamlib's own `rigctld` on this PC (any radio Hamlib supports, e.g. Xiegu G90 over its USB/CI-V
interface) or a network CAT box that speaks the same protocol (e.g. an ESP32 on an old Yaesu).

Protocol subset (plain, not extended responses), one command per line:
  f            -> "14025000"              frequency in Hz
  m            -> "CW" "500"              mode and passband (two lines)
  F 14025000   -> "RPRT 0"
  M CW 500     -> "RPRT 0"                passband 0 = the radio's normal width, -1 = no change
  errors       -> "RPRT -n"

rig.type "flrig": the XML-RPC server of a running Flrig (HTTP, default 127.0.0.1:12345), see FlrigConnection.

Subscribes:
  rig.set     {freq_hz?, mode?, passband_hz?}
Publishes:
  rig.status  {state: connecting|connected|disconnected|off, host, port, msg?}
  rig.state   {freq_hz, mode, passband_hz}      when anything changed (polled)
  rig.error   {cmd, msg}                         a set command was refused
"""
from __future__ import annotations

import http.client
import logging
import queue
import re
import socket
import threading
import xmlrpc.client
from xml.parsers.expat import ExpatError

from .bus import Bus

log = logging.getLogger(__name__)

RETRY_S = 5.0
TIMEOUT_S = 2.0
DEFAULT_PORTS = {"rigctld": 4532, "flrig": 12345}
NORMAL_CW_HZ = 500           # Flrig: width after Narrow when the earlier width is not known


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


    def set_freq(self, freq_hz: int) -> None:
        self.command(f"F {int(freq_hz)}")

    def set_mode(self, mode: str, passband_hz: int = -1) -> None:
        self.command(f"M {mode} {int(passband_hz)}")


class _TimeoutTransport(xmlrpc.client.Transport):
    def __init__(self, timeout: float):
        super().__init__()
        self._timeout = timeout

    def make_connection(self, host):
        conn = super().make_connection(host)
        conn.timeout = self._timeout
        return conn


def _hz(text) -> int:
    """A Flrig bandwidth label in Hz: "500", "2.4k", "500 Hz". Others ("NONE", "FILT-1") give 0."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(k?)\s*(?:hz)?\s*", str(text), re.I)
    return int(round(float(m[1]) * (1000 if m[2] else 1))) if m else 0


class FlrigConnection:
    """Flrig's XML-RPC server, with the same methods as RigConnection. Not thread-safe.

      rig.get_vfo           -> "14025000"     frequency in Hz, as text
      rig.set_vfo           <- 14025000.0     must be a double
      rig.get_mode          -> "CW"           names are the radio's own: CW, CW-R, CW-U, CW-L...
      rig.get_bw            -> ["500", ""]    two texts when the radio has two filter controls
      rig.get_bws           -> [["Bandwidth", "300", "500", ...]]     the first text is a label
      rig.set_bandwidth     <- 500            Flrig takes the nearest width in its table
    """

    def __init__(self, host: str, port: int, timeout: float = TIMEOUT_S):
        host = f"[{host}]" if ":" in host and not host.startswith("[") else host
        self._rpc = xmlrpc.client.ServerProxy(f"http://{host}:{int(port)}/RPC2", transport=_TimeoutTransport(timeout))
        self._normal_hz = 0                     # width before Narrow
        try:
            self._call("rig.get_xcvr")          # nothing is connected before the first call
        except RigError as e:
            raise ConnectionError(str(e)) from e

    def close(self) -> None:
        self._rpc("close")()

    def _call(self, method: str, *args):
        try:
            return getattr(self._rpc, method)(*args)
        except xmlrpc.client.Fault as e:
            raise RigError(f"{method}: {e.faultString}") from e
        except (xmlrpc.client.Error, http.client.HTTPException, ExpatError) as e:
            raise ConnectionError(f"no valid answer from Flrig: {e}") from e

    def get_freq(self) -> int:
        return int(float(self._call("rig.get_vfo")))

    def _bw(self) -> tuple[int, bool]:
        """(width in Hz or 0 if not known, True if the radio has two filter controls)"""
        ans = self._call("rig.get_bw")
        ans = list(ans) if isinstance(ans, (list, tuple)) else [ans]
        if len(ans) > 1 and str(ans[1]).strip():
            return 0, True
        return (_hz(ans[0]) if ans else 0), False

    def get_mode(self) -> tuple[str, int]:
        mode = str(self._call("rig.get_mode")).strip()
        try:
            return mode, self._bw()[0]
        except RigError:
            return mode, 0

    def set_freq(self, freq_hz: int) -> None:
        self._call("rig.set_vfo", float(freq_hz))

    def set_mode(self, mode: str, passband_hz: int = -1) -> None:
        if mode != str(self._call("rig.get_mode")).strip():
            self._call("rig.set_mode", mode)
        if passband_hz < 0:
            return
        now, two_controls = self._bw()
        if two_controls:
            raise RigError("this radio has two filter controls in Flrig, set the filter there")
        if passband_hz == 0:
            target = self._normal_hz or NORMAL_CW_HZ
        else:
            target = self._available(passband_hz)
            if now > target:
                self._normal_hz = now
        self._call("rig.set_bandwidth", int(target))

    def _available(self, hz: int) -> int:
        """The widest of the radio's filters that is not wider than `hz`, otherwise its narrowest."""
        try:
            table = self._call("rig.get_bws")
        except RigError:
            return hz
        if table and isinstance(table[0], (list, tuple)):
            table = table[0]
        widths = sorted(w for w in map(_hz, table) if w)
        if not widths:
            return hz
        return max([w for w in widths if w <= hz], default=widths[0])


CONNECTIONS = {"rigctld": RigConnection, "flrig": FlrigConnection}


def probe_connection(host: str, port: int, kind: str = "rigctld") -> tuple[bool, str]:
    """Settings dialog: connect once and read the frequency and mode."""
    try:
        c = CONNECTIONS[kind](host, port)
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
    # names differ: Hamlib CWR, Flrig CW-R, CW-L, CW-LSB...
    sign = -1 if re.sub(r"[^A-Z]", "", mode.upper()).startswith(("CWR", "CWL")) else 1
    return int(round(freq_hz + sign * delta_hz))


class RigClient:
    def __init__(self, bus: Bus, settings, connect=None):
        self.bus = bus
        self.settings = settings
        self._connect = connect              # None = by the rig.type setting
        self._q: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self.connected = False
        self.state: dict = {}
        bus.subscribe("rig.set", self._on_set)

    def enabled(self) -> bool:
        return bool(self.settings.get("rig.enabled", False))

    def kind(self) -> str:
        kind = self.settings.get("rig.type")
        return kind if kind in CONNECTIONS else "rigctld"

    def address(self) -> tuple[str, int]:
        return ((self.settings.get("rig.host") or "127.0.0.1").strip(),
                int(self.settings.get("rig.port") or DEFAULT_PORTS[self.kind()]))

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
        connect = self._connect or CONNECTIONS[self.kind()]
        while not self._stop.is_set():
            self.bus.publish("rig.status", state="connecting", host=host, port=port)
            try:
                conn = connect(host, port)
            except OSError as e:
                self.bus.publish("rig.status", state="disconnected", host=host, port=port, msg=str(e))
                self._stop.wait(RETRY_S)
                continue
            self.connected = True
            self.bus.publish("rig.status", state="connected", host=host, port=port)
            try:
                self._session(conn)
            except (OSError, RigError, ValueError, IndexError) as e:   # RigError: e.g. the radio is off
                log.info("radio connection lost: %s", e)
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
                conn.set_freq(req["freq_hz"])
            if "mode" in req or "passband_hz" in req:
                mode = req.get("mode") or self.state.get("mode") or "CW"
                conn.set_mode(mode, int(req.get("passband_hz", -1)))
        except RigError as e:
            self.bus.publish("rig.error", cmd=str(req), msg=str(e))
