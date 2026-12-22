"""Offline calibration and board registration pages."""
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QGraphicsScene, QGraphicsView,
    QHBoxLayout, QLabel, QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from . import aprilgrid
from .registration import demo_photo, diagram, qimage
from .vision import (
    DEMO_D, DEMO_K, DEMO_SIZE, Intrinsics, calibrate, chessboards, green_corners, project,
    read_image, registration,
)


def button(layout, title, callback):
    btn = QPushButton(title)
    btn.clicked.connect(callback)
    layout.addWidget(btn)
    return btn


def label(layout, text):
    widget = QLabel(text)
    widget.setWordWrap(True)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    layout.addWidget(widget)
    return widget


class Canvas(QGraphicsView):
    clicked = Signal(float, float)

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setBackgroundBrush(QColor("#06151d"))
        self.press = None
        self.level = 0

    def display(self, image, points=(), reset=False):
        scene = self.scene()
        scene.clear()
        base = scene.addPixmap(QPixmap.fromImage(image))
        scene.setSceneRect(base.boundingRect())
        for i, (x, y) in enumerate(points, 1):
            scene.addEllipse(x-7, y-7, 14, 14, QPen(QColor("#ffad4b"), 3), QColor("#182431"))
            num = scene.addSimpleText(str(i))
            num.setBrush(QColor("#ffca78"))
            num.setScale(1.4)
            num.setPos(x+9, y-28)
        if reset or not self.level:
            self.fit()

    def fit(self):
        self.level = 0
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self.level:
            self.fit()

    def wheelEvent(self, event):
        step = 1 if event.angleDelta().y() > 0 else -1
        if 0 <= self.level+step <= 14:
            self.level += step
            if self.level:
                self.scale(1.22**step, 1.22**step)
            else:
                self.fit()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.press = event.position()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if self.press is not None and (event.position()-self.press).manhattanLength() < 4:
            p = self.mapToScene(event.position().toPoint())
            if self.sceneRect().contains(p):
                self.clicked.emit(p.x(), p.y())
        self.press = None


class CalibrationJob(QThread):
    progress = Signal(str)
    result = Signal(object)
    failed = Signal(str)

    def __init__(self, paths, pattern, pitch, parent, april=False):
        super().__init__(parent)
        self.april = april
        self.paths, self.pattern, self.pitch = paths, pattern, pitch

    def run(self):
        def report(name):
            if self.isInterruptionRequested():
                raise InterruptedError("已取消标定")
            self.progress.emit(f"检测标定板 · {Path(name).name}")
        try:
            if self.paths:
                images = ((name, read_image(name)) for name in self.paths)
            elif self.april:
                images = aprilgrid.samples(DEMO_SIZE, DEMO_K, DEMO_D)
            else:
                images = chessboards()
            self.result.emit(calibrate(images, self.pattern, self.pitch, not self.paths, report,
                                       april=self.april))
        except (OSError, ValueError, cv2.error) as exc:
            self.failed.emit(str(exc))


