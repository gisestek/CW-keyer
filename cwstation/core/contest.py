"""Contest mode (FR-CORE-11): serial numbers, exchange, dupes and the Enter key that sends the next step.

One template covers every contest:
  contest.exchange  what we send, e.g. "5NN {NR}", "5NN 16" (CQ zone) or "5NN {NR} {MYLOC}"
  contest.rcvd      what the other station sends, as field names, e.g. "RST NR", "RST ZONE", "RST NR LOC".
                    RST and NR are special (RST is a report, NR a number that may use cut numbers),
                    any other name is free text.

Each contest has its own ADIF file (log folder / contest-<NAME>-<YEAR>.adi unless set). The next serial
number is the number of QSOs in that file + 1, so it survives restarts and a QSO that was never logged
does not use up a number. Dupes are checked against the same file.

Enter with an empty input line sends the next step ("Enter sends message"):
  Run:  no call -> CQ (F1)   call -> exchange (F2)   exchange received -> TU (F3) and log   none yet -> AGN (F7)
  S&P:  call -> my call (F4)   exchange received -> exchange (F6) and log   none yet -> my call again
"""
from __future__ import annotations

import datetime as dt
import re
import threading
import time
from pathlib import Path

from .adif import band_for, read_records
from .bus import Bus
from .callsigns import find_callsigns
from .worked import base_call

RST_TOKEN = re.compile(r"^(5NN|599|[1-5][1-9][1-9]|[1-5][1-9N][1-9N])$")
CUT_TO_DIGIT = str.maketrans({"T": "0", "O": "0", "N": "9", "A": "1", "E": "5"})
NOISE = {"TU", "R", "K", "BK", "DE", "QSL", "73", "TEST", "CQ", "EE", "EEE", "NR", "UR", "RST", "TNX", "GL",
         "GM", "GA", "GE", "?", "AGN", "QRZ", "PSE", "HR", "FB", "ES", "CFM", "RR", "QSO"}
RATE_WINDOW_S = 3600

DEFAULT_MACROS = {
    "F1": {"label": "CQ", "text": "CQ TEST {MYCALL} {MYCALL}"},
    "F2": {"label": "Exch", "text": "{CALL} {EXCH}"},
    "F3": {"label": "TU", "text": "TU {MYCALL}"},
    "F4": {"label": "MyCall", "text": "{MYCALL}"},
    "F5": {"label": "HisCall", "text": "{CALL}"},
    "F6": {"label": "S&P Exch", "text": "TU {EXCH}"},
    "F7": {"label": "AGN", "text": "AGN?"},
    "F8": {"label": "NR?", "text": "NR?"},
}


def uncut(token: str) -> str:
    """'TT1' -> '001', '5NN' -> '599'. Anything that does not become all digits is returned unchanged."""
    t = token.upper().translate(CUT_TO_DIGIT)
    return t if t.isdigit() else token.upper()


def cut(number: str) -> str:
    """'009' -> 'TTN' (0 -> T, 9 -> N), the usual contest cut numbers."""
    return number.replace("0", "T").replace("9", "N")


def is_rst(token: str) -> bool:
    return bool(RST_TOKEN.match(token.upper()))


def rst_value(token: str) -> str:
    t = uncut(token)
    return t if t.isdigit() and len(t) == 3 else "599"


def parse_exchange(text: str, rcvd: str, calls: tuple[str, ...] = ()) -> dict:
    """Pick the received exchange out of the other station's decoded text.

    text   everything the other station sent in this QSO
    rcvd   field names, e.g. "RST NR"
    calls  our own and the other station's call (not part of the exchange)
    Returns {"rst": "599"?, "nr": "12"?, "exch": "12"} with only the fields that were found; "exch" is
    every field but RST, joined with spaces (ADIF SRX_STRING).
    """
    fields = [f.upper() for f in (rcvd or "").split()] or ["RST", "NR"]
    skip = NOISE | {c.upper() for c in calls if c}
    tokens = [t for t in text.upper().split() if not (t.startswith("<") and t.endswith(">"))]
    tokens = [t for t in tokens if t not in skip and not find_callsigns_exact(t)]
    out: dict[str, str] = {}
    rest_fields = list(fields)
    if fields[0] == "RST":
        rest_fields = fields[1:]
        # the last report that is followed by something
        # (a serial number can look like a report: real CW reports nearly always end in 9 / N)
        cands = [i for i, t in enumerate(tokens) if is_rst(t) and (i + 1 < len(tokens) or not rest_fields)]
        strong = [i for i in cands if tokens[i][-1] in "9N"]
        start = (strong or cands or [None])[-1]
        if start is None:
            return out
        out["rst"] = rst_value(tokens[start])
        tokens = tokens[start + 1:]
    values: list[str] = []
    i = 0
    for name in rest_fields:
        while i < len(tokens):
            t = tokens[i]
            i += 1
            if name == "NR":
                n = uncut(t)
                if n.isdigit():
                    out["nr"] = str(int(n))
                    values.append(out["nr"])
                    break
                continue                       # not a number: noise, keep looking
            values.append(t)
            break
    if values:
        out["exch"] = " ".join(values)
    return out


