"""Talks to the shared session service (asistan/canli/canli.py). No GTK here."""
import json
import os
import socket
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SOCKET = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "corridor-canli.sock"


def order(value, seconds=6, once=False):
    """once: for what must not be done twice. Then None means that it was never sent, and an answer that got lost is a TimeoutError."""
    sent = False
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(seconds)
            sock.connect(str(SOCKET))
            sent = True
            sock.sendall(json.dumps(value, ensure_ascii=False).encode() + b"\n")
            with sock.makefile("rb") as lines:
                answer = json.loads(lines.readline(1 << 20))
        return answer if isinstance(answer, dict) else None
    except (OSError, ValueError, RecursionError):
        if once and sent:
            raise TimeoutError("Ekran servisinden cevap gelmedi.") from None
        return None


_orders = ThreadPoolExecutor(max_workers=1)


def ask(value, done=lambda _: None):
    def send():
        done(order(value))

    if value["op"] == "dur":      # interrupt the current task immediately
        threading.Thread(target=send, daemon=True).start()
    else:
        _orders.submit(send)      # a close must not overtake an open
