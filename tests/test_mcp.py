import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.mcpserver.exceptions import ToolError

from solderray import mcp_server
from solderray.assembly import AssemblyQueue
from solderray.eda.project import read_board
from solderray.mcp_server import Board, server
from solderray.model import Placement

ROOT = Path(__file__).resolve().parents[1]


def write_project(folder):
    project = Path(folder) / "demo.eprj3"
    project.write_text('{"format":"folder"}')
    board = project.parent / "pcb" / "main.epcb2"
    board.parent.mkdir()
    rows = [("DOCHEAD", "", dict(docType="FOOTPRINT", uuid="fp")), ("META", "META", dict(title="C0402")),
            ("DOCHEAD", "", dict(docType="DEVICE", uuid="dev")),
            ("META", "META", dict(attributes=dict(Value="180pF"))),
            ("DOCHEAD", "", dict(docType="PCB", uuid="board"))]
    for uid, ref, layer, x in (("a", "C2", 1, 500), ("b", "C1", 1, 100), ("c", "C10", 2, 100)):
        rows.append(("COMPONENT", uid, dict(layerId=layer, x=x, y=0, angle=0)))
        rows += [("ATTR", f"{uid}{k}", dict(parentId=uid, key=k, value=v))
                 for k, v in dict(Footprint="fp", Device="dev", Designator=ref).items()]
    board.write_text("".join(json.dumps(dict(type=t, id=i, ticket=1)) + "||" + json.dumps(d) + "|\n"
                             for t, i, d in rows), encoding="utf8")
    return project, board


def call(name, **args):
    return asyncio.run(server.call_tool(name, args)).structured_content


class McpToolTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project, self.board = write_project(folder.name)
        self.src = str(self.project)

    def test_tools_are_read_only(self):
        tools = asyncio.run(server.list_tools())
        self.assertEqual({t.name for t in tools},
                         {"list_eda_sessions", "list_boards", "board_summary", "find_components",
                          "locate_component", "plan_assembly", "assembly_progress"})
        self.assertTrue(all(t.annotations.read_only_hint and not t.annotations.destructive_hint
                            for t in tools))

    def test_summary_search_and_plan(self):
        info = call("board_summary", source=self.src)
        self.assertEqual((info["components"], info["top"], info["bottom"]), (3, 2, 1))
        self.assertEqual(call("list_boards", project=self.src)["boards"], ["main.epcb2"])
        found = call("find_components", source=self.src, query="c0402 180", side="top")
        self.assertEqual([p["ref"] for p in found["parts"]], ["C1", "C2"])
        self.assertEqual(call("find_components", source=self.src, limit=1)["truncated"], True)
        plan = call("plan_assembly", source=self.src, side="top")
        self.assertEqual(plan["groups"], [dict(step=1, value="180pF", package="C0402",
                                               refs=["C1", "C2"], count=2)])

    def test_locate(self):
        hit = call("locate_component", source=self.src, ref="c1")
        self.assertEqual(hit["part"]["x_mm"], 2.54)
        self.assertEqual(hit["same_value_and_package"], ["C2"])
        self.assertEqual(hit["nearest"][0], dict(ref="C2", value="180pF", package="C0402",
                                                 distance_mm=10.16))
        with self.assertRaisesRegex(ToolError, "找不到位号 X9"):
            call("locate_component", source=self.src, ref="X9")
        with self.assertRaisesRegex(ToolError, "side"):
            call("find_components", source=self.src, side="left")

    def test_region_in_outline(self):
        parts = [Placement("U1", "MCU", "QFN", 9, 1, 0, "bottom")]
        with patch.object(mcp_server, "load", return_value=Board("x", parts, (0, 0, 10, 10))):
            pos = call("locate_component", source="x", ref="U1")
        self.assertEqual(pos["board_position"]["region"], "下右")
        self.assertIn("左右对调", pos["notes"][-1])

    def test_progress_is_read_and_checked(self):
        queue = AssemblyQueue(read_board(self.board))
        queue.mark("done")
        path = self.project.parent / "progress.json"
        queue.save(path)
        before = path.read_bytes()
        result = call("assembly_progress", source=self.src, progress_file=str(path))
        self.assertEqual(result["faces"]["top"], dict(total=2, done=1, later=[], pending=1,
                                                      next_pending=["C2"]))
        self.assertEqual(result["current"]["ref"], "C2")
        self.assertEqual(path.read_bytes(), before)
        data = json.loads(before)
        data["board"] = "other"
        path.write_text(json.dumps(data), encoding="utf8")
        with self.assertRaisesRegex(ToolError, "不匹配"):
            call("assembly_progress", source=self.src, progress_file=str(path))

    def test_live_editor_via_cli(self):
        session = dict(sessionId="s1", status="alive", headless=False, title="T | 嘉立创EDA", path="p")
        part = dict(ref="R1", value="10k", package="R0603", x=100, y=0, rotation=90, layer=1)
        replies = [dict(ok=True, value=[session]), dict(ok=True, value=[session]),
                   dict(ok=True, value=[part])]
        def fake(args, **_):
            return subprocess.CompletedProcess(args, 0, json.dumps(replies.pop(0)).encode())
        with patch("solderray.eda.jlc.subprocess.run", side_effect=fake) as run:
            self.assertEqual(call("list_eda_sessions")["sessions"][0]["project"], "p")
            hit = call("locate_component", source="eda", ref="R1")
        self.assertEqual(hit["source"], "嘉立创 EDA 实时画布 · T")
        self.assertEqual(run.call_args.args[0][1:4], ["invoke", "--session", "s1"])
        with self.assertRaisesRegex(ToolError, "eda:序号"):
            call("board_summary", source="eda:x")


class McpStdioTests(unittest.TestCase):
    def test_round_trip(self):
        async def go(project):
            env = {**os.environ, "PYTHONPATH": str(ROOT), "QT_QPA_PLATFORM": "offscreen"}
            params = StdioServerParameters(command=sys.executable, args=["-m", "solderray.mcp_server"],
                                           cwd=str(ROOT), env=env)
            async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
                await session.initialize()
                ok = await session.call_tool("plan_assembly", {"source": str(project)})
                bad = await session.call_tool("board_summary", {"source": str(project) + ".txt"})
                return ok, bad
        with TemporaryDirectory() as folder:
            project, _ = write_project(folder)
            ok, bad = asyncio.run(go(project))
        self.assertFalse(ok.is_error)
        self.assertEqual(ok.structured_content["groups"][0]["refs"], ["C1", "C2"])
        self.assertTrue(bad.is_error)
