"""Plain-language explanations for common CW abbreviations (FR-RX-10).

"QSB PLS QRS" is shown as "QSB (signal fading) PLS QRS (send slower)". Only the
text on the screen changes: the text log, the QSO fields and the ADIF log get
the text as it was sent.

The explanations are user-interface strings, keys "abbr.<ABBREVIATION>" in
cwstation/i18n/<language>.json. A key ending in "?" is the question form
("abbr.QRL?"); without one the plain form is used. To add an abbreviation, add a key.
"""
from __future__ import annotations

import re

from .callsigns import find_callsigns
from .i18n import tr

# a word with optional punctuation; the question mark may be decoded as a word of its own
WORD_RE = re.compile(r"(?P<word>[^\s?.,=+]+)(?P<q>\s*\?+)?[.,=+]*")

# the word after these is a name or a place, even if it looks like an abbreviation (OP AL, QTH GA)
BEFORE_NAMES = {"NAME", "OP", "QTH"}


def explanation(word: str, question: bool = False) -> str:
    for key in ([f"abbr.{word}?"] if question else []) + [f"abbr.{word}"]:
        s = tr(key)
        if s != key:
            return s
    return ""


class LineExplainer:
    """Explains each abbreviation once per line of the text stream.

    The text of one line arrives in pieces, so this remembers what the line already
    explained and which word came last.
    """

    def __init__(self) -> None:
        self._seen: set[str] = set()
        self._prev = ""
        self._prev_is_call = False

    def explain(self, text: str) -> list[tuple[int, str]]:
        """Returns [(position, explanation)]: insert " (explanation)" at each position, in order."""
        up = text.upper()
        calls = [(s, e) for s, e, _ in find_callsigns(up)]
        words = list(WORD_RE.finditer(up))
        out = []
        for i, m in enumerate(words):
            word, question = m["word"], bool(m["q"])
            prev, prev_is_call = self._prev, self._prev_is_call
            is_call = any(s < m.end("word") and m.start("word") < e for s, e in calls)
            self._prev, self._prev_is_call = word, is_call
            if is_call or (prev in BEFORE_NAMES and word != prev):
                continue
            if i + 1 < len(words) and words[i + 1]["word"] == word:
                continue                      # CQ CQ CQ: explain the last one
            if not self._certain(word, prev, prev_is_call):
                continue
            s = explanation(word, question)
            if s and s not in self._seen:
                self._seen.add(s)
                out.append((m.end(), s))
        return out

    @staticmethod
    def _certain(word: str, prev: str, prev_is_call: bool) -> bool:
        """Single letters and HI are explained only where they are clearly abbreviations."""
        if word == "K":
            return prev_is_call or prev in ("PSE", "PLS", "AR", "BK")
        if word == "R":
            return prev in ("", "R") or prev_is_call
        if word == "HI":
            return prev == "HI"               # HI HI = laughter, a single HI may be a greeting
        return True
