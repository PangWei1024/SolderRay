"""USB preview and local playback, independent of the PCB coordinate system."""
from datetime import datetime
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from . import aprilgrid
from .capture import Capture, devices


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.image = QImage()
        self.mirror = self.grid = self.cross = False
        self.setMinimumSize(240, 140)
        self.reset()

    def reset(self):
        self.zoom = 1.
        self.offset = QPointF()
        self.drag = None
        self.update()

    def frame_rect(self):
        w, h = self.image.width(), self.image.height()
        scale = min(self.width()/w, self.height()/h)*self.zoom
        return QRectF((self.width()-w*scale)/2+self.offset.x(),
                      (self.height()-h*scale)/2+self.offset.y(), w*scale, h*scale)

    def constrain(self):
        area = self.frame_rect()
        dx = max(0., (area.width()-self.width())/2)
        dy = max(0., (area.height()-self.height())/2)
        self.offset = QPointF(max(-dx, min(dx, self.offset.x())), max(-dy, min(dy, self.offset.y())))
        self.update()

    def resizeEvent(self, event):
        if not self.image.isNull():
            self.constrain()

    def wheelEvent(self, event):
        if self.image.isNull():
            return
        old = self.zoom
        self.zoom = min(8., max(1., old * 1.2**(event.angleDelta().y()/120)))
        delta = event.position()-QPointF(self.width()/2, self.height()/2)
        self.offset = delta + (self.offset-delta)*(self.zoom/old)
        self.constrain()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.image.isNull():
            self.drag = event.position(), self.offset

    def mouseMoveEvent(self, event):
        if self.drag:
            self.offset = self.drag[1]+event.position()-self.drag[0]
            self.constrain()

    def mouseReleaseEvent(self, event):
        self.drag = None

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#06121b"))
        if self.image.isNull():
            p.setPen(QColor("#a8c3cf"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "选择视频源并启动预览\n\n离线演示无需连接相机")
            return
        area = self.frame_rect()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.save()
        if self.mirror:
            p.translate(2*area.center().x(), 0)
            p.scale(-1, 1)
        p.drawImage(area, self.image)
        p.restore()
        if self.grid:
            p.setPen(QPen(QColor(225, 252, 255, 115), 1))
            for i in (1, 2):
                x, y = area.left()+area.width()*i/3, area.top()+area.height()*i/3
                p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
                p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
        if self.cross:
            p.setPen(QPen(QColor("#ffbd54"), 2))
            c = area.center()
            for delta in (QPointF(24, 0), QPointF(0, 24)):
                p.drawLine(c-delta, c+delta)
        p.setPen(QColor("#d5f1ed"))
        p.fillRect(10, 10, 68, 26, QColor(4, 22, 28, 205))
        p.drawText(20, 29, f"{self.zoom:.1f} ×")


class CameraPage(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.directory = Path(__file__).resolve().parents[1] / "local" / "captures"
        self.setStyleSheet("""
            QComboBox {padding:8px; background:#152f3c; border:1px solid #2b4b58; border-radius:6px;}
            QPushButton:checked {background:#195343; color:#89f7d7; border-color:#48cba8;}
            QPushButton#start {background:#69e4c3; color:#092524; font-weight:bold;}
        """)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.sources = QComboBox()
        self.sources.setMinimumContentsLength(12)
        self.sources.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.sources.addItem("离线演示", None)
        self.sources.currentIndexChanged.connect(self.source_changed)
        top.addWidget(self.sources, 1)
        self.refresh = QPushButton("刷新设备")
        self.refresh.clicked.connect(self.discover)
        top.addWidget(self.refresh)
        self.video = QPushButton("打开视频")
        self.video.clicked.connect(self.open_video)
        top.addWidget(self.video)
        self.modes = QComboBox()
        for w, h in ((1920, 1080), (1280, 720), (640, 480)):
            self.modes.addItem(f"{w} × {h}", (w, h))
        top.addWidget(self.modes)
        self.start = QPushButton("启动预览")
        self.start.setObjectName("start")
        self.start.clicked.connect(self.toggle)
        top.addWidget(self.start)
        self.stats = QLabel("未启动   /   点击刷新设备查找 USB 相机")
        self.stats.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.stats)
        self.preview = Preview()
        layout.addWidget(self.preview, 1)
        tools = QHBoxLayout()
        layout.addLayout(tools)
        self.hold = QPushButton("定格")
        self.hold.setCheckable(True)
        self.hold.toggled.connect(self.freeze)
        tools.addWidget(self.hold)
        self.photo = QPushButton("拍照")
        self.photo.clicked.connect(self.save)
        tools.addWidget(self.photo)
        self.grid_photo = QPushButton("采集标定板")
        self.grid_photo.setToolTip("识别 12 × 12 AprilGrid，保存未叠加的相机原图")
        self.grid_photo.clicked.connect(self.capture_grid)
        tools.addWidget(self.grid_photo)
        folder = QPushButton("照片目录")
        folder.clicked.connect(self.open_folder)
        tools.addWidget(folder)
        tools.addStretch()
        self.overlays = {}
        for attr, label in (("mirror", "镜像"), ("cross", "十字线"), ("grid", "网格")):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.toggled.connect(lambda checked, key=attr: self.overlay(key, checked))
            tools.addWidget(btn)
            self.overlays[attr] = btn
        reset = QPushButton("复位")
        reset.clicked.connect(self.preview.reset)
        tools.addWidget(reset)
        self.settings = QPushButton("驱动设置")
        self.settings.clicked.connect(self.show_settings)
        tools.addWidget(self.settings)
        self.note = QLabel("滚轮缩放，左键拖动。照片保留原始尺寸，不叠加辅助线。")
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.note)
        self.timer = QTimer(self)
        self.timer.setInterval(25)
        self.timer.timeout.connect(self.poll)
        self.idle()

    def overlay(self, key, checked):
        setattr(self.preview, key, checked)
        self.preview.update()

    def source_changed(self):
        self.modes.setEnabled(self.worker is None and not isinstance(self.sources.currentData(), Path))

    def discover(self):
        self.sources.clear()
        self.sources.addItem("离线演示", None)
        try:
            found = devices()
        except Exception as exc:
            self.note.setText(f"设备枚举失败：{exc}")
            return
        for d in found:
            self.sources.addItem(f"{d.name}  ·  #{d.index}", d.index)
        if found:
            self.sources.setCurrentIndex(1)
        self.stats.setText(f"找到 {len(found)} 个视频设备，请确认所选设备后再启动。")

    def open_video(self):
        filename, _ = QFileDialog.getOpenFileName(self, "打开本地视频", "", "视频 (*.mp4 *.avi *.mkv *.mov)")
        if filename:
            path = Path(filename)
            self.sources.addItem(f"回放 · {path.name}", path)
            self.sources.setCurrentIndex(self.sources.count()-1)
            self.toggle()

    def idle(self):
        self.timer.stop()
        self.worker = None
        self.hold.setChecked(False)
        self.preview.image = QImage()
        self.preview.reset()
        for control in (self.hold, self.photo, self.grid_photo, self.settings):
            control.setEnabled(False)
        for control in (self.sources, self.refresh, self.video, self.start):
            control.setEnabled(True)
        self.source_changed()
        self.start.setText("启动预览")

    def toggle(self):
        if self.worker is not None:
            self.stop()
            return
        source = self.sources.currentData()
        self.grid_poses = []
        self.worker = Capture(source, self.modes.currentData())
        self.last = 0
        self.last_time = monotonic()
        for control in (self.sources, self.refresh, self.video, self.modes):
            control.setEnabled(False)
        self.note.setText("滚轮缩放，左键拖动。照片保留原始尺寸，不叠加辅助线。")
        self.start.setText("停止预览")
        self.stats.setText("正在启动…")
        self.worker.start()
        self.timer.start()

    def stop(self):
        if self.worker:
            self.worker.stop_requested.set()
            self.stats.setText("正在释放视频源…")
            for control in (self.start, self.photo, self.hold, self.settings):
                control.setEnabled(False)

    def freeze(self, on):
        self.hold.setText("恢复" if on else "定格")
        if not on:
            self.last = 0

    def show_settings(self):
        if self.worker:
            self.worker.settings.set()
            self.note.setText("亮度、对比度、曝光和白平衡由相机驱动提供。请在调整后关闭驱动面板。")

    def poll(self):
        worker = self.worker
        if not worker.is_alive():
            self.idle()
            self.stats.setText(worker.error or "预览已停止")
            return
        if worker.stop_requested.is_set():
            return
        count, frame, fps = worker.snapshot()
        if worker.notice:
            self.note.setText(worker.notice)
            worker.notice = ""
        if count == self.last:
            if monotonic()-self.last_time > 3:
                self.stats.setText("等待视频帧，当前画面未更新。请检查连接和驱动设置。")
            return
        self.last, self.last_time = count, monotonic()
        h, w = frame.shape[:2]
        if not self.hold.isChecked():
            self.preview.image = QImage(frame.data, w, h, frame.strides[0], QImage.Format.Format_BGR888).copy()
            self.preview.update()
        self.photo.setEnabled(True)
        self.hold.setEnabled(True)
        self.settings.setEnabled(isinstance(worker.source, int))
        self.grid_photo.setEnabled(isinstance(worker.source, int))
        state = "已定格" if self.hold.isChecked() else "预览中"
        rate = f"{fps:.1f} FPS" if fps else "测量帧率中"
        mismatch = "   ·   设备返回尺寸与请求不同" if isinstance(worker.source, int) and worker.size != (w, h) else ""
        self.stats.setText(f"{state}   /   {w} × {h}   ·   {rate}{mismatch}")

    def open_folder(self):
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.directory))):
                self.note.setText(f"无法打开目录：{self.directory}")
        except OSError as exc:
            self.note.setText(str(exc))

    def capture_grid(self):
        image = self.preview.image
        if image.isNull() or not self.worker or not isinstance(self.worker.source, int):
            return
        try:
            # QImage rows may be padded. The preview stores an unmirrored full-size BGR copy.
            pixels = np.ndarray((image.height(), image.width(), 3), np.uint8,
                                buffer=image.constBits(), strides=(image.bytesPerLine(), 3, 1))
            result = aprilgrid.detect(pixels)
            if result is None:
                self.note.setText("未识别足够的 AprilGrid 标签，未保存。检查板型、清晰度和照明。")
                return
            signature = result[3]
            if any(np.max(np.abs(signature-old)) < 1 for old in self.grid_poses):
                self.note.setText("与本次已采集姿态重复，未保存。请改变标定板姿态。")
                return
            path = self.directory / f"grid_{datetime.now():%Y%m%d_%H%M%S_%f}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            if not image.save(str(path), "PNG"):
                raise OSError("无法写入标定照片")
            self.grid_poses.append(signature)
            self.note.setText(f"检测到 {len(result[2])} 枚标签 · 本次已采 {len(self.grid_poses)} 张 · {path.name}")
        except (OSError, cv2.error) as error:
            self.note.setText(f"标定板采集失败 · {error}")

    def save(self):
        if self.preview.image.isNull():
            return
        tag = "demo" if self.worker.source is None else "video" if isinstance(self.worker.source, Path) else "usb"
        path = self.directory / f"{tag}_{datetime.now():%Y%m%d_%H%M%S_%f}.png"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if not self.preview.image.save(str(path), "PNG"):
                raise OSError("请检查磁盘空间和写入权限")
            self.note.setText(f"照片已保存到 local/captures/{path.name}")
        except OSError as exc:
            self.note.setText(f"未能保存照片：{exc}")
