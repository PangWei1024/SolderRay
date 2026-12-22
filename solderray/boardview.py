from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QTransform, QPainterPath
from PySide6.QtWidgets import QWidget


class BoardView(QWidget):
    picked = Signal(str)
    points = ()
    matches = frozenset()
    target = None
    art = None
    drag = None

    def __init__(self):
        super().__init__()
        self.layers = {"board", "pads", "body", "silk"}
        self.reset_view()

    def reset_view(self):
        self.zoom = 1.
        self.offset = QPointF()
        self.update()

    def set_layer(self, layer, enabled):
        if enabled:
            self.layers.add(layer)
        else:
            self.layers.discard(layer)
        self.update()

    def wheelEvent(self, event):
        if not self.art:
            return
        old = self.zoom
        self.zoom = max(0.5, min(60., old * 1.22 ** (event.angleDelta().y()/120)))
        delta = event.position() - QPointF(self.width()/2, self.height()/2)
        self.offset = delta + (self.offset-delta)*(self.zoom/old)
        self.update()

    def mousePressEvent(self, event):
        if self.art and event.button() == Qt.MouseButton.LeftButton:
            self.drag = (event.position(), self.offset)

    def mouseMoveEvent(self, event):
        if self.drag:
            self.offset = self.drag[1] + (event.position()-self.drag[0])
            self.update()

    def mouseReleaseEvent(self, event):
        if not self.drag:
            return
        start, self.drag = self.drag[0], None
        if (event.position()-start).manhattanLength() > 4 or not self.art or not self.points:
            return
        position = self.transform().inverted()[0].map(event.position())
        for c in self.points:
            box = self.art.hits.get(c.ref)
            if box and box.adjusted(-4, -4, 4, 4).contains(position):
                self.picked.emit(c.ref)
                break

    def transform(self):
        bounds = self.art.bounds
        scale = self.zoom * min((self.width()-48)/max(bounds.width(), 1),
                                (self.height()-48)/max(bounds.height(), 1))
        center = bounds.center()
        tr = QTransform().translate(self.width()/2 + self.offset.x(), self.height()/2 + self.offset.y())
        return tr.scale(scale, -scale).translate(-center.x(), -center.y())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#091921"))
        p.setPen(QColor("#24404a"))
        for x in range(10, self.width(), 20):
            for y in range(10, self.height(), 20):
                p.drawPoint(x, y)
        if not self.points:
            return
        if not self.art:
            self.draw_points(p)
            return
        tr = self.transform()
        p.setTransform(tr)
        scale = max(.001, tr.m11())
        no_brush = Qt.BrushStyle.NoBrush
        visible = [s for s in self.art.shapes if not s.side or s.side == self.target.side]
        if "board" in self.layers:
            board = QPainterPath()
            for item in visible:
                if item.layer == "board":
                    board.addPath(item.path)
            p.fillPath(board, QColor("#104e43"))
            p.setPen(QPen(QColor("#65bf9d"), 2/scale))
            p.drawPath(board)
        colors = {"pads": "#efbb61", "holes": "#071720", "silk": "#fffbea", "body": "#4ee7fb"}
        for layer, color in colors.items():
            if ("pads" if layer == "holes" else layer) not in self.layers:
                continue
            for item in visible:
                if item.layer != layer:
                    continue
                if layer == "body":
                    p.fillPath(item.path, QColor(51, 207, 232, 38))
                    outline = QPen(QColor(color), max(1.9/scale, item.width))
                    outline.setDashPattern([4., 2.])
                    p.setPen(outline)
                    p.setBrush(no_brush)
                    p.drawPath(item.path)
                elif item.filled:
                    p.fillPath(item.path, QColor(color))
                else:
                    pen = QPen(QColor(color), max(item.width, 1.4/scale))
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                    p.setPen(pen)
                    p.setBrush(no_brush)
                    p.drawPath(item.path)
        for part in self.matches | {self.target}:
            rect = self.art.hits.get(part.ref)
            if not rect:
                continue
            active = part == self.target
            pen = QPen(QColor("#ff9948" if active else "#68ffae"), (2.5 if active else 1.5)/scale)
            if not active:
                pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(no_brush)
            margin = 4 + 2/scale
            p.drawRoundedRect(rect.adjusted(-margin, -margin, margin, margin), 9, 9)

    def draw_points(self, p):
        xs, ys = [c.x_mm for c in self.points], [c.y_mm for c in self.points]
        w, h = self.width(), self.height()
        scale = min((w-100)/(max(xs)-min(xs) or 1), (h-100)/(max(ys)-min(ys) or 1))
        cx, cy = (max(xs)+min(xs))/2, (max(ys)+min(ys))/2
        for c in sorted(self.points, key=lambda a: a == self.target):
            x, y = round(w/2+(c.x_mm-cx)*scale), round(h/2-(c.y_mm-cy)*scale)
            color = QColor("#ffc46b" if c == self.target else "#59e0bc" if c in self.matches else "#a6bec9")
            p.setPen(QPen(color, 2))
            p.setBrush(color)
            p.drawEllipse(x-6, y-6, 12, 12)
            p.drawText(x-50, y+12, 100, 24, Qt.AlignmentFlag.AlignCenter, c.ref)
