"""Convert JLCEDA vector records to paths in board space (mil, Y up)."""
from dataclasses import dataclass, field
from math import atan2, degrees, hypot, radians, tan

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QFont, QPainterPath, QTransform


@dataclass
class Shape:
    layer: str
    path: QPainterPath
    side: str = ""
    ref: str = ""
    width: float = 0
    filled: bool = False


@dataclass
class Artwork:
    shapes: list[Shape] = field(default_factory=list)
    bounds: QRectF = field(default_factory=QRectF)
    hits: dict = field(default_factory=dict)
    skipped: int = 0

    def add(self, item):
        box = item.path.boundingRect()
        self.shapes.append(item)
        if item.layer == "board":
            self.bounds |= box if not box.isEmpty() else box.adjusted(-0.00001, -0.00001, 0.00001, 0.00001)
        if item.ref and item.layer in ("pads", "body"):
            self.hits[item.ref] = self.hits.get(item.ref, QRectF()) | box


def arc(path, sweep, x, y):
    start = path.currentPosition()
    dx, dy = x-start.x(), y-start.y()
    if not sweep or not (dx or dy):
        path.lineTo(x, y)
        return
    t = 0.5 / tan(radians(sweep)/2)
    cx, cy = x-dx/2-dy*t, y-dy/2+dx*t
    radius = hypot(cx-x, cy-y)
    angle = degrees(atan2(start.y()-cy, start.x()-cx))
    path.arcTo(QRectF(cx-radius, cy-radius, radius*2, radius*2), -angle, -sweep)


def poly(seq):
    path = QPainterPath()
    if isinstance(seq[0], list):
        for sub in seq:
            path.addPath(poly(sub))
    elif seq[0] == "R":
        x, y, w, h = seq[1:5]
        angle, radius = (seq[5:] + [0, 0])[:2]
        path.addRoundedRect(QRectF(0, -h, w, h), radius, radius)
        path = QTransform().translate(x, y).rotate(angle).map(path)
    elif seq[0] == "CIRCLE":
        path.addEllipse(QPointF(seq[1], seq[2]), seq[3], seq[3])
    else:
        path.moveTo(*seq[:2])
        i = 2
        while i < len(seq):
            if seq[i] == "ARC":
                arc(path, *seq[i+1:i+4])
                i += 4
            elif seq[i] == "Z":
                path.closeSubpath()
                i += 1
            else:
                if seq[i] == "L":
                    i += 1
                path.lineTo(seq[i], seq[i+1])
                i += 2
    return path


def pad_path(spec):
    shape = QPainterPath()
    kind = spec.get("padType") or spec.get("holeType")
    if kind in ("POLYGON", "POLY"):
        return poly(spec["path"])
    w, h = spec["width"], spec["height"]
    rect = QRectF(-w/2, -h/2, w, h)
    if kind == "ELLIPSE":
        shape.addEllipse(rect)
    elif kind in ("RECT", "OVAL", "ROUND", "OBLONG"):
        radius = min(w, h)/2 if kind != "RECT" else spec.get("radius", 0)
        shape.addRoundedRect(rect, radius, radius)
    else:
        raise ValueError("unsupported pad")
    return shape


def lettering(data, text):
    # Size the actual glyph bounds, independent of desktop DPI.
    font = QFont("Consolas")
    font.setPixelSize(100)
    font.setWeight(QFont.Weight.Medium)
    path = QPainterPath()
    path.addText(0, 0, font, text)
    box = path.boundingRect()
    origin = data.get("origin", "LEFT_BOTTOM")
    x = box.left() if "LEFT" in origin else box.right() if "RIGHT" in origin else box.center().x()
    y = box.bottom() if "BOTTOM" in origin else box.top() if "TOP" in origin else box.center().y()
    scale = data.get("fontSize", 45) / max(1, box.height())
    # Compress the advance for compact PCB lettering while preserving cap height.
    tr = QTransform().translate(data["x"], data["y"]).rotate(data.get("angle", 0))
    tr.scale(scale * (-0.85 if data.get("mirror") else 0.85), -scale).translate(-x, -y)
    return tr.map(path)


def draw_record(art, kind, d, transform, ref="", flipped=False):
    layer = d.get("layerId")
    side = ""
    if layer in (1, 2, 3, 4):
        side = "bottom" if (layer in (2, 4)) != flipped else "top"
    if kind == "PAD":
        tr = QTransform().translate(d["centerX"], d["centerY"]).rotate(d.get("padAngle", 0))
        offset = QTransform().translate(d.get("padOffsetX", 0), d.get("padOffsetY", 0))
        pad = offset.map(pad_path(d["defaultPad"]))
        art.add(Shape("pads", transform.map(tr.map(pad)), side, ref, filled=True))
        if d.get("hole"):
            hole = QTransform().rotate(d.get("relativeAngle", 0)).map(pad_path(d["hole"]))
            art.add(Shape("holes", transform.map(tr.map(hole)), side, ref, filled=True))
        return
    if layer not in (3, 4, 11, 48):
        return
    group = {11: "board", 48: "body"}.get(layer, "silk")
    if layer == 48 and ref:
        side = "bottom" if flipped else "top"
    filled = kind in ("FILL", "ATTR", "STRING")
    if kind in ("ATTR", "STRING"):
        if kind == "ATTR" and not d.get("valueVisible"):
            return
        text = d.get("value") or d.get("text") or d.get("string")
        if not text or d.get("x") is None or d.get("y") is None:
            return
        path = lettering(d, str(text))
    elif kind in ("LINE", "ARC"):
        path = QPainterPath(QPointF(d["startX"], d["startY"]))
        arc(path, d.get("angle", 0), d["endX"], d["endY"])
    else:
        path = poly(d["path"])
    art.add(Shape(group, transform.map(path), side, ref, d.get("width") or 1, filled))


def build_artwork(records, links):
    art = Artwork()
    def append(items, transform, ref="", flipped=False):
        for kind, data in items:
            try:
                draw_record(art, kind, data, transform, ref, flipped)
            except (KeyError, TypeError, IndexError, ValueError, OverflowError):
                art.skipped += 1

    append(records.get(None, []), QTransform())
    for component, footprint in links:
        tr = QTransform().translate(component.x_mm/0.0254, component.y_mm/0.0254)
        tr.rotate(component.rotation_deg)
        bottom = component.side == "bottom"
        if bottom:
            tr.scale(-1, 1)
        if not footprint or footprint not in records:
            art.skipped += 1
            continue
        append(records[footprint], tr, component.ref, bottom)
    return art
