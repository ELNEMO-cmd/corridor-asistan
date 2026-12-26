#!/usr/bin/env python3
"""Runs on ev-sunucu. Lets the laptop's assistant use the local Qwen (127.0.0.1:8003) and pauses the GPU miner meanwhile.

With the miner running the model answers nothing within a minute; with it paused, 40-60 tokens/s. Except for requests marked X-Keep-Mining, the miner is stopped
(SIGSTOP) when a request arrives and continued IDLE seconds after the last one, whatever happens to the request.
Listens on the Tailscale address only and wants the assistant's token.
"""
import hmac
import http.client
import http.server
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

LISTEN = (os.environ.get("NOBETCI_HOST", "127.0.0.1"), int(os.environ.get("NOBETCI_PORT", "8023")))
MODEL = ("127.0.0.1", int(os.environ.get("NOBETCI_MODEL", "8003")))
TOKEN = Path(os.environ.get("NOBETCI_TOKEN", str(Path.home() / ".config/laya-asistan/token")))
MINER = os.environ.get("NOBETCI_MADENCI", "SRBMiner-MULTI")
HELD = Path(os.environ.get("NOBETCI_DURDURULAN", str(TOKEN.with_name("nobetci-durdurulan"))))      # what it has stopped, for the next start after a crash
IDLE = int(os.environ.get("NOBETCI_BOS", "12"))        # seconds without a request before the miner goes on
PATHS = {"/v1/models": "GET", "/v1/chat/completions": "POST", "/health": "GET", "/slots": "GET", "/uyan": "POST"}


class Miner:
    def __init__(self):
        self.lock = threading.Lock()
        self.users = 0
        self.last = 0.0
        self.paused = False
        self.total = 0.0
        self.since = 0.0
        self.stopped = []

    @staticmethod
    def born(pid, stat=None):
        """Name and start time: a PID alone may belong to another process by now."""
        stat = stat or Path(f"/proc/{pid}/stat").read_text()
        name, rest = stat[stat.index("(") + 1:stat.rindex(")")], stat[stat.rindex(")") + 2:].split()
        return f"{pid} {rest[19]} {name}"

    def hold(self, line):
        """Written down BEFORE the signal: whoever is killed between the two leaves nothing frozen that nobody knows of."""
        try:
            with HELD.open("a") as f:
                f.write(line + "\n")
            return True
        except OSError:
            return False

    def recover(self):
        """After a crash: let go on what the last run had stopped, and only that."""
        try:
            lines = HELD.read_text().splitlines()
        except OSError:
            return
        for line in lines:
            try:
                fd = os.pidfd_open(int(line.split()[0]))
            except (OSError, ValueError, IndexError):
                continue
            try:
                if self.born(line.split()[0]) == line:
                    signal.pidfd_send_signal(fd, signal.SIGCONT)
            except (OSError, ValueError, IndexError):
                pass
            finally:
                os.close(fd)
        HELD.unlink(missing_ok=True)

    def pause(self):
        name = MINER[:15]
        found = subprocess.run(["pgrep", "-x", name], capture_output=True, text=True).stdout.split()
        for pid in found:
            try:
                fd = os.pidfd_open(int(pid))  # stays tied to this process even when its PID is reused
            except OSError:
                continue
            try:
                stat = Path(f"/proc/{pid}/stat").read_text()
                prefix = f"{pid} ({name}) "
                if stat.startswith(prefix) and not stat.removeprefix(prefix).startswith(("T", "t", "Z", "X")) and self.hold(self.born(pid, stat)):
                    signal.pidfd_send_signal(fd, signal.SIGSTOP)
                    self.stopped.append(fd)
                    continue
            except OSError:
                pass
            os.close(fd)

    def enter(self):
        with self.lock:
            self.users += 1
            if not self.paused:
                self.pause()
                self.paused, self.since = True, time.monotonic()

    def leave(self):
        with self.lock:
            self.users -= 1
            self.last = time.monotonic()

    def resume(self, force=False):
        with self.lock:
            if self.paused and (force or self.users <= 0 and time.monotonic() - self.last > IDLE):
                while self.stopped:
                    fd = self.stopped.pop()
                    try:
                        signal.pidfd_send_signal(fd, signal.SIGCONT)
                    except OSError:
                        pass
                    finally:
                        os.close(fd)
                HELD.unlink(missing_ok=True)
                self.paused = False
                self.total += time.monotonic() - self.since

    def watch(self):
        while True:
            time.sleep(1)
            self.resume()


miner = Miner()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, *_):
        pass

    def refuse(self, code):
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def handle_one(self, method):
        given = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if not hmac.compare_digest(given.encode(), TOKEN.read_text().strip().encode()):
            return self.refuse(401)
        if PATHS.get(self.path) != method:
            return self.refuse(404)
        size = int(self.headers.get("Content-Length") or 0)
        if size > 24 << 20:
            return self.refuse(413)
        body = self.rfile.read(size)
        if self.path == "/uyan":                      # the user started to type or speak: have the cards ready
            miner.enter()
            miner.leave()
            return self.refuse(204)
        busy = method == "POST" and self.headers.get("X-Keep-Mining") != "1"
        if busy:
            miner.enter()
        link = http.client.HTTPConnection(*MODEL, timeout=600)
        try:
            link.request(method, self.path, body, {"Content-Type": "application/json"})
            answer = link.getresponse()
            self.send_response(answer.status)
            self.send_header("Content-Type", answer.headers.get("Content-Type", "application/json"))
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            while chunk := answer.read1(16384):
                self.wfile.write(chunk)
                self.wfile.flush()
        except (OSError, http.client.HTTPException):
            self.close_connection = True              # the laptop went away or the model did not answer
        finally:
            link.close()
            if busy:
                miner.leave()

    def do_GET(self):
        self.handle_one("GET")

    def do_POST(self):
        self.handle_one("POST")


def main():
    miner.recover()
    threading.Thread(target=miner.watch, daemon=True).start()

    def bye(*_):
        miner.resume(force=True)
        os._exit(0)
    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    server = http.server.ThreadingHTTPServer(LISTEN, Handler)
    print("nöbetçi", LISTEN, "->", MODEL, flush=True)
    try:
        server.serve_forever()
    finally:
        miner.resume(force=True)


if __name__ == "__main__":
    main()
