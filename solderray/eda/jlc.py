"""Read-only bridge to a running JLCEDA Pro PCB editor."""
import json
import os
from pathlib import Path
import shutil
import subprocess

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
    const device = c.getState_Component()?.uuid?.name;
    const name = c.getState_Name();
    return {
        ref: c.getState_Designator(),
        // Same order as saved projects: Value, then device title. Name may be an
        // unresolved template such as "={Manufacturer Part}".
        value: props.Value || device || (/^=\\{/.test(name || "") ? "" : name) || c.getState_SupplierId(),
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


def run_cli(*args, timeout=20):
    """Blocking CLI call for headless callers. The desktop uses QProcess instead."""
    try:
        reply = subprocess.run([executable(), *args], capture_output=True, timeout=timeout,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise ValueError("嘉立创 EDA 响应超时") from exc
    except OSError as exc:
        raise ValueError("无法启动嘉立创 EDA 专业版，请设置 SOLDERRAY_EDA 路径") from exc
    if reply.returncode:
        raise ValueError("读取失败，请确认已打开工程并选中 PCB 画布")
    return decode(reply.stdout)


def live_sessions():
    rows = run_cli("session", "list")
    return [s for s in rows if isinstance(s, dict) and s.get("status") == "alive"
            and not s.get("headless") and s.get("sessionId")]


def read_live(index=None):
    """Read the current PCB canvas of the 1-based visible editor window."""
    sessions = live_sessions()
    if not sessions:
        raise ValueError("请先在嘉立创 EDA 专业版打开工程并切换到 PCB 画布")
    if index is None and len(sessions) > 1:
        raise ValueError(f"有 {len(sessions)} 个编辑器窗口，请用 eda:序号 指定")
    index = index or 1
    if not 1 <= index <= len(sessions):
        raise ValueError(f"窗口序号应为 1–{len(sessions)}")
    session = sessions[index-1]
    rows = run_cli("invoke", "--session", str(session["sessionId"]), "--code", READ_COMPONENTS)
    return session, placements(rows)
