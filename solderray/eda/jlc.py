"""Read-only bridge to a running JLCEDA Pro PCB editor."""
import json
import os
from pathlib import Path
import shutil

from ..model import Placement


def executable():
    override = os.getenv("SOLDERRAY_EDA")
    if override:
        return override
    found = shutil.which("lceda-pro.exe")
    if found:
        return found
    for base in (os.getenv("ProgramFiles"), "D:/Program Files", os.getenv("LOCALAPPDATA")):
        if base:
            path = Path(base) / "lceda-pro" / "lceda-pro.exe"
            if path.is_file():
                return str(path)
    return "lceda-pro"


READ_COMPONENTS = """
const parts = await eda.pcb_PrimitiveComponent.getAll();
return parts.map(c => {
    const fp = c.getState_Footprint();
    const props = c.getState_OtherProperty() || {};
    return {
        ref: c.getState_Designator(),
        value: props.Value || c.getState_Name() || c.getState_SupplierId(),
        package: fp?.name || fp?.uuid,
        x: c.getState_X(), y: c.getState_Y(),
        rotation: c.getState_Rotation(), layer: c.getState_Layer()
    };
});
"""


def decode(raw):
    result = json.loads(raw)
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise ValueError("EDA 请求失败，请确认已打开 PCB 画布")
    if not isinstance(result.get("value"), list):
        raise ValueError("EDA 返回的数据类型不匹配")
    return result["value"]


def placements(rows):
    result = []
    seen = set()
    for index, row in enumerate(rows, 1):
        try:
            ref = (row.get("ref") or "").strip()
            if not ref or ref in seen:
                raise ValueError(f"位号为空或重复：{ref}")
            side = {1: "top", 2: "bottom"}[row["layer"]]
            result.append(Placement(ref, str(row.get("value") or "—"),
                                    str(row.get("package") or "—"),
                                    float(row["x"]) * 0.0254, float(row["y"]) * 0.0254,
                                    float(row["rotation"]), side))
            seen.add(ref)
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
            raise ValueError(f"元件 {index} 数据异常：{exc}") from exc
    if not result:
        raise ValueError("没有元件，请在嘉立创 EDA 中切换到 PCB 画布")
    return result
