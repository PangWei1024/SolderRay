import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox

from solderray.assembly import AssemblyQueue, group
from solderray.desktop import DEMO, Window


class QueueTests(unittest.TestCase):
    def test_same_face_and_history(self):
        q = AssemblyQueue(DEMO)
        q.current = "R1"
        q.mark("done")
        self.assertEqual(q.current, "R2")
        q.mark("later")
        self.assertEqual(q.current, "R3")
        q.undo()
        self.assertEqual((q.current, q.states), ("R2", {"R1": "done"}))
        for _ in range(5):
            q.mark("done")
        self.assertEqual(len(q.states), 6)
        self.assertNotIn("R4", q.states)
        self.assertEqual(q.target.side, "top")
        q.mark("pending")
        self.assertNotIn(q.current, q.states)

    def test_save_failure_preserves_previous_progress(self):
        q = AssemblyQueue(DEMO)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "assembly.json"
            q.save(path)
            original = path.read_bytes()
            q.mark("done")
            with patch.object(Path, "replace", side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    q.save(path)
            self.assertEqual(original, path.read_bytes())
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_sort_and_missing_fields(self):
        q = AssemblyQueue([replace(DEMO[0], ref="R10"), DEMO[1]])
        self.assertEqual(q.current, "R2")
        self.assertNotEqual(group(replace(DEMO[0], value="—")),
                            group(replace(DEMO[1], value="—")))

    def test_restore_requires_matching_placements(self):
        q = AssemblyQueue(DEMO)
        q.mark("later")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "测试.json"
            q.save(path)
            other = AssemblyQueue(DEMO[::-1])
            other.restore(path)
            self.assertEqual((q.states, q.current), (other.states, other.current))
            changed = AssemblyQueue([replace(DEMO[0], x_mm=0), *DEMO[1:]])
            with self.assertRaises(ValueError):
                changed.restore(path)
            data = json.loads(path.read_text(encoding="utf8"))
            data["states"] = {"missing": "done"}
            path.write_text(json.dumps(data), encoding="utf8")
            with self.assertRaises(ValueError):
                other.restore(path)
            self.assertEqual(other.states, q.states)


class AssemblyGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.w = Window()
        self.a = self.w.assembly
        self.w.tabs.setCurrentWidget(self.a)

    def tearDown(self):
        self.a.dirty = False
        self.w.close()

    def test_progress_and_cancel_reload(self):
        a = self.a
        a.pick("R1")
        a.done.click()
        self.assertEqual(a.progress.value(), 1)
        self.assertEqual(a.board.target.ref, "R2")
        self.assertNotIn(DEMO[0], a.board.matches)
        a.side.setCurrentIndex(1)
        self.assertEqual(a.progress.value(), 0)
        a.later.click()
        self.assertEqual(a.queue.states["R4"], "later")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel):
            self.assertFalse(self.w.load(DEMO, "new"))
        self.assertTrue(a.dirty)
        a.undo.click()
        a.undo.click()
        self.assertEqual(a.board.target.ref, "R1")
        self.assertFalse(a.queue.states)

    def test_preview_does_not_replace_other_photo(self):
        self.w.registration.raw = object()
        self.a.side.setCurrentIndex(1)
        self.w.preview_part("R4")
        self.assertIs(self.w.tabs.currentWidget(), self.a)
        self.assertIsNotNone(self.w.registration.raw)

    def test_preview_reuses_same_face_registration(self):
        w = self.w
        w.query.setText("R4")
        w.registration.simulate()
        matrix = w.registration.matrix
        self.assertIsNotNone(matrix)
        self.a.side.setCurrentIndex(1)
        w.preview_part("R4")
        self.assertIs(w.registration.matrix, matrix)
        self.assertEqual(w.galvo.refs.currentData().ref, "R4")
        self.assertIs(w.tabs.currentWidget(), w.galvo)
