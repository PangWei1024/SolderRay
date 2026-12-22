import unittest

from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication

from solderray.artwork import build_artwork, poly
from solderray.desktop import Window
from solderray.model import Placement


class ArtworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_arc(self):
        path = poly([1, 0, "ARC", 90, 0, 1])
        self.assertAlmostEqual(path.currentPosition().x(), 0)
        self.assertAlmostEqual(path.currentPosition().y(), 1)
        self.assertAlmostEqual(path.length(), 1.571, delta=0.04)

    def test_rotated_footprint(self):
        part = Placement("C1", "1n", "C", 2.54, 5.08, 90, "top")
        records = {
            None: [("POLY", dict(layerId=11, path=["R", 0, 400, 500, 400, 0, 0]))],
            "fp": [
                ("PAD", dict(layerId=1, centerX=10, centerY=0,
                             defaultPad=dict(padType="RECT", width=8, height=4))),
                ("POLY", dict(layerId=48, path=["R", -10, 5, 20, 10, 0, 0])),
                ("POLY", dict(layerId=3, path=[-10, 8, "L", 10, 8])),
            ]
        }
        art = build_artwork(records, [(part, "fp")])
        self.assertEqual(art.bounds.width(), 500)
        self.assertEqual(art.bounds.top(), 0)
        self.assertEqual({s.layer for s in art.shapes}, {"board", "body", "pads", "silk"})
        pad = art.shapes[1].path.boundingRect()
        self.assertEqual(pad.center(), QPointF(100, 210))
        self.assertEqual(pad.width(), 4)
        window = Window()
        window.load([part], "board", art)
        window.grab()
        window.layers[1].click()
        self.assertNotIn("pads", window.map.layers)
        window.map.zoom = 4
        window.fit.click()
        self.assertEqual(window.map.zoom, 1)
        window.close()
