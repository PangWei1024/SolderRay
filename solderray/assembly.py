"""Per-board assembly progress. Only an operator can mark a placement done."""
from dataclasses import astuple
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


def group(part):
    if any(v.strip() in ("", "—", "-", "?") for v in (part.value, part.package)):
        return (part.ref,)
    return part.value, part.package


def natural(ref):
    return tuple((1, int(s)) if s.isdecimal() else (0, s.casefold())
                 for s in re.split(r"(\d+)", ref))


class AssemblyQueue:
    def __init__(self, parts):
        self.parts = {p.ref: p for p in parts}
        self.faces = {}
        for p in parts:
            self.faces.setdefault(p.side, []).append(p)
        for face in self.faces.values():
            face.sort(key=lambda p: (group(p), natural(p.ref)))
        self.current = self.faces[parts[0].side][0].ref
        self.states = {}
        self.history = []
        rows = sorted(astuple(p) for p in parts)
        self.identity = sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()

    @property
    def target(self):
        return self.parts[self.current]

    def mark(self, state):
        if state not in ("done", "later", "pending"):
            raise ValueError("未知装配状态")
        ref = self.current
        old = self.states.get(ref, "pending")
        if old == state:
            return
        self.history.append((ref, old))
        if state == "pending":
            self.states.pop(ref)
            return
        self.states[ref] = state
        face = self.faces[self.target.side]
        i = face.index(self.target)
        for p in face[i+1:] + face[:i]:
            if p.ref not in self.states:
                self.current = p.ref
                return

    def undo(self):
        ref, state = self.history.pop()
        self.current = ref
        if state == "pending":
            self.states.pop(ref)
        else:
            self.states[ref] = state

    def save(self, path):
        path = Path(path)
        data = dict(version=1, board=self.identity, current=self.current, states=self.states)
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            tmp = Path(stream.name)
        try:
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)

    def restore(self, path):
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or data.get("version") != 1 or data.get("board") != self.identity:
            raise ValueError("进度与当前元件清单或坐标不匹配")
        states, ref = data.get("states"), data.get("current")
        if (not isinstance(ref, str) or ref not in self.parts or not isinstance(states, dict)
                or any(k not in self.parts or v not in ("done", "later") for k, v in states.items())):
            raise ValueError("无效的位号或进度状态")
        self.states, self.current = states, ref
        self.history.clear()