def find_callsigns_exact(token: str) -> bool:
    """True if the whole token is a callsign (a free-text field such as a zone never is)."""
    spans = find_callsigns(token)
    return bool(spans) and spans[0][0] == 0 and spans[0][1] == len(token)


def slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]+", "-", name or "").strip("-").upper()


class ContestSession:
    """Contest state on top of the ordinary QSO session.

    Publishes contest.state {enabled, mode, name, nr, count, rate, dupe, call, next, log}.
    """

    def __init__(self, bus: Bus, settings, qso, clock=time.time):
        self.bus = bus
        self.settings = settings
        self.qso = qso
        self._clock = clock
        self._lock = threading.RLock()
        self._sig: tuple = ()
        self._records: list[dict] = []
        self.step = "idle"              # idle | exch_sent (Run) | call_sent (S&P)
        self.step_call = ""
        self._dupe_ok = ""              # S&P: dupe call the operator chose to call anyway
        self._last_state: dict = {}
        bus.subscribe("qso.update", self._on_qso)
        bus.subscribe("qso.logged", lambda m: self.reset())

    # ------------------------------------------------------------ settings
    def enabled(self) -> bool:
        return bool(self.settings.get("contest.enabled", False))

    def mode(self) -> str:
        return "sp" if self.settings.get("contest.mode", "run") == "sp" else "run"

    def set_enabled(self, on: bool) -> None:
        self.settings.set("contest.enabled", bool(on))
        self.reset()

    def set_mode(self, mode: str) -> None:
        self.settings.set("contest.mode", "sp" if mode == "sp" else "run")
        self.reset()

    def log_path(self) -> Path:
        custom = (self.settings.get("contest.log_file") or "").strip()
        if custom:
            return Path(custom)
        year = dt.datetime.fromtimestamp(self._clock(), dt.timezone.utc).year
        name = slug(self.settings.get("contest.name", "")) or "CONTEST"
        return self.settings.log_folder() / f"contest-{name}-{year}.adi"

    # ------------------------------------------------------------ log file
    def records(self) -> list[dict]:
        p = self.log_path()
        try:
            st = p.stat()
            sig = (str(p), st.st_mtime_ns, st.st_size)
        except OSError:
            sig = (str(p), 0, 0)
        with self._lock:
            if sig != self._sig:
                try:
                    self._records = read_records(p) if sig[2] else []
                except OSError:
                    self._records = []
                self._sig = sig
            return list(self._records)

    def next_serial(self) -> int:
        return len(self.records()) + 1

    def nr_text(self, n: int | None = None) -> str:
        s = f"{n or self.next_serial():03d}"
        return cut(s) if self.settings.get("contest.cut_numbers", True) else s

    def rate(self) -> int:
        """QSOs in the last hour."""
        now = self._clock()
        count = 0
        for r in self.records():
            try:
                t = dt.datetime.strptime(r.get("qso_date", "") + r.get("time_on", "")[:6].ljust(6, "0"),
                                         "%Y%m%d%H%M%S").replace(tzinfo=dt.timezone.utc).timestamp()
            except ValueError:
                continue
            if now - t <= RATE_WINDOW_S:
                count += 1
        return count

    def is_dupe(self, call: str, band: str | None = None) -> bool:
        if not call:
            return False
        key = base_call(call)
        per_band = bool(self.settings.get("contest.dupe_per_band", True))
        band = (band if band is not None else band_for(self.settings.get("qso.freq_mhz"))).lower()
        for r in self.records():
            if base_call(r.get("call", "")) == key and (not per_band or (r.get("band") or "").lower() == band):
                return True
        return False

    # ------------------------------------------------------------ variables and ADIF
    def variables(self, base: dict[str, str]) -> dict[str, str]:
        """{NR} and {EXCH} for the TX module; `base` holds the other variables ({MYLOC} …)."""
        from .macros import expand

        v = dict(base)
        v["NR"] = self.nr_text()
        v["EXCH"] = " ".join(expand(self.settings.get("contest.exchange", "5NN {NR}") or "", v).split())
        return v

    def adif_fields(self, base: dict[str, str]) -> dict:
        """Contest fields for the QSO being logged (call before the serial number goes up)."""
        from .macros import expand

        n = self.next_serial()
        sent = expand(self.settings.get("contest.exchange", "5NN {NR}") or "", {**base, "NR": f"{n:03d}"})
        words = [uncut(w) if w.upper() != "5NN" else "599" for w in sent.split()]
        rst_sent = words.pop(0) if words and is_rst(words[0]) else ""
        f = self.qso.fields()
        exch = f.get("exch", "")
        out = {"contest_id": (self.settings.get("contest.name") or "").strip().upper(),
               "stx": n if "{NR}" in (self.settings.get("contest.exchange") or "").upper() else "",
               "stx_string": " ".join(words), "srx_string": exch}
        if "NR" in (self.settings.get("contest.rcvd") or "RST NR").upper().split():
            nums = [w for w in exch.split() if w.isdigit()]
            out["srx"] = nums[0] if nums else ""
        if rst_sent:
            out["rst_sent"] = rst_sent
        return out

    # ------------------------------------------------------------ Enter sends message
    def next_action(self) -> str:
        """What Enter on an empty input line does now: cq, exch, tu_log, agn, mycall, sp_log, none."""
        f = self.qso.fields()
        call = f.get("call", "")
        if self.step != "idle" and call != self.step_call:
            self.step = "idle"                  # call corrected after the first step: start over
        if self.mode() == "run":
            if not call:
                return "cq"
            if self.step == "idle":
                return "exch"
            return "tu_log" if f.get("exch") else "agn"
        if not call:
            return "none"
        if self.step == "idle":
            return "mycall"
        return "sp_log" if f.get("exch") else "mycall"

    def macro_for(self, action: str) -> str | None:
        return {"cq": "F1", "exch": "F2", "tu_log": "F3", "agn": "F7", "mycall": "F4", "sp_log": "F6"}.get(action)

    def advance(self, action: str) -> None:
        """Record that `action` was sent."""
        call = self.qso.fields().get("call", "")
        if action == "exch":
            self.step, self.step_call = "exch_sent", call
        elif action == "mycall":
            self.step, self.step_call = "call_sent", call
        elif action in ("tu_log", "sp_log"):
            self.step, self.step_call = "idle", ""
        self.publish()

    def note_macro(self, key: str) -> None:
        """A macro key pressed by hand moves the Enter sequence along too."""
        if not self.enabled():
            return
        if key == "F2" and self.mode() == "run":
            self.advance("exch")
        elif key == "F4" and self.mode() == "sp" and self.qso.fields().get("call"):
            self.advance("mycall")

    def dupe_needs_confirm(self) -> bool:
        """S&P: the first Enter on a dupe only warns; a second Enter calls anyway."""
        call = self.qso.fields().get("call", "")
        if self.mode() != "sp" or self.step != "idle" or not self.is_dupe(call) or self._dupe_ok == call:
            return False
        self._dupe_ok = call
        return True

    def reset(self) -> None:
        self.step, self.step_call, self._dupe_ok = "idle", "", ""
        self.publish()

    # ------------------------------------------------------------ state
    def _on_qso(self, m: dict) -> None:
        self.publish()

    def state(self) -> dict:
        call = self.qso.fields().get("call", "") if self.qso else ""
        enabled = self.enabled()
        return {"enabled": enabled, "mode": self.mode(), "name": self.settings.get("contest.name", "") or "",
                "nr": self.nr_text() if enabled else "", "count": len(self.records()) if enabled else 0,
                "rate": self.rate() if enabled else 0, "call": call,
                "dupe": enabled and self.is_dupe(call), "next": self.next_action() if enabled else "",
                "log": str(self.log_path()) if enabled else ""}

    def publish(self) -> None:
        s = self.state()
        if s != self._last_state:
            self._last_state = s
            self.bus.publish("contest.state", **s)
