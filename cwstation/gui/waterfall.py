"""Waterfall (spectrogram) display like DeepCW's: time runs left to right, frequency upwards.

Shows 100–1500 Hz, marks the band the decoder uses (400–1200 Hz), our own
transmissions (red bar at the bottom) and the current strongest tone.
"""
from __future__ import annotations

import colorsys
import datetime as dt
import time
from collections import deque

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QCheckBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QWidget

from .colors import station_color, station_marker_color

DECODE_MIN_HZ = 400
DECODE_MAX_HZ = 1200
RANGE_DB = 30.0           # default contrast: dB from black to full colour
AUTO_OFFSET_DB = -3.0     # auto: the noise floor is drawn this many dB above black (negative: noise stays dim)
MANUAL_FLOOR_DB = -90.0   # manual mode: dBFS shown as black
PASSBAND_MARGIN_DB = 12.0 # auto: bins this far below the passband noise stay dark (outside the radio's filter)
MAX_SECONDS = 30
STATION_MARK_S = 90.0     # a station marker fades away after this long without a signal
MARK_W = 11               # size of the station triangle on the right edge


def build_lut() -> np.ndarray:
    """256-entry colour map, same formula as the DeepCW web app (blue -> red/yellow)."""
    lut = np.zeros((256, 4), dtype=np.uint8)
    for v in range(256):
        t = (v / 255) ** 2.2
        r, g, b = colorsys.hls_to_rgb((220 * (1 - t)) / 360, 0.15 + 0.75 * t, 1.0)
        lut[v] = (int(b * 255), int(g * 255), int(r * 255), 255)  # QImage.Format_RGB32 is BGRA in memory
    return lut


