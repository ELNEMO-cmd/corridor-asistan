"""python3 -B -m unittest test_kopru   (the line to the browser extension; no browser)"""
import base64
import json
import hmac
import threading
import tempfile
from unittest.mock import patch
import os
import socket
import queue
import struct
import sys
import time
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "canli"))
import kopru
kopru.print = lambda *_, **__: None          # its threads outlive the tests; writing while Python shuts down aborts it


class Pipe:
    """Keep the wire format but never open a listening port."""
    def __init__(self):
        self.inbox, self.rest = queue.Queue(), b""

    def settimeout(self, seconds):
        self.seconds = seconds

    def sendall(self, data):
        self.peer.inbox.put(data)

    def recv(self, n):
        if not self.rest:
            try:
                self.rest = self.inbox.get(timeout=self.seconds)
            except queue.Empty:
                raise TimeoutError
        data, self.rest = self.rest[:n], self.rest[n:]
        return data

    def close(self):
        self.peer.inbox.put(b"")

    def shutdown(self, how):
        self.close()
        self.inbox.put(b"")


class Line(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.key = Path(folder.name) / "anahtar.json"
        with patch.object(kopru, "KEY", self.key), patch.object(socket, "create_server"), patch.object(threading.Thread, "start"):
            self.k = kopru.Kopru()

    def call(self, origin=kopru.ORIGIN, path="/ajan", valid=True):
        c, other = Pipe(), Pipe()
        c.peer, other.peer = other, c
        c.settimeout(4)
        threading.Thread(target=self.k.meet, args=(other,), daemon=True).start()
        self.addCleanup(c.close)
        c.sendall(f"GET {path} HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nOrigin: {origin}\r\nSec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\n\r\n".encode())
        hello = c.recv(4096)
        if b"101" in hello:
            nonce = os.urandom(32).hex()
            self.say(c, dict(nonce=nonce))
            answer = self.hear(c)
            def proof(side):
                return hmac.digest(bytes.fromhex(json.loads(self.key.read_text())),
                                   f"{side}:{nonce}:{answer['nonce']}".encode(), "sha256").hex()
            self.assertEqual(answer["imza"], proof("kopru"))
            self.say(c, dict(imza=proof("eklenti" if valid else "kopru")))
        return c, hello

    def test_auth(self):
        self.assertEqual(self.key.stat().st_mode & 0o777, 0o600)
        self.assertIn(b"403", self.call("chrome-extension://abc")[1])
        self.assertEqual(self.call(valid=False)[0].recv(1), b"")
        self.assertFalse(self.k.there)

    def test_live_and_dead(self):
        first, _ = self.call()
        self.say(first, {"surum": "0"})
        self.hear(first)
        second, _ = self.call()
        self.say(first, dict(no=self.hear(first)["no"], nabiz=1))
        self.assertEqual(second.recv(1), b"")
        third, _ = self.call()
        self.hear(first)
        self.assertEqual(first.recv(1), b"")
        self.k.renewed = ""
        self.say(third, {"surum": "0"})
        self.assertEqual(self.hear(third)["op"], "yenilen")

    def test_private(self):
        import ast
        from types import SimpleNamespace
        tree = ast.parse(kopru.MANIFEST.parents[1].joinpath("canli/canli.py").read_text())
        page = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "page")
        scope = dict(bridge=SimpleNamespace(there=True), goz=SimpleNamespace(ask=lambda _: dict(gizli=True)))
        exec(compile(ast.Module(body=[page], type_ignores=[]), "canli.py", "exec"), scope)
        self.assertIn("hata", scope["page"](dict(op="sayfa_adim"), threading.Event()))


    def say(self, c, value):
        data, mask = json.dumps(value).encode(), os.urandom(4)
        size = len(data)
        head = bytes([129, 128 | size]) if size < 126 else bytes([129, 254]) + struct.pack(">H", size) if size < 65536 else bytes([129, 255]) + struct.pack(">Q", size)
        c.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def hear(self, c):
        a, size = c.recv(2)
        size &= 127
        if size == 126:
            size = struct.unpack(">H", c.recv(2))[0]
        return json.loads(c.recv(size))

    def test_only_an_extension_is_let_in(self):
        for origin, path in (("https://evil.example", "/ajan"), ("null", "/ajan"), (kopru.ORIGIN, "/x")):
            self.assertIn(b"403", self.call(origin, path)[1])
        self.assertFalse(self.k.there)

    def test_question_and_answer(self):
        import threading
        c, hello = self.call()
        self.assertIn(b"101", hello)
        end = time.time() + 2
        while not self.k.there and time.time() < end:
            time.sleep(.01)
        got = []
        w = threading.Thread(target=lambda: got.append(self.k.ask({"op": "bak"}, 3)))
        w.start()
        asked = self.hear(c)
        self.assertEqual(asked["op"], "bak")
        self.say(c, {"no": asked["no"], "satirlar": ["ş" * 90000]})          # longer than one short frame
        w.join(3)
        self.assertEqual(len(got[0]["satirlar"][0]), 90000)

    def test_silence_is_not_success(self):
        self.assertIn("bağlı değil", self.k.ask({"op": "bak"}, .2)["hata"])
        self.call()
        time.sleep(.2)
        self.assertTrue(self.k.ask({"op": "yap"}, .2)["belirsiz"])

    def test_an_old_copy_is_asked_to_renew_once(self):
        c, _ = self.call()
        self.say(c, {"surum": "0.1"})
        self.assertEqual(self.hear(c), {"op": "yenilen"})
        self.say(c, {"surum": "0.1"})
        c.settimeout(.3)
        self.assertRaises(TimeoutError, c.recv, 1)


if __name__ == "__main__":
    unittest.main()
