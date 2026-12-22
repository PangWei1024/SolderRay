"""MCP server for AI agents: read JLCEDA Pro projects and SolderRay assembly progress.

Every tool is read-only. Progress files are only read; marking parts done stays with the
operator in the desktop client. Run with: python -m solderray.mcp_server
"""
from collections import Counter
from dataclasses import dataclass
from functools import wraps
from math import hypot
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .assembly import AssemblyQueue, group, natural
from .eda.jlc import live_sessions, read_live
from .eda.project import board_files, ensure_qt, read_layout
from .model import Placement

MIL_MM = .0254
ensure_qt()  # Qt must start on the main thread; tools run in worker threads
SOURCE = ("source 为 .eprj3 / .epcb2 文件的绝对路径，或写 eda / eda:序号 读取"
          "正在运行的嘉立创 EDA 专业版当前 PCB 画布。board 仅在多板工程中指定 PCB 文件名。")

server = MCPServer(
    "solderray",
    title="SolderRay 光引智焊",
    version="0.1.0",
    instructions=(
        "SolderRay 读取嘉立创 EDA 专业版 PCB，用于手工贴片与焊接的装配引导。" + SOURCE +
        "坐标单位为毫米，取封装原点，未必是焊盘中心。底面沿用设计视角，翻板后左右镜像。"
        "所有工具只读，不修改工程或装配进度，当前也不驱动振镜或激光器。"
        "相同参数与封装只说明可能同料，物料编码、极性与不装项仍需人工核对。"),
)