class WaterfallWidget(QWidget):
    def __init__(self, tx_windows=None, seconds: int = 12, parent=None):
        super().__init__(parent)
        self.tx_windows = tx_windows
        self.seconds = seconds
        self.setMinimumHeight(80)
        self._lut = build_lut()
        self._cols: deque[np.ndarray] = deque()
        self._times: deque[float] = deque()
        self._dt = 0.015
        self._f0 = 100.0
        self._df = 6.25
        self._floor = -90.0
        self._bin_floor: np.ndarray | None = None   # per-frequency noise floor (auto levels)
        self.auto = True
        self.offset_db = AUTO_OFFSET_DB
        self.floor_db = MANUAL_FLOOR_DB
        self.range_db = RANGE_DB
        self._tone_hz: int | None = None
        self._tone_t = 0.0
        self._stations: list[tuple[float, int, float]] = []   # (hz, station index, last heard)
        self._image: QImage | None = None
        self._dirty = False
        self._timer = QTimer(self, interval=66)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()
        self.setToolTip("Waterfall: 100–1500 Hz. Dashed lines = decoder band 400–1200 Hz. Red bar = your transmission. Triangle on the right = the pitch a station is decoded from, in that station's text colour.")

    # -- data --
    def add_spectrum(self, m: dict) -> None:
        cols = np.asarray(m.get("cols", []), dtype=np.float32) / 2.0
        if cols.size == 0:
            return
        self._dt, self._f0, self._df = float(m["dt"]), float(m["f0"]), float(m["df"])
        t0 = float(m["t0"])
        for i, c in enumerate(cols):
            self._cols.append(c)
            self._times.append(t0 + i * self._dt)
        max_cols = int(MAX_SECONDS / self._dt) + 10
        while len(self._cols) > max_cols:
            self._cols.popleft()
            self._times.popleft()
        # noise-floor trackers (20th percentile of the newest columns): one over the whole display
        # and one per frequency bin. A steady carrier fades into the background in ~10–20 s.
        recent = cols[-min(len(cols), 20):]
        floor = float(np.percentile(recent, 20))
        self._floor += 0.1 * (floor - self._floor)
        per_bin = np.percentile(recent, 20, axis=0)
        if self._bin_floor is None or self._bin_floor.shape != per_bin.shape:
            self._bin_floor = per_bin.astype(np.float32)
        else:
            # falls quickly (a gap between CW elements is the noise), rises slowly (~10 s), so keyed
            # signals and QSB do not lift the floor but a band change or AGC step settles
            diff = per_bin - self._bin_floor
            self._bin_floor += np.where(diff < 0, 0.3, 0.01) * diff
        self._dirty = True

    def black_level(self) -> np.ndarray | float:
        """dB value drawn as black: per frequency in auto mode, one number in manual mode.

        Auto: each bin's own noise floor, so a narrow CW filter (where the whole picture used to be
        the passband's loud noise against near-silence elsewhere) shows the noise dark and the
        signals bright. Bins well below the passband noise keep the passband's level, so the part
        outside the radio's filter stays black instead of being stretched into noise.
        """
        if not self.auto:
            return self.floor_db
        if self._bin_floor is None:
            return self._floor
        passband = float(np.percentile(self._bin_floor, 95))
        return np.maximum(self._bin_floor, passband - PASSBAND_MARGIN_DB) - self.offset_db

    def set_levels(self, auto: bool | None = None, offset_db: float | None = None,
                   floor_db: float | None = None, range_db: float | None = None) -> None:
        if auto is not None:
            self.auto = bool(auto)
        if offset_db is not None:
            self.offset_db = float(offset_db)
        if floor_db is not None:
            self.floor_db = float(floor_db)
        if range_db is not None:
            self.range_db = max(10.0, float(range_db))
        self._dirty = True

    def set_tone(self, hz: int | None) -> None:
        self._tone_hz, self._tone_t = hz, time.time()

    def set_stations(self, stations) -> None:
        """Decoded stations as (pitch_hz, station index, last heard time)."""
        self._stations = list(stations)

    def set_seconds(self, seconds: int) -> None:
        self.seconds = seconds
        self._dirty = True

    def clear(self) -> None:
        self._cols.clear()
        self._times.clear()
        self._dirty = True

    # -- drawing --
    def _refresh(self) -> None:
        if self._dirty:
            self._build_image()
        self.update()  # repaint anyway: the TX bar and time axis move

    def _build_image(self) -> None:
        self._dirty = False
        n = int(self.seconds / self._dt)
        if not self._cols:
            self._image = None
            return
        cols = list(self._cols)[-n:]
        data = np.stack(cols, axis=1)  # [bins, time]
        black = self.black_level()
        if isinstance(black, np.ndarray):
            black = black[:, None]
        vals = np.clip((data - black) / self.range_db * 255, 0, 255).astype(np.uint8)
        vals = vals[::-1, :]  # high frequencies on top
        if vals.shape[1] < n:  # pad the left side (older than available data) with background
            pad = np.zeros((vals.shape[0], n - vals.shape[1]), dtype=np.uint8)
            vals = np.concatenate([pad, vals], axis=1)
        rgba = np.ascontiguousarray(self._lut[vals])
        h, w = rgba.shape[:2]
        self._image = QImage(rgba.data, w, h, 4 * w, QImage.Format_RGB32).copy()

    def _y_for_hz(self, hz: float, rect: QRectF, bins: int) -> float:
        frac = (hz - self._f0) / (bins * self._df)
        return rect.bottom() - frac * rect.height()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        r = QRectF(self.rect())
        axis_w = 38
        plot = QRectF(r.left() + axis_w, r.top(), r.width() - axis_w, r.height() - 14)
        p.fillRect(r, QColor(12, 13, 16))
        bins = len(self._cols[0]) if self._cols else int((1500 - 100) / self._df)
        if self._image is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            p.drawImage(plot, self._image)

        now = self._times[-1] + self._dt if self._times else time.time()
        t_left = now - self.seconds
        x_of = lambda t: plot.left() + (t - t_left) / self.seconds * plot.width()

        # decoder band
        pen = QPen(QColor(255, 255, 255, 110), 1, Qt.DashLine)
        p.setPen(pen)
        for hz in (DECODE_MIN_HZ, DECODE_MAX_HZ):
            y = self._y_for_hz(hz, plot, bins)
            p.drawLine(int(plot.left()), int(y), int(plot.right()), int(y))

        # frequency labels
        p.setPen(QColor(190, 190, 190))
        f = p.font()
        f.setPointSize(8)
        p.setFont(f)
        for hz in (400, 800, 1200):
            y = self._y_for_hz(hz, plot, bins)
            p.drawText(QRectF(r.left(), y - 7, axis_w - 4, 14), Qt.AlignRight | Qt.AlignVCenter, str(hz))

        # own transmissions
        if self.tx_windows is not None:
            for s, e in self.tx_windows.windows(t_left):
                x0 = max(plot.left(), x_of(s))
                x1 = min(plot.right(), x_of(e if e is not None else now))
                if x1 > x0:
                    p.fillRect(QRectF(x0, plot.bottom() - 5, x1 - x0, 5), QColor(231, 76, 60))
                    p.fillRect(QRectF(x0, plot.top(), x1 - x0, plot.height() - 5), QColor(231, 76, 60, 28))

        # time ticks every 5 s
        p.setPen(QColor(170, 170, 170))
        step = 5 if self.seconds <= 18 else 10
        first = int(t_left // step + 1) * step
        for t in range(first, int(now) + 1, step):
            x = x_of(t)
            p.drawLine(int(x), int(plot.bottom()), int(x), int(plot.bottom() + 3))
            label = dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%H:%M:%S")
            p.drawText(QRectF(x - 30, plot.bottom() + 1, 60, 13), Qt.AlignCenter, label)

        # live strongest tone: a short white tick on the left edge
        if self._tone_hz and time.time() - self._tone_t < 2 and 100 <= self._tone_hz <= 1500:
            y = self._y_for_hz(self._tone_hz, plot, bins)
            p.setPen(QPen(QColor(255, 255, 255, 200), 2))
            p.drawLine(int(plot.left()), int(y), int(plot.left() + 7), int(y))

        # decoded stations: on the right edge, a triangle in the same colour as
        # that station's text, at the pitch its characters are decoded from
        now_s = time.time()
        for hz, index, heard in self._stations:
            if not hz or now_s - heard > STATION_MARK_S:
                continue
            y = self._y_for_hz(hz, plot, bins)
            fill = QColor(station_color(index))
            faint = QColor(station_marker_color(index))
            faint.setAlpha(70)
            right = plot.right() - 2
            p.setPen(QPen(faint, 1, Qt.DotLine))
            p.drawLine(int(plot.left() + 8), int(y), int(right - MARK_W), int(y))
            tri = QPolygonF([QPointF(right, y - MARK_W / 2),
                             QPointF(right, y + MARK_W / 2),
                             QPointF(right - MARK_W, y)])
            p.setPen(QPen(QColor(255, 255, 255, 235), 1))
            p.setBrush(fill)
            p.drawPolygon(tri)
            p.setBrush(Qt.NoBrush)
        p.end()


class LevelsPanel(QWidget):
    """Waterfall levels: Auto, level (brightness) and contrast. Opened from the toolbar or a right click."""

    changed = Signal(dict)    # {auto, offset_db, floor_db, range_db}

    def __init__(self, wf: WaterfallWidget, tr, parent=None):
        super().__init__(parent)
        self.wf, self.tr = wf, tr
        f = QFormLayout(self)
        f.setContentsMargins(10, 8, 10, 8)
        self.auto = QCheckBox(tr("wf.auto"))
        self.auto.setToolTip(tr("wf.auto.tip"))
        f.addRow(self.auto)
        self.level = QSlider(Qt.Horizontal)
        self.level.setMinimumWidth(180)
        self.level_val = QLabel()
        self.level_val.setMinimumWidth(64)
        row = QHBoxLayout(); row.addWidget(self.level, 1); row.addWidget(self.level_val)
        self.level_label = QLabel(tr("wf.level"))
        f.addRow(self.level_label, row)
        self.contrast = QSlider(Qt.Horizontal, minimum=15, maximum=80)
        self.contrast_val = QLabel()
        row = QHBoxLayout(); row.addWidget(self.contrast, 1); row.addWidget(self.contrast_val)
        f.addRow(tr("wf.contrast"), row)
        self.contrast.setToolTip(tr("wf.contrast.tip"))
        reset = QPushButton(tr("wf.reset"))
        reset.clicked.connect(self.reset)
        f.addRow(reset)
        self.sync()
        self.auto.toggled.connect(self._auto_toggled)
        self.level.valueChanged.connect(self._emit)
        self.contrast.valueChanged.connect(self._emit)

    def sync(self) -> None:
        """Show the waterfall's current values."""
        for w in (self.auto, self.level, self.contrast):
            w.blockSignals(True)
        self.auto.setChecked(self.wf.auto)
        self._level_range()
        self.level.setValue(int(round(self.wf.offset_db if self.wf.auto else self.wf.floor_db)))
        self.contrast.setValue(int(round(self.wf.range_db)))
        for w in (self.auto, self.level, self.contrast):
            w.blockSignals(False)
        self._labels()

    def _level_range(self) -> None:
        if self.auto.isChecked():
            # how far above black the noise is drawn: higher = brighter background
            self.level.setRange(-20, 30)
            self.level.setToolTip(self.tr("wf.level.auto.tip"))
        else:
            # the dBFS value drawn as black: lower = brighter picture
            self.level.setRange(-130, -20)
            self.level.setToolTip(self.tr("wf.level.manual.tip"))

    def _labels(self) -> None:
        v = self.level.value()
        self.level_val.setText(f"{v:+d} dB" if self.auto.isChecked() else f"{v} dBFS")
        self.contrast_val.setText(f"{self.contrast.value()} dB")

    def _auto_toggled(self, on: bool) -> None:
        self.level.blockSignals(True)
        self._level_range()
        if on:
            self.level.setValue(int(round(self.wf.offset_db)))
        else:
            # start manual mode from what auto mode showed, so the picture does not jump
            black = self.wf.black_level()
            start = float(np.median(black)) if isinstance(black, np.ndarray) else float(black)
            self.level.setValue(int(round(start)))
        self.level.blockSignals(False)
        self._emit()

    def reset(self) -> None:
        self.wf.set_levels(auto=True, offset_db=AUTO_OFFSET_DB, range_db=RANGE_DB)
        self.sync()
        self._emit()

    def _emit(self) -> None:
        self._labels()
        values = {"auto": self.auto.isChecked(), "range_db": float(self.contrast.value())}
        values["offset_db" if values["auto"] else "floor_db"] = float(self.level.value())
        self.wf.set_levels(**values)
        self.changed.emit({"auto": self.wf.auto, "offset_db": self.wf.offset_db,
                           "floor_db": self.wf.floor_db, "range_db": self.wf.range_db})
