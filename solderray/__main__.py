import argparse
from pathlib import Path

from PySide6.QtWidgets import QApplication
from .desktop import Window


def main():
    parser = argparse.ArgumentParser(description="SolderRay PCB 查看器")
    parser.add_argument("project", type=Path, nargs="?", help="嘉立创 .eprj3 或 .epcb2 文件")
    args = parser.parse_args()
    app = QApplication([])
    window = Window()
    if args.project:
        window.open_file(args.project)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
