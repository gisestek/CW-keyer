"""QSO session: collects the fields of the contact in progress from the decoded text (FR-CORE-04).

Everything is a suggestion: the operator sees the fields in the QSO window and
can edit them before the contact is logged (UC6).

The session follows one station at a time:
  - until we transmit, the current call is the station heard last;
  - our first transmission starts the contact (TIME_ON) and keeps the call, until the QSO is
    logged or cleared, we call CQ again, or nothing has been sent for LOCK_S;
  - a call clicked or typed by the operator always wins.
When the call changes to another station, everything known about the previous one is dropped. A
change of one character is a correction and keeps the contact.
"""
from __future__ import annotations

import datetime as dt
import re
import threading
import time
from dataclasses import dataclass

from .bus import Bus
from .callsigns import differences, find_callsigns, likely_other_station

GRID_RE = re.compile(r"\b[A-R]{2}[0-9]{2}(?:[A-X]{2})?\b")
RST_RE = re.compile(r"\b(?:RST|UR|URS)\s+(5NN|[1-5][1-9][1-9])\b")
RST_ANY_RE = re.compile(r"\b(5NN|[1-5][1-9][1-9])\b")
NAME_RE = re.compile(r"\b(?:NAME|OP|OM)\s+([A-Z]{2,12})\b")
QTH_RE = re.compile(r"\bQTH\s+([A-Z]{2,15}(?:\s+[A-Z]{2,15})?)\b")
# words that follow the QTH but are not part of it
QTH_STOP = {"HW", "HR", "K", "KN", "BK", "PSE", "UR", "RST", "NAME", "OP", "QTH", "DE", "ES", "TNX",
            "TU", "SK", "AR", "WX", "RIG", "ANT", "PWR", "QSL", "VY", "FB", "CUL", "AGN", "R", "73"}
MAX_WORDS = 150
RECENT_S = 30          # a callsign heard within this time is "the station heard now"
LOCK_S = 1800          # after our last transmission the contact counts as ongoing for this long
REPLY_S = 120          # text heard this soon after the last activity still belongs to the contact
UNKNOWN_START_S = 1800


def _rst(value: str) -> str:
    return "599" if value == "5NN" else value


@dataclass
class Word:
    text: str
    t: float
    msg: int           # number of the rx.text message it came in
    station: int       # pitch group (FR-RX-08), 0 = the one being worked


