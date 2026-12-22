import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication

from solderray.desktop import Window
from solderray.registration import transform
from solderray.vision import (DEMO_D, DEMO_K, DEMO_SIZE, Intrinsics, calibrate, chessboards,
                               green_corners, project, rectangle, registration)


class VisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_chessboard_solution_and_roundtrip(self):
        profile, _, errors, missed = calibrate(chessboards(), (9, 6), 10, True)
        self.assertGreaterEqual(len(errors), 10)
        self.assertEqual(len(errors)+len(missed), 12)
        self.assertLess(profile.rms, .3)
        np.testing.assert_allclose(profile.matrix, DEMO_K, atol=5)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"参数.json"
            profile.save(path)
            loaded = Intrinsics.load(path)
            self.assertTrue(loaded.synthetic)
            np.testing.assert_allclose(loaded.distortion, profile.distortion)
            with self.assertRaises(ValueError):
                loaded.correct(np.zeros((240, 320, 3), np.uint8))

    def test_bad_inputs(self):
        blank = np.zeros((160, 240, 3), np.uint8)
        with self.assertRaises(ValueError):
            calibrate([("blank", blank)], (9, 6), 10)
        with self.assertRaises(ValueError):
            green_corners(blank)
        for corners in ([[0, 0]]*4, [[0, 0], [50, 0], [30, 0], [0, 60]],
                        [[0, 0], [50, 50], [0, 50], [50, 0]]):
            with self.assertRaises(ValueError):
                registration((0, 0, 20, 10), corners)

    def test_design_to_pixels(self):
        bounds = (-170, 210, 300, 100)
        corners = [[40, 20], [290, 10], [350, 170], [10, 180]]
        h = registration(bounds, corners)
        np.testing.assert_allclose(project(h, rectangle(bounds)), corners, atol=1e-5)
        xy = [-25, 255]
        pixel = transform(h).map(QPointF(*xy))
        np.testing.assert_allclose([pixel.x(), pixel.y()], project(h, [xy])[0])

    def test_manual_and_auto(self):
        window = Window()
        self.addCleanup(window.close)
        r = window.registration
        r.simulate()
        self.assertIsNotNone(r.matrix)
        r.set_profile(Intrinsics(DEMO_SIZE, DEMO_K, DEMO_D, 0, 12, True))
        self.assertIsNone(r.matrix)
        r.detect()
        xy = np.array([(p.x_mm, p.y_mm) for p in r.parts if p.side == "top"])/.0254
        errors = np.linalg.norm(project(r.truth, xy)-project(r.matrix, xy), axis=1)
        self.assertLess(errors.max(), 3)
        corners = r.corners.copy()
        r.clear()
        for point in corners:
            r.click(*point)
        r.check.click()
        r.click(*project(r.matrix, xy)[0])
        self.assertIn("0.000 mm", r.info.text())
        r.back()
        self.assertFalse(r.export.isEnabled())
        r.click(*corners[-1])
        self.assertTrue(r.export.isEnabled())
        window.pick("R4")
        self.assertIsNone(r.raw)
        self.assertFalse(r.export.isEnabled())

    def test_photo_calibration_guard(self):
        window = Window()
        self.addCleanup(window.close)
        r = window.registration
        from types import SimpleNamespace
        from PySide6.QtCore import QRectF
        art = SimpleNamespace(bounds=QRectF(0, 0, 1000, 500), shapes=[])
        r.board(window.parts, art, "top", "R1")
        r.set_profile(Intrinsics(DEMO_SIZE, DEMO_K, DEMO_D, 0, 12, True))
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp)/"静态板图.png"
            img = np.zeros((960, 1280, 3), np.uint8)
            cv2.rectangle(img, (120, 100), (1100, 800), (60, 120, 25), -1)
            cv2.imencode(".png", img)[1].tofile(file)
            with patch("solderray.vision_ui.QFileDialog.getOpenFileName", return_value=(str(file), "")):
                r.open_image()
            self.assertFalse(r.correct.isEnabled())
            r.detect()
            self.assertIsNotNone(r.matrix)
            r.set_profile(Intrinsics(DEMO_SIZE, DEMO_K, DEMO_D, 0, 12))
            self.assertTrue(r.correct.isChecked())
            self.assertFalse(r.export.isEnabled())

