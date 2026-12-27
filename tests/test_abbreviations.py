"""Explanations of CW abbreviations in the received text (FR-RX-10)."""
import json
import time

import pytest

from test_gui import gui, qapp  # noqa: F401  (fixtures)

from cwstation.core import i18n
from cwstation.core.abbreviations import LineExplainer
from cwstation.core.resources import resource_path


@pytest.fixture(autouse=True)
def english():
    i18n.load("en")


def show(text, line=None):
    out, pos = "", 0
    for at, s in (line or LineExplainer()).explain(text):
        out += text[pos:at] + f" ({s})"
        pos = at
    return out + text[pos:]


def test_example():
    assert show("THERES SOME QSB PLS QRS") == "THERES SOME QSB (signal fading) PLS (please) QRS (send slower)"


@pytest.mark.parametrize("text, expected", [
    ("CQ CQ CQ DE OH2BH OH2BH K",
     "CQ CQ CQ (calling any station) DE (from) OH2BH OH2BH K (over, go ahead)"),
    ("QRL?", "QRL? (is the frequency in use?)"),
    ("QRL ? DE OH2BH", "QRL ? (is the frequency in use?) DE (from) OH2BH"),
    ("QRL", "QRL (frequency is busy)"),
    ("QSB?", "QSB? (signal fading)"),                     # no question form: the plain one
    ("R R FB", "R R (received OK) FB (fine, excellent)"),
    ("NAME AL ES", "NAME AL ES (and)"),
    ("NAME ES QTH GA", "NAME ES QTH (location) GA"),        # the word after NAME/QTH is a name
    ("A K E R", "A K E R"),                               # stray letters
    ("HI ALL", "HI ALL"),
    ("HI HI", "HI HI (laughter)"),
    ("QRS73 DE/P", "QRS73 DE/P"),                         # only whole words
    ("", ""),
])
def test_explained(text, expected):
    assert show(text) == expected


def test_once_per_line_across_pieces():
    line = LineExplainer()
    assert show("QRS PSE DE OH2BH", line) == "QRS (send slower) PSE (please) DE (from) OH2BH"
    assert show(" K QRS", line) == " K (over, go ahead) QRS"
    assert show("QRS") == "QRS (send slower)"             # a new line explains it again


def test_every_abbreviation_is_one_word():
    strings = json.loads(open(resource_path("cwstation/i18n/en.json"), encoding="utf-8").read())
    keys = [k[5:] for k in strings if k.startswith("abbr.")]
    assert len(keys) > 60
    assert all(k == k.upper() and " " not in k for k in keys)


def rx(station, text, t, **kw):
    station.bus.publish("rx.text", text=text, t_start=t, t_end=t + 1, own_tx=False, station=0, **kw)


def test_stream_setting_and_raw_data(gui):  # noqa: F811
    app, station, win, _ = gui
    t = time.time()
    rx(station, "OH2BH DE SM5XYZ UR RST 579", t)
    rx(station, "NAME ERIK PSE QRS", t + 1.5)
    app.processEvents()
    text = win.stream.toPlainText()
    assert "RST (signal report) 579 NAME ERIK PSE (please) QRS (send slower)" in text
    assert 'href="call:SM5XYZ"' in win.stream.toHtml()    # callsigns are still links
    f = station.qso.fields()
    assert (f["call"], f["name"].upper(), f["rst_rcvd"]) == ("SM5XYZ", "ERIK", "579")

    station.settings.set("ui.explain_abbr", False)
    rx(station, "PSE QRS QRS", t + 60)
    app.processEvents()
    assert win.stream.toPlainText().endswith("PSE QRS QRS")

    station.textlog.flush()
    log = "".join(p.read_text(encoding="utf-8") for p in station.settings.log_folder().glob("*.txt"))
    assert "PSE QRS" in log and "(" not in log


def test_settings_dialog_checkbox(gui):  # noqa: F811
    from cwstation.gui.settings_dialog import SettingsDialog

    _, station, win, _ = gui
    dlg = SettingsDialog(station.settings, win)
    assert dlg.explain_abbr.isChecked()
    dlg.explain_abbr.setChecked(False)
    dlg.apply()
    assert station.settings.get("ui.explain_abbr") is False
