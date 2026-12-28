"""Settings dialog (UC10, FR-CORE-01, FR-RX-01)."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QSpinBox, QTabWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from PySide6.QtCore import Qt

from ..core import i18n
from ..core.i18n import tr
from ..core.macros import macro_keys
from ..rx.audio import list_input_devices


class SettingsDialog(QDialog):
    def __init__(self, settings, parent=None, tab: str = ""):
        super().__init__(parent)
        self.s = settings
        self.setWindowTitle(tr("settings.title"))
        self.setMinimumWidth(520)
        tabs = QTabWidget()

        # Station
        w = QWidget(); f = QFormLayout(w)
        self.callsign = QLineEdit(settings.get("station.callsign", ""))
        self.name = QLineEdit(settings.get("station.name", ""))
        self.qth = QLineEdit(settings.get("station.qth", ""))
        self.locator = QLineEdit(settings.get("station.locator", ""))
        f.addRow(tr("settings.callsign"), self.callsign)
        f.addRow(tr("settings.name"), self.name)
        f.addRow(tr("settings.qth"), self.qth)
        f.addRow(tr("settings.locator"), self.locator)
        self.language = QComboBox()
        langs = i18n.available_languages()
        self.language.addItems(langs)
        cur = settings.get("ui.language", "en")
        if cur in langs:
            self.language.setCurrentText(cur)
        f.addRow(tr("settings.language"), self.language)
        self.font_size = QSpinBox(minimum=8, maximum=32, value=int(settings.get("ui.font_size", 13)))
        f.addRow(tr("settings.font_size"), self.font_size)
        f.addRow(QLabel(tr("settings.restart_note")))
        self.explain_abbr = QCheckBox()
        self.explain_abbr.setChecked(bool(settings.get("ui.explain_abbr", True)))
        self.explain_abbr.setToolTip(tr("settings.explain_abbr.tip"))
        f.addRow(tr("settings.explain_abbr"), self.explain_abbr)
        self.upd_auto = QCheckBox()
        self.upd_auto.setChecked(bool(settings.get("update.auto", True)))
        f.addRow(tr("settings.update.auto"), self.upd_auto)
        self.upd_pre = QCheckBox()
        self.upd_pre.setChecked(bool(settings.get("update.prerelease", True)))
        f.addRow(tr("settings.update.prerelease"), self.upd_pre)
        tabs.addTab(w, tr("settings.tab.station"))

        # Audio
        w = QWidget(); f = QFormLayout(w)
        self.device = QComboBox()
        self.device.addItem(tr("settings.device.default"), "")
        for label in list_input_devices():
            self.device.addItem(label, label)
        stored = settings.get("audio.device", "")
        idx = self.device.findData(stored)
        if idx < 0 and stored:
            self.device.addItem(stored, stored)
            idx = self.device.count() - 1
        self.device.setCurrentIndex(max(0, idx))
        f.addRow(tr("settings.device"), self.device)
        self.channel = QComboBox()
        self.channel.addItem(tr("settings.channel.left"), 0)
        self.channel.addItem(tr("settings.channel.right"), 1)
        self.channel.setCurrentIndex(int(settings.get("audio.channel", 0)))
        f.addRow(tr("settings.channel"), self.channel)
        self.samplerate = QComboBox()
        for sr in (48000, 44100):
            self.samplerate.addItem(str(sr), sr)
        self.samplerate.setCurrentIndex(max(0, self.samplerate.findData(int(settings.get("audio.samplerate", 48000)))))
        f.addRow(tr("settings.samplerate"), self.samplerate)
        tabs.addTab(w, tr("settings.tab.audio"))

        # Keyer
        w = QWidget(); f = QFormLayout(w)
        self.keyer_type = QComboBox()
        self.keyer_type.addItem(tr("settings.keyer.type.wifi"), "wifi")
        self.keyer_type.addItem(tr("settings.keyer.type.winkeyer"), "winkeyer")
        idx = self.keyer_type.findData(settings.get("keyer.type", "wifi"))
        self.keyer_type.setCurrentIndex(max(0, idx))
        self.keyer_type.currentIndexChanged.connect(self._keyer_type_changed)
        f.addRow(tr("settings.keyer.type"), self.keyer_type)
        self.url = QLineEdit(settings.get("keyer.url", ""))
        self.url_label = QLabel(tr("settings.keyer.url"))
        f.addRow(self.url_label, self.url)
        self.serial_port = QComboBox()
        self.serial_port.setEditable(True)
        self.serial_port.setMinimumWidth(260)
        stored_port = settings.get("keyer.serial_port", "")
        from ..tx.winkeyer_client import list_ports

        for label in list_ports():
            self.serial_port.addItem(label)
        self.serial_port.setEditText(stored_port)
        self.port_label = QLabel(tr("settings.keyer.port"))
        f.addRow(self.port_label, self.serial_port)
        self.wk_note = QLabel(tr("settings.keyer.winkeyer_note"))
        self.wk_note.setWordWrap(True)
        self.wk_note.setStyleSheet("color:#b9770e;")
        f.addRow(self.wk_note)
        self.wpm = QSpinBox(minimum=5, maximum=50, value=int(settings.get("keyer.wpm", 20)))
        f.addRow(tr("settings.keyer.wpm"), self.wpm)
        self.weight = QSpinBox(minimum=25, maximum=75, value=int(settings.get("keyer.weight", 50)))
        f.addRow(tr("settings.keyer.weight"), self.weight)
        self.keydown = QSpinBox(minimum=1000, maximum=10500, singleStep=500,
                                value=int(settings.get("keyer.keydown_max_ms", 10500)))
        f.addRow(tr("settings.keyer.keydown"), self.keydown)
        self.txmax = QSpinBox(minimum=10000, maximum=120000, singleStep=10000,
                              value=int(settings.get("keyer.tx_max_ms", 120000)))
        f.addRow(tr("settings.keyer.tx"), self.txmax)
        self.tune_s = QSpinBox(minimum=1, maximum=10, value=int(settings.get("keyer.tune_s", 5)))
        self.tune_s.setSuffix(" s")
        f.addRow(tr("settings.keyer.tune"), self.tune_s)
        self.max_message = QSpinBox(minimum=15, maximum=100, singleStep=5,
                                    value=int(settings.get("keyer.max_message_s", 60)))
        self.max_message.setSuffix(" s")
        f.addRow(tr("settings.keyer.max_message"), self.max_message)
        self.limits_note = QLabel(tr("settings.keyer.limits_note"))
        self.limits_note.setWordWrap(True)
        f.addRow(self.limits_note)
        self._tab_index = {"keyer": tabs.addTab(w, tr("settings.tab.keyer"))}
        self._keyer_type_changed()

        # Log
        w = QWidget(); f = QFormLayout(w)
        row = QHBoxLayout()
        self.log_folder = QLineEdit(str(settings.log_folder()))
        browse = QPushButton(tr("settings.log.browse"))
        browse.clicked.connect(self._browse)
        row.addWidget(self.log_folder, 1)
        row.addWidget(browse)
        f.addRow(tr("settings.log.folder"), row)
        self.pause = QDoubleSpinBox(minimum=1.0, maximum=60.0, singleStep=0.5,
                                    value=float(settings.get("log.line_pause_s", 3.0)))
        f.addRow(tr("settings.log.pause"), self.pause)
        tabs.addTab(w, tr("settings.tab.log"))

        # QSO / ADIF
        w = QWidget(); f = QFormLayout(w)
        row = QHBoxLayout()
        self.adif_file = QLineEdit(settings.get("qso.adif_file", ""))
        adif_browse = QPushButton(tr("settings.log.browse"))
        adif_browse.clicked.connect(self._browse_adif)
        row.addWidget(self.adif_file, 1)
        row.addWidget(adif_browse)
        f.addRow(tr("settings.qso.adif"), row)
        row = QHBoxLayout()
        self.worked_adif = QLineEdit(settings.get("qso.worked_adif", ""))
        self.worked_adif.setPlaceholderText(tr("settings.qso.worked.placeholder"))
        worked_browse = QPushButton(tr("settings.log.browse"))
        worked_browse.clicked.connect(self._browse_worked)
        row.addWidget(self.worked_adif, 1)
        row.addWidget(worked_browse)
        f.addRow(tr("settings.qso.worked"), row)
        self.tx_pwr = QLineEdit(str(settings.get("qso.tx_pwr", "")))
        f.addRow(tr("settings.qso.power"), self.tx_pwr)
        self.cq_interval = QSpinBox(minimum=2, maximum=120, value=int(settings.get("cq.interval_s", 8)))
        f.addRow(tr("settings.cq.interval"), self.cq_interval)
        tabs.addTab(w, tr("qso.title"))

        # Wavelog
        w = QWidget(); f = QFormLayout(w)
        wl = settings.get("wavelog", {}) or {}
        self.wl_enabled = QCheckBox()
        self.wl_enabled.setChecked(bool(wl.get("enabled")))
        f.addRow(tr("settings.wavelog.enabled"), self.wl_enabled)
        self.wl_url = QLineEdit(wl.get("url", ""))
        self.wl_url.setPlaceholderText("https://wavelog.example.com")
        f.addRow(tr("settings.wavelog.url"), self.wl_url)
        self.wl_key = QLineEdit(wl.get("key", ""))
        self.wl_key.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        f.addRow(tr("settings.wavelog.key"), self.wl_key)
        self.wl_profile = QLineEdit(str(wl.get("station_profile_id", "")))
        f.addRow(tr("settings.wavelog.profile"), self.wl_profile)
        test = QPushButton(tr("settings.wavelog.test"))
        test.clicked.connect(self._test_wavelog)
        self.wl_result = QLabel("")
        self.wl_result.setWordWrap(True)
        f.addRow(test, self.wl_result)
        tabs.addTab(w, tr("settings.tab.wavelog"))

        # GridTracker (FR-CORE-13)
        w = QWidget(); f = QFormLayout(w)
        gt = settings.get("gridtracker", {}) or {}
        self.gt_enabled = QCheckBox()
        self.gt_enabled.setChecked(bool(gt.get("enabled")))
        f.addRow(tr("settings.gridtracker.enabled"), self.gt_enabled)
        self.gt_host = QLineEdit(gt.get("host", "127.0.0.1"))
        f.addRow(tr("settings.gridtracker.host"), self.gt_host)
        self.gt_port = QSpinBox(minimum=1, maximum=65535, value=int(gt.get("port", 2333) or 2333))
        f.addRow(tr("settings.gridtracker.port"), self.gt_port)
        self.gt_qrz = QCheckBox()
        self.gt_qrz.setChecked(bool(gt.get("qrz_grid", True)))
        f.addRow(tr("settings.gridtracker.qrz_grid"), self.gt_qrz)
        gnote = QLabel(tr("settings.gridtracker.note"))
        gnote.setWordWrap(True)
        gnote.setStyleSheet("color:#5a5a5a;")
        f.addRow(gnote)
        self._tab_index["gridtracker"] = tabs.addTab(w, "GridTracker")

        # QRZ.com
        w = QWidget(); f = QFormLayout(w)
        qz = settings.get("qrz", {}) or {}
        self.qrz_user = QLineEdit(qz.get("username", ""))
        f.addRow(tr("settings.qrz.user"), self.qrz_user)
        self.qrz_pw = QLineEdit(qz.get("password", ""))
        self.qrz_pw.setEchoMode(QLineEdit.Password)
        f.addRow(tr("settings.qrz.password"), self.qrz_pw)
        self.qrz_auto = QCheckBox()
        self.qrz_auto.setChecked(bool(qz.get("auto", True)))
        f.addRow(tr("settings.qrz.auto"), self.qrz_auto)
        qtest = QPushButton(tr("settings.wavelog.test"))
        qtest.clicked.connect(self._test_qrz)
        self.qrz_result = QLabel("")
        self.qrz_result.setWordWrap(True)
        f.addRow(qtest, self.qrz_result)
        qnote = QLabel(tr("settings.qrz.note"))
        qnote.setWordWrap(True)
        qnote.setStyleSheet("color:#5a5a5a;")
        f.addRow(qnote)
        tabs.addTab(w, "QRZ.com")

        # Macros
        w = QWidget(); lay = QVBoxLayout(w)
        keys = macro_keys((settings.get("macros") or {}).keys())
        self.macro_table = QTableWidget(len(keys), 3)
        self.macro_table.setHorizontalHeaderLabels(
            [tr("settings.macros.key"), tr("settings.macros.label"), tr("settings.macros.text")])
        self.macro_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.macro_table.verticalHeader().setVisible(False)
        for r, key in enumerate(keys):
            m = settings.get(f"macros.{key}") or {}
            item = QTableWidgetItem(key)
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            self.macro_table.setItem(r, 0, item)
            self.macro_table.setItem(r, 1, QTableWidgetItem(m.get("label", "")))
            self.macro_table.setItem(r, 2, QTableWidgetItem(m.get("text", "")))
        lay.addWidget(self.macro_table)
        note = QLabel(tr("settings.macros.note"))
        note.setWordWrap(True)
        lay.addWidget(note)
        tabs.addTab(w, tr("settings.tab.macros"))

        # Radio control through rigctld or Flrig (FR-CORE-12)
        w = QWidget(); f = QFormLayout(w)
        rg = settings.get("rig", {}) or {}
        self.rig_enabled = QCheckBox()
        self.rig_enabled.setChecked(bool(rg.get("enabled")))
        f.addRow(tr("settings.rig.enabled"), self.rig_enabled)
        self.rig_type = QComboBox()
        self.rig_type.addItem(tr("settings.rig.type.rigctld"), "rigctld")
        self.rig_type.addItem(tr("settings.rig.type.flrig"), "flrig")
        self.rig_type.setCurrentIndex(max(0, self.rig_type.findData(rg.get("type", "rigctld"))))
        f.addRow(tr("settings.rig.type"), self.rig_type)
        self.rig_host = QLineEdit(rg.get("host", "127.0.0.1"))
        f.addRow(tr("settings.rig.host"), self.rig_host)
        self.rig_port = QSpinBox(minimum=1, maximum=65535, value=int(rg.get("port", 4532) or 4532))
        f.addRow(tr("settings.rig.port"), self.rig_port)
        self.rig_poll = QSpinBox(minimum=100, maximum=5000, singleStep=100, value=int(rg.get("poll_ms", 500) or 500))
        self.rig_poll.setSuffix(" ms")
        f.addRow(tr("settings.rig.poll"), self.rig_poll)
        self.rig_narrow = QSpinBox(minimum=50, maximum=1000, singleStep=50, value=int(rg.get("narrow_hz", 300) or 300))
        self.rig_narrow.setSuffix(" Hz")
        f.addRow(tr("settings.rig.narrow"), self.rig_narrow)
        self.rig_pitch = QSpinBox(minimum=300, maximum=1000, singleStep=10, value=int(rg.get("pitch_hz", 600) or 600))
        self.rig_pitch.setSuffix(" Hz")
        f.addRow(tr("settings.rig.pitch"), self.rig_pitch)
        rtest = QPushButton(tr("settings.wavelog.test"))
        rtest.clicked.connect(self._test_rig)
        self.rig_result = QLabel("")
        self.rig_result.setWordWrap(True)
        f.addRow(rtest, self.rig_result)
        self.rig_note = QLabel(tr(f"settings.rig.note.{self.rig_type.currentData()}"))
        self.rig_note.setWordWrap(True)
        self.rig_note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.rig_note.setStyleSheet("color:#5a5a5a;")
        f.addRow(self.rig_note)
        self.rig_type.currentIndexChanged.connect(self._rig_type_changed)
        self._tab_index["rig"] = tabs.addTab(w, tr("settings.tab.rig"))

        # Contest (FR-CORE-11)
        w = QWidget(); lay = QVBoxLayout(w); f = QFormLayout()
        ct = settings.get("contest", {}) or {}
        self.ct_enabled = QCheckBox()
        self.ct_enabled.setChecked(bool(ct.get("enabled")))
        f.addRow(tr("settings.contest.enabled"), self.ct_enabled)
        self.ct_name = QLineEdit(ct.get("name", ""))
        self.ct_name.setPlaceholderText("CQ-WW-CW, SAC-CW, OH-ACTIVITY …")
        f.addRow(tr("settings.contest.name"), self.ct_name)
        self.ct_mode = QComboBox()
        self.ct_mode.addItem(tr("settings.contest.mode.run"), "run")
        self.ct_mode.addItem(tr("settings.contest.mode.sp"), "sp")
        self.ct_mode.setCurrentIndex(max(0, self.ct_mode.findData(ct.get("mode", "run"))))
        f.addRow(tr("settings.contest.mode"), self.ct_mode)
        self.ct_exchange = QLineEdit(ct.get("exchange", "5NN {NR}"))
        f.addRow(tr("settings.contest.exchange"), self.ct_exchange)
        self.ct_rcvd = QLineEdit(ct.get("rcvd", "RST NR"))
        f.addRow(tr("settings.contest.rcvd"), self.ct_rcvd)
        self.ct_cut = QCheckBox()
        self.ct_cut.setChecked(bool(ct.get("cut_numbers", True)))
        f.addRow(tr("settings.contest.cut"), self.ct_cut)
        self.ct_dupe_band = QCheckBox()
        self.ct_dupe_band.setChecked(bool(ct.get("dupe_per_band", True)))
        f.addRow(tr("settings.contest.dupe_band"), self.ct_dupe_band)
        row = QHBoxLayout()
        self.ct_log = QLineEdit(ct.get("log_file", ""))
        self.ct_log.setPlaceholderText(tr("settings.contest.log.placeholder"))
        ct_browse = QPushButton(tr("settings.log.browse"))
        ct_browse.clicked.connect(self._browse_contest_log)
        row.addWidget(self.ct_log, 1)
        row.addWidget(ct_browse)
        f.addRow(tr("settings.contest.log"), row)
        lay.addLayout(f)
        ckeys = macro_keys((settings.get("contest.macros") or {}).keys())
        self.ct_macro_table = QTableWidget(len(ckeys), 3)
        self.ct_macro_table.setHorizontalHeaderLabels(
            [tr("settings.macros.key"), tr("settings.macros.label"), tr("settings.macros.text")])
        self.ct_macro_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.ct_macro_table.verticalHeader().setVisible(False)
        for r, key in enumerate(ckeys):
            m = settings.get(f"contest.macros.{key}") or {}
            item = QTableWidgetItem(key)
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            self.ct_macro_table.setItem(r, 0, item)
            self.ct_macro_table.setItem(r, 1, QTableWidgetItem(m.get("label", "")))
            self.ct_macro_table.setItem(r, 2, QTableWidgetItem(m.get("text", "")))
        lay.addWidget(self.ct_macro_table, 1)
        cnote = QLabel(tr("settings.contest.note"))
        cnote.setWordWrap(True)
        cnote.setStyleSheet("color:#5a5a5a;")
        lay.addWidget(cnote)
        self._tab_index["contest"] = tabs.addTab(w, tr("settings.tab.contest"))
        if tab in self._tab_index:
            tabs.setCurrentIndex(self._tab_index[tab])

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(buttons)

    def _keyer_type_changed(self) -> None:
        winkey = self.keyer_type.currentData() == "winkeyer"
        for wdg in (self.url, self.url_label):
            wdg.setVisible(not winkey)
        for wdg in (self.serial_port, self.port_label, self.wk_note):
            wdg.setVisible(winkey)
        for wdg in (self.keydown, self.txmax, self.limits_note):
            wdg.setEnabled(not winkey)      # the safety limits live in our own keyer only

    def _rig_type_changed(self) -> None:
        from ..core.rig import DEFAULT_PORTS

        kind = self.rig_type.currentData()
        if self.rig_port.value() in DEFAULT_PORTS.values():     # a port of the user's own is kept
            self.rig_port.setValue(DEFAULT_PORTS[kind])
        self.rig_note.setText(tr(f"settings.rig.note.{kind}"))
        self.rig_result.clear()

    def _test_rig(self) -> None:
        from ..core.rig import probe_connection

        ok, msg = probe_connection(self.rig_host.text().strip() or "127.0.0.1", self.rig_port.value(),
                                   self.rig_type.currentData())
        self.rig_result.setText(tr("settings.rig.ok", info=msg) if ok else tr("settings.wavelog.fail", msg=msg[:200]))

    def _browse_contest_log(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, tr("settings.contest.log"), self.ct_log.text() or "contest.adi",
                                              "ADIF (*.adi *.adif)")
        if path:
            self.ct_log.setText(path)

    def _browse_adif(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, tr("settings.qso.adif"), self.adif_file.text() or "cwstation.adi",
                                              "ADIF (*.adi *.adif)")
        if path:
            self.adif_file.setText(path)

    def _browse_worked(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("settings.qso.worked"), self.worked_adif.text(),
                                              "ADIF (*.adi *.adif)")
        if path:
            self.worked_adif.setText(path)

    def _test_wavelog(self) -> None:
        from ..core.bus import Bus
        from ..core.wavelog import WavelogClient

        probe = {"wavelog": {"enabled": True, "url": self.wl_url.text().strip(),
                             "key": self.wl_key.text().strip(),
                             "station_profile_id": self.wl_profile.text().strip()}}

        class _S:
            def get(self, name, default=None):
                return probe.get(name, default) if "." not in name else default

        client = WavelogClient(Bus(), _S(), self.s.path.parent / "wavelog-test.jsonl")
        ok, msg = client.test()
        self.wl_result.setText(tr("settings.wavelog.ok") if ok else tr("settings.wavelog.fail", msg=msg[:200]))

    def _test_qrz(self) -> None:
        from ..core.bus import Bus
        from ..core.qrz import QrzClient

        probe = {"qrz": {"username": self.qrz_user.text().strip(), "password": self.qrz_pw.text()}}

        class _S:
            def get(self, name, default=None):
                return probe.get(name, default) if "." not in name else default

        ok, msg = QrzClient(Bus(), _S()).test_login()
        if ok:
            self.qrz_result.setText(tr("settings.qrz.ok_limited") if "non-subscriber" in msg.lower()
                                    else tr("settings.qrz.ok", exp=msg))
        else:
            self.qrz_result.setText(tr("settings.wavelog.fail", msg=msg[:200]))

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("settings.log.folder"), self.log_folder.text())
        if d:
            self.log_folder.setText(d)

    def apply(self) -> None:
        s = self.s
        s.set("station.callsign", self.callsign.text().strip().upper())
        s.set("station.name", self.name.text().strip())
        s.set("station.qth", self.qth.text().strip())
        s.set("station.locator", self.locator.text().strip().upper())
        s.set("ui.language", self.language.currentText() or "en")
        s.set("ui.font_size", self.font_size.value())
        s.set("ui.explain_abbr", self.explain_abbr.isChecked())
        s.set("update.auto", self.upd_auto.isChecked())
        s.set("update.prerelease", self.upd_pre.isChecked())
        s.set("audio.device", self.device.currentData() or "")
        s.set("audio.channel", int(self.channel.currentData()))
        s.set("audio.samplerate", int(self.samplerate.currentData()))
        s.set("keyer.type", self.keyer_type.currentData() or "wifi")
        s.set("keyer.url", self.url.text().strip())
        s.set("keyer.serial_port", self.serial_port.currentText().strip())
        s.set("keyer.wpm", self.wpm.value())
        s.set("keyer.weight", self.weight.value())
        s.set("keyer.keydown_max_ms", self.keydown.value())
        s.set("keyer.tx_max_ms", self.txmax.value())
        s.set("keyer.max_message_s", self.max_message.value())
        s.set("log.folder", self.log_folder.text().strip())
        s.set("log.line_pause_s", self.pause.value())
        s.set("qso.adif_file", self.adif_file.text().strip())
        s.set("qso.tx_pwr", self.tx_pwr.text().strip())
        s.set("qso.worked_adif", self.worked_adif.text().strip())
        s.set("keyer.tune_s", self.tune_s.value())
        s.set("cq.interval_s", self.cq_interval.value())
        s.set("wavelog.enabled", self.wl_enabled.isChecked())
        s.set("wavelog.url", self.wl_url.text().strip())
        s.set("wavelog.key", self.wl_key.text().strip())
        s.set("wavelog.station_profile_id", self.wl_profile.text().strip())
        s.set("gridtracker.enabled", self.gt_enabled.isChecked())
        s.set("gridtracker.host", self.gt_host.text().strip() or "127.0.0.1")
        s.set("gridtracker.port", self.gt_port.value())
        s.set("gridtracker.qrz_grid", self.gt_qrz.isChecked())
        s.set("qrz.username", self.qrz_user.text().strip())
        s.set("qrz.password", self.qrz_pw.text())
        s.set("qrz.auto", self.qrz_auto.isChecked())
        for r in range(self.macro_table.rowCount()):
            key = self.macro_table.item(r, 0).text()
            s.set(f"macros.{key}.label", (self.macro_table.item(r, 1) or QTableWidgetItem("")).text().strip())
            s.set(f"macros.{key}.text", (self.macro_table.item(r, 2) or QTableWidgetItem("")).text().strip())
        s.set("contest.enabled", self.ct_enabled.isChecked())
        s.set("contest.name", self.ct_name.text().strip().upper())
        s.set("contest.mode", self.ct_mode.currentData() or "run")
        s.set("contest.exchange", " ".join(self.ct_exchange.text().split()) or "5NN {NR}")
        s.set("contest.rcvd", " ".join(self.ct_rcvd.text().upper().split()) or "RST NR")
        s.set("contest.cut_numbers", self.ct_cut.isChecked())
        s.set("contest.dupe_per_band", self.ct_dupe_band.isChecked())
        s.set("contest.log_file", self.ct_log.text().strip())
        for r in range(self.ct_macro_table.rowCount()):
            key = self.ct_macro_table.item(r, 0).text()
            s.set(f"contest.macros.{key}.label", (self.ct_macro_table.item(r, 1) or QTableWidgetItem("")).text().strip())
            s.set(f"contest.macros.{key}.text", (self.ct_macro_table.item(r, 2) or QTableWidgetItem("")).text().strip())
        s.set("rig.enabled", self.rig_enabled.isChecked())
        s.set("rig.type", self.rig_type.currentData())
        s.set("rig.host", self.rig_host.text().strip() or "127.0.0.1")
        s.set("rig.port", self.rig_port.value())
        s.set("rig.poll_ms", self.rig_poll.value())
        s.set("rig.narrow_hz", self.rig_narrow.value())
        s.set("rig.pitch_hz", self.rig_pitch.value())
