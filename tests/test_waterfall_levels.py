"""Waterfall levels: a narrow CW filter must not saturate the picture (auto levels), manual levels."""
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cwstation.rx.waterfall import SpectrumProcessor  # noqa: E402

FS = 3200


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    yield QApplication.instance() or QApplication([])


def narrow_filter_audio(seconds=14):
    """Loud noise only in 525–775 Hz (radio's CW filter + AGC), keyed CW at 650 Hz ~10 dB above it."""
    rng = np.random.default_rng(1)
    n = FS * seconds
    spec = np.fft.rfft(rng.normal(size=n))
    f = np.fft.rfftfreq(n, 1 / FS)
    spec[(f < 525) | (f > 775)] *= 0.003
    noise = np.fft.irfft(spec, n)
    noise *= 0.3 / noise.std()
    t = np.arange(n) / FS
    key = ((t * 4).astype(int) % 3 != 0).astype(float)
    return noise + 0.45 * np.sin(2 * np.pi * 650 * t) * key, key


def feed(wf, x):
    sp = SpectrumProcessor(FS)
    for i in range(0, len(x), 320):
        t0, cols = sp.feed(x[i:i + 320])
        if len(cols):
            wf.add_spectrum({"t0": t0, "dt": sp.dt, "f0": sp.f0, "df": sp.df,
                             "cols": np.round(cols * 2).astype(int).tolist()})
    return sp


def levels(wf):
    """Colour index 0–255 of every pixel, [bins, time], low frequencies first."""
    data = np.stack(list(wf._cols)[-int(wf.seconds / wf._dt):], axis=1)
    black = wf.black_level()
    black = black[:, None] if isinstance(black, np.ndarray) else black
    return np.clip((data - black) / wf.range_db * 255, 0, 255)


def test_narrow_filter_does_not_saturate(qapp):
    from cwstation.gui.waterfall import WaterfallWidget

    x, key = narrow_filter_audio()
    wf = WaterfallWidget(None, 12)
    sp = feed(wf, x)
    v = levels(wf)
    b = lambda hz: int(round((hz - sp.f0) / sp.df))      # noqa: E731
    noise, signal, outside = v[b(580)], v[b(650)], v[b(1200)]
    assert np.median(noise) < 100                          # passband noise is not washed out
    assert np.percentile(signal, 90) > np.median(noise) + 60   # the CW (key down) stands out
    assert np.median(outside) < 20                         # outside the filter stays dark

    # the previous formula (one floor for the whole display, mostly the silent part) saturated
    old = np.clip((np.stack(list(wf._cols)[-800:], axis=1) - wf._floor + 6) / 45 * 255, 0, 255)
    assert np.median(old[b(580)]) == 255


def test_manual_levels_and_panel(qapp):
    from cwstation.core import i18n
    from cwstation.core.i18n import tr
    from cwstation.gui.waterfall import LevelsPanel, WaterfallWidget

    i18n.load("en")
    wf = WaterfallWidget(None, 12)
    feed(wf, narrow_filter_audio(4)[0])
    panel = LevelsPanel(wf, tr)
    got = []
    panel.changed.connect(got.append)
    panel.auto.setChecked(False)                 # manual starts from what auto showed
    assert not wf.auto and -60 < wf.floor_db < 0 and got[-1]["auto"] is False
    panel.level.setValue(-40)
    assert wf.black_level() == -40.0 and got[-1]["floor_db"] == -40.0
    panel.contrast.setValue(60)
    assert wf.range_db == 60.0
    panel.reset()
    assert wf.auto and wf.range_db == 30.0 and got[-1]["offset_db"] == -3.0
