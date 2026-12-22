"""Capture in one worker. Publish only the latest immutable frame."""
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic

import cv2
import numpy as np
from cv2_enumerate_cameras import enumerate_cameras


def devices():
    return sorted(enumerate_cameras(cv2.CAP_DSHOW),
                  key=lambda d: ("usb" not in d.name.lower(), d.index))


def test_card(width, height):
    image = np.full((height, width, 3), (44, 30, 15), dtype=np.uint8)
    step = max(8, width // 32)
    for x in range(0, width, step):
        cv2.line(image, (x, 0), (x, height), (60, 47, 28))
    for y in range(0, height, step):
        cv2.line(image, (0, y), (width, y), (60, 47, 28))
    board = (66, 88, 12)
    cv2.rectangle(image, (width//8, height//6), (7*width//8, 5*height//6), board, -1)
    for col in range(4):
        for row in range(2):
            x, y = width*(5+col*4)//22, height*(3+row*3)//9
            for sign in (-1, 1):
                px = x + sign*step
                cv2.rectangle(image, (px-step//3, y-step//2), (px+step//3, y+step//2),
                              (95, 190, 246), -1)
            cv2.putText(image, f"R{row*4+col+1}", (x-step//2, y+step),
                        cv2.FONT_HERSHEY_SIMPLEX, width/1900, (215, 245, 232), 2, cv2.LINE_AA)
    return image


class Capture(Thread):
    """source is None (demo), a local Path, or a DirectShow device index."""

    def __init__(self, source, size):
        super().__init__(daemon=True)
        self.source = source
        self.size = size
        self.stop_requested = Event()
        self.settings = Event()
        self.lock = Lock()
        self.latest = None
        self.count = 0
        self.fps = 0.0
        self.error = ""
        self.notice = ""
        self.since = monotonic()
        self.baseline = 0

    def snapshot(self):
        with self.lock:
            return self.count, self.latest, self.fps

    def publish(self, frame):
        now = monotonic()
        with self.lock:
            self.count += 1
            self.latest = frame
            if now-self.since >= 1:
                self.fps = (self.count-self.baseline)/(now-self.since)
                self.since, self.baseline = now, self.count

    def run(self):
        try:
            if self.source is None:
                self.demo()
            elif isinstance(self.source, Path):
                self.replay()
            else:
                self.camera()
        except (OSError, ValueError, cv2.error, RuntimeError) as exc:
            self.error = str(exc)[:180]

    def demo(self):
        width, height = self.size
        card = test_card(width, height)
        tick = monotonic()
        while not self.stop_requested.is_set():
            frame = card.copy()
            cv2.putText(frame, f"DEMO    {self.count:06d}", (width//8, height//9),
                        cv2.FONT_HERSHEY_SIMPLEX, width/1500, (175, 230, 96), 2, cv2.LINE_AA)
            self.publish(frame)
            tick = max(tick+1/30, monotonic())
            self.stop_requested.wait(tick-monotonic())

    def replay(self):
        if not self.source.is_file():
            raise ValueError("找不到视频文件")
        cap = cv2.VideoCapture(str(self.source), cv2.CAP_FFMPEG)
        try:
            rate = cap.get(cv2.CAP_PROP_FPS)
            interval = 1/(rate if 1 <= rate <= 240 else 30)
            tick = monotonic()
            while not self.stop_requested.is_set():
                ok, frame = cap.read()
                if not ok:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    ok, frame = cap.read()
                    if not ok:
                        raise ValueError("视频解码失败，请更换文件")
                self.publish(frame)
                tick = max(tick+interval, monotonic())
                self.stop_requested.wait(tick-monotonic())
        finally:
            cap.release()

    def camera(self):
        cap = cv2.VideoCapture(self.source, cv2.CAP_DSHOW)
        try:
            if not cap.isOpened():
                raise ValueError("无法打开相机，请检查占用、连接和隐私权限")
            width, height = self.size
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            cap.set(cv2.CAP_PROP_FPS, 30)
            # DirectShow can revert to YUY2 when the frame size or rate changes.
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            failures = 0
            while not self.stop_requested.is_set():
                if self.settings.is_set():
                    self.settings.clear()
                    if not cap.set(cv2.CAP_PROP_SETTINGS, 1):
                        self.notice = "驱动未确认参数面板可用"
                ok, frame = cap.read()
                if not ok or frame is None or not frame.size:
                    failures += 1
                    if failures >= 8:
                        raise ValueError("相机未返回图像，请检查连接或更换分辨率后重试")
                    self.stop_requested.wait(.04)
                    continue
                failures = 0
                self.publish(frame)
        finally:
            cap.release()
