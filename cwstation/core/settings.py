"""Settings stored as human-readable JSON (FR-CORE-01, NFR-07).

Windows: %APPDATA%\\CWStation\\settings.json
Linux:   ~/.config/CWStation/settings.json
"""
from __future__ import annotations

import copy
import json
import logging
import os
import shutil
import sys
import threading
import time
from pathlib import Path

from .. import APP_ID

log = logging.getLogger(__name__)

DEFAULTS: dict = {
    "station": {"callsign": "", "name": "", "qth": "", "locator": ""},
    "audio": {"device": "", "channel": 0, "samplerate": 48000},
    "keyer": {
        "type": "wifi",              # "wifi" = WebSocket keyer, "winkeyer" = serial WinKeyer
        "serial_port": "",           # COM port of the WinKeyer, e.g. "COM5" or "/dev/ttyUSB0"
        "url": "ws://cwkeyer.local:81/",
        "wpm": 20,
        "weight": 50,
        "keydown_max_ms": 10500,
        "tx_max_ms": 120000,
        "heartbeat_ms": 3000,
        "tune_s": 5,                 # TUNE length; the WiFi keyer caps it at 10 s (FR-TX-08)
        "max_message_s": 60,         # longest single text/macro on air; longer ones are refused
    },
    "log": {"folder": "", "line_pause_s": 3.0},
    "ui": {"language": "en", "font_size": 13, "window": None, "waterfall_seconds": 12, "splitter": None,
           "call_splitter": None, "call_panel": True,
           "explain_abbr": True,     # "QRS (send slower)" in the received text (FR-RX-10)
           "wf_auto": True, "wf_offset_db": -3.0, "wf_floor_db": -90.0, "wf_range_db": 30.0},
    "macros": {
        "F1": {"label": "CQ", "text": "CQ CQ CQ DE {MYCALL} {MYCALL} K"},
        "F2": {"label": "MYCALL", "text": "{MYCALL}"},
        "F3": {"label": "73", "text": "TU 73 DE {MYCALL} <SK>"},
        "F4": {"label": "Answer", "text": "{CALL} DE {MYCALL} {MYCALL} K"},
        "F5": {"label": "Report", "text": "{CALL} DE {MYCALL} UR RST {RST} {RST} NAME {MYNAME} {MYNAME} QTH {MYQTH} HW? {CALL} DE {MYCALL} K"},
        "F6": {"label": "QSL", "text": "R R TNX FER QSO DR {NAME} 73 ES CUL {CALL} DE {MYCALL} <SK>"},
    },
    "qso": {"freq_mhz": 7.03, "tx_pwr": "100", "adif_file": "", "worked_adif": ""},
    "cq": {"interval_s": 8, "macro": "F1"},
    "rig": {
        "enabled": False,            # read and set the radio (FR-CORE-12)
        "type": "rigctld",           # "rigctld" = Hamlib, "flrig" = Flrig's XML-RPC server (port 12345)
        "host": "127.0.0.1",
        "port": 4532,
        "poll_ms": 500,
        "narrow_hz": 300,            # passband of the Narrow button
        "pitch_hz": 600,             # radio's CW pitch: zero beat when the sidetone is not heard
    },
    "contest": {
        "enabled": False,
        "name": "",                  # ADIF CONTEST_ID and log file name, e.g. "CQ-WW-CW"
        "mode": "run",               # "run" = calling CQ, "sp" = search and pounce
        "exchange": "5NN {NR}",      # what we send; {NR} = serial number
        "rcvd": "RST NR",            # what we receive: RST, NR (number) or any free-text field name
        "cut_numbers": True,         # {NR}: 0 -> T, 9 -> N
        "dupe_per_band": True,       # the same station counts once per band (False: once per contest)
        "log_file": "",              # empty = log folder/contest-<NAME>-<YEAR>.adi
        "macros": {
            "F1": {"label": "CQ", "text": "CQ TEST {MYCALL} {MYCALL}"},
            "F2": {"label": "Exch", "text": "{CALL} {EXCH}"},
            "F3": {"label": "TU", "text": "TU {MYCALL}"},
            "F4": {"label": "MyCall", "text": "{MYCALL}"},
            "F5": {"label": "HisCall", "text": "{CALL}"},
            "F6": {"label": "S&P Exch", "text": "TU {EXCH}"},
            "F7": {"label": "AGN", "text": "AGN?"},
            "F8": {"label": "NR?", "text": "NR?"},
        },
    },
    "wavelog": {"enabled": False, "url": "", "key": "", "station_profile_id": ""},
    "gridtracker": {"enabled": False, "host": "127.0.0.1", "port": 2333,
                    "qrz_grid": True},   # look up a missing locator on QRZ.com (FR-CORE-13)
    "qrz": {"username": "", "password": "", "auto": True},
    "update": {"auto": True, "prerelease": True, "last_check": 0, "skip": ""},
}


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / APP_ID


def default_log_folder() -> Path:
    docs = Path.home() / "Documents"
    return (docs if docs.exists() else Path.home()) / APP_ID / "logs"


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        elif not isinstance(out.get(k), dict):     # a damaged section keeps its defaults
            out[k] = v
    return out


class Settings:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (config_dir() / "settings.json")
        self._lock = threading.RLock()
        self.data = copy.deepcopy(DEFAULTS)
        self.broken_copy: Path | None = None    # where an unreadable settings file was saved
        self.load()

    def load(self) -> None:
        with self._lock:
            if self.path.exists():
                try:
                    data = json.loads(self.path.read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        raise ValueError("not a settings file")
                    self.data = _merge(DEFAULTS, data)
                except (OSError, ValueError):
                    log.exception("settings file unreadable, using defaults: %s", self.path)
                    self.data = copy.deepcopy(DEFAULTS)
                    self._keep_broken()

    def _keep_broken(self) -> None:
        """The next save would overwrite the unreadable file: keep a copy for repairing by hand."""
        copy_path = self.path.with_name(f"{self.path.stem}-broken-{time.strftime('%Y%m%d-%H%M%S')}.json")
        try:
            shutil.copy2(self.path, copy_path)
            self.broken_copy = copy_path
        except OSError:
            log.exception("could not copy the unreadable settings file")

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)

    def get(self, dotted: str, default=None):
        with self._lock:
            node = self.data
            for part in dotted.split("."):
                if not isinstance(node, dict) or part not in node:
                    return default
                node = node[part]
            return copy.deepcopy(node)

    def set(self, dotted: str, value) -> None:
        with self._lock:
            parts = dotted.split(".")
            node = self.data
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = value

    def log_folder(self) -> Path:
        folder = self.get("log.folder") or ""
        return Path(folder) if folder else default_log_folder()