def tool(description, cached=False):
    hints = ToolAnnotations(read_only_hint=True, destructive_hint=False,
                            idempotent_hint=cached, open_world_hint=False)
    def wrap(fn):
        @wraps(fn)
        def run(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except (OSError, ValueError) as exc:  # report as a tool error, not a crash
                raise ToolError(str(exc)) from exc
        return server.tool(description=description, annotations=hints, structured_output=True)(run)
    return wrap


@dataclass
class Board:
    label: str
    parts: list[Placement]
    outline: tuple | None = None  # left, bottom, right, top in mm, design Y up
    pads: int | None = None


_cache = {}


def load(source, board=None):
    text = (source or "").strip()
    if text.lower() == "eda" or text.lower().startswith("eda:"):
        number = text.partition(":")[2].strip()
        if number and not number.isdecimal():
            raise ValueError("实时画布请写成 eda 或 eda:序号")
        session, parts = read_live(int(number) if number else None)
        title = str(session.get("title") or "嘉立创 EDA").split(" | ")[0]
        return Board(f"嘉立创 EDA 实时画布 · {title}", parts)
    files = board_files(Path(text).expanduser())
    if board:
        files = [p for p in files if board in (p.stem, p.name)]
        if not files:
            raise ValueError(f"工程中没有名为 {board} 的 PCB")
    target = files[0]
    key = target.resolve(), target.stat().st_mtime_ns
    if key not in _cache:
        parts, art = read_layout(target)
        b = art.bounds
        outline = None if b.isEmpty() else tuple(v*MIL_MM for v in
                                                 (b.left(), b.top(), b.right(), b.bottom()))
        _cache.clear()
        _cache[key] = Board(f"已保存工程 · {target.name}", parts, outline,
                            sum(s.layer == "pads" for s in art.shapes))
    return _cache[key]


def row(p):
    return dict(ref=p.ref, value=p.value, package=p.package, side=p.side,
                x_mm=round(p.x_mm, 3), y_mm=round(p.y_mm, 3), rotation_deg=round(p.rotation_deg, 3))


def check_side(side):
    if side not in (None, "top", "bottom"):
        raise ValueError("side 只能是 top 或 bottom")
    return side


@tool("列出正在运行的嘉立创 EDA 专业版可见窗口及其工程路径。序号用于 source=\"eda:序号\"。")
def list_eda_sessions() -> dict[str, Any]:
    return dict(sessions=[dict(index=i, title=str(s.get("title") or ""), project=s.get("path"))
                          for i, s in enumerate(live_sessions(), 1)])


@tool("列出 .eprj3 工程中的 PCB 文件名，供其他工具的 board 参数使用。", cached=True)
def list_boards(project: str) -> dict[str, Any]:
    return dict(boards=[p.name for p in board_files(Path(project).expanduser())])


@tool("PCB 摘要：板框尺寸、焊盘数、两面元件数与物料组数。实时画布暂不提供板框和焊盘。" + SOURCE)
def board_summary(source: str, board: str | None = None) -> dict[str, Any]:
    b = load(source, board)
    sides = Counter(p.side for p in b.parts)
    return dict(source=b.label, components=len(b.parts), top=sides["top"], bottom=sides["bottom"],
                material_groups={s: len({group(p) for p in b.parts if p.side == s}) for s in sides},
                pads=b.pads,
                size_mm=None if b.outline is None else [round(b.outline[2]-b.outline[0], 2),
                                                        round(b.outline[3]-b.outline[1], 2)],
                missing_value_or_package=sum("—" in (p.value, p.package) for p in b.parts))


@tool("按位号、参数或封装搜索元件。不区分大小写，空格分隔的多个词需全部命中，query 为空时列出全部。" + SOURCE)
def find_components(source: str, query: str = "", side: str | None = None,
                    board: str | None = None, limit: int = 50) -> dict[str, Any]:
    b, side = load(source, board), check_side(side)
    words = query.casefold().split()
    hits = sorted((p for p in b.parts if side in (None, p.side)
                   and all(w in f"{p.ref} {p.value} {p.package}".casefold() for w in words)),
                  key=lambda p: natural(p.ref))
    limit = max(1, min(int(limit), 500))
    return dict(source=b.label, total=len(hits), parts=[row(p) for p in hits[:limit]],
                truncated=len(hits) > limit)


@tool("定位一个位号：设计坐标、在板框内的相对区域、同面最近的元件，以及同面同参数同封装的其他位号。" + SOURCE)
def locate_component(source: str, ref: str, board: str | None = None) -> dict[str, Any]:
    b = load(source, board)
    target = next((p for p in b.parts if p.ref.casefold() == ref.strip().casefold()), None)
    if target is None:
        raise ValueError(f"找不到位号 {ref}")
    face = [p for p in b.parts if p.side == target.side and p is not target]
    distance = lambda p: hypot(p.x_mm-target.x_mm, p.y_mm-target.y_mm)
    result = dict(
        source=b.label, part=row(target),
        nearest=[dict(ref=p.ref, value=p.value, package=p.package, distance_mm=round(distance(p), 2))
                 for p in sorted(face, key=distance)[:4]],
        same_value_and_package=sorted((p.ref for p in face if group(p) == group(target)), key=natural),
        notes=["坐标为封装原点，未必是焊盘中心", "实物振镜指示尚未接入，结果仅为设计坐标"])
    if b.outline:
        left, bottom, right, top = b.outline
        fx = (target.x_mm-left)/max(right-left, 1e-9)
        fy = (target.y_mm-bottom)/max(top-bottom, 1e-9)
        third = lambda f, names: names[min(2, max(0, int(f*3)))]
        result["board_position"] = dict(
            from_left_mm=round(target.x_mm-left, 2), from_bottom_mm=round(target.y_mm-bottom, 2),
            region=third(fy, "下中上") + third(fx, "左中右"),
            inside_outline=0 <= fx <= 1 and 0 <= fy <= 1)
        result["notes"].append("区域按设计视图（Y 轴向上）划分为三行三列" +
                               ("；底面元件翻板后左右对调" if target.side == "bottom" else ""))
    return result


@tool("生成一面的按物料装配顺序：相同参数与封装为一组，组内按位号自然排序，与桌面端装配队列一致。" + SOURCE)
def plan_assembly(source: str, side: str = "top", board: str | None = None) -> dict[str, Any]:
    b, side = load(source, board), check_side(side) or "top"
    face = AssemblyQueue(b.parts).faces.get(side, [])
    groups, last = [], None
    for p in face:
        if group(p) != last:
            groups.append(dict(step=len(groups)+1, value=p.value, package=p.package, refs=[]))
            last = group(p)
        groups[-1]["refs"].append(p.ref)
    for g in groups:
        g["count"] = len(g["refs"])
    return dict(source=b.label, side=side, components=len(face), groups=groups,
                notes=["参数或封装缺失的元件各自单独成组", "请核对物料编码、极性与不装项"])


@tool("读取桌面端「保存进度」生成的 JSON，汇总各板面已完成、暂缓与待装元件。工程与进度不匹配时报错。只读，不修改进度。" + SOURCE)
def assembly_progress(source: str, progress_file: str, board: str | None = None) -> dict[str, Any]:
    b = load(source, board)
    queue = AssemblyQueue(b.parts)
    queue.restore(Path(progress_file).expanduser())
    faces = {}
    for side, face in queue.faces.items():
        pending = [p.ref for p in face if p.ref not in queue.states]
        faces[side] = dict(total=len(face), done=sum(queue.states.get(p.ref) == "done" for p in face),
                           later=[p.ref for p in face if queue.states.get(p.ref) == "later"],
                           pending=len(pending), next_pending=pending[:10])
    return dict(source=b.label, current=row(queue.target), faces=faces)


def main():
    server.run("stdio")


if __name__ == "__main__":
    main()
