"""On-demand, INFO-only query for the legacy F407 NetLite controller."""
import socket
from time import monotonic

from PySide6.QtCore import QThread, Signal

ADDRESS = ("192.168.1.40", 5000)


def query_info():
    deadline = monotonic() + 3
    reply = bytearray()
    with socket.create_connection(ADDRESS, timeout=3) as conn:
        conn.sendall(b"INFO\r\n")
        while b"\n" not in reply:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError("等待 INFO 超时")
            conn.settimeout(remaining)
            block = conn.recv(1024)
            if not block or len(reply) + len(block) > 2048:
                raise ValueError("控制板回复不完整或超长")
            reply.extend(block)
    text = reply.partition(b"\n")[0].decode("ascii").strip()
    if not text.startswith("INFO "):
        raise ValueError("未收到 INFO 回复")
    fields = dict(item.split("=", 1) for item in text.split()[1:] if "=" in item)
    if fields.get("BOARD") != "F407NET" or fields.get("TRANSPORT") != "TCP" or not fields.get("FW"):
        raise ValueError("设备标识与 F407NET 不匹配")
    return fields


class InfoJob(QThread):
    result = Signal(str)

    def run(self):
        try:
            info = query_info()
            message = f"F407NET · {info['FW']} · TCP 查询成功，连接已释放"
        except (OSError, ValueError) as error:
            message = f"控制板查询失败 · {error}"
        self.result.emit(message)


if __name__ == "__main__":
    print(query_info())
