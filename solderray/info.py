"""Headless summary of a saved JLCEDA Pro project, for scripts and reproducible checks."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys

from .eda.project import board_files, read_layout


def summarize(path: Path, board: str | None = None):
    from PySide6.QtGui import QGuiApplication
    if QGuiApplication.instance() is None:  # outline text needs fonts, no window is shown
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        summarize.app = QGuiApplication([])
    boards = board_files(path)
    if board:
        boards = [p for p in boards if p.stem == board or p.name == board]
        if not boards:
            raise ValueError(f"工程中没有名为 {board} 的 PCB")
    target = boards[0]
    parts, art = read_layout(target)
    bounds = art.bounds
    size = None if bounds.isEmpty() else [round(bounds.width()*.0254, 2),
                                          round(bounds.height()*.0254, 2)]
    sides = Counter(p.side for p in parts)
    return {
        "board": target.name,
        "boards": [p.name for p in board_files(path)],
        "size_mm": size,
        "pads": sum(s.layer == "pads" for s in art.shapes),
        "components": len(parts),
        "top": sides["top"],
        "bottom": sides["bottom"],
        "parts": [dict(ref=p.ref, value=p.value, package=p.package, side=p.side,
                       x_mm=round(p.x_mm, 3), y_mm=round(p.y_mm, 3), rotation_deg=p.rotation_deg)
                  for p in sorted(parts, key=lambda p: p.ref)],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m solderray.info",
                                     description="读取已保存的嘉立创 EDA 专业版工程，输出 PCB 与元件摘要")
    parser.add_argument("project", type=Path, help=".eprj3 清单或 .epcb2 文件")
    parser.add_argument("--board", help="多块 PCB 时指定文件名，默认取第一块")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args(argv)
    try:
        info = summarize(args.project, args.board)
    except (OSError, ValueError) as exc:
        print(f"读取失败：{exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    size = "未识别板框" if info["size_mm"] is None else "{} × {} mm".format(*info["size_mm"])
    print(f"PCB {info['board']} · {size} · {info['pads']} 个焊盘 · "
          f"{info['components']} 个元件（顶面 {info['top']}，底面 {info['bottom']}）")
    for p in info["parts"]:
        side = "顶" if p["side"] == "top" else "底"
        print(f"{p['ref']:<8}{side}  X {p['x_mm']:>9.3f}  Y {p['y_mm']:>9.3f}  "
              f"{p['rotation_deg']:>6g}°  {p['value']}  {p['package']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