class CalibrationPage(QWidget):
    changed = Signal(object)

    def __init__(self):
        super().__init__()
        self.profile = self.job = None
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.kind = QComboBox()
        self.kind.addItems(["AprilGrid 36h11", "棋盘格"])
        bar.addWidget(self.kind)
        self.spec = QLabel("12 × 12　中心距 10 mm　黑框 8 mm")
        bar.addWidget(self.spec)
        self.chess_options = QWidget()
        options = QHBoxLayout(self.chess_options)
        options.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.chess_options)
        self.inputs = []
        for title, value in (("内角点列", 9), ("行", 6), ("格宽 mm", 10)):
            options.addWidget(QLabel(title))
            item = QDoubleSpinBox() if title.startswith("格宽") else QSpinBox()
            if isinstance(item, QDoubleSpinBox):
                item.setRange(.01, 500)
            else:
                item.setRange(3, 40)
            item.setValue(value)
            self.inputs.append(item)
            options.addWidget(item)
        bar.addStretch()
        self.files = button(bar, "选择照片并标定", self.open_images)
        self.demo = button(bar, "模拟标定", lambda: self.start([]))
        self.status = label(layout, "")
        self.kind.currentIndexChanged.connect(self.update_kind)
        self.update_kind()
        self.canvas = Canvas()
        layout.addWidget(self.canvas, 1)
        self.info = label(layout, "暂无参数。标定后可在 PCB 配准页使用镜头校正。")
        bottom = QHBoxLayout()
        layout.addLayout(bottom)
        button(bottom, "适应窗口", self.canvas.fit)
        bottom.addStretch()
        self.restore = button(bottom, "载入参数", self.load)
        self.save_btn = button(bottom, "保存参数", self.save)
        self.save_btn.setEnabled(False)

    def update_kind(self):
        april = self.kind.currentIndex() == 0
        self.chess_options.setVisible(not april)
        self.spec.setVisible(april)
        self.status.setText("同一相机与分辨率，至少 5 个不同姿态，建议 12–20 张。"
                            + ("预览标出有效标签中心与编号。" if april else "按内角点数设置行列。"))

    def open_images(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "选择标定板照片", str(Path(__file__).resolve().parents[1]/"local"/"captures"),
            "照片 (*.jpg *.jpeg *.png *.bmp)")
        if paths:
            self.start(paths)

    def start(self, paths):
        if self.job and self.job.isRunning():
            return
        cols, rows, pitch = [v.value() for v in self.inputs]
        april = self.kind.currentIndex() == 0
        if april:
            cols, rows, pitch = aprilgrid.COLS, aprilgrid.ROWS, aprilgrid.PITCH_MM
        elif not paths:
            cols, rows, pitch = 9, 6, 10
            for item, v in zip(self.inputs, (cols, rows, pitch)):
                item.setValue(v)
        self.apply(None)
        if self.job:
            self.job.deleteLater()
        self.job = CalibrationJob(paths, (cols, rows), pitch, self, april)
        self.job.progress.connect(self.status.setText)
        self.job.failed.connect(self.status.setText)
        self.job.result.connect(self.complete)
        self.job.finished.connect(self.ready)
        for obj in [self.kind, *self.inputs, self.demo, self.files, self.restore]:
            obj.setEnabled(False)
        self.job.start()

    def ready(self):
        for obj in [self.kind, *self.inputs, self.demo, self.files, self.restore]:
            obj.setEnabled(True)

    def complete(self, result):
        profile, img, errors, skipped = result
        self.apply(profile)
        self.canvas.display(qimage(img), reset=True)
        worst = max(errors, key=errors.get)
        self.status.setText(f"识别 {profile.views} 张，跳过 {len(skipped)} 张   /   最大单图 RMS "
                            f"{errors[worst]:.3f} px · {Path(worst).name}   /   预览第一张有效图")
        self.status.setToolTip("\n".join(skipped))

    def apply(self, profile):
        self.profile = profile
        self.save_btn.setEnabled(profile is not None)
        self.canvas.scene().clear()
        self.status.setToolTip("")
        if profile:
            k = profile.matrix
            mode = "模拟参数 · 仅用于合成图" if profile.synthetic else "实拍参数"
            self.info.setText(f"{mode}   /   {profile.board or '旧版参数'}   /   {profile.size[0]} × {profile.size[1]}   /   "
                              f"RMS {profile.rms:.3f} px   /   fx {k[0,0]:.2f}   fy {k[1,1]:.2f}"
                              f"   cx {k[0,2]:.2f}   cy {k[1,2]:.2f}")
        else:
            self.info.setText("暂无标定参数")
        self.changed.emit(profile)

    def save(self):
        name, _ = QFileDialog.getSaveFileName(self, "保存相机参数", "camera.json", "JSON (*.json)")
        if name:
            try:
                self.profile.save(name)
                self.status.setText(f"已保存 {name}")
            except OSError as exc:
                self.status.setText(str(exc))

    def load(self):
        name, _ = QFileDialog.getOpenFileName(self, "载入相机参数", "", "JSON (*.json)")
        if name:
            try:
                self.apply(Intrinsics.load(name))
                self.status.setText(f"已载入 {name}")
            except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
                self.status.setText(f"载入失败，保留原参数：{exc}")


