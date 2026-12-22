import unittest

import numpy as np
from PySide6.QtWidgets import QApplication

from solderray.desktop import Window
from solderray.galvo import MIL_MM, VirtualGalvo
from solderray.vision import registration


class VirtualTests(unittest.TestCase):
    def setUp(self):
        h = registration((-100, 50, 1200, 800),
                         [[160, 120], [1050, 150], [1040, 780], [180, 750]])
        self.m = VirtualGalvo((1280, 960), h)

    def test_holdout(self):
        self.m.calibrate()
        self.assertEqual(len(self.m.samples), 49)
        self.assertEqual(len(self.m.probes), 36)
        self.assertTrue(set(map(tuple, self.m.probes)).isdisjoint(map(tuple, self.m.samples)))
        self.assertLess(self.m.residuals().max(), 1.5)
        self.assertLess(self.m.residuals().mean(), self.m.residuals(False).mean()/10)

    def test_perspective_and_units(self):
        self.m.calibrate()
        mm = np.array([[-100, 850], [1100, 50], [440, 350]])*MIL_MM
        data = self.m.project_mm(mm)
        np.testing.assert_allclose(data.pixels[:2], [[160, 120], [1040, 780]])
        np.testing.assert_allclose(self.m.from_pixels(data.pixels), mm, atol=1e-6)
        np.testing.assert_allclose(data.returned, mm, atol=.09)

    def test_reject_invalid(self):
        with self.assertRaises(ValueError):
            self.m.project_mm([[1, 1]])
        self.m.calibrate()
        for point in ([1.1, 0], [0, -1.1], [np.nan, 0]):
            with self.assertRaises(ValueError):
                self.m.forward([point])
        with self.assertRaises(ValueError):
            VirtualGalvo((640, 480), np.zeros((3, 3)))


class ProjectionUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_click_and_invalidate(self):
        w = Window()
        self.addCleanup(w.close)
        g = w.galvo
        w.tabs.setCurrentWidget(g)
        self.assertIsNone(g.model)
        g.demo.click()
        self.assertTrue(g.export.isEnabled())
        self.assertIsNotNone(g.output)
        g.pick(640, 480)
        np.testing.assert_allclose(g.result.pixels[0], [640, 480])
        self.assertFalse(g.mode.isEnabled())
        g.refs.setCurrentIndex(1)
        self.assertTrue(g.mode.isEnabled())
        self.assertEqual(w.registration.refs.currentText(), "R2")
        g.grid.click()
        g.compensate.click()
        self.assertFalse(g.compensate.isChecked())
        w.registration.back()
        self.assertIsNone(g.model)
        self.assertIsNone(g.result)
        self.assertFalse(g.export.isEnabled())
        self.assertFalse(g.grid.isChecked())

