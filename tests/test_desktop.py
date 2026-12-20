import unittest

from PySide6.QtWidgets import QApplication
from solderray.desktop import Window
from solderray.eda.jlc import decode, placements


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_search_and_face(self):
        w = Window()
        self.assertEqual({p.ref for p in w.map.matches}, {"R1", "R2"})
        w.query.setText("r4")
        self.assertEqual([p.ref for p in w.map.points], ["R4"])
        w.query.setText("missing")
        self.assertFalse(w.map.points)
        w.query.clear()
        self.assertEqual(w.listing.count(), 7)
        w.close()

    def test_coordinate_conversion(self):
        row = dict(ref="U1", layer=2, x=1000, y=-500, rotation=90)
        part, = placements([row])
        self.assertEqual((part.x_mm, part.y_mm, part.side), (25.4, -12.7, "bottom"))
        for invalid in ([], [row, row], [dict(row, x="nan")], [dict(row, layer=8)]):
            with self.assertRaises(ValueError):
                placements(invalid)

    def test_cli_reply(self):
        self.assertEqual(decode(b'{"ok":true,"value":[]}'), [])
        for raw in (b'{"ok":false}', b'{"ok":true,"value":null}', b''):
            with self.assertRaises(ValueError):
                decode(raw)
