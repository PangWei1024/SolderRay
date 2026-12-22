"""Read saved JLCEDA Pro folder projects without starting the editor."""
from collections import defaultdict
import json
import os
from pathlib import Path

from .jlc import placements


GRAPHICS = {"PAD", "POLY", "FILL", "LINE", "ARC", "STRING", "ATTR"}


def board_files(path: Path):
    if path.suffix.lower() == ".epcb2":
        return [path]
    if path.suffix.lower() != ".eprj3":
        raise ValueError("请选择 .eprj3 或 .epcb2 文件")
    manifest = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(manifest, dict) or manifest.get("format", "folder") != "folder":
        raise ValueError("仅支持文件夹格式的工程")
    boards = sorted(p for p in (path.parent / "pcb").glob("*.epcb2") if p.is_file())
    if not boards:
        raise ValueError("工程旁的 pcb 目录中没有 .epcb2 文件")
    return boards


def _records(path):
    """Keep the winning revision per document, primitive kind and id."""
    latest = {}
    blocked = set()
    doc = None
    with path.open(encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, 1):
            line = line.strip()
            if not line:
                continue
            try:
                if "||" not in line:
                    raise ValueError("记录不完整")
                header, body = line.split("||", 1)
                # The editor omits the closing "|" on the final record; a cut-off body still
                # fails json.loads below, so half-written files are rejected.
                payload = body.removesuffix("|") or '""'
                meta = json.loads(header)
                kind = meta["type"]
                if kind in ("DOCHEAD", "DOCTYPE"):
                    info = json.loads(payload)
                    doc = (info["docType"], info["uuid"])
                    client = str(info.get("client", ""))
                    continue
                if not doc or doc[0] not in ("DEVICE", "FOOTPRINT", "PCB"):
                    continue
                if kind == "DELETE_DOC":
                    blocked.add(doc)
                    continue
                if kind not in GRAPHICS and kind not in ("META", "COMPONENT"):
                    continue
                key = doc, kind, meta["id"]
                ticket = int(meta.get("ticket", 0))
                old = latest.get(key)
                if old and (old[0] > ticket or (old[0] == ticket and old[1] < client)):
                    continue
                data = json.loads(payload)
                if data != "" and not isinstance(data, dict):
                    raise ValueError("未知记录内容")
                latest[key] = ticket, client, data
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"{path.name} 第 {number} 行格式异常：{exc}") from exc
    for (doc, kind, uid), (_, _, data) in latest.items():
        if doc not in blocked and data != "":
            yield doc, kind, uid, data


def _parse(path: Path):
    graphics = defaultdict(list)
    footprints = []
    library = {}
    boards = set()
    components = {}
    attrs = defaultdict(dict)
    for doc, kind, uid, data in _records(path):
        if kind in GRAPHICS and doc[0] in ("PCB", "FOOTPRINT"):
            graphics[None if doc[0] == "PCB" else doc[1]].append((kind, data))
        if doc[0] != "PCB":
            if kind == "META":
                library[doc] = data
            continue
        boards.add(doc)
        if kind == "COMPONENT":
            components[uid] = data
        elif kind == "ATTR" and data.get("parentId") and data.get("key"):
            attrs[data["parentId"]][data["key"]] = data.get("value")
    if len(boards) != 1:
        raise ValueError("文件应包含一份有效 PCB 文档")
    rows = []
    for uid, part in components.items():
        try:
            props = {**(part.get("attrs") or {}), **attrs[uid]}
            device = library.get(("DEVICE", props.get("Device")), {})
            fields = {**(device.get("attributes") or {}), **props}
            fp = fields.get("Footprint")
            footprints.append(fp)
            package = library.get(("FOOTPRINT", fp), {}).get("title") or fp
            value = fields.get("Value") or device.get("title") or fields.get("Name")
            rows.append(dict(ref=fields.get("Designator"), value=value, package=package,
                             x=part["x"], y=part["y"], layer=part["layerId"],
                             rotation=part.get("angle", 0)))
        except (KeyError, TypeError) as exc:
            raise ValueError(f"元件 {uid} 字段异常：{exc}") from exc
    return placements(rows), graphics, footprints


def read_board(path: Path):
    return _parse(path)[0]


def ensure_qt():
    """Outline text needs Qt fonts. Headless callers get an offscreen application."""
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        ensure_qt.app = QApplication([])


def read_layout(path: Path):
    ensure_qt()
    from ..artwork import build_artwork
    parts, graphics, footprints = _parse(path)
    return parts, build_artwork(graphics, zip(parts, footprints))