class QsoSession:
    """Keeps the recent text of both stations and the suggested QSO fields."""

    FIELDS = ("call", "name", "qth", "gridsquare", "rst_sent", "rst_rcvd", "comment", "exch")

    def __init__(self, bus: Bus, settings, clock=time.time):
        self.bus = bus
        self.settings = settings
        self._clock = clock
        self._lock = threading.RLock()
        self._msg = 0
        self._reset()
        bus.subscribe("rx.text", self._on_rx)
        bus.subscribe("tx.queued", self._on_tx)
        bus.subscribe("tx.echo", self._on_echo)

    def _reset(self) -> None:
        self.manual: dict[str, str] = {}
        self.auto: dict[str, str] = {}
        self._call = ""                      # station the fields are about
        self._names: set[str] = set()        # the call as decoded before it was corrected
        self._words: list[Word] = []
        self._tx: list[tuple[float, str]] = []
        self._hints: dict[int, str] = {}     # report suggested from the signal strength (FR-CORE-07)
        self._station = 0
        self._t_call: float | None = None    # the call became current
        self._t_tx: float | None = None      # our first transmission to it
        self._t_last: float | None = None
        self._lock_until = 0.0

    def _my_call(self) -> str:
        return (self.settings.get("station.callsign") or "").upper()

    # -- collecting --
    def _on_rx(self, msg: dict) -> None:
        if msg.get("own_tx"):
            return
        words = msg.get("text", "").upper().split()
        if not words:
            return
        with self._lock:
            t = msg.get("t_start") or self._clock()
            station = int(msg.get("station") or 0)
            if msg.get("rst"):
                self._hints[station] = str(msg["rst"])
            self._msg += 1
            self._words = (self._words + [Word(w, t, self._msg, station) for w in words])[-MAX_WORDS:]
            self._follow()
            if self._call and any(self._word_call(w) == self._call for w in words):
                self._station = station
            end = msg.get("t_end") or t
            if self._t_tx is None or t - (self._t_last or t) <= REPLY_S:
                self._t_last = max(self._t_last or 0, end)
            self._reparse()

    def _on_tx(self, msg: dict) -> None:
        with self._lock:
            now = self._clock()
            text = msg.get("text", "").upper().strip()
            self._tx = (self._tx + [(now, text)])[-40:]
            if text.startswith("CQ "):
                self._lock_until = 0.0       # calling CQ again: the next answer is a new contact
            elif self._call:
                self._t_tx = self._t_tx or now
                self._lock_until = now + LOCK_S
                self._t_last = max(self._t_last or 0, now)
            self._reparse()

    def _on_echo(self, _msg: dict) -> None:
        if self._t_tx is not None:
            with self._lock:
                self._t_last = max(self._t_last or 0, self._clock())

    # -- which station --
    def _follow(self) -> None:
        """Without a contact or a call set by hand, the current station is the one heard last."""
        if self.manual.get("call") or self._clock() < self._lock_until:
            return
        t = self._words[-1].t
        recent = [w.text for w in self._words if t - w.t <= RECENT_S]
        call = likely_other_station(" ".join(recent), self._my_call())
        if not call or call == self._call:
            return
        if self._call and differences(call, self._call) <= 1:
            if recent.count(call) > recent.count(self._call):      # one decoding error does not change it
                self._names.add(self._call)
                self._call = call
            return
        self._begin(call, self._words[-1].t)

    def _begin(self, call: str, t: float) -> None:
        """`call` is a new station: keep only the text that can be from or to it."""
        self._call = call
        self._names = set()
        mine = self._my_call()
        first = 0
        for i in range(1, len(self._words)):
            if self._words[i - 1].text == "DE":
                other = self._word_call(self._words[i].text)
                if other and other not in (call, mine):
                    first = i + 1
        heard = [w for w in self._words[first:]]
        said = [w for w in heard if self._word_call(w.text) == call]
        self._words = [w for w in heard if w.msg >= said[0].msg] if said else []
        self._station = said[-1].station if said else 0
        now = self._clock()
        sent = [i for i, (ts, text) in enumerate(self._tx) if call in text.split() and now - ts <= LOCK_S]
        self._tx = self._tx[sent[0]:] if sent else []
        self._t_call = t
        self._t_tx = self._tx[0][0] if self._tx else None
        self._t_last = max([t] + [w.t for w in self._words] + [ts for ts, _ in self._tx])
        self._lock_until = self._tx[-1][0] + LOCK_S if self._tx else 0.0

    @staticmethod
    def _word_call(word: str) -> str:
        found = find_callsigns("DE " + word)
        return found[0][2] if found else ""

    def _their_words(self) -> list[Word]:
        """Words of the current station: from "DE <somebody else>" on they are not, until it is heard
        again or we have sent something."""
        if not self._call:
            return list(self._words)
        mine, theirs, prev, out = self._my_call(), True, None, []
        for w in self._words:
            if prev is not None:
                if any(prev.t < ts <= w.t for ts, _ in self._tx):
                    theirs = True
                other = self._word_call(w.text) if prev.text == "DE" else ""
                if other and other != mine:
                    theirs = any(differences(other, c) <= 2 for c in {self._call, *self._names})
            if theirs:
                out.append(w)
            prev = w
        return out

    # -- fields --
    def _reparse(self) -> None:
        words = self._their_words()
        text = " ".join(w.text for w in words)
        auto: dict[str, str] = {}
        if self._call:
            auto["call"] = self._call
        m = RST_RE.search(text) or RST_ANY_RE.search(text)
        if m:
            auto["rst_rcvd"] = _rst(m.group(1))
        m = NAME_RE.search(text)
        if m:
            auto["name"] = m.group(1).title()
        m = QTH_RE.search(text)
        if m:
            qth = [w for w in m.group(1).split() if w not in QTH_STOP]
            if qth:
                auto["qth"] = " ".join(qth).title()
        m = GRID_RE.search(text)
        if m:
            auto["gridsquare"] = m.group(0)
        if self.settings.get("contest.enabled", False):
            # contest: the report and exchange come in a fixed order, e.g. "5NN TT1" (FR-CORE-11)
            from .contest import parse_exchange

            if self.settings.get("contest.mode") == "sp":
                # what it sent before we called was for somebody else
                text = " ".join(w.text for w in words if self._t_tx is not None and w.t >= self._t_tx)
                auto.pop("rst_rcvd", None)
            ex = parse_exchange(text, self.settings.get("contest.rcvd", "RST NR") or "RST NR",
                                (self._my_call(), self._call))
            if ex.get("rst"):
                auto["rst_rcvd"] = ex["rst"]
            if ex.get("exch"):
                auto["exch"] = ex["exch"]
        sent = " ".join(text for _, text in self._tx) if self._call else ""
        m = RST_RE.search(sent) or RST_ANY_RE.search(sent)
        auto["rst_sent"] = _rst(m.group(1)) if m else (self._hints.get(self._station) or "599")
        if auto != self.auto:
            self.auto = auto
            self.bus.publish("qso.update", fields=self.fields())

    # -- API --
    def fields(self) -> dict[str, str]:
        with self._lock:
            out = {f: self.auto.get(f, "") for f in self.FIELDS}
            out.update({k: v for k, v in self.manual.items() if k in self.FIELDS})
            return out

    def set_field(self, name: str, value: str, correction: bool = False) -> None:
        """A field set by hand. Another callsign starts a new contact, unless `correction` is set or
        only one character differs. An empty callsign clears the contact."""
        if name == "call" and not value:
            self.clear()
            return
        focus = 0
        with self._lock:
            if name == "call" and value != self._call:
                if correction or (self._call and differences(value, self._call) <= 1):
                    if self._call:
                        self._names.add(self._call)
                    self._call = value
                else:
                    if self._call:
                        self.manual = {}
                    self._begin(value, self._clock())
                    focus = self._station
                    if focus:                # it becomes the worked station for the receiver too
                        self._hints = {0: self._hints.get(focus, "")}
                        for w in self._words:
                            w.station = 0
                        self._station = 0
            self.manual[name] = value
            self._reparse()
        if focus:
            self.bus.publish("rx.focus", station=focus)
        self.bus.publish("qso.update", fields=self.fields())

    def clear(self) -> None:
        with self._lock:
            self._reset()
        self.bus.publish("qso.update", fields=self.fields())

    def times(self) -> tuple[float, float]:
        """(start, end) of the contact: our first transmission to the station, otherwise when it became
        the current one. An older time than UNKNOWN_START_S without any transmission tells only how long
        we have listened, so then the time is now."""
        with self._lock:
            now = self._clock()
            start = self._t_tx
            if start is None and self._t_call is not None and now - self._t_call <= UNKNOWN_START_S:
                start = self._t_call
            if start is None:                # call typed only when logging: the last run of our transmissions
                for ts, _ in reversed(self._tx):
                    if (start or now) - ts > UNKNOWN_START_S / 2:
                        break
                    start = ts
            if start is None:
                return now, now
            return start, max(start, self._t_last or now)

    def to_adif_dict(self, freq_mhz: float | None, tx_pwr: str = "") -> dict:
        with self._lock:
            f = self.fields()
            t0, t1 = (dt.datetime.fromtimestamp(t, dt.timezone.utc) for t in self.times())
            st = self.settings.get("station", {}) or {}
            return {
                "call": f.get("call", ""),
                "qso_date": t0.strftime("%Y%m%d"),
                "time_on": t0.strftime("%H%M%S"),
                "time_off": t1.strftime("%H%M%S"),
                "freq_mhz": freq_mhz,
                "mode": "CW",
                "rst_sent": f.get("rst_sent") or "599",
                "rst_rcvd": f.get("rst_rcvd") or "599",
                "name": f.get("name", ""),
                "qth": f.get("qth", ""),
                "gridsquare": f.get("gridsquare", ""),
                "tx_pwr": tx_pwr or self.settings.get("qso.tx_pwr", ""),
                "comment": f.get("comment", ""),
                "station_callsign": st.get("callsign", ""),
                "operator": st.get("callsign", ""),
                "my_gridsquare": st.get("locator", ""),
            }
