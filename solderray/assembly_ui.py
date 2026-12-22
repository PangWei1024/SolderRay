from PySide6.QtCore import Qt, Signal, QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLabel, QListWidget, QMessageBox,
    QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from .assembly import AssemblyQueue, group
from .boardview import BoardView


class AssemblyPage(QWidget):
    preview = Signal(str)

    def __init__(self):
        super().__init__()
        self.dirty = False
        self.setStyleSheet("""
            QComboBox {padding:7px; background:#142e3a; border:1px solid #315566;}
            QProgressBar {background:#183643;border:0;border-radius:4px;}
            QProgressBar::chunk {background:#63e5c2;border-radius:4px;}
            QPushButton#finish {background:#63e5c2;color:#092521;font-weight:bold;}
            QLabel#part {font:bold 21px 'Microsoft YaHei UI';color:#ffc46b;}
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(18,16,18,16)
        bar = QHBoxLayout()
        root.addLayout(bar)
        self.side = QComboBox()
        self.side.currentIndexChanged.connect(self.switch)
        bar.addWidget(self.side)
        self.counts = QLabel()
        bar.addWidget(self.counts, 1)

        def add(row, text, action):
            button = QPushButton(text)
            button.clicked.connect(action)
            row.addWidget(button)
            return button

        add(bar, "载入进度", self.restore)
        add(bar, "保存进度", self.save)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(7)
        root.addWidget(self.progress)
        body = QHBoxLayout()
        root.addLayout(body, 1)
        self.rows = QListWidget()
        self.rows.setFixedWidth(286)
        self.rows.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.rows.currentRowChanged.connect(self.select)
        body.addWidget(self.rows)
        panel = QVBoxLayout()
        body.addLayout(panel, 1)
        self.title = QLabel()
        self.title.setObjectName("part")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)
        panel.addWidget(self.title)
        self.coords = QLabel()
        panel.addWidget(self.coords)
        self.board = BoardView()
        self.board.picked.connect(self.pick)
        panel.addWidget(self.board, 1)
        tools = QHBoxLayout()
        root.addLayout(tools)
        self.undo = add(tools, "撤销", lambda: self.change(None))
        self.reset = add(tools, "改回待装", lambda: self.change("pending"))
        add(tools, "适应窗口", self.board.reset_view)
        tools.addStretch()
        add(tools, "模拟投影", lambda: self.preview.emit(self.queue.current))
        self.later = add(tools, "暂缓", lambda: self.change("later"))
        self.done = add(tools, "完成并继续", lambda: self.change("done"))
        self.done.setObjectName("finish")
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        root.addWidget(self.note)

    def load(self, parts, art):
        self.queue = AssemblyQueue(parts)
        self.board.art = art
        with QSignalBlocker(self.side):
            self.side.clear()
            for side in self.queue.faces:
                self.side.addItem("顶面" if side == "top" else "底面", side)
        self.dirty = False
        self.redraw()

    def switch(self):
        face = self.queue.faces[self.side.currentData()]
        self.queue.current = next((p.ref for p in face if p.ref not in self.queue.states), face[0].ref)
        self.redraw()

    def pick(self, ref):
        self.rows.setCurrentRow(self.board.points.index(self.queue.parts[ref]))

    def select(self, row):
        if row < 0:
            return
        q = self.queue
        p = self.board.points[row]
        q.current = p.ref
        self.title.setText(f"{p.ref}    {p.value}    {p.package}")
        self.coords.setText(f"X {p.x_mm:.3f} mm     Y {p.y_mm:.3f} mm     旋转 {p.rotation_deg:g}°")
        self.board.target = p
        self.board.matches = {c for c in self.board.points
                              if c.ref not in q.states and group(c) == group(p)}
        self.board.update()
        state = q.states.get(p.ref)
        self.reset.setEnabled(state is not None)
        self.done.setEnabled(state != "done")
        self.later.setEnabled(state is None)
        self.undo.setEnabled(bool(q.history))

    def redraw(self):
        q = self.queue
        face = q.faces[q.target.side]
        if self.board.points is not face:
            self.board.reset_view()
        self.board.points = face
        with QSignalBlocker(self.side):
            self.side.setCurrentIndex(self.side.findData(q.target.side))
        done = later = 0
        with QSignalBlocker(self.rows):
            self.rows.clear()
            for i, p in enumerate(face):
                state = q.states.get(p.ref)
                done += state == "done"
                later += state == "later"
                tag, color = {"done": ("已装", "#63e5c2"), "later": ("暂缓", "#ffc46b"),
                              None: ("待装", "#d9e6ec")}[state]
                self.rows.addItem(f"{tag}   {p.ref}    {p.value}    {p.package}")
                self.rows.item(i).setForeground(QColor(color))
                self.rows.item(i).setToolTip(f"{p.ref}  {p.value}  {p.package}")
            self.rows.setCurrentRow(face.index(q.target))
        self.select(self.rows.currentRow())
        self.progress.setRange(0, len(face))
        self.progress.setValue(done)
        left = len(face)-done-later
        self.counts.setText(f"本面已装 {done} / {len(face)}     待装 {left}     暂缓 {later}")
        hint = "绿色为同参数、同封装的待装候选，请核对物料编码和极性。底面按设计视角显示。"
        if not left:
            hint = "请点选暂缓项继续处理。" if later else "本面已完成，请复核装配。"
        self.note.setText(("进度未保存    ·    " if self.dirty else "") + hint)

    def change(self, state):
        if state is None:
            self.queue.undo()
        else:
            self.queue.mark(state)
        self.dirty = True
        self.redraw()

    def save(self):
        path, _ = QFileDialog.getSaveFileName(self, "保存装配进度", "assembly.json", "JSON (*.json)")
        if not path:
            return False
        try:
            self.queue.save(path)
        except OSError as exc:
            self.note.setText(f"保存失败　{exc}")
            return False
        self.dirty = False
        self.redraw()
        self.note.setText(f"进度已保存　{path}")
        return True

    def allow_replace(self):
        if not self.dirty:
            return True
        b = QMessageBox.StandardButton
        choice = QMessageBox.question(self, "装配进度", "是否先保存当前装配进度？",
                                      b.Save | b.Discard | b.Cancel, b.Save)
        return choice == b.Discard or (choice == b.Save and self.save())

    def restore(self):
        path, _ = QFileDialog.getOpenFileName(self, "载入装配进度", "", "JSON (*.json)")
        if not path or not self.allow_replace():
            return
        try:
            self.queue.restore(path)
        except (OSError, ValueError) as exc:
            self.note.setText(f"载入失败，保留原进度　{exc}")
            return
        self.dirty = False
        self.redraw()
