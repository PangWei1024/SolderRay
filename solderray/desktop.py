from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QMainWindow,
    QPushButton, QVBoxLayout, QWidget,
)

from .eda.jlc import READ_COMPONENTS, decode, executable, placements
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


class Map(QWidget):
    points = ()
    target = None
    matches = frozenset()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#112733"))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor("#203b46"))
        w, h = self.width(), self.height()
        for x in range(0, w, 32):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, 32):
            p.drawLine(0, y, w, y)
        if not self.points:
            return
        xs = [c.x_mm for c in self.points]
        ys = [c.y_mm for c in self.points]
        scale = min((w-100)/(max(xs)-min(xs) or 1), (h-100)/(max(ys)-min(ys) or 1))
        cx, cy = (max(xs)+min(xs))/2, (max(ys)+min(ys))/2
        for c in sorted(self.points, key=lambda a: a == self.target):
            x = round(w/2 + (c.x_mm-cx)*scale)
            y = round(h/2 - (c.y_mm-cy)*scale)
            active = c == self.target
            color = QColor("#ffc46b" if active else "#59e0bc" if c in self.matches else "#a6bec9")
            p.setPen(QPen(color, 2))
            if active:
                p.drawEllipse(x-16, y-16, 32, 32)
            p.setBrush(color)
            p.drawEllipse(x-6, y-6, 12, 12)
            p.setBrush(Qt.BrushStyle.NoBrush)
            if len(self.points) <= 40 or active:
                p.drawText(x-50, y+19, 100, 24, Qt.AlignmentFlag.AlignCenter, c.ref)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SolderRay · 光引智焊")
        self.resize(1050, 660)
        self.setMinimumSize(760, 460)
        self.setStyleSheet("""
            QWidget { background:#0b1a23; color:#e4eff3; font:15px 'Microsoft YaHei UI'; }
            QLabel#brand { color:#63e5c2; font:bold 24px 'Segoe UI'; }
            QPushButton, QLineEdit, QListWidget { padding:9px; border-radius:6px;
                background:#142e3a; border:1px solid #254451; }
            QPushButton:hover, QListWidget::item:selected { background:#215669; }
            QPushButton:disabled { color:#78909c; }
            QListWidget::item { padding:9px; }
            QLabel#detail { color:#ffc46b; font-size:18px; }
        """)
        root = QWidget()
        self.setCentralWidget(root)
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
        left.addWidget(self.listing)
        self.map = Map()
        body.addWidget(self.map, 1)
        self.detail = QLabel()
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setWordWrap(True)
        self.detail.setObjectName("detail")
        layout.addWidget(self.detail)
        layout.addWidget(QLabel("橙色为当前元件   ·   绿色为同面同值同封装候选   ·   仅显示原点，底面未镜像"))
        self.listing.currentRowChanged.connect(self.choose)
        self.query.textChanged.connect(self.refresh)
        self.proc = QProcess(self)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.failed)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.proc.kill)
        self.load(DEMO, "模拟数据")

    def load(self, parts, source):
        self.parts = parts
        self.source.setText(f"  /  {source} · {len(parts)} 件")
        self.status.setText("选择元件查看位置。读取工程前请在嘉立创 EDA 中切换至 PCB 画布。")
        self.query.clear()
        self.refresh()

    def refresh(self):
        key = self.query.text().strip().casefold()
        self.filtered = [c for c in self.parts if key in f"{c.ref} {c.value} {c.package}".casefold()]
        self.listing.clear()
        for c in self.filtered:
            self.listing.addItem(f"{c.ref}    {c.value}    {c.package}")
        self.listing.setCurrentRow(0 if self.filtered else -1)

    def choose(self, row):
        if row < 0:
            self.map.points = ()
            self.detail.setText("没有匹配的元件")
        else:
            face, c, matches = select(self.parts, self.filtered[row].ref)
            self.map.points, self.map.target = face, c
            self.map.matches = set(matches) if "—" not in (c.value, c.package) else set()
            side = "顶面" if c.side == "top" else "底面"
            self.detail.setText(f"{c.ref}   {side}   {c.value}   {c.package}   /   "
                                f"X {c.x_mm:.3f} mm   Y {c.y_mm:.3f} mm   {c.rotation_deg:g}°")
        self.map.update()

    def start(self, phase, args):
        self.phase = phase
        self.connect_btn.setEnabled(False)
        self.status.setText("正在读取嘉立创 EDA…")
        self.timer.start(20000)
        self.proc.start(executable(), args)

    def connect_eda(self):
        self.start("sessions", ["session", "list"])

    def failed(self, error):
        self.timer.stop()
        self.connect_btn.setEnabled(True)
        self.status.setText("无法启动 EDA 或请求超时。请检查 SOLDERRAY_EDA 路径。保留原视图。")

    def finished(self, code, exit_status):
        self.timer.stop()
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

    def closeEvent(self, event):
        self.timer.stop()
        if self.proc.state() != QProcess.ProcessState.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(1000)
        super().closeEvent(event)
