from PySide6.QtWidgets import QApplication
from .desktop import Window


def main():
    app = QApplication([])
    window = Window()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
