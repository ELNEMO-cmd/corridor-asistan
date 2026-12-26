"""The screen as it happens, for one request: canli.py sends a line for every change, this keeps them until the model looks again.

A model takes pictures, not a film. So it gets what a film would have told it: each change with its time, up to two pictures
from in between, and it is stopped from acting on, or waiting for, something that has already happened.
"""
import json
import os
import re
import socket
import threading
import time
from contextlib import suppress
from pathlib import Path

SOCKET = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "corridor-canli.sock"
NUMBERS = re.compile(r"[\W\d]*")            # a line of digits and signs only: clocks and counters


def words(text):
    """The lines that say something. A running clock is not news."""
    return {l for l in (text or "").splitlines() if not NUMBERS.fullmatch(l)}


class Akis:
    def __init__(self):
        self.lock, self.rows, self.scene, self.sock = threading.Condition(), [], {}, None
        self.seen_at = self.since = 0.0             # when the stream looked last, and when the model did
        with suppress(OSError):
            self.sock = socket.socket(socket.AF_UNIX)
            self.sock.settimeout(3)
            self.sock.connect(str(SOCKET))
            self.sock.sendall(b'{"op":"akis"}\n')
            self.sock.settimeout(None)
            threading.Thread(target=self.read, args=(self.sock.makefile("rb"),), daemon=True).start()
            return
        self.close()

    @property
    def alive(self):
        return self.sock is not None

    def read(self, lines):
        with suppress(OSError, ValueError):
            for line in lines:
                row = json.loads(line)
                if "sahne" not in row:
                    if row.get("hata"):
                        break
                    continue                            # a sign of life
                with self.lock:
                    self.scene, self.seen_at = row["sahne"], row.get("an", time.monotonic())
                    self.rows = (self.rows + [{"an": time.monotonic(), **row}])[-40:]
                    for old in self.rows[:-6]:
                        old.pop("kare", None)
                    self.lock.notify_all()
        self.close()

    def close(self):
        sock, self.sock = self.sock, None
        if sock:
            with suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)
            sock.close()
        with self.lock:
            self.rows, self.scene = [], {}
            self.lock.notify_all()

    def take(self):
        """What happened since the last call: (lines with times, pictures from in between, oldest first)."""
        with self.lock:
            rows, self.rows = self.rows, []
        told = [f"{r['saat']} {r['olay']}" for r in rows if r.get("olay")]
        return told[-8:], [r["kare"] for r in rows[:-1] if r.get("kare") and r.get("olay")][-2:]

    def moved(self, sight):
        """Do other words stand on the screen than the model saw?"""
        with self.lock:
            scene = self.scene if self.seen_at >= self.since else None
        return bool(sight is not None and scene and not scene.get("gizli") and words(scene.get("metin")) != words(sight))

    def wait(self, sight, seconds, cancelled):
        """True as soon as something happened and has settled. Words count at once; counters and mere pictures only when they stand still again, so a film or a clock never does."""
        end, moved = time.monotonic() + seconds, None         # moved: since when other words stand there; a page that never rests must not hide them for ever
        while time.monotonic() < end and self.alive and not cancelled():
            with self.lock:
                last = max((r["an"] for r in self.rows if r.get("olay") and r["an"] >= self.since), default=None)
                still = time.monotonic() - last if last else 0
            if self.moved(sight):
                moved = moved or time.monotonic()
                with self.lock:
                    typing = {l for l in words(self.scene.get("metin")) ^ words(sight)} and all(l.startswith("[") and "] = " in l for l in words(self.scene.get("metin")) ^ words(sight))
                # Somebody writes in a field: a pause between two words is not the end.
                if (still > 3 or last is None) if typing else still > .7 or last is None or time.monotonic() - moved > 2.5:
                    return True
            elif last and still > 3:
                return True
            with self.lock:
                self.lock.wait(.25)
        return False
