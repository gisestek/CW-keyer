"""Main window: one text stream for RX and TX, input line, macros, STOP."""
from __future__ import annotations

import copy
import datetime as dt
import math
import time

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont, QFontDatabase, QKeySequence, QShortcut, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar,
    QMenu, QPushButton, QSizePolicy, QSpinBox, QSplitter, QTextEdit, QToolButton, QVBoxLayout, QWidget,
    QWidgetAction,
)

from .. import APP_NAME, __version__
from ..app import Station
from ..core.abbreviations import LineExplainer
from ..core.adif import band_for
from ..core.callsigns import find_callsigns
from ..core.i18n import tr
from ..core.macros import active_macros, expand_known, macro_keys
from .call_panel import CallPanel
from .colors import station_color
from .waterfall import LevelsPanel, WaterfallWidget

RX_COLOR = QColor("#1b1b1b")
TX_COLOR = QColor("#c0392b")
TIME_COLOR = QColor("#8a8a8a")
REF_COLOR = QColor("#7d8a96")
CALL_COLOR = QColor("#1f6fb2")
ABBR_COLOR = QColor("#7d8a96")
TX_PREFIX_W = 14          # "HH:MM:SSZ TX  "
TX_REF_LAG_S = 1.0        # decoded sidetone may be timed slightly before the first echo
NOTE_COLOR = QColor("#b9770e")
MAX_BLOCKS = 5000
TUNE_ARM_MS = 3000        # the second TUNE click must come within this time


class ClickableLabel(QLabel):
    """A label that acts as a button (the keyer chip opens the keyer's settings page)."""

    clicked = Signal()

    def __init__(self, text: str = ""):
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class BusBridge(QObject):
    """Delivers bus messages to the GUI thread."""

    message = Signal(dict)

    def __init__(self, bus):
        super().__init__()
        bus.subscribe("*", self.message.emit)


