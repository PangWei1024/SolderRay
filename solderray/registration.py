"""Static PCB projection. Artwork uses mil, image coordinates use pixels."""
import cv2
import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPolygonF, QTransform

from .vision import DEMO_D, DEMO_K, DEMO_SIZE, project, rectangle, registration


def qimage(bgr):
    h, w = bgr.shape[:2]
    return QImage(bgr.data, w, h, bgr.strides[0], QImage.Format.Format_BGR888).copy()


def transform(h):
    return QTransform(*h.T.ravel().tolist())


def diagram(art, parts, side, bounds, h, target=None, background=None, opacity=.85):
    """Render a clean simulated board or blend the engineering layers over a photo."""
    photo = background is not None
    img = qimage(background) if photo else QImage(*DEMO_SIZE, QImage.Format.Format_RGB32)
    if not photo:
        img.fill(QColor("#17242d"))
    p = QPainter(img)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tr = transform(h)
        corners = project(h, rectangle(bounds))
        font = QFont('Consolas')
        font.setPixelSize(20)
        p.setFont(font)
        border = QPolygonF([QPointF(*xy) for xy in corners])
        p.setOpacity(opacity if photo else 1.)
        p.setPen(QPen(QColor("#56ebcb"), 2) if photo else Qt.PenStyle.NoPen)
        p.setBrush(Qt.BrushStyle.NoBrush if photo else QColor("#166048"))
        p.drawPolygon(border)
        if art:
            for item in art.shapes:
                if item.side and item.side != side:
                    continue
                path = tr.map(item.path)
                if photo:
                    if item.layer not in ("pads", "body", "board"):
                        continue
                    color = {"pads": "#ffce6d", "body": "#68dfff", "board": "#50ffcf"}[item.layer]
                    p.setPen(QPen(QColor(color), 2))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawPath(path)
                elif item.layer in ("pads", "silk", "holes"):
                    color = QColor({"pads": "#deb567", "silk": "#e1eee3", "holes": "#17242d"}[item.layer])
                    if item.filled:
                        p.fillPath(path, color)
                    else:
                        p.setPen(QPen(color, max(1., item.width*900/bounds[2])))
                        p.setBrush(Qt.BrushStyle.NoBrush)
                        p.drawPath(path)
        for c in parts:
            if c.side != side:
                continue
            point = tr.map(QPointF(c.x_mm/.0254, c.y_mm/.0254))
            if not art:
                p.setPen(QPen(QColor("#75dbfe" if photo else "#e3bc73"), 3))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(point, 11, 11)
                if not photo:
                    p.drawText(point+QPointF(18, 5), c.ref)
            if photo and c == target:
                p.setPen(QPen(QColor("#ff9245"), 4))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(point, 22, 22)
                p.drawLine(point-QPointF(12, 0), point+QPointF(12, 0))
                p.drawLine(point-QPointF(0, 12), point+QPointF(0, 12))
                p.setPen(QColor("#ffffff"))
                box = p.fontMetrics().boundingRect(c.ref).adjusted(-6, -3, 6, 3)
                box.moveTo(min(img.width()-box.width(), int(point.x()+24)), max(0, int(point.y()-40)))
                p.fillRect(box, QColor("#0c2630"))
                p.drawText(box, Qt.AlignmentFlag.AlignCenter, c.ref)
    finally:
        p.end()
    return img


def demo_photo(art, parts, side, bounds):
    """Render an ideal plane, apply known lens distortion, retain independent truth."""
    _, _, w, h = bounds
    scale = min(970/w, 660/h)
    rx, ry = w*scale/2, h*scale/2
    corners = [[640-rx*.92, 480-ry-25], [640+rx, 480-ry+52],
               [640+rx*.91, 480+ry], [640-rx, 480+ry-45]]
    truth = registration(bounds, corners)
    image = diagram(art, parts, side, bounds, truth).convertToFormat(QImage.Format.Format_RGB888)
    pixels = np.frombuffer(image.constBits(), np.uint8).reshape(960, 1280, 3)
    grid = np.indices((960, 1280), np.float32)[::-1].transpose(1, 2, 0).copy()
    mapping = cv2.undistortPoints(grid.reshape(-1, 1, 2), DEMO_K, DEMO_D, P=DEMO_K)
    raw = cv2.remap(cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR), mapping.reshape(grid.shape),
                    None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return raw, truth
