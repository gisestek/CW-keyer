"""Finding callsigns in decoded text (FR-CORE-03)."""
from __future__ import annotations

import re

# country prefix/ + prefix + number + 1–4 letters + /suffix. The prefix is one or two letters (OH2BH),
# a letter and a digit (S51AB, E71A) or a digit and letters (9A1AA, 2E0ABC, 3DA0XY). Special event
# stations have longer numbers (OH100SRAL, DL70BUND).
CALL_RE = re.compile(r"\b(?:[A-Z0-9]{1,4}/)?(?:[A-Z]{1,2}|[A-Z][0-9]|[0-9][A-Z]{1,2})[0-9]{1,4}[A-Z]{1,4}"
                     r"(?:/[A-Z0-9]{1,4})?\b")

# things that match the pattern but are not callsigns in a CW QSO
NOT_CALLS = {"CQ", "DE", "K", "KN", "SK", "AR", "BK", "TU", "RST", "QTH", "QRZ", "QSL", "PSE",
             "5NN", "599", "73", "88", "QRP", "QRM", "QRN", "QSB", "WX", "RIG", "ANT", "HW", "UR",
             "R5NN", "S9", "OM", "YL", "ES", "GM", "GA", "GE", "TNX", "FB", "CUL", "AGN", "ABT"}
RADIO_RE = re.compile(r"(?:FT|TS|IC|TR|TM|FTDX)[0-9]{3,4}[A-Z]+")   # FT991A, TS590SG
REPORT_RE = re.compile(r"R?5NN.*")                                   # 5NN14A: report and exchange run together
LOCATOR_RE = re.compile(r"[A-R]{2}[0-9]{2}[A-X]{2}")                 # KP20LE; DL70AB is a call only after DE


def find_callsigns(text: str) -> list[tuple[int, int, str]]:
    """Returns [(start, end, call)] for likely callsigns, in order."""
    up = text.upper()
    out = []
    for m in CALL_RE.finditer(up):
        call = m.group(0)
        if RADIO_RE.fullmatch(call) or REPORT_RE.fullmatch(call):
            continue
        if LOCATOR_RE.fullmatch(call) and not re.search(r"\bDE\s+$", up[:m.start()]):
            continue
        base = call.split("/")[-1] if len(call.split("/")[-1]) > 2 else call.split("/")[0]
        if base in NOT_CALLS:
            continue
        out.append((m.start(), m.end(), call))
    return out


def likely_other_station(text: str, my_call: str = "") -> str | None:
    """Best guess for the station heard: the last callsign after DE, otherwise the first callsign."""
    up = " ".join(text.upper().split())
    mine = (my_call or "").upper()
    calls = [(s, c) for s, _, c in find_callsigns(up) if c != mine]
    after_de = [c for s, c in calls if up[:s].endswith("DE ") and (s == 3 or up[s - 4] == " ")]
    if after_de:
        return after_de[-1]
    return calls[0][1] if calls else None


def differences(a: str, b: str) -> int:
    """Edit distance: 1 = one character wrong, missing or extra (a corrected callsign, not a new one)."""
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, cb in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (ca != cb))
    return row[-1]
