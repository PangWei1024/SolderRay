import json
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from solderray.info import main


class InfoCliTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name) / "demo.eprj3"
        self.project.write_text('{"format":"folder"}')
        board = self.project.parent / "pcb" / "main.epcb2"
        board.parent.mkdir()
        rows = [("DOCHEAD", "", dict(docType="FOOTPRINT", uuid="fp")),
                ("META", "META", dict(title="C0402")),
                ("DOCHEAD", "", dict(docType="DEVICE", uuid="dev")),
                ("META", "META", dict(attributes=dict(Value="180pF"))),
                ("DOCHEAD", "", dict(docType="PCB", uuid="board")),
                ("COMPONENT", "p", dict(layerId=1, x=100, y=-50, angle=90))]
        rows += [("ATTR", k, dict(parentId="p", key=k, value=v))
                 for k, v in dict(Footprint="fp", Device="dev", Designator="C1").items()]
        board.write_text("".join(json.dumps(dict(type=t, id=i, ticket=1)) + "||" + json.dumps(d) + "|\n"
                                 for t, i, d in rows), encoding="utf8")

    def run_cli(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def test_json_summary(self):
        code, out, _ = self.run_cli(self.project, "--json")
        info = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual((info["components"], info["top"], info["size_mm"]), (1, 1, None))
        self.assertEqual(info["parts"][0], dict(ref="C1", value="180pF", package="C0402", side="top",
                                                x_mm=2.54, y_mm=-1.27, rotation_deg=90))

    def test_rejects_bad_input(self):
        code, out, err = self.run_cli(self.project.with_suffix(".txt"))
        self.assertEqual((code, out), (1, ""))
        self.assertIn(".eprj3", err)
        code, _, err = self.run_cli(self.project, "--board", "missing")
        self.assertEqual(code, 1)
        self.assertIn("missing", err)
