import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from solderray.desktop import Window


class CameraTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.window = Window()
        self.addCleanup(self.window.close)
        self.page = self.window.camera
        self.page.directory = Path(tmp.name)
        self.window.tabs.setCurrentWidget(self.page)

    def until(self, ready):
        end = time.monotonic()+4
        while time.monotonic() < end:
            self.app.processEvents()
            if ready():
                return
            time.sleep(.01)
        self.fail(self.page.stats.text())

    def test_demo_freeze_save_and_release(self):
        page = self.page
        with patch("solderray.capture.cv2.VideoCapture") as capture:
            self.assertIsNone(page.worker)
            page.start.click()
            self.until(lambda: page.photo.isEnabled())
            page.hold.click()
            before = page.preview.image.copy()
            count = page.last
            self.until(lambda: page.last > count+2)
            self.assertEqual(page.preview.image, before)
            for btn in page.overlays.values():
                btn.click()
            page.preview.zoom = 3
            page.preview.grab()
            page.photo.click()
            saved = QImage(str(next(page.directory.glob("demo_*.png"))))
            self.assertEqual((saved.width(), saved.height()), (1920, 1080))
            self.assertEqual(saved.convertToFormat(before.format()), before)
            page.hold.click()
            self.until(lambda: page.preview.image != before)
            self.window.tabs.setCurrentIndex(0)
            self.until(lambda: page.worker is None)
            self.assertTrue(page.preview.image.isNull())
            capture.assert_not_called()

    def test_local_clip_loops(self):
        page = self.page
        path = page.directory / "test.avi"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 25, (160, 120))
        self.assertTrue(writer.isOpened())
        for color in (50, 120, 240):
            writer.write(np.full((120, 160, 3), color, dtype=np.uint8))
        writer.release()
        with patch("solderray.camera.QFileDialog.getOpenFileName", return_value=(str(path), "")):
            page.video.click()
        self.until(lambda: page.last >= 5)
        self.assertEqual(page.preview.image.width(), 160)
        self.assertFalse(page.settings.isEnabled())
        page.start.click()
        self.until(lambda: page.worker is None)

    @patch("solderray.capture.enumerate_cameras")
    @patch("solderray.capture.cv2.VideoCapture")
    def test_usb_preference_and_failure(self, capture, enum):
        enum.return_value = [SimpleNamespace(name="Integrated", index=0),
                             SimpleNamespace(name="USB Camera", index=2)]
        page = self.page
        page.refresh.click()
        capture.assert_not_called()
        capture.return_value.isOpened.return_value = False
        page.start.click()
        self.until(lambda: page.worker is None)
        capture.assert_called_once_with(2, cv2.CAP_DSHOW)
        capture.return_value.release.assert_called_once()
        self.assertIn("无法打开", page.stats.text())
        self.assertTrue(page.start.isEnabled())

    @patch("solderray.capture.cv2.VideoCapture")
    def test_camera_resolution_and_disconnect(self, capture):
        page = self.page
        page.sources.addItem("Test", 0)
        page.sources.setCurrentIndex(1)
        cap = capture.return_value
        frame = np.zeros((480, 640, 3), np.uint8)
        cap.read.side_effect = [(True, frame)] + [(False, None)]*8
        page.start.click()
        self.until(lambda: page.photo.isEnabled())
        self.assertIn("640 × 480", page.stats.text())
        self.assertIn("尺寸与请求不同", page.stats.text())
        self.assertTrue(page.settings.isEnabled())
        self.until(lambda: page.worker is None)
        self.assertIn("未返回图像", page.stats.text())
        cap.release.assert_called_once()
        self.assertFalse(page.photo.isEnabled())

    def test_no_device(self):
        with patch("solderray.camera.devices", return_value=[]):
            self.page.refresh.click()
        self.assertEqual(self.page.sources.count(), 1)
        self.assertIn("找到 0", self.page.stats.text())
