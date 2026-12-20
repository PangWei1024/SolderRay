from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Placement:
    ref: str
    value: str
    package: str
    x_mm: float
    y_mm: float
    rotation_deg: float
    side: str

    def __post_init__(self):
        if not all((self.ref, self.value, self.package)):
            raise ValueError("位号、参数和封装不能为空")
        if self.side not in ("top", "bottom"):
            raise ValueError("板面必须为 top 或 bottom")
        if not all(map(isfinite, (self.x_mm, self.y_mm, self.rotation_deg))):
            raise ValueError("坐标或角度不是有限数值")


def select(parts, ref):
    target = next((p for p in parts if p.ref == ref), None)
    if target is None:
        raise ValueError(f"找不到位号 {ref}")
    face = [p for p in parts if p.side == target.side]
    matches = [p for p in face if (p.value, p.package) == (target.value, target.package)]
    return face, target, matches
