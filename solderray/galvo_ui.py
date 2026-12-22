"""Virtual projection over the current registered image. No hardware transport."""


import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget,
)

from .galvo import MIL_MM, VirtualGalvo
from .registration import qimage
from .vision_ui import Canvas, button, label


def polyline(painter, points, color, width, dashed=False):
    pen = QPen(QColor(color), width)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    if dashed:
        pen.setStyle(Qt.PenStyle.DashLine)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPolyline(QPolygonF([QPointF(*xy) for xy in points]))


def contours(art, part, side, layer):
    if not art:
        return
    for item in art.shapes:
        if item.ref != part.ref or item.layer != layer or item.side not in ("", side):
            continue
        for polygon in item.path.toSubpathPolygons():
            xy = np.array([(p.x(), p.y()) for p in polygon])*MIL_MM
            if len(xy) > 1:
                # Interpolate before passing the line through nonlinear virtual optics.
                yield np.vstack([np.linspace(a, b, 12, endpoint=False)
                                 for a, b in zip(xy, xy[1:])] + [xy[-1:]])


class GalvoPage(QWidget):
    def __init__(self, registration):
        super().__init__()
        self.reg = registration
        self.model = self.output = self.custom = self.result = None
        self.setStyleSheet("""
            QLabel#metric {font: 16px 'Consolas'; color:#d8f4fc; background:#132d38;
                            padding:9px; border-radius:5px;}
            QLabel#heading {font:bold 16px 'Microsoft YaHei UI'; color:#6ae4c3;}
            QPushButton#go {color:#092521; background:#69e4c3; font-weight:bold;}
            QComboBox {padding:7px; background:#142e3a; border:1px solid #315566; border-radius:5px;}
        """)
        root = QVBoxLayout(self)
        bar = QHBoxLayout()
        root.addLayout(bar)
        self.demo = button(bar, "模拟板图", self.simulate)
        self.fit = button(bar, "7 × 7 标定", self.calibrate)
        self.fit.setObjectName("go")
        self.compensate = QCheckBox("应用补偿")
        self.grid = QCheckBox("标定网格")
        for control in (self.compensate, self.grid):
            bar.addWidget(control)
            control.toggled.connect(self.render)
        bar.addStretch()
        self.canvas = Canvas()
        self.canvas.clicked.connect(self.pick)
        button(bar, "适应窗口", self.canvas.fit)
        self.export = button(bar, "导出 PNG", self.save)
        body = QHBoxLayout()
        root.addLayout(body, 1)
        body.addWidget(self.canvas, 1)
        panel = QWidget()
        panel.setFixedWidth(275)
        body.addWidget(panel)
        side = QVBoxLayout(panel)
        side.setSpacing(7)
        label(side, "虚拟振镜   /   仅仿真").setObjectName("heading")
        self.source = label(side, "")
        self.refs = QComboBox()
        self.refs.currentIndexChanged.connect(self.change_ref)
        side.addWidget(self.refs)
        self.mode = QComboBox()
        self.mode.addItems(["元件轮廓", "焊盘边界", "中心点"])
        self.mode.currentIndexChanged.connect(self.render)
        side.addWidget(self.mode)
        self.readouts = []
        for name in ("PCB 坐标   mm", "相机像素   px", "振镜坐标   UV  /  ±1", "模拟落点   px"):
            label(side, name)
            row = label(side, "—")
            row.setObjectName("metric")
            self.readouts.append(row)
        self.error = label(side, "")
        self.total = label(side, "")
        self.error.setStyleSheet("color:#ffcf87")
        side.addStretch()
        self.score = label(side, "")
        self.score.setStyleSheet("color:#6ae4c3")
        self.status = label(root, "")
        self.legend = label(root, "青色虚线为目标，绿色为模拟投影。点选板面可反查坐标。")
        self.invalidate()

    def invalidate(self):
        self.model = self.output = self.result = self.custom = None
        self.compensate.setChecked(False)
        self.grid.setChecked(False)
        self.canvas.scene().clear()
        self.canvas.level = 0
        self.canvas.scene().setSceneRect(0, 0, 0, 0)
        self.refs.clear()
        self.source.setText("等待 PCB 配准")
        self.status.setText("请先完成 PCB 配准，或点击「模拟板图」开始离线演示。")
        self.clear_data()
        self.score.clear()
        self.legend.setText("青色虚线为目标，绿色为模拟投影。点选板面可反查坐标。")
        for control in (self.fit, self.refs, self.mode, self.compensate, self.grid):
            control.setEnabled(False)

    def clear_data(self):
        self.result = self.output = None
        self.export.setEnabled(False)
        for row in self.readouts:
            row.setText("—")
        self.error.clear()
        self.total.clear()

    def simulate(self):
        if self.reg.raw is not None and self.reg.truth is None:
            self.status.setText("当前有实拍照片。请在 PCB 配准页切换至模拟板图，以免覆盖选点。")
            return
        self.reg.simulate()
        self.refresh()
        if self.model:
            self.calibrate()

    def refresh(self):
        r = self.reg
        self.demo.setEnabled(r.raw is None or r.truth is not None)
        if r.matrix is None:
            self.invalidate()
            if r.raw is not None:
                self.status.setText("板角尚未配准，请在 PCB 配准页确认四角。")
            return
        if self.model is None:
            self.model = VirtualGalvo(r.photo.shape[1::-1], r.matrix)
            self.fit.setEnabled(True)
            self.refs.setEnabled(True)
            self.mode.setEnabled(True)
            self.source.setText(f"{r.filename}   ·   {'顶面' if r.side == 'top' else '底面'}"
                                f"   ·   {'已校正' if r.correct.isChecked() else '未校正'}")
            self.refs.blockSignals(True)
            for i in range(r.refs.count()):
                part = r.refs.itemData(i)
                self.refs.addItem(f"{part.ref}    {part.value}", part)
            self.refs.blockSignals(False)
            self.canvas.level = 0
        self.refs.setCurrentIndex(r.refs.currentIndex())
        self.render()

    def change_ref(self, index):
        if index < 0 or not self.model:
            return
        self.custom = None
        self.reg.refs.setCurrentIndex(index)
        self.render()

    def calibrate(self):
        if not self.model:
            return
        self.model.calibrate()
        self.compensate.setEnabled(True)
        self.grid.setEnabled(True)
        self.compensate.setChecked(True)
        self.render()

    def pick(self, x, y):
        if not self.model:
            return
        mm = self.model.from_pixels([[x, y]])[0]
        bx, by, w, h = self.reg.bounds
        if not (bx <= mm[0]/MIL_MM <= bx+w and by <= mm[1]/MIL_MM <= by+h):
            self.status.setText("点击位置在板框外，保留原目标。")
            return
        self.custom = mm
        self.refs.blockSignals(True)
        self.refs.setCurrentIndex(-1)
        self.refs.setPlaceholderText("手动点选 · 选择位号返回")
        self.refs.blockSignals(False)
        self.mode.setEnabled(False)
        self.render()

    def render(self):
        if not self.model:
            return
        self.clear_data()
        m, r = self.model, self.reg
        compensated = self.compensate.isEnabled() and self.compensate.isChecked()
        part = self.refs.currentData()
        self.mode.setEnabled(part is not None)
        if part is None and self.custom is None:
            return
        xy = [part.x_mm, part.y_mm] if part else self.custom
        name = part.ref if part else "XY"
        paths = []
        fallback = False
        if part and self.mode.currentIndex() < 2:
            layer = ("body", "pads")[self.mode.currentIndex()]
            paths = list(contours(r.art, part, r.side, layer))
            fallback = not paths
        if m.weights is not None:
            errors = m.residuals(compensated)
            self.score.setText(f"36 个独立检查点\n平均 {errors.mean():.2f} px   最大 {errors.max():.2f} px")
        else:
            self.score.setText("未标定 · 使用理想线性映射")
        try:
            result = m.project_mm([xy], compensated)
            lines = [m.project_mm(path, compensated) for path in paths]
        except ValueError as exc:
            self.status.setText(str(exc))
            self.canvas.display(qimage(r.photo))
            return
        self.result = result
        for i, values in enumerate([result.pcb, result.pixels, result.uv, result.landed]):
            self.readouts[i].setText(f"{values[0,0]:.4f}    {values[0,1]:.4f}" if i == 2 else
                                     f"{values[0,0]:.2f}    {values[0,1]:.2f}")
        px = np.linalg.norm(result.landed-result.pixels)
        mm = np.linalg.norm(result.returned-result.pcb)
        self.error.setText(f"投影偏差   {px:.2f} px   /   {mm:.3f} mm")
        if r.truth is not None:
            anchors = np.array([(c.x_mm, c.y_mm) for c in r.parts if c.side == r.side])
            try:
                spots = m.project_mm(anchors, compensated).landed
                residual = np.linalg.norm(spots-r.true_pixels(anchors/MIL_MM), axis=1)
                self.total.setText(f"含配准 · {len(anchors)} 个元件锚点\n平均 {residual.mean():.2f} px   最大 {residual.max():.2f} px")
            except ValueError:
                self.total.setText("部分锚点越界，未统计全板偏差")
        self.output = self.paint_projection(lines, compensated, name)
        self.canvas.display(self.output)
        self.export.setEnabled(True)
        self.legend.setText("青色虚线为目标，绿色为模拟投影。点选板面可反查坐标。"
                            + ("   蓝点为标定点，黄圈为检查点。" if self.grid.isChecked() else ""))
        note = "无该层图形，改用中心点" if fallback else self.mode.currentText() if part else "手动点选"
        self.status.setText(f"{name}   /   {note}   /   {'已补偿' if compensated else '未补偿'}"
                            "   ·   仅模拟投影偏差，不含照片配准误差。")

    def paint_projection(self, lines, compensated, name):
        image = qimage(self.reg.photo)
        p = QPainter(image)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            m = self.model
            size = max(.6, min(image.width()/1280, image.height()/960))
            if self.grid.isChecked() and m.observed is not None:
                nodes = m.observed.reshape(7, 7, 2)
                for line in [*nodes, *nodes.swapaxes(0, 1)]:
                    polyline(p, line, "#809ee5ff", 1.4*size)
                for xy in m.observed:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor("#8de7ff"))
                    p.drawEllipse(QPointF(*xy), 5*size, 5*size)
                for xy in m.forward(m.probes):
                    p.setPen(QPen(QColor("#ffc366"), 2*size))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawEllipse(QPointF(*xy), 5*size, 5*size)
            for line in lines:
                polyline(p, line.pixels, "#6adeff", 3*size, True)
                for color, width in (("#2648ff67", 20), ("#5648ff67", 10),
                                     ("#5eff80", 4), ("#efffed", 1.6)):
                    polyline(p, line.landed, color, width*size)
            point = QPointF(*self.result.pixels[0])
            spot = QPointF(*self.result.landed[0])
            p.setPen(QPen(QColor("#83eaff"), 2*size, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(point, 19*size, 19*size)
            if (point-spot).manhattanLength() > 8*size:
                p.drawLine(point, spot)
            glow = QRadialGradient(spot, 22*size)
            for stop, color in ((0, "#ffffff"), (.15, "#caffb8"), (.32, "#53ff66"), (1, "#003fff60")):
                glow.setColorAt(stop, QColor(color))
            p.setBrush(glow)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(spot, 22*size, 22*size)
            font = QFont("Consolas")
            font.setPixelSize(round(20*size))
            font.setBold(True)
            p.setFont(font)
            text = f"SIM   /   {name}   /   {'CAL' if compensated else 'RAW'}"
            box = p.fontMetrics().boundingRect(text).adjusted(-12, -7, 12, 7)
            box.moveTo(14, 14)
            p.fillRect(box, QColor("#0b1a23"))
            p.setPen(QColor("#79ffad"))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        finally:
            p.end()
        return image

    def save(self):
        name, _ = QFileDialog.getSaveFileName(self, "导出模拟投影", "simulation.png", "PNG (*.png)")
        if name and self.output is not None:
            self.status.setText("模拟投影已保存" if self.output.save(name, "PNG") else "保存失败")