class MainWindow(QMainWindow):
    def __init__(self, station: Station):
        super().__init__()
        self.station = station
        self.settings = station.settings
        self.bus = station.bus
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self._last_kind: str | None = None   # kind of the last line in the stream: RX, TX, NOTE
        self._rx_block = None
        self._rx_last_t = 0.0
        self._rx_explainer = LineExplainer()  # abbreviations explained on the current RX line
        self._tx_blocks: list[dict] = []     # {start, last, tx: QTextBlock, ref: QTextBlock|None}
        self._cur_tx: dict | None = None
        self._queued = ""
        self._tx_busy = False
        self._rx_station = 0                 # station whose text the current RX line holds
        self._rx_wpm: float | None = None    # last measured speed of the other station
        self._stations: dict[int, tuple[float, float]] = {}   # index -> (pitch Hz, last heard)
        self._rx_rst: tuple[str, float] | None = None          # suggested report and its SNR
        self._keyer_info: dict = {}          # last keyer.status: host, fw, version
        self._contest: dict = {}             # last contest.state

        self._build_ui()
        self._build_menu()
        self._restore_geometry()

        self.bridge = BusBridge(self.bus)
        self.bridge.message.connect(self._on_message)
        self._show_contest(self.station.contest.state())
        if self.settings.broken_copy:
            self._note(tr("settings.broken", path=str(self.settings.broken_copy)))

        self._wpm_timer = QTimer(self, singleShot=True, interval=250)
        self._wpm_timer.timeout.connect(lambda: self.bus.publish("tx.set", wpm=self.wpm.value()))
        # TUNE button state: released when the keyer reports idle, on STOP, or at the latest by this timer
        self._tune_timer = QTimer(self, singleShot=True)
        self._tune_timer.timeout.connect(lambda: self._set_tune_state("idle"))
        self._tune_arm_timer = QTimer(self, singleShot=True, interval=TUNE_ARM_MS)
        self._tune_arm_timer.timeout.connect(lambda: self._tune_state == "armed" and self._set_tune_state("idle"))
        self._set_tune_state("idle")
        # a callsign picked up from the decoded text is looked up once it has stayed put for a moment
        self._lookup_timer = QTimer(self, singleShot=True, interval=1500)
        self._lookup_timer.timeout.connect(self._auto_lookup)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(6)

        self.sim_banner = QLabel(tr("keyer.simulated"))
        self.sim_banner.setAlignment(Qt.AlignCenter)
        self.sim_banner.setStyleSheet("background:#f4d03f;color:#000;font-weight:bold;padding:4px;")
        self.sim_banner.setVisible(self.station.sim_keyer)
        root.addWidget(self.sim_banner)
        self._build_update_bar(root)

        top = QHBoxLayout()
        self.keyer_label = ClickableLabel(tr("keyer.disconnected"))
        self.keyer_label.setStyleSheet(self._chip("#922b21"))
        self.keyer_label.clicked.connect(self._open_keyer_page)
        self._update_keyer_tip()
        top.addWidget(self.keyer_label)
        self.tx_lamp = QLabel(tr("tx.idle"))
        self.tx_lamp.setAlignment(Qt.AlignCenter)
        self.tx_lamp.setMinimumWidth(56)
        self._set_tx_lamp(False)
        top.addWidget(self.tx_lamp)
        top.addStretch(1)
        top.addWidget(QLabel(tr("tx.wpm")))
        self.wpm = QSpinBox(minimum=5, maximum=50, value=int(self.settings.get("keyer.wpm", 20)))
        self.wpm.setMinimumWidth(70)
        self.wpm.valueChanged.connect(lambda _: self._wpm_timer.start())
        self.wpm.valueChanged.connect(lambda _: self._update_airtime())
        top.addWidget(self.wpm)
        self.match_btn = QPushButton(tr("rx.match"))
        self.match_btn.setToolTip(tr("rx.match.tip"))
        self.match_btn.setEnabled(False)
        self.match_btn.clicked.connect(self._match_speed)
        top.addWidget(self.match_btn)
        self.rx_info = QLabel("")
        self.rx_info.setMinimumWidth(170)
        self.rx_info.setToolTip(tr("rx.info.tip"))
        self.rx_info.setStyleSheet("color:#5a5a5a;")
        top.addWidget(self.rx_info)
        top.addSpacing(16)
        top.addWidget(QLabel(tr("wf.label")))
        self.wf_seconds = QComboBox()
        for sec in (6, 12, 18, 30):
            self.wf_seconds.addItem(f"{sec} s", sec)
        self.wf_seconds.setCurrentIndex(max(0, self.wf_seconds.findData(int(self.settings.get("ui.waterfall_seconds", 12)))))
        top.addWidget(self.wf_seconds)
        self.wf_levels_btn = QToolButton(text=tr("wf.levels"))
        self.wf_levels_btn.setToolTip(tr("wf.levels.tip"))
        self.wf_levels_btn.setPopupMode(QToolButton.InstantPopup)
        self.wf_levels_btn.setFocusPolicy(Qt.NoFocus)
        top.addWidget(self.wf_levels_btn)
        top.addSpacing(12)
        self.freq_label = QLabel(tr("qso.freq"))        # the CAT chip takes its place when the radio is controlled
        top.addWidget(self.freq_label)
        # radio control (FR-CORE-12): status chip, then the frequency (from the radio when connected)
        self.rig_label = ClickableLabel("CAT")
        self.rig_label.clicked.connect(lambda: self._open_settings("rig"))
        self.rig_label.setVisible(bool(self.settings.get("rig.enabled", False)))
        self._rig_connected = False
        self._set_rig_chip("off")
        top.addWidget(self.rig_label)
        self.freq = QDoubleSpinBox(minimum=0.0, maximum=1300.0, decimals=5, singleStep=0.001,
                                   value=float(self.settings.get("qso.freq_mhz") or 0))
        self.freq.setSuffix(" MHz")
        self.freq.setMinimumWidth(124)
        self.freq.setKeyboardTracking(False)      # typing does not QSY the radio digit by digit
        self.freq.valueChanged.connect(self._freq_changed)
        top.addWidget(self.freq)
        self.band_label = QLabel(band_for(self.freq.value()) or "–")
        self.band_label.setMinimumWidth(38)
        top.addWidget(self.band_label)
        self.rig_mode = QLabel("")
        self.rig_mode.setStyleSheet("color:#5a5a5a;")
        top.addWidget(self.rig_mode)
        self.zero_btn = QPushButton(tr("rig.zero"))
        self.zero_btn.setFocusPolicy(Qt.NoFocus)
        self.zero_btn.setToolTip(tr("rig.zero.tip"))
        self.zero_btn.clicked.connect(self._zero_beat)
        self.zero_btn.setMaximumWidth(56)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=self._zero_beat, context=Qt.ApplicationShortcut)
        top.addWidget(self.zero_btn)
        self.narrow_btn = QPushButton(tr("rig.narrow"))
        self.narrow_btn.setCheckable(True)
        self.narrow_btn.setFocusPolicy(Qt.NoFocus)
        self.narrow_btn.clicked.connect(self._toggle_narrow)
        self.narrow_btn.setMaximumWidth(64)
        top.addWidget(self.narrow_btn)
        self._zb: tuple[float, float | None] | None = None    # (tone Hz, delta Hz) of the worked station
        self._update_rig_widgets()
        # TUNE next to the frequency: first click arms it, a second click within TUNE_ARM_MS keys the carrier
        self.tune_btn = QPushButton(tr("tx.tune"))
        self.tune_btn.setFocusPolicy(Qt.NoFocus)
        self.tune_btn.setMinimumWidth(78)
        self.tune_btn.setToolTip(tr("tx.tune.tip", s=self.settings.get("keyer.tune_s", 5)))
        self.tune_btn.clicked.connect(self._tune_clicked)
        QShortcut(QKeySequence("Ctrl+T"), self, activated=self.tune_btn.click, context=Qt.ApplicationShortcut)
        top.addWidget(self.tune_btn)
        root.addLayout(top)

        mono = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        mono.setPointSize(int(self.settings.get("ui.font_size", 13)))
        self.stream = QTextEdit(readOnly=True)
        self.stream.setFont(mono)
        self.stream.document().setMaximumBlockCount(MAX_BLOCKS)
        self.stream.setLineWrapMode(QTextEdit.WidgetWidth)
        self.stream.setMouseTracking(True)
        self.stream.mouseReleaseEvent = self._stream_clicked
        self.waterfall = WaterfallWidget(self.station.tx_windows, int(self.wf_seconds.currentData()))
        self.wf_seconds.currentIndexChanged.connect(self._wf_seconds_changed)
        self.waterfall.set_levels(auto=bool(self.settings.get("ui.wf_auto", True)),
                                  offset_db=float(self.settings.get("ui.wf_offset_db", -3.0)),
                                  floor_db=float(self.settings.get("ui.wf_floor_db", -90.0)),
                                  range_db=float(self.settings.get("ui.wf_range_db", 30.0)))
        # levels: the toolbar button and a right click on the waterfall open the same panel
        self.wf_levels = LevelsPanel(self.waterfall, tr)
        self.wf_levels.changed.connect(self._wf_levels_changed)
        self.wf_levels_menu = QMenu(self)
        act = QWidgetAction(self.wf_levels_menu)
        act.setDefaultWidget(self.wf_levels)
        self.wf_levels_menu.addAction(act)
        self.wf_levels_menu.aboutToShow.connect(self.wf_levels.sync)
        self.wf_levels_btn.setMenu(self.wf_levels_menu)
        self.waterfall.setContextMenuPolicy(Qt.CustomContextMenu)
        self.waterfall.customContextMenuRequested.connect(
            lambda pos: self.wf_levels_menu.popup(self.waterfall.mapToGlobal(pos)))
        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.addWidget(self.waterfall)
        # decoded text usually fills only the left part of the window: callsign details on the right
        self.call_panel = CallPanel(self.settings)
        self.call_panel.use_in_qso.connect(self._use_qrz_in_qso)
        self.call_panel.lookup_requested.connect(lambda c: self.station.qrz.lookup(c))
        self.call_split = QSplitter(Qt.Horizontal)
        self.call_split.setHandleWidth(4)
        self.call_split.addWidget(self.stream)
        self.call_split.addWidget(self.call_panel)
        self.call_split.setStretchFactor(0, 1)
        self.call_split.setStretchFactor(1, 0)
        self.call_split.setCollapsible(0, False)
        csizes = self.settings.get("ui.call_splitter")
        self.call_split.setSizes(csizes if isinstance(csizes, list) and len(csizes) == 2 else [700, 270])
        self.call_panel.setVisible(bool(self.settings.get("ui.call_panel", True)))
        self.splitter.addWidget(self.call_split)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        sizes = self.settings.get("ui.splitter")
        self.splitter.setSizes(sizes if isinstance(sizes, list) and len(sizes) == 2 else [170, 400])
        root.addWidget(self.splitter, 1)

        self.pending = QLabel("")
        self.pending.setFont(mono)
        self.pending.setStyleSheet("color:#7f8c8d;font-style:italic;")
        self.pending.setMinimumHeight(mono.pointSize() * 2)
        root.addWidget(self.pending)

        self.queue_label = QLabel("")
        self.queue_label.setFont(mono)
        self.queue_label.setStyleSheet("color:#c0392b;")
        root.addWidget(self.queue_label)

        qso_row = QHBoxLayout()
        self.qso_fields = {}
        self.qso_labels = {}
        for name, width in (("call", 110), ("name", 90), ("qth", 110), ("rst_sent", 50), ("rst_rcvd", 50),
                            ("exch", 110)):
            label = QLabel(tr(f"qso.{name}"))
            qso_row.addWidget(label)
            edit = QLineEdit()
            edit.setMaximumWidth(width)
            edit.editingFinished.connect(lambda n=name: self._qso_field_edited(n))
            edit.returnPressed.connect(lambda n=name: self._qso_field_return(n))
            qso_row.addWidget(edit)
            self.qso_fields[name] = edit
            self.qso_labels[name] = label
        self.qso_fields["exch"].setToolTip(tr("contest.exch.tip"))
        self.qso_clear = QPushButton(tr("qso.clear"))
        self.qso_clear.clicked.connect(lambda: self.station.qso.clear())
        qso_row.addWidget(self.qso_clear)
        # contest mode (FR-CORE-11): Run/S&P, next serial number, dupe, QSO count and rate
        self.dupe_label = QLabel(tr("contest.dupe"))
        self.dupe_label.setStyleSheet(self._chip("#c0392b"))
        self.dupe_label.setToolTip(tr("contest.dupe.tip"))
        qso_row.addWidget(self.dupe_label)
        qso_row.addStretch(1)
        self.contest_mode_btn = QPushButton("RUN")
        self.contest_mode_btn.setFocusPolicy(Qt.NoFocus)
        self.contest_mode_btn.setMinimumWidth(64)
        self.contest_mode_btn.setToolTip(tr("contest.mode.tip"))
        self.contest_mode_btn.clicked.connect(self._toggle_contest_mode)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self._toggle_contest_mode, context=Qt.ApplicationShortcut)
        qso_row.addWidget(self.contest_mode_btn)
        self.contest_nr = QLabel("")
        self.contest_nr.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.contest_nr.setToolTip(tr("contest.nr.tip"))
        qso_row.addWidget(self.contest_nr)
        self.contest_stats = QLabel("")
        self.contest_stats.setStyleSheet("color:#5a5a5a;")
        qso_row.addWidget(self.contest_stats)
        self.contest_widgets = (self.contest_mode_btn, self.contest_nr, self.contest_stats)
        root.addLayout(qso_row)

        bottom = QHBoxLayout()
        left = QVBoxLayout()
        self.input = QLineEdit(placeholderText=tr("tx.input.placeholder"))
        big = QFont(mono)
        big.setPointSize(mono.pointSize() + 2)
        self.input.setFont(big)
        self.input.returnPressed.connect(self._send_input)
        self.input.textChanged.connect(self._update_airtime)
        input_row = QHBoxLayout()
        input_row.addWidget(self.input, 1)
        # time on air / limit for one message; red when the text would be refused
        self.airtime = QLabel()
        self.airtime.setFont(mono)
        self.airtime.setToolTip(tr("tx.airtime.tip"))
        input_row.addWidget(self.airtime)
        left.addLayout(input_row)
        macro_row = QHBoxLayout()
        self.macro_buttons = {}
        keys = set((self.settings.get("macros") or {}).keys()) | set((self.settings.get("contest.macros") or {}).keys())
        for key in macro_keys(keys):
            btn = QPushButton(key)
            btn.clicked.connect(lambda _=False, k=key: self._send_macro(k))
            # right click (or Shift+F-key): copy the macro into the input line to edit it before sending
            btn.setContextMenuPolicy(Qt.CustomContextMenu)
            btn.customContextMenuRequested.connect(lambda _pos, k=key: self._edit_macro(k))
            QShortcut(QKeySequence(key), self, activated=lambda k=key: self._send_macro(k),
                      context=Qt.ApplicationShortcut)
            QShortcut(QKeySequence(f"Shift+{key}"), self, activated=lambda k=key: self._edit_macro(k),
                      context=Qt.ApplicationShortcut)
            macro_row.addWidget(btn)
            self.macro_buttons[key] = btn
        self.cq_button = QPushButton(tr("cq.button"))
        self.cq_button.setCheckable(True)
        self.cq_button.clicked.connect(lambda _: self.station.cq.toggle())
        macro_row.addWidget(self.cq_button)
        self.log_button = QPushButton(tr("qso.log_button"))
        self.log_button.clicked.connect(self._log_qso)
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self._log_qso, context=Qt.ApplicationShortcut)
        macro_row.addWidget(self.log_button)
        macro_row.addStretch(1)
        left.addLayout(macro_row)
        self._refresh_macro_buttons()
        bottom.addLayout(left, 1)

        self.stop_btn = QPushButton(tr("tx.stop"))
        self.stop_btn.setMinimumSize(120, 80)
        self.stop_btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.stop_btn.setStyleSheet(
            "QPushButton{background:#c0392b;color:white;font-size:18px;font-weight:bold;border-radius:6px;}"
            "QPushButton:pressed{background:#922b21;}")
        self.stop_btn.setFocusPolicy(Qt.NoFocus)
        self.stop_btn.clicked.connect(lambda: self._stop("button"))
        bottom.addWidget(self.stop_btn)
        root.addLayout(bottom)

        # Esc works from any field (SR-01)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=lambda: self._stop("esc"),
                  context=Qt.ApplicationShortcut)

        self.setCentralWidget(central)

        sb = self.statusBar()
        self.level_bar = QProgressBar(minimum=-60, maximum=0, value=-60, textVisible=False)
        self.level_bar.setFixedWidth(160)
        self.level_bar.setFixedHeight(12)
        sb.addPermanentWidget(self.level_bar)
        self.level_label = QLabel("")
        sb.addPermanentWidget(self.level_label)
        self.level_warn = QLabel("")
        sb.addPermanentWidget(self.level_warn)
        sep = QFrame(frameShape=QFrame.VLine)
        sb.addPermanentWidget(sep)
        self.audio_label = QLabel(tr("rx.no_audio"))
        sb.addPermanentWidget(self.audio_label)

        self.input.setFocus()

    def _build_menu(self) -> None:
        m = self.menuBar().addMenu(APP_NAME)
        act = QAction(tr("menu.settings"), self, triggered=self._open_settings, shortcut=QKeySequence("Ctrl+,"))
        m.addAction(act)
        m.addAction(QAction(tr("menu.open_log"), self, triggered=self._open_log))
        self.call_panel_action = QAction(tr("menu.call_panel"), self, checkable=True,
                                         checked=self.call_panel.isVisible(), shortcut=QKeySequence("Ctrl+K"))
        self.call_panel_action.toggled.connect(self._toggle_call_panel)
        m.addAction(self.call_panel_action)
        m.addSeparator()
        self.contest_action = QAction(tr("menu.contest"), self, checkable=True,
                                      checked=self.station.contest.enabled(), shortcut=QKeySequence("Ctrl+Shift+C"))
        self.contest_action.toggled.connect(self._set_contest)
        m.addAction(self.contest_action)
        m.addAction(QAction(tr("menu.contest_settings"), self, triggered=lambda: self._open_settings("contest")))
        m.addSeparator()
        m.addAction(QAction(tr("menu.check_updates"), self,
                            triggered=lambda: self.station.updater.check(manual=True)))
        m.addAction(QAction(tr("menu.about"), self, triggered=self._about))
        m.addAction(QAction("Exit", self, triggered=self.close, shortcut=QKeySequence.Quit))

    @staticmethod
    def _chip(bg: str) -> str:
        return f"background:{bg};color:white;padding:3px 8px;border-radius:4px;font-weight:bold;"

    def _set_tx_lamp(self, on: bool) -> None:
        self.tx_lamp.setText(tr("tx.lamp") if on else tr("tx.idle"))
        self.tx_lamp.setStyleSheet(self._chip("#e74c3c" if on else "#7f8c8d"))

    # ------------------------------------------------------------------ actions
    def _send_input(self) -> None:
        text = self.input.text()
        if not text.strip():
            if self.station.contest.enabled():
                self._contest_enter()
            return
        if self._wpm_timer.isActive():  # a speed change still waiting: apply it first, so the
            self._wpm_timer.stop()      # length check and the keyer use the same WPM
            self.bus.publish("tx.set", wpm=self.wpm.value())
        p = self.station.tx.prepare(text)
        self.bus.publish("tx.send", text=text)
        if p["seconds"] <= p["limit"]:
            self.input.clear()   # too long: TX refuses it, the text stays here to be shortened

    @staticmethod
    def _mmss(seconds: float) -> str:
        s = int(math.ceil(seconds - 1e-6))
        return f"{s // 60}:{s % 60:02d}"

    def _update_airtime(self) -> None:
        text = self.input.text()
        if not text.strip():
            self.airtime.clear()
            return
        p = self.station.tx.prepare(text, self.wpm.value())
        over = p["seconds"] > p["limit"]
        self.airtime.setText(f"{self._mmss(p['seconds'])} / {self._mmss(p['limit'])}")
        self.airtime.setStyleSheet("color:#e74c3c; font-weight:bold;" if over else "color:#7f8c8d;")

    def _send_macro(self, key: str) -> None:
        self._apply_pending_wpm()
        self.station.send_macro(key)

    def _apply_pending_wpm(self) -> None:
        if self._wpm_timer.isActive():
            self._wpm_timer.stop()
            self.bus.publish("tx.set", wpm=self.wpm.value())

    def _edit_macro(self, key: str) -> None:
        """Right click on a macro: put its text in the input line, variables filled in where known,
        so it can be edited (a greeting before DE, a repeat) and sent with Enter."""
        text = ((active_macros(self.settings).get(key) or {}).get("text") or "").strip()
        if not text:
            return
        text = expand_known(text, self.station.tx.variables())
        cur = self.input.text()
        if cur.strip():
            pos = self.input.cursorPosition()
            before, after = cur[:pos], cur[pos:]
            joined = (before.rstrip() + " " if before.strip() else "") + text
            self.input.setText(joined + (" " + after.lstrip() if after.strip() else ""))
            self.input.setCursorPosition(len(joined))
        else:
            self.input.setText(text)
            # the usual edit is a word before "DE <my call>": put the cursor there, otherwise at the end
            idx = text.upper().rfind(" DE ")
            self.input.setCursorPosition(idx if idx >= 0 else len(text))
        self.input.setFocus()
        self.statusBar().showMessage(tr("macro.copied", fkey=key), 4000)

    def _refresh_macro_buttons(self) -> None:
        """Labels and tooltips from the active set; keys the set does not use are hidden."""
        active = active_macros(self.settings)
        for key, btn in self.macro_buttons.items():
            m = active.get(key) or {}
            btn.setText(f"{key}  " + m.get("label", "").replace("&", "&&"))   # "S&P" is not a mnemonic
            btn.setToolTip(tr("macro.tip", text=m.get("text", ""), fkey=key))
            btn.setVisible(bool(m.get("text")))

    def _set_tune_state(self, state: str) -> None:
        """idle -> armed ("Sure?") -> on (carrier). Only the keyer's answer (tx.tuning) turns it on."""
        self._tune_state = state
        if state == "armed":
            self.tune_btn.setText(tr("tx.tune.confirm"))
            self.tune_btn.setStyleSheet("QPushButton{background:#f4d03f;color:#000;font-weight:bold;}")
            self._tune_arm_timer.start()
        elif state == "on":
            self.tune_btn.setText(tr("tx.tune.on"))
            self.tune_btn.setStyleSheet("QPushButton{background:#e74c3c;color:white;font-weight:bold;}")
            self._tune_arm_timer.stop()
        else:
            self.tune_btn.setText(tr("tx.tune"))
            self.tune_btn.setStyleSheet("")
            self._tune_arm_timer.stop()
            self._tune_timer.stop()

    def _tune_clicked(self) -> None:
        """TUNE needs two clicks; while tuning, one click stops it (FR-TX-08)."""
        if self._tune_state == "on":
            self._stop("tune")
            self._set_tune_state("idle")
        elif self._tune_state == "idle":
            self._set_tune_state("armed")
        else:
            self._set_tune_state("idle")          # "on" only when the keyer accepted it (tx.tuning)
            if self.cq_button.isChecked():
                self.station.cq.stop("manual")
            self.bus.publish("tx.tune")

    def _stop(self, source: str) -> None:
        if getattr(self, "_tune_state", "idle") == "armed":
            self._set_tune_state("idle")
        self.bus.publish("tx.stop", reason=source)

    def _freq_changed(self, value: float) -> None:
        self.band_label.setText(band_for(value) or "–")
        self.settings.set("qso.freq_mhz", round(value, 5))
        if self.call_panel.call and self.call_panel.worked.isVisible():
            self._show_worked(self.call_panel.call)        # "new on this band" follows the band
        if self.station.contest.enabled():
            self.station.contest.publish()                  # dupes are per band
        if self._rig_connected and not self._freq_from_rig:
            self.bus.publish("rig.set", freq_hz=int(round(value * 1e6)))

    # ------------------------------------------------------------------ radio (FR-CORE-12)
    _freq_from_rig = False

    def _set_rig_chip(self, state: str, msg: str = "") -> None:
        host = f"{self.settings.get('rig.host', '')}:{self.settings.get('rig.port', '')}"
        color = {"connected": "#1e8449", "connecting": "#b9770e"}.get(state, "#922b21")
        self.rig_label.setStyleSheet(self._chip(color))
        via = tr(f"rig.via.{self.station.rig.kind()}")
        tip = tr(f"rig.status.{state}", host=host, via=via) + (f"\n{msg}" if msg else "") + "\n" + tr("rig.click")
        self.rig_label.setToolTip(tip)

    def _update_rig_widgets(self) -> None:
        on = bool(self.settings.get("rig.enabled", False))
        self.rig_label.setVisible(on)
        for w in (self.rig_mode, self.zero_btn, self.narrow_btn):
            w.setVisible(on)
        self.freq_label.setVisible(not on)
        self.zero_btn.setEnabled(self._rig_connected and self._zb is not None)
        self.narrow_btn.setEnabled(self._rig_connected)
        self.narrow_btn.setToolTip(tr("rig.narrow.tip", hz=self.settings.get("rig.narrow_hz", 300)))
        if not self._rig_connected:
            self.rig_mode.setText("")

    def _show_rig_state(self, m: dict) -> None:
        mhz = (m.get("freq_hz") or 0) / 1e6
        if mhz and abs(mhz - self.freq.value()) > 5e-6:
            self._freq_from_rig = True
            try:
                self.freq.setValue(mhz)
            finally:
                self._freq_from_rig = False
        mode, pb = m.get("mode", ""), int(m.get("passband_hz") or 0)
        self.rig_mode.setText(f"{mode} {pb}" if pb else mode)
        self.rig_mode.setToolTip(tr("rig.mode.tip", mode=mode, pb=pb))
        narrow = 0 < pb <= int(self.settings.get("rig.narrow_hz", 300) or 300)
        self.narrow_btn.setChecked(narrow)

    def _zero_beat(self) -> None:
        """Move the VFO so the worked station sounds at our own pitch."""
        from ..core.rig import zero_beat_target

        state = self.station.rig.state
        if not (self._rig_connected and self._zb and state.get("freq_hz")):
            return
        tone, delta = self._zb
        if delta is None:                       # sidetone not heard: use the radio's pitch setting
            delta = tone - float(self.settings.get("rig.pitch_hz", 600) or 600)
        target = zero_beat_target(state["freq_hz"], state.get("mode", "CW"), delta)
        self.bus.publish("rig.set", freq_hz=target)
        self._note(tr("rig.zeroed", delta=f"{delta:+.0f}", freq=f"{target / 1e6:.5f}"))
        self._zb = None
        self._update_rig_widgets()

    def _toggle_narrow(self, on: bool) -> None:
        pb = int(self.settings.get("rig.narrow_hz", 300) or 300) if on else 0     # 0 = the radio's normal width
        self.bus.publish("rig.set", passband_hz=pb)

    def _log_qso(self) -> None:
        if self.station.contest.enabled():
            self._contest_log()
            return
        from .qso_dialog import QsoDialog

        dlg = QsoDialog(self.station, self)
        if dlg.exec():
            try:
                dlg.commit()
            except OSError as e:
                QMessageBox.warning(self, tr("qso.title"), tr("qso.write_failed", msg=str(e)))
            self.freq.blockSignals(True)
            self.freq.setValue(float(self.settings.get("qso.freq_mhz") or 0))
            self.freq.blockSignals(False)

    def _stream_clicked(self, event) -> None:
        href = self.stream.anchorAt(event.pos())
        QTextEdit.mouseReleaseEvent(self.stream, event)
        if href.startswith("call:"):
            call = href[5:]
            self.station.qso.set_field("call", call)
            self.statusBar().showMessage(tr("qso.call_set", call=call), 4000)
            if not self.call_panel.isVisible():
                self.call_panel_action.setChecked(True)
            self.station.qrz.lookup(call)

    def _show_worked(self, call: str) -> None:
        if not call:
            return
        try:
            qsos = self.station.worked.lookup(call)
        except Exception:  # noqa: BLE001  a broken log file must not break the window
            return
        self.call_panel.show_worked(qsos, band_for(self.freq.value()))

    def _toggle_call_panel(self, on: bool) -> None:
        self.call_panel.setVisible(on)
        self.settings.set("ui.call_panel", bool(on))

    def _auto_lookup(self) -> None:
        call = self.station.qso.fields().get("call", "")
        if call and call != self.call_panel.call and self.call_panel.isVisible():
            self.station.qrz.lookup(call)

    def _use_qrz_in_qso(self, values: dict) -> None:
        """'Use in QSO': copy the QRZ name, QTH and locator into the QSO fields."""
        for name in ("call", "name", "qth", "gridsquare"):
            if values.get(name):
                self.station.qso.set_field(name, values[name])
        self.statusBar().showMessage(tr("qrz.used", call=values.get("call", "")), 4000)

    def _open_settings(self, tab: str = "") -> bool:
        from .settings_dialog import SettingsDialog

        old = copy.deepcopy(self.settings.data)
        dlg = SettingsDialog(self.settings, self, tab=tab)
        if not dlg.exec():
            return False
        dlg.apply()
        self.station.apply_settings(old)
        self._refresh_macro_buttons()
        self._update_keyer_tip()
        self._update_rig_widgets()
        self.contest_action.blockSignals(True)
        self.contest_action.setChecked(self.station.contest.enabled())
        self.contest_action.blockSignals(False)
        self.station.contest.publish()
        self.tune_btn.setToolTip(tr("tx.tune.tip", s=self.settings.get("keyer.tune_s", 5)))
        if self.call_panel.call:
            self._show_worked(self.call_panel.call)
        self.wpm.blockSignals(True)
        self.wpm.setValue(int(self.settings.get("keyer.wpm", 20)))
        self.wpm.blockSignals(False)
        self._update_airtime()
        return True

    # ------------------------------------------------------------------ keyer page
    def _keyer_page_url(self) -> str:
        host = self._keyer_info.get("host") or ""
        if not host:
            from urllib.parse import urlparse

            host = urlparse(self.settings.get("keyer.url") or "").hostname or ""
        if not host:
            return ""
        return f"http://[{host}]/" if ":" in host else f"http://{host}/"

    def _update_keyer_tip(self) -> None:
        if self.station.sim_keyer or self.station.keyer_type() == "winkeyer":
            tip = tr("keyer.click.settings")
        else:
            tip = tr("keyer.click.web", url=self._keyer_page_url() or "?")
        fw = self._keyer_info.get("fw")
        if fw:
            tip = tr("keyer.fw", fw=fw, version=self._keyer_info.get("version", "")) + "\n" + tip
        self.keyer_label.setToolTip(tip)

    def _open_keyer_page(self) -> None:
        """Keyer chip clicked: the WiFi keyer's own web page in the browser; for WinKeyer and the
        simulator (which have none) the keyer page of the program's settings."""
        if self.station.sim_keyer or self.station.keyer_type() == "winkeyer":
            self._open_settings("keyer")
            return
        url = self._keyer_page_url()
        if not url:
            self._open_settings("keyer")
            return
        if self._keyer_info.get("fw") == "cwkeyer-esp8266":
            # the basic firmware serves only the WebSocket; the human-emulation firmware has the page
            box = QMessageBox(self)
            box.setWindowTitle(APP_NAME)
            box.setText(tr("keyer.no_web", fw=self._keyer_info.get("fw", ""),
                           version=self._keyer_info.get("version", ""), url=url))
            web = box.addButton(tr("keyer.no_web.open"), QMessageBox.AcceptRole)
            prog = box.addButton(tr("keyer.no_web.settings"), QMessageBox.ActionRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            if box.clickedButton() is prog:
                self._open_settings("keyer")
                return
            if box.clickedButton() is not web:
                return
        QDesktopServices.openUrl(QUrl(url))
        self.statusBar().showMessage(tr("keyer.opened", url=url), 5000)

    # ------------------------------------------------------------------ contest (FR-CORE-11)
    def _set_contest(self, on: bool) -> None:
        c = self.station.contest
        if on and not (self.settings.get("contest.name") or "").strip():
            # first time: the contest needs a name (log file, CONTEST_ID) and an exchange
            self.settings.set("contest.enabled", True)
            if not self._open_settings("contest") or not (self.settings.get("contest.name") or "").strip():
                self.settings.set("contest.enabled", False)
                self.contest_action.blockSignals(True)
                self.contest_action.setChecked(False)
                self.contest_action.blockSignals(False)
                self.station.contest.publish()
                return
            on = bool(self.settings.get("contest.enabled"))
        if self.cq_button.isChecked():
            self.station.cq.stop("manual")
        c.set_enabled(on)
        self.settings.save()
        self._refresh_macro_buttons()
        self._note(tr("contest.on", name=self.settings.get("contest.name", ""), path=str(c.log_path()))
                   if on else tr("contest.off"))

    def _toggle_contest_mode(self) -> None:
        c = self.station.contest
        if not c.enabled():
            return
        c.set_mode("sp" if c.mode() == "run" else "run")

    def _contest_enter(self) -> None:
        self._apply_pending_wpm()
        if self.cq_button.isChecked():
            self.station.cq.stop("manual")
        call = self.station.qso.fields().get("call", "")
        result = self.station.contest_enter()
        if result == "dupe":
            self.statusBar().showMessage(tr("contest.dupe_confirm", call=call), 8000)
        elif result == "no_call":
            self.statusBar().showMessage(tr("contest.sp_no_call"), 6000)
        elif result in ("tu_log", "sp_log"):
            self.statusBar().showMessage(tr("contest.logged", call=call), 4000)

    def _contest_log(self) -> None:
        """Ctrl+L in contest mode logs at once, without the QSO window."""
        call = self.station.qso.fields().get("call", "")
        if not call:
            self.statusBar().showMessage(tr("contest.log_no_call"), 6000)
            return
        try:
            self.station.log_qso()
        except OSError as e:
            QMessageBox.warning(self, tr("qso.title"), tr("qso.write_failed", msg=str(e)))
            return
        self.statusBar().showMessage(tr("contest.logged", call=call), 4000)

    def _qso_field_edited(self, name: str) -> None:
        value = self.qso_fields[name].text().strip()
        if name in ("call", "exch"):
            value = value.upper()
        if value != self.station.qso.fields().get(name, ""):
            self.station.qso.set_field(name, value)

    def _qso_field_return(self, name: str) -> None:
        """Enter in the call or exchange field works like Enter on an empty input line in contest mode."""
        self._qso_field_edited(name)
        if self.station.contest.enabled() and name in ("call", "exch", "rst_rcvd"):
            self._contest_enter()

    def _show_contest(self, m: dict) -> None:
        self._contest = m
        on = bool(m.get("enabled"))
        for w in self.contest_widgets:
            w.setVisible(on)
        for name in ("name", "qth"):
            self.qso_fields[name].setVisible(not on)
            self.qso_labels[name].setVisible(not on)
        self.qso_fields["exch"].setVisible(on)
        self.qso_labels["exch"].setVisible(on)
        self.dupe_label.setVisible(on and bool(m.get("dupe")))
        self.qso_fields["call"].setStyleSheet("background:#f5b7b1;" if on and m.get("dupe") else "")
        if self.contest_action.isChecked() != on:
            self.contest_action.blockSignals(True)
            self.contest_action.setChecked(on)
            self.contest_action.blockSignals(False)
        self._refresh_macro_buttons()
        self.log_button.setText(tr("contest.log_button") if on else tr("qso.log_button"))
        if not on:
            self.input.setPlaceholderText(tr("tx.input.placeholder"))
            return
        sp = m.get("mode") == "sp"
        self.contest_mode_btn.setText("S&&P" if sp else "RUN")
        self.contest_mode_btn.setStyleSheet(
            "QPushButton{background:%s;color:white;font-weight:bold;}" % ("#7d3c98" if sp else "#1f6fb2"))
        self.contest_nr.setText(tr("contest.nr", nr=m.get("nr", "")))
        self.contest_stats.setText(tr("contest.stats", name=m.get("name", ""), count=m.get("count", 0),
                                      rate=m.get("rate", 0)))
        self.contest_stats.setToolTip(m.get("log", ""))
        nxt = m.get("next", "")
        self.input.setPlaceholderText(tr(f"contest.next.{nxt}", call=m.get("call", "")) if nxt else "")

    def _open_log(self) -> None:
        folder = self.settings.log_folder()
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # ------------------------------------------------------------------ updates (FR-CORE-10)
    def _build_update_bar(self, root) -> None:
        self.update_bar = QFrame()
        self.update_bar.setObjectName("updateBar")
        self.update_bar.setStyleSheet("#updateBar{background:#e8f1fb;border:1px solid #b9d3ee;border-radius:4px;}"
                                      "#updateBar QLabel{background:transparent;}")
        lay = QHBoxLayout(self.update_bar)
        lay.setContentsMargins(10, 3, 6, 3)
        self.update_label = QLabel()
        lay.addWidget(self.update_label, 1)
        self.update_progress = QProgressBar(minimum=0, maximum=100, textVisible=True)
        self.update_progress.setFixedWidth(180)
        self.update_progress.setVisible(False)
        lay.addWidget(self.update_progress)
        self.update_notes_btn = QPushButton(tr("update.notes"))
        self.update_notes_btn.clicked.connect(self._update_notes)
        lay.addWidget(self.update_notes_btn)
        self.update_btn = QPushButton(tr("update.now"))
        self.update_btn.setStyleSheet("QPushButton{font-weight:bold;}")
        self.update_btn.clicked.connect(self._update_clicked)
        lay.addWidget(self.update_btn)
        self.update_skip_btn = QPushButton(tr("update.skip"))
        self.update_skip_btn.clicked.connect(self._update_skip)
        lay.addWidget(self.update_skip_btn)
        self.update_close_btn = QPushButton("✕")
        self.update_close_btn.setFlat(True)
        self.update_close_btn.setFixedWidth(28)
        self.update_close_btn.setToolTip(tr("update.later"))
        self.update_close_btn.clicked.connect(self._update_later)
        lay.addWidget(self.update_close_btn)
        for b in (self.update_notes_btn, self.update_btn, self.update_skip_btn, self.update_close_btn):
            b.setFocusPolicy(Qt.NoFocus)
        self.update_bar.setVisible(False)
        self._update: dict = {}
        self._update_state = "idle"          # idle | offered | downloading | ready
        root.addWidget(self.update_bar)

    def _on_update_message(self, t: str, m: dict) -> None:
        if t == "update.available":
            self._update = m
            self._update_state = "offered"
            size = f"{m.get('size', 0) / 1e6:.0f} MB" if m.get("size") else ""
            self.update_label.setText(tr("update.available", version=m.get("version", ""), size=size))
            self.update_btn.setText(tr("update.now") if m.get("one_click") else tr("update.download_page"))
            self.update_btn.setToolTip("" if m.get("one_click") else tr(f"update.why.{m.get('reason', 'source')}"))
            for b in (self.update_btn, self.update_notes_btn, self.update_skip_btn, self.update_close_btn):
                b.setVisible(True)
                b.setEnabled(True)
            self.update_progress.setVisible(False)
            self.update_bar.setVisible(True)
        elif t == "update.none" and m.get("manual"):
            QMessageBox.information(self, APP_NAME, tr("update.none", version=__version__))
        elif t == "update.error":
            if self._update_state == "downloading":
                self._update_state = "offered"
                self.update_progress.setVisible(False)
                self.update_btn.setEnabled(True)
                self.update_close_btn.setEnabled(True)
                self.update_btn.setText(tr("update.retry"))
                self.update_label.setText(tr("update.failed", msg=m.get("msg", "")))
            elif m.get("manual"):
                QMessageBox.warning(self, APP_NAME, tr("update.check_failed", msg=m.get("msg", "")))
        elif t == "update.progress":
            total = int(m.get("total") or 0)
            if total:
                self.update_progress.setValue(int(100 * int(m.get("done", 0)) / total))
        elif t == "update.ready":
            self._update_state = "ready"
            self.update_label.setText(tr("update.restarting", version=m.get("version", "")))
            self.update_progress.setVisible(False)
            if self._tx_busy or self._tune_state == "on":     # never restart in the middle of a transmission
                self._stop("update")
            QTimer.singleShot(300, self._install_update)

    def _update_clicked(self) -> None:
        m = self._update
        if not m:
            return
        if not m.get("one_click"):
            QDesktopServices.openUrl(QUrl(m.get("page", "")))
            return
        if self._tx_busy or self._tune_state == "on" or self.cq_button.isChecked():
            self.statusBar().showMessage(tr("update.wait_tx"), 6000)
            return
        call = self.station.qso.fields().get("call", "")
        if call and QMessageBox.question(self, APP_NAME, tr("update.qso_open", call=call)) != QMessageBox.Yes:
            return
        if not self.station.updater.start_download():
            return
        self._update_state = "downloading"
        self.update_label.setText(tr("update.downloading", version=m.get("version", "")))
        self.update_progress.setValue(0)
        self.update_progress.setVisible(True)
        self.update_btn.setEnabled(False)
        self.update_skip_btn.setVisible(False)
        self.update_notes_btn.setVisible(False)
        self.update_close_btn.setEnabled(False)

    def _install_update(self) -> None:
        from ..core.settings import config_dir

        try:
            self.station.updater.install_and_restart(config_dir() / "update.log")
        except Exception as e:  # noqa: BLE001
            self._on_update_message("update.error", {"msg": str(e)})
            self._update_state = "offered"
            return
        self.close()                      # STOP, settings saved; the helper swaps the folder and restarts

    def _update_notes(self) -> None:
        m = self._update
        box = QMessageBox(self)
        box.setWindowTitle(tr("update.notes_title", version=m.get("version", "")))
        box.setText(m.get("notes") or tr("update.no_notes"))
        box.setTextFormat(Qt.MarkdownText)
        open_btn = box.addButton(tr("update.open_page"), QMessageBox.ActionRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl(m.get("page", "")))

    def _update_skip(self) -> None:
        self.settings.set("update.skip", self._update.get("version", ""))
        self._update_later()

    def _update_later(self) -> None:
        self.update_bar.setVisible(False)
        self._update_state = "idle"

    def _about(self) -> None:
        QMessageBox.about(self, APP_NAME, tr("about.text", version=__version__))

    # ------------------------------------------------------------------ stream
    def _wf_levels_changed(self, v: dict) -> None:
        self.settings.set("ui.wf_auto", bool(v["auto"]))
        self.settings.set("ui.wf_offset_db", round(v["offset_db"], 1))
        self.settings.set("ui.wf_floor_db", round(v["floor_db"], 1))
        self.settings.set("ui.wf_range_db", round(v["range_db"], 1))

    def _wf_seconds_changed(self) -> None:
        sec = int(self.wf_seconds.currentData())
        self.waterfall.set_seconds(sec)
        self.settings.set("ui.waterfall_seconds", sec)

    @staticmethod
    def _stamp(t: float, label: str) -> str:
        return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%H:%M:%SZ") + f" {label:<2s}  "

    def _fmt(self, color: QColor, italic: bool = False) -> QTextCharFormat:
        f = QTextCharFormat()
        f.setForeground(color)
        f.setFontItalic(italic)
        return f

    def _near_bottom(self) -> bool:
        sb = self.stream.verticalScrollBar()
        return sb.value() >= sb.maximum() - 40

    def _scroll_if(self, was_bottom: bool) -> None:
        if was_bottom:
            sb = self.stream.verticalScrollBar()
            sb.setValue(sb.maximum())

    def _insert_rx_text(self, cur: QTextCursor, text: str, color: QColor) -> None:
        """Insert decoded text, callsigns as clickable links (FR-CORE-03), abbreviations explained (FR-RX-10)."""
        if self.settings.get("ui.explain_abbr", True):
            pos = 0
            for at, explanation in self._rx_explainer.explain(text):
                self._insert_rx_words(cur, text[pos:at], color)
                cur.insertText(f" ({explanation})", self._fmt(ABBR_COLOR, italic=True))
                pos = at
            text = text[pos:]
        self._insert_rx_words(cur, text, color)

    def _insert_rx_words(self, cur: QTextCursor, text: str, color: QColor) -> None:
        pos = 0
        for start, end, call in find_callsigns(text):
            if start > pos:
                cur.insertText(text[pos:start], self._fmt(color))
            fmt = self._fmt(CALL_COLOR)
            fmt.setAnchor(True)
            fmt.setAnchorHref(f"call:{call}")
            fmt.setFontUnderline(True)
            cur.insertText(text[start:end], fmt)
            pos = end
        if pos < len(text):
            cur.insertText(text[pos:], self._fmt(color))

    def _new_line_at_end(self, prefix: str, text: str, color: QColor, italic: bool = False, rx: bool = False):
        doc = self.stream.document()
        cur = QTextCursor(doc)
        cur.movePosition(QTextCursor.End)
        if not doc.isEmpty():
            cur.insertBlock()
        if prefix:
            cur.insertText(prefix, self._fmt(TIME_COLOR))
        if rx:
            self._insert_rx_text(cur, text, color)
        else:
            cur.insertText(text, self._fmt(color, italic))
        return cur.block()

    def _append_to_block(self, block, text: str, color: QColor, rx: bool = False) -> bool:
        if block is None or not block.isValid():
            return False
        cur = QTextCursor(block)
        cur.movePosition(QTextCursor.EndOfBlock)
        if rx:
            self._insert_rx_text(cur, text, color)
        else:
            cur.insertText(text, self._fmt(color))
        return True

    def _insert_line_after(self, block, prefix: str, text: str, color: QColor):
        cur = QTextCursor(block)
        cur.movePosition(QTextCursor.EndOfBlock)
        cur.insertBlock()
        cur.insertText(prefix, self._fmt(TIME_COLOR))
        cur.insertText(text, self._fmt(color))
        return cur.block()

    def _is_last_block(self, block) -> bool:
        return block is not None and block.isValid() and block == self.stream.document().lastBlock()

    def _show_tx_char(self, ch: str) -> None:
        """Own transmission: one line per transmission, characters appended as the keyer sends them."""
        was = self._near_bottom()
        now = time.time()
        pause = float(self.settings.get("log.line_pause_s", 3.0))
        cur = self._cur_tx
        if cur and now - cur["last"] <= pause and self._append_to_block(cur["tx"], ch, TX_COLOR):
            cur["last"] = now
        else:
            block = self._new_line_at_end(self._stamp(now, "TX"), ch.lstrip(), TX_COLOR)
            self._cur_tx = {"start": now, "last": now, "tx": block, "ref": None}
            self._tx_blocks = [b for b in self._tx_blocks if b["tx"].isValid()][-30:] + [self._cur_tx]
            self._last_kind = "TX"
        self._scroll_if(was)

    def _show_rx(self, m: dict) -> None:
        was = self._near_bottom()
        text = m.get("text", "")
        t0 = m.get("t_start") or time.time()
        t1 = m.get("t_end") or t0
        if m.get("own_tx"):
            # decoded sidetone of our own transmission: reference line right under its TX line
            for blk in reversed(self._tx_blocks):
                if blk["start"] - TX_REF_LAG_S <= t1 and blk["tx"].isValid():
                    if blk["ref"] is not None and self._append_to_block(blk["ref"], " " + text, REF_COLOR):
                        pass
                    else:
                        blk["ref"] = self._insert_line_after(blk["tx"], " " * (TX_PREFIX_W - 5) + "ref  ",
                                                             text, REF_COLOR)
                    self._scroll_if(was)
                    return
        station = int(m.get("station") or 0)
        color = QColor(station_color(station))
        pause = float(self.settings.get("log.line_pause_s", 3.0))
        rx_open = self._rx_block is not None and self._rx_block.isValid() and station == self._rx_station and (
            (self._last_kind == "RX" and self._is_last_block(self._rx_block))
            # heard before our TX started but decoded after: keep it on the RX line above the TX line
            or (self._cur_tx is not None and t1 <= self._cur_tx["start"] + 0.5)
        )
        if rx_open and t0 - self._rx_last_t <= pause:
            self._append_to_block(self._rx_block, " " + text, color, rx=True)
        else:
            self._rx_explainer = LineExplainer()
            self._rx_block = self._new_line_at_end(self._stamp(t0, "RX"), text, color, rx=True)
            self._last_kind = "RX"
        self._rx_station = station
        self._rx_last_t = t1
        self._scroll_if(was)

    def _show_signal(self, m: dict) -> None:
        """Other station's speed and pitch (FR-RX-09): toolbar text and waterfall markers."""
        wpm, tone, delta = m.get("wpm"), m.get("tone_hz"), m.get("delta_hz")
        snr, rst = m.get("snr_db"), m.get("rst")
        if tone:
            self._stations[int(m.get("station", 0))] = (tone, time.time())
            if int(m.get("station") or 0) == 0:
                self._zb = (float(tone), delta)
                self._update_rig_widgets()
            self.waterfall.set_stations([(hz, idx, t) for idx, (hz, t) in self._stations.items()])
        if wpm:
            self._rx_wpm = wpm
            self.match_btn.setEnabled(abs(round(wpm) - self.wpm.value()) >= 1)
        parts = []
        if self._rx_wpm:
            parts.append(tr("rx.speed", wpm=round(self._rx_wpm)))
        if delta is not None and abs(delta) >= 10:
            parts.append(tr("rx.offset", delta=f"{delta:+.0f}"))
        if rst and snr is not None and int(m.get("station") or 0) == 0:
            self._rx_rst = (rst, snr)
        if getattr(self, "_rx_rst", None):
            parts.append(tr("rx.report", rst=self._rx_rst[0], snr=f"{self._rx_rst[1]:+.0f}"))
        self.rx_info.setText("  ".join(parts))

    def _match_speed(self) -> None:
        """Set our sending speed to the other station's speed."""
        if not self._rx_wpm:
            return
        wpm = max(self.wpm.minimum(), min(self.wpm.maximum(), int(round(self._rx_wpm))))
        self.wpm.setValue(wpm)          # valueChanged sends tx.set
        self.match_btn.setEnabled(False)
        self._note(tr("rx.matched", wpm=wpm))

    def _note(self, text: str) -> None:
        was = self._near_bottom()
        self._new_line_at_end("", text, NOTE_COLOR, italic=True)
        self._last_kind = "NOTE"
        self._scroll_if(True if was else False)

    def _update_queue_label(self) -> None:
        q = self._queued.strip()
        self.queue_label.setText(tr("tx.queue", text=q[:120]) if q else "")

    # ------------------------------------------------------------------ bus
    def _on_message(self, m: dict) -> None:
        t = m["type"]
        if t.startswith("update."):
            self._on_update_message(t, m)
            return
        if t == "rx.spectrum":
            self.waterfall.add_spectrum(m)
        elif t == "rx.text":
            self._show_rx(m)
        elif t == "rx.signal":
            self._show_signal(m)
        elif t == "rx.pending":
            self.pending.setText(m.get("text", "")[-160:])
        elif t == "rx.level":
            self.level_bar.setValue(int(max(-60, min(0, m["rms_dbfs"]))))
            self.waterfall.set_tone(m.get("tone_hz") if m.get("warning") != "weak" else None)
            self.level_label.setText(tr("rx.level", rms=m["rms_dbfs"], tone=m["tone_hz"]))
            w = m.get("warning", "")
            self.level_warn.setText(tr(f"rx.warn.{w}") if w else "")
            self.level_warn.setStyleSheet("color:#c0392b;font-weight:bold;" if w == "clip" else "color:#b9770e;")
        elif t == "rx.status":
            state = m.get("state")
            if state == "running":
                self.audio_label.setText(tr("rx.device", name=m.get("source", "")))
            elif state == "error":
                msg = m.get("msg", "")
                if msg.startswith("model_missing:"):
                    text = tr("rx.model_missing", path=msg.split(":", 1)[1])
                elif msg.startswith("audio_lost:"):
                    text = tr("rx.audio_lost", name=msg.split(":", 1)[1])
                else:
                    text = tr("rx.error", msg=msg)
                self.audio_label.setText(tr("rx.no_audio"))
                self.level_bar.setValue(self.level_bar.minimum())
                self.level_label.clear()
                self.level_warn.clear()
                self._note(text)
            else:
                self.audio_label.setText(tr("rx.no_audio"))
        elif t == "tx.echo":
            ch = m.get("ch", "")
            self._show_tx_char(ch)
            idx = self._queued.find(ch)
            if idx >= 0:
                self._queued = self._queued[idx + 1:]
            self._update_queue_label()
        elif t == "tx.queued":
            self._queued += m.get("text", "")
            self._update_queue_label()
        elif t == "tx.tuning":
            self._set_tune_state("on")
            self._tune_timer.start(int(m.get("ms", 5000)) + 1500)
            self._note(tr("tx.tuning", s=f"{m.get('ms', 0) / 1000:g}"))
        elif t == "tx.state":
            if not m.get("busy") and self._tune_state == "on":
                self._set_tune_state("idle")
            self._tx_busy = bool(m.get("busy"))
            self._set_tx_lamp(self._tx_busy)
            if not self._tx_busy:
                self._queued = ""
                self._update_queue_label()
        elif t == "tx.stopped":
            if self._tune_state == "on":
                self._set_tune_state("idle")
            had = bool(self._queued.strip()) or self._tx_busy
            self._queued = ""
            self._update_queue_label()
            self._set_tx_lamp(False)
            reason = m.get("reason", "")
            if had and reason not in ("shutdown",) and not reason.isupper():  # faults have their own note
                if reason in ("", "host", "button", "esc", "ota", "tune"):
                    self._note(tr("tx.stopped"))
                else:
                    self._note(tr("tx.stopped.reason", reason=tr(f"tx.stop_reason.{reason}")))
        elif t == "tx.fault":
            code = m.get("code", "")
            self._note(tr(f"tx.fault.{code}"))
        elif t == "tx.warning":
            code = m.get("code")
            text = {"not_connected": tr("tx.not_connected"),
                    "dropped_chars": tr("tx.dropped", chars=m.get("detail", "")),
                    "no_callsign": tr("tx.no_callsign"),
                    "no_call": tr("tx.no_call"),
                    "tune_busy": tr("tx.tune_busy"),
                    "too_long": tr("tx.too_long", secs=self._mmss(m.get("seconds", 0)),
                                   limit=self._mmss(m.get("limit", 0)), wpm=round(m.get("wpm", 0)))
                    }.get(code, code)
            self.statusBar().showMessage(text, 8000)
            if code in ("not_connected", "no_callsign", "no_call", "too_long"):
                self._note(text)
        elif t == "keyer.status":
            state = m.get("state")
            host = m.get("host", "")
            self._keyer_info = {"host": host, "fw": m.get("fw", "") if state == "connected" else
                                self._keyer_info.get("fw", ""), "version": m.get("version", "")
                                if state == "connected" else self._keyer_info.get("version", "")}
            self._update_keyer_tip()
            if state == "connected":
                self.keyer_label.setText(tr("keyer.connected", host=host))
                self.keyer_label.setStyleSheet(self._chip("#1e8449"))
            elif state == "connecting":
                self.keyer_label.setText(tr("keyer.connecting", host=host))
                self.keyer_label.setStyleSheet(self._chip("#b9770e"))
            else:
                self.keyer_label.setText(tr("keyer.disconnected"))
                self.keyer_label.setStyleSheet(self._chip("#922b21"))
                self._set_tx_lamp(False)
        elif t == "qso.update":
            f = m.get("fields", {})
            for name, edit in self.qso_fields.items():
                if not edit.hasFocus() and edit.text() != f.get(name, ""):
                    edit.setText(f.get(name, ""))
            if f.get("call") and f["call"] != self.call_panel.call and self.settings.get("qrz.auto", True):
                self._lookup_timer.start()
        elif t == "qrz.result":
            if m.get("quiet") and m.get("call") != self.call_panel.call:
                return                       # background lookup of a logged station (GridTracker)
            self.call_panel.show_result(m)
            if m.get("state") != "busy":
                self._show_worked(m.get("call", ""))
        elif t == "qso.logged":
            self._note(tr("qso.logged", call=m.get("call", ""), path=m.get("path", "")))
            if self.call_panel.call:
                self._show_worked(self.call_panel.call)
            for edit in self.qso_fields.values():
                edit.clear()
        elif t == "wavelog.status":
            state = m.get("state")
            if state == "sent":
                self.statusBar().showMessage(tr("wavelog.sent", call=m.get("call", "")), 6000)
            elif state == "duplicate":
                self.statusBar().showMessage(tr("wavelog.duplicate", call=m.get("call", "")), 6000)
            elif state == "rejected":
                self._note(tr("wavelog.rejected", call=m.get("call", ""), msg=m.get("msg", "")[:200]))
            elif state == "error":
                self.statusBar().showMessage(tr("wavelog.error", msg=m.get("msg", ""),
                                                pending=m.get("pending", 0)), 10000)
            elif state == "queued" and m.get("pending", 0) > 1:
                self.statusBar().showMessage(tr("wavelog.queued", pending=m.get("pending", 0)), 6000)
        elif t == "gridtracker.status":
            if m.get("state") == "sent":
                grid = m.get("gridsquare", "")
                key = {"qrz": "gridtracker.sent_qrz", "qso": "gridtracker.sent"}.get(
                    m.get("grid_source", ""), "gridtracker.sent_no_grid")
                self.statusBar().showMessage(tr(key, call=m.get("call", ""), grid=grid), 6000)
            else:
                self.statusBar().showMessage(tr("gridtracker.error", call=m.get("call", ""),
                                                msg=m.get("msg", "")[:200]), 10000)
        elif t == "cq.state":
            self.cq_button.setChecked(bool(m.get("active")))
            if not m.get("active") and m.get("reason") == "answer":
                self._note(tr("cq.stopped_answer"))
        elif t == "rig.state":
            self._show_rig_state(m)
        elif t == "rig.status":
            state = m.get("state", "off")
            self._rig_connected = state == "connected"
            self._set_rig_chip(state, m.get("msg", ""))
            self._update_rig_widgets()
        elif t == "rig.error":
            self.statusBar().showMessage(tr("rig.error", msg=m.get("msg", "")), 8000)
        elif t == "contest.state":
            self._show_contest(m)
        elif t == "keyer.error":
            self.statusBar().showMessage(f"Keyer: {m.get('code')} {m.get('msg', '')}", 8000)

    # ------------------------------------------------------------------ window
    def _restore_geometry(self) -> None:
        geo = self.settings.get("ui.window")
        if isinstance(geo, list) and len(geo) == 4:
            self.setGeometry(*geo)
        else:
            self.resize(980, 640)

    def closeEvent(self, event) -> None:  # noqa: N802
        g = self.geometry()
        self.settings.set("ui.window", [g.x(), g.y(), g.width(), g.height()])
        self.settings.set("ui.splitter", self.splitter.sizes())
        if self.call_panel.isVisible():
            self.settings.set("ui.call_splitter", self.call_split.sizes())
        self.station.shutdown()  # STOP before the window goes away (SR-05)
        event.accept()
