"""The line to the browser extension (tarayici/): a WebSocket on 127.0.0.1, spoken by nobody but that extension.

The extension calls, not the other way round. A web page may call too; it is told apart by its Origin, which a browser does not let a
page choose. What goes over the line: "look at the page in front" and "do this step in it".
"""
import base64
import hashlib
import json
import hmac
import os
import secrets
import queue
import socket
import struct
import threading
from contextlib import suppress
from pathlib import Path

PORT = 8797
MANIFEST = Path(__file__).resolve().parent.parent / "tarayici/manifest.json"
SEAL = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


PUBLIC = base64.b64decode(json.loads(MANIFEST.read_text())["key"])
ORIGIN = "chrome-extension://" + hashlib.sha256(PUBLIC).hexdigest()[:32].translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
KEY = MANIFEST.with_name("anahtar.json")


def secret():
    try:
        fd = os.open(KEY, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        with os.fdopen(os.open(KEY, os.O_RDONLY | os.O_NOFOLLOW)) as f:
            os.fchmod(f.fileno(), 0o600)
            key = json.load(f)
    else:
        key = secrets.token_hex(32)
        with os.fdopen(fd, "w") as f:
            json.dump(key, f)
    if not isinstance(key, str) or len(key) != 64:
        raise ValueError("Köprü anahtarı geçersiz.")
    return bytes.fromhex(key)


class Kopru:
    def __init__(self, port=PORT):
        self.conn, self.lock, self.asking, self.count, self.boxes, self.renewed = None, threading.Lock(), threading.Lock(), 0, {}, ""
        self.key, self.joining = secret(), threading.Lock()
        self.server = socket.create_server(("127.0.0.1", port), reuse_port=False)
        threading.Thread(target=self.listen, daemon=True).start()
        threading.Thread(target=self.pulse, daemon=True).start()

    @property
    def there(self):
        return self.conn is not None

    def listen(self):
        while True:
            conn, _ = self.server.accept()
            threading.Thread(target=self.meet, args=(conn,), daemon=True).start()

    def meet(self, conn):
        with suppress(OSError, ValueError, KeyError, TypeError, StopIteration):
            conn.settimeout(5)
            head = b""
            while b"\r\n\r\n" not in head and len(head) < 8192:
                part = conn.recv(2048)
                if not part:
                    return conn.close()
                head += part
            rows = dict(r.split(": ", 1) for r in head.decode("latin1").split("\r\n")[1:] if ": " in r)
            rows = {k.lower(): v for k, v in rows.items()}
            if rows.get("origin") != ORIGIN or not head.startswith(b"GET /ajan "):
                conn.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\n")
                return conn.close()
            proof = base64.b64encode(hashlib.sha1((rows["sec-websocket-key"] + SEAL).encode()).digest()).decode()
            conn.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {proof}\r\n\r\n".encode())
            messages = self.messages(conn)
            client = next(messages)["nonce"]
            if not isinstance(client, str) or len(client) != 64:
                raise ValueError
            server = secrets.token_hex(32)
            def proof_for(side):
                return hmac.digest(self.key, f"{side}:{client}:{server}".encode(), "sha256").hex()
            self.send(conn, json.dumps(dict(nonce=server, imza=proof_for("kopru"))).encode())
            if not hmac.compare_digest(next(messages)["imza"], proof_for("eklenti")):
                raise ValueError
            with self.joining:
                old = self.conn
                if old:
                    if self.alive(old):
                        return conn.close()
                    with suppress(OSError):
                        old.shutdown(socket.SHUT_RDWR)
                conn.settimeout(None)
                self.conn = conn
            print("tarayıcı: bağlandı", flush=True)
            for message in messages:
                if self.conn is not conn:
                    break
                if message.get("surum"):
                    self.renew(conn, message["surum"])
                if box := self.boxes.pop(message.get("no"), None):
                    box.put(message)
        with self.joining:
            if self.conn is conn:
                self.conn = None
                print("tarayıcı: ayrıldı", flush=True)
        with suppress(OSError):
            conn.close()

    @staticmethod
    def exactly(conn, n):
        data = b""
        while len(data) < n:
            part = conn.recv(min(65536, n - len(data)))
            if not part:
                raise OSError("kapandı")
            data += part
        return data

    def alive(self, conn):
        token = secrets.token_hex(16)
        box = self.boxes[token] = queue.Queue()
        try:
            self.send(conn, json.dumps(dict(op="nabiz", no=token)).encode())
            return box.get(timeout=2).get("nabiz") == 1
        except (OSError, queue.Empty):
            return False
        finally:
            self.boxes.pop(token, None)

    def messages(self, conn):
        whole = b""
        while True:
            a, b = self.exactly(conn, 2)
            size = b & 127
            if size == 126:
                size = struct.unpack(">H", self.exactly(conn, 2))[0]
            elif size == 127:
                size = struct.unpack(">Q", self.exactly(conn, 8))[0]
            if size + len(whole) > 4_000_000:
                raise OSError("çok büyük")
            mask = self.exactly(conn, 4) if b & 128 else b"\0\0\0\0"
            data = bytes(c ^ mask[i % 4] for i, c in enumerate(self.exactly(conn, size)))
            kind = a & 15
            if kind == 8:
                return
            if kind == 9:
                self.send(conn, data, 10)
            if kind not in (0, 1):
                continue
            whole += data
            if a & 128:
                message, whole = json.loads(whole), b""
                if not isinstance(message, dict):
                    raise ValueError
                yield message

    def renew(self, conn, runs):
        """Brave keeps the extension as it was when it was loaded. Asked once for each version, not for ever."""
        with suppress(OSError, ValueError, KeyError):
            there = json.loads(MANIFEST.read_text())["version"]
            if there not in (runs, self.renewed):
                self.renewed = there
                self.send(conn, b'{"op":"yenilen"}')

    def send(self, conn, data, kind=1):
        size = len(data)
        head = bytes([128 | kind]) + (bytes([size]) if size < 126 else b"\x7e" + struct.pack(">H", size) if size < 65536 else b"\x7f" + struct.pack(">Q", size))
        with self.lock:
            conn.sendall(head + data)

    def pulse(self):
        """The extension's worker is put to sleep after half a minute of silence."""
        while True:
            threading.Event().wait(20)
            if conn := self.conn:
                with suppress(OSError):
                    self.send(conn, b'{"op":"nabiz"}')

    def ask(self, order, seconds=6):
        conn = self.conn
        if conn is None:
            return dict(hata="Tarayıcı eklentisi bağlı değil.", yok=True)
        with self.asking:
            self.count += 1
            number, box = self.count, queue.Queue()
            self.boxes[number] = box
            try:
                self.send(conn, json.dumps({**order, "no": number}, ensure_ascii=False).encode())
                return box.get(timeout=seconds)
            except (OSError, queue.Empty):
                return dict(hata="Tarayıcı eklentisi cevap vermedi. Adım yapılmış olabilir.", belirsiz=True)
            finally:
                self.boxes.pop(number, None)
