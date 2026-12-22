import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
from PySide6.QtWidgets import QApplication

from solderray import aprilgrid, controller, vision
from solderray.camera import CameraPage
from solderray.capture import Capture
from solderray.registration import qimage


class ControllerTests(unittest.TestCase):
    @patch("solderray.controller.socket.create_connection")
    def test_only_info_and_fragmented_reply(self, connect):
        conn = connect.return_value.__enter__.return_value
        conn.recv.side_effect = [b"INFO FW=scan-v2 BOARD=F4", b"07NET TRANSPORT=TCP\r", b"\n"]
        self.assertEqual(controller.query_info()["FW"], "scan-v2")
        conn.sendall.assert_called_once_with(b"INFO\r\n")
        connect.return_value.__exit__.assert_called_once()

    @patch("solderray.controller.socket.create_connection")
    def test_disconnect_invalid_board_and_oversized(self, connect):
        conn = connect.return_value.__enter__.return_value
        for data in ([b"INFO FW=xyz", b""], [b"INFO FW=x BOARD=OTHER TRANSPORT=TCP\n"],
                     [b"x"*1024]*3):
            conn.recv.side_effect = data
            with self.assertRaises(ValueError):
                controller.query_info()

    @patch("solderray.capture.cv2.VideoCapture")
    def test_mjpeg_last(self, capture):
        worker = Capture(0, (1920, 1080))
        worker.stop_requested.set()
        worker.camera()
        cap = capture.return_value
        self.assertEqual(cap.set.call_args.args, (cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG")))
        cap.release.assert_called_once()


class AprilGridTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.samples = list(aprilgrid.samples(vision.DEMO_SIZE, vision.DEMO_K, vision.DEMO_D))

    def test_partial_grid_and_blank(self):
        img = self.samples[0][1].copy()
        img[:, :580] = 255
        xyz, pts, ids, _ = aprilgrid.detect(img)
        self.assertGreaterEqual(len(ids), 6)
        self.assertLess(len(ids), 144)
        np.testing.assert_equal(xyz[:, 0], ids % 12 * 10)
        np.testing.assert_equal(xyz[:, 1], ids // 12 * 10)
        self.assertEqual(len(pts), len(ids))
        self.assertIsNone(aprilgrid.detect(np.zeros_like(img)))

    def test_solution_duplicate_and_json(self):
        images = self.samples + [("repeat", self.samples[0][1])]
        profile, _, _, skipped = vision.calibrate(images, (12, 12), 10, True, april=True)
        self.assertIn("repeat", skipped)
        self.assertGreaterEqual(profile.views, 10)
        self.assertLess(profile.rms, .7)
        np.testing.assert_allclose(profile.matrix, vision.DEMO_K, atol=10)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"标定.json"
            profile.save(path)
            saved = vision.Intrinsics.load(path)
            self.assertTrue(saved.synthetic)
            self.assertEqual(saved.board, aprilgrid.BOARD)

    def test_usb_sample_no_overlays_or_duplicates(self):
        page = CameraPage()
        page.worker = SimpleNamespace(source=0)
        page.grid_poses = []
        with tempfile.TemporaryDirectory() as tmp:
            page.directory = Path(tmp)
            img = self.samples[0][1]
            page.preview.image = qimage(img).convertToFormat(page.preview.image.Format.Format_BGR888)
            page.preview.mirror = True
            page.capture_grid()
            page.capture_grid()
            path, = page.directory.glob("grid_*.png")
            np.testing.assert_equal(vision.read_image(path), img)
            self.assertIn("重复", page.note.text())
        page.worker = None
        page.close()
