import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication
from solderray.desktop import Window
from solderray.eda.project import board_files, read_board


class ProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name) / "test.eprj3"
        self.project.write_text('{"format":"folder"}')
        self.board = self.project.parent / "pcb" / "main.epcb2"
        self.board.parent.mkdir()
        self.record("DOCHEAD", "", dict(docType="FOOTPRINT", uuid="fp"))
        self.record("META", "META", dict(title="C0402"))
        self.record("DOCHEAD", "", dict(docType="DEVICE", uuid="dev"))
        self.record("META", "META", dict(attributes=dict(Value="180pF")))
        self.record("DOCHEAD", "", dict(docType="PCB", uuid="board"))
        self.record("COMPONENT", "p", dict(layerId=2, x=100, y=-50, angle=90))
        for key, value in dict(Footprint="fp", Device="dev", Designator="C1").items():
            self.record("ATTR", key, dict(parentId="p", key=key, value=value))

    def record(self, kind, uid, data, ticket=1):
        with self.board.open("a", encoding="utf8") as f:
            header = dict(type=kind, id=uid, ticket=ticket)
            f.write(json.dumps(header) + "||" + json.dumps(data) + "|\n")

    def test_open(self):
        w = Window()
        with patch("solderray.desktop.QFileDialog.getOpenFileName",
                   return_value=(str(self.project), "")):
            w.open_project()
        c = w.map.target
        self.assertEqual((c.ref, c.value, c.package), ("C1", "180pF", "C0402"))
        self.assertEqual((c.side, c.x_mm, c.y_mm, c.rotation_deg), ("bottom", 2.54, -1.27, 90))
        w.close()

    def test_revisions(self):
        self.record("ATTR", "Designator", dict(parentId="p", key="Designator", value="C3"), 3)
        self.record("ATTR", "Designator", dict(parentId="p", key="Designator", value="C2"), 2)
        self.assertEqual(read_board(self.board)[0].ref, "C3")
        self.record("COMPONENT", "p", "", 5)
        with self.assertRaises(ValueError):
            read_board(self.board)

    def test_final_record_without_pipe(self):
        text = self.board.read_text(encoding="utf8").rstrip("\n")
        self.board.write_text(text.removesuffix("|"), encoding="utf8")
        self.assertEqual(read_board(self.board)[0].ref, "C1")
        self.board.write_text(text[:-20], encoding="utf8")
        with self.assertRaisesRegex(ValueError, "第 9 行"):
            read_board(self.board)

    def test_multi_board(self):
        other = self.board.with_name("second.epcb2")
        other.touch()
        self.assertEqual(board_files(self.project), [self.board, other])
        self.assertEqual(board_files(other), [other])
        with self.assertRaises(ValueError):
            read_board(other)
