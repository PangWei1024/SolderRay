from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QTimer
from .assembly_ui import AssemblyPage
from .boardview import BoardView
from .camera import CameraPage
from .controller import ADDRESS, InfoJob
from .galvo_ui import GalvoPage
from .vision_ui import CalibrationPage, RegistrationPage
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QMainWindow,
    QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from .eda.jlc import READ_COMPONENTS, decode, executable, placements
from .eda.project import board_files, read_layout
from .model import Placement, select


DEMO = [
    Placement("R1", "10k", "R0603", 5, 20, 0, "top"),
    Placement("R2", "10k", "R0603", 20, 20, 90, "top"),
    Placement("R3", "10k", "R0805", 35, 20, 0, "top"),
    Placement("C1", "100nF", "C0603", 5, 5, 90, "top"),
    Placement("U1", "NE555", "SOIC-8", 20, 5, 0, "top"),
    Placement("D1", "LED", "LED0805", 35, 5, 180, "top"),
    Placement("R4", "10k", "R0603", 5, 20, 0, "bottom"),
]


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SolderRay · 光引智焊")
        self.resize(1240, 820)
        self.setMinimumSize(760, 460)
        self.setStyleSheet("""
            QWidget { background:#0b1a23; color:#e4eff3; font:15px 'Microsoft YaHei UI'; }
            QLabel#brand { color:#63e5c2; font:bold 24px 'Segoe UI'; }
            QPushButton, QLineEdit, QListWidget { padding:9px; border-radius:6px;
                background:#142e3a; border:1px solid #254451; }
            QPushButton:hover, QListWidget::item:selected { background:#215669; }
            QPushButton:disabled { color:#78909c; }
            QListWidget::item { padding:5px; }
            QScrollBar:vertical { width:6px; background:#142e3a; }
            QScrollBar::handle:vertical { background:#436572; border-radius:3px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
            QLabel#detail { color:#ffc46b; font-size:18px; }
        """)
        root = QWidget()
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabBar::tab { padding:12px 26px; background:#102430; color:#a2bcc6; }
            QTabBar::tab:selected { color:#63e5c2; border-bottom:2px solid #63e5c2; }
            QTabWidget::pane { border:none; }
        """)
        self.setCentralWidget(self.tabs)
        self.info_job = InfoJob(self)
        self.check_board = QPushButton("查询 F407")
        self.check_board.setToolTip(f"{ADDRESS[0]}:{ADDRESS[1]} · 只发送 INFO，勿与旧上位机同时连接")
        self.statusBar().addPermanentWidget(self.check_board)
        self.check_board.clicked.connect(self.probe_controller)
        self.info_job.result.connect(self.statusBar().showMessage)
        self.info_job.finished.connect(lambda: self.check_board.setEnabled(True))
        self.tabs.addTab(root, "PCB 设计图")
        self.camera = CameraPage()
        self.tabs.addTab(self.camera, "USB 相机")
        self.calibration = CalibrationPage()
        self.registration = RegistrationPage()
        self.tabs.addTab(self.calibration, "相机标定")
        self.tabs.addTab(self.registration, "PCB 配准")
        self.galvo = GalvoPage(self.registration)
        self.tabs.addTab(self.galvo, "虚拟振镜")
        self.assembly = AssemblyPage()
        self.tabs.addTab(self.assembly, "装配队列")
        self.assembly.preview.connect(self.preview_part)
        self.registration.mapping_changed.connect(self.galvo.invalidate)
        self.calibration.changed.connect(self.registration.set_profile)
        self.tabs.currentChanged.connect(self.switch_page)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        brand = QLabel("SolderRay")
        brand.setObjectName("brand")
        bar.addWidget(brand)
        self.source = QLabel()
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        bar.addWidget(self.source, 1)
        self.open_btn = QPushButton("打开工程")
        self.open_btn.clicked.connect(self.open_project)
        bar.addWidget(self.open_btn)
        self.connect_btn = QPushButton("读取嘉立创 EDA")
        self.connect_btn.clicked.connect(self.connect_eda)
        bar.addWidget(self.connect_btn)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        left = QVBoxLayout()
        body.addLayout(left)
        self.query = QLineEdit()
        self.query.setPlaceholderText("搜索位号、参数、封装")
        self.query.setClearButtonEnabled(True)
        left.addWidget(self.query)
        self.listing = QListWidget()
        self.listing.setFixedWidth(275)
        self.listing.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.listing.setTextElideMode(Qt.TextElideMode.ElideRight)
        left.addWidget(self.listing)
        self.map = BoardView()
        self.map.picked.connect(self.pick)
        tools = QHBoxLayout()
        layout.addLayout(tools)
        self.layers = []
        for layer, name, color in (("board", "板框", "#65bf9d"), ("pads", "焊盘", "#efbb61"),
                                   ("silk", "丝印", "#fffbea"), ("body", "元件轮廓", "#5ddce7")):
            button = QPushButton(name)
            button.setCheckable(True)
            button.setChecked(True)
            button.setStyleSheet(f"QPushButton:checked {{color:{color};border-bottom:2px solid {color}}}"
                                 "QPushButton:!checked {color:#78909c}")
            button.toggled.connect(lambda on, key=layer: self.map.set_layer(key, on))
            tools.addWidget(button)
            self.layers.append(button)
        tools.addStretch()
        self.fit = QPushButton("适应窗口")
        self.fit.clicked.connect(self.map.reset_view)
        tools.addWidget(self.fit)
        body.addWidget(self.map, 1)
        self.detail = QLabel()
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setWordWrap(True)
        self.detail.setObjectName("detail")
        layout.addWidget(self.detail)
        layout.addWidget(QLabel("橙色选中   ·   绿色同规格候选   ·   滚轮缩放，拖动平移，点击元件定位   ·   底面按设计视角显示"))
        self.listing.currentRowChanged.connect(self.choose)
        self.query.textChanged.connect(self.refresh)
        self.proc = QProcess(self)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.failed)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.proc.kill)
        self.load(DEMO, "模拟数据")

    def pick(self, ref):
        self.query.blockSignals(True)
        self.query.clear()
        self.query.blockSignals(False)
        self.refresh(ref=ref)

    def preview_part(self, ref):
        r = self.registration
        if r.side != self.assembly.queue.target.side and r.raw is not None:
            self.assembly.note.setText("当前照片属于另一板面。请先在 PCB 设计图切换板面并重新配准。")
            return
        self.pick(ref)
        self.tabs.setCurrentWidget(self.galvo)

    def load(self, parts, source, art=None):
        if not self.assembly.allow_replace():
            return False
        self.assembly.load(parts, art)
        self.map.art = art
        self.map.reset_view()
        for button in [self.fit, *self.layers]:
            button.setEnabled(art is not None)
        self.parts = parts
        self.registration.board(parts, art, parts[0].side, parts[0].ref)
        self.source.setText(f"  /  {source} · {len(parts)} 件")
        self.status.setText("选择元件查看位置。读取工程前请在嘉立创 EDA 中切换至 PCB 画布。")
        self.query.clear()
        self.refresh()

        return True

    def refresh(self, text=None, *, ref=None):
        key = self.query.text().strip().casefold()
        self.filtered = [c for c in self.parts if key in f"{c.ref} {c.value} {c.package}".casefold()]
        self.listing.clear()
        for c in self.filtered:
            self.listing.addItem(f"{c.ref}    {c.value}    {c.package}")
            self.listing.item(self.listing.count()-1).setToolTip(c.package)
        self.listing.setCurrentRow(next((i for i, p in enumerate(self.filtered) if p.ref == ref),
                                       0 if self.filtered else -1))

    def choose(self, row):
        if row < 0:
            self.map.points = ()
            self.detail.setText("没有匹配的元件")
        else:
            face, c, matches = select(self.parts, self.filtered[row].ref)
            self.map.points, self.map.target = face, c
            if c.side != self.registration.side:
                self.registration.board(self.parts, self.map.art, c.side, c.ref)
            else:
                self.registration.refs.setCurrentText(c.ref)
            self.map.matches = set(matches) if "—" not in (c.value, c.package) else set()
            side = "顶面" if c.side == "top" else "底面"
            self.detail.setText(f"{c.ref}   {side}   {c.value}   {c.package}   /   "
                                f"X {c.x_mm:.3f} mm   Y {c.y_mm:.3f} mm   {c.rotation_deg:g}°")
        self.map.update()

    def open_project(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, "打开嘉立创工程或 PCB", "", "嘉立创 EDA (*.eprj3 *.epcb2)")
        if not filename:
            return
        self.open_file(Path(filename))

    def open_file(self, filename):
        try:
            boards = board_files(Path(filename))
            board = boards[0]
            if len(boards) > 1:
                names = [p.name for p in boards]
                choice, ok = QInputDialog.getItem(self, "选择 PCB", "板卡", names, 0, False)
                if not ok:
                    return
                board = boards[names.index(choice)]
            parts, art = read_layout(board)
            if art.bounds.isEmpty():
                if not self.load(parts, board.name):
                    return
                self.status.setText("未识别板框，当前仅显示元件原点。")
                return
            if not self.load(parts, board.name, art):
                return
            pads = sum(s.layer == "pads" for s in art.shapes)
            size = f"{art.bounds.width()*.0254:.2f} × {art.bounds.height()*.0254:.2f} mm"
            note = f"   ·   {art.skipped} 项未绘制" if art.skipped else ""
            self.status.setText(f"PCB   /   {size}   ·   {pads} 个焊盘   ·   已保存版本{note}")
        except (OSError, ValueError) as exc:
            self.status.setText(f"读取失败：{exc}。保留原视图。")

    def start(self, phase, args):
        self.phase = phase
        self.open_btn.setEnabled(False)
        self.connect_btn.setEnabled(False)
        self.status.setText("正在读取嘉立创 EDA…")
        self.timer.start(20000)
        self.proc.start(executable(), args)

    def connect_eda(self):
        self.start("sessions", ["session", "list"])

    def failed(self, error):
        self.timer.stop()
        self.open_btn.setEnabled(True)
        self.connect_btn.setEnabled(True)
        self.status.setText("无法启动 EDA 或请求超时。请检查 SOLDERRAY_EDA 路径。保留原视图。")

    def finished(self, code, exit_status):
        self.timer.stop()
        self.open_btn.setEnabled(True)
        self.connect_btn.setEnabled(True)
        raw = bytes(self.proc.readAllStandardOutput())
        self.proc.readAllStandardError()
        try:
            if code:
                raise ValueError("读取失败，请确认已打开工程并选中 PCB 画布")
            rows = decode(raw)
            if self.phase == "parts":
                self.load(placements(rows), self.current_title)
                return
            sessions = [s for s in rows if s.get("status") == "alive" and not s.get("headless")]
            if not sessions:
                raise ValueError("请先在嘉立创 EDA 专业版打开工程并切换到 PCB 画布")
            labels = [f"{i+1}. {s.get('title') or 'EDA'}" for i, s in enumerate(sessions)]
            title = labels[0]
            if len(labels) > 1:
                title, ok = QInputDialog.getItem(self, "嘉立创 EDA", "选择窗口", labels, 0, False)
                if not ok:
                    self.status.setText("已取消读取，保留原视图。")
                    return
            self.current_title = title
            sid = sessions[labels.index(title)]["sessionId"]
            self.start("parts", ["invoke", "--session", str(sid), "--code", READ_COMPONENTS])
        except (ValueError, KeyError, AttributeError, TypeError) as exc:
            self.status.setText(f"{exc}。保留原视图。")

    def probe_controller(self):
        self.check_board.setEnabled(False)
        self.statusBar().showMessage(f"正在查询 {ADDRESS[0]}:{ADDRESS[1]} …")
        self.info_job.start()

    def switch_page(self, index):
        if self.tabs.widget(index) is self.galvo:
            self.galvo.refresh()
        if self.tabs.widget(index) is not self.camera:
            self.camera.stop()

    def closeEvent(self, event):
        if not self.assembly.allow_replace():
            event.ignore()
            return
        self.info_job.wait()
        job = self.calibration.job
        if job and job.isRunning():
            job.requestInterruption()
            job.wait()
        self.camera.stop()
        if self.camera.worker:
            self.camera.worker.join(timeout=1)
        self.timer.stop()
        if self.proc.state() != QProcess.ProcessState.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(1000)
        super().closeEvent(event)