class RegistrationPage(QWidget):
    mapping_changed = Signal()

    def __init__(self):
        super().__init__()
        self.profile = self.raw = self.truth = self.output = self.matrix = None
        self.corners = []
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        button(bar, "打开照片", self.open_image)
        button(bar, "模拟板图", self.simulate)
        self.correct = QCheckBox("镜头校正")
        self.correct.toggled.connect(self.prepare)
        bar.addWidget(self.correct)
        bar.addStretch()
        self.auto = button(bar, "识别绿板", self.detect)
        self.rotate = button(bar, "轮换起点", self.shift)
        self.undo = button(bar, "撤销", self.back)
        self.clear_btn = button(bar, "重新选点", self.clear)
        self.status = label(layout, "")
        self.canvas = Canvas()
        self.canvas.clicked.connect(self.click)
        layout.addWidget(self.canvas, 1)
        self.info = label(layout, "")
        bottom = QHBoxLayout()
        layout.addLayout(bottom)
        self.refs = QComboBox()
        self.refs.setMinimumWidth(115)
        bottom.addWidget(self.refs)
        self.refs.currentIndexChanged.connect(self.render)
        self.check = button(bottom, "检查锚点", self.inspect)
        self.check.setCheckable(True)
        bottom.addWidget(QLabel("叠加"))
        self.blend = QSlider(Qt.Orientation.Horizontal)
        self.blend.setRange(0, 100)
        self.blend.setValue(85)
        self.blend.valueChanged.connect(self.render)
        bottom.addWidget(self.blend)
        button(bottom, "适应窗口", self.canvas.fit)
        self.export = button(bottom, "导出 PNG", self.save)

    def board(self, parts, art, side, ref):
        self.parts, self.art, self.side = parts, art, side
        self.bounds = art.bounds.getRect() if art else None
        self.raw = self.truth = self.output = self.matrix = None
        self.canvas.scene().clear()
        self.correct.blockSignals(True)
        self.correct.setChecked(False)
        self.correct.blockSignals(False)
        self.refs.blockSignals(True)
        self.refs.clear()
        for part in parts:
            if part.side == side:
                self.refs.addItem(part.ref, part)
        self.refs.setCurrentText(ref)
        self.refs.blockSignals(False)
        self.status.setText("打开 PCB 工程后导入同面照片，或点击「模拟板图」体验离线配准。")
        self.info.setText("仅支持完整矩形板。底面实拍请先镜像至设计视角。")
        self.clear()

    def set_profile(self, profile):
        self.profile = profile
        self.prepare()

    def simulate(self):
        if self.bounds is None:
            self.bounds = (0., 0., 40/.0254, 25/.0254)
        self.raw, self.truth = demo_photo(self.art, self.parts, self.side, self.bounds)
        self.filename = "模拟板图"
        self.prepare()
        self.detect()

    def open_image(self):
        if not self.art:
            self.status.setText("请先从 PCB 设计图页打开含板框的嘉立创工程")
            return
        name, _ = QFileDialog.getOpenFileName(self, "打开 PCB 照片", "", "照片 (*.jpg *.jpeg *.png *.bmp)")
        if name:
            try:
                self.raw = read_image(name)
                self.truth = None
                self.filename = Path(name).name
                self.prepare()
            except (ValueError, OSError, cv2.error) as exc:
                self.status.setText(str(exc))

    def prepare(self, checked=None):
        self.correct.setEnabled(False)
        if self.raw is None:
            return
        synthetic = self.truth is not None
        allowed = self.profile is not None and synthetic == self.profile.synthetic
        reason = "未校正"
        if allowed and self.profile.size != self.raw.shape[1::-1]:
            allowed, reason = False, "未校正 · 分辨率不符"
        elif not allowed and self.profile:
            reason = "未校正 · 模拟与实拍参数不可混用"
        self.correct.blockSignals(True)
        self.correct.setEnabled(allowed)
        self.correct.setChecked(allowed and checked is not False)
        self.correct.blockSignals(False)
        self.photo = self.raw
        if self.correct.isChecked():
            self.photo = self.profile.correct(self.raw)
            reason = "已校正"
        side = "顶面" if self.side == "top" else "底面"
        self.status.setText(f"{self.filename}   /   {side}   /   {reason}   /   "
                            "按设计图左上、右上、右下、左下依次点选板角")
        self.clear()
        self.canvas.fit()

    def detect(self):
        self.clear()
        try:
            self.corners = green_corners(self.photo).tolist()
            self.solve()
        except ValueError as exc:
            self.info.setText(str(exc))

    def clear(self):
        self.mapping_changed.emit()
        self.matrix = self.output = None
        self.corners = []
        self.check.setChecked(False)
        self.auto.setEnabled(self.raw is not None)
        self.clear_btn.setEnabled(self.raw is not None)
        self.correct.setEnabled(self.raw is not None and self.profile is not None
                                and self.profile.synthetic == (self.truth is not None)
                                and self.profile.size == self.raw.shape[1::-1])
        self.render()

    def back(self):
        self.mapping_changed.emit()
        self.corners.pop()
        self.matrix = None
        self.render()

    def shift(self):
        self.corners.append(self.corners.pop(0))
        self.solve()

    def inspect(self):
        if self.check.isChecked():
            self.info.setText("点选照片中当前元件的封装锚点，测量其与预测位置的偏差。")
        else:
            self.render()

    def click(self, x, y):
        if self.matrix is not None:
            if self.check.isChecked():
                c = self.refs.currentData()
                expected = np.array([c.x_mm, c.y_mm])/.0254
                pixel = np.linalg.norm(project(self.matrix, [expected])[0]-[x, y])
                physical = np.linalg.norm(project(np.linalg.inv(self.matrix), [[x, y]])[0]-expected)*.0254
                self.info.setText(f"{c.ref}   /   手动锚点偏差 {pixel:.2f} px   ·   {physical:.3f} mm")
                self.check.setChecked(False)
            return
        if len(self.corners) < 4:
            self.corners.append([x, y])
            self.solve()

    def solve(self):
        self.mapping_changed.emit()
        self.matrix = None
        if len(self.corners) == 4:
            try:
                self.matrix = registration(self.bounds, self.corners)
            except ValueError as exc:
                self.render()
                self.info.setText(str(exc))
                return
        self.render()

    def render(self):
        solved = self.matrix is not None
        self.undo.setEnabled(bool(self.corners))
        self.rotate.setEnabled(solved)
        self.check.setChecked(False)
        for control in (self.export, self.check, self.blend):
            control.setEnabled(solved)
        if self.raw is None:
            return
        if not solved:
            self.output = None
            self.canvas.display(qimage(self.photo), self.corners)
            self.info.setText(f"已选 {len(self.corners)} / 4   ·   可滚轮放大、拖动平移，或自动识别绿色板框")
            return
        c = self.refs.currentData()
        self.output = diagram(self.art, self.parts, self.side, self.bounds, self.matrix,
                              c, self.photo, self.blend.value()/100)
        self.canvas.display(self.output, self.corners)
        note = "请核对 1 号角与位号方向，必要时轮换起点。"
        if self.truth is not None:
            xy = np.array([(p.x_mm, p.y_mm) for p in self.parts if p.side == self.side])/.0254
            err = np.linalg.norm(self.true_pixels(xy)-project(self.matrix, xy), axis=1)
            note = f"模拟 · {len(xy)} 个锚点平均偏差 {err.mean():.2f} px，最大 {err.max():.2f} px"
        self.info.setText(f"{c.ref}   /   {note}")

    def true_pixels(self, xy):
        """Known synthetic pixel locations, independent of the four detected corners."""
        if self.truth is None:
            raise ValueError("实拍图没有模拟真值")
        ideal = project(self.truth, xy)
        normalized = (ideal-DEMO_K[:2, 2])/DEMO_K.diagonal()[:2]
        world = np.column_stack((normalized, np.ones(len(xy))))
        truth = cv2.projectPoints(world, np.zeros(3), np.zeros(3), DEMO_K, DEMO_D)[0]
        if self.correct.isChecked():
            k = self.profile.matrix
            truth = cv2.undistortPoints(truth, k, self.profile.distortion, P=k)
        return truth[:, 0]

    def save(self):
        name, _ = QFileDialog.getSaveFileName(self, "导出叠加图", "overlay.png", "PNG (*.png)")
        if name:
            self.info.setText("叠加图已保存" if self.output.save(name, "PNG") else "保存失败")
