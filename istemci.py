"""Client for asistand.py; used by Home and from a terminal: python3 istemci.py "istek" """
import json
import os
import socket
import sys
import threading
from pathlib import Path

SILENCE = 60        # the service says something at least every 10 s while it works
SOCKET = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "corridor-asistan.sock"


def say(text):
    """Send directly to the voice service, without occupying the brain."""
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(1)
            sock.connect(str(SOCKET.with_name("corridor-ses.sock")))
            sock.sendall(json.dumps({"op": "soyle", "metin": text}).encode() + b"\n")
    except OSError:
        pass


def note(text):
    """What the user says while the assistant works. True: the running request has it."""
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(3)
            sock.connect(str(SOCKET))
            sock.sendall(json.dumps({"op": "not", "text": text}, ensure_ascii=False).encode() + b"\n")
            return json.loads(sock.makefile("rb").readline(4096)).get("t") == "tamam"
    except (OSError, ValueError, AttributeError):
        return False


def available():
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(1)
            sock.connect(str(SOCKET))
        return True
    except OSError:
        return False


class Step(str):
    """Words on the way to the answer. kind: "adim" a step begins, "son" it ended (worked: how), "" only words."""
    kind, worked = "", None
    question = ""                   # the same as a question to be spoken


def asked(event):
    title = Step(event["islem"])
    title.question = str(event.get("soru") or "")
    return title


def ask(text, *, source="typed", desktop="ultra", undo=None, cancel=None, progress=lambda _: None, confirm=lambda *_: False, question=lambda *_: None):
    """Blocks until the answer. confirm(title, detail, cancel) -> bool; question(text, cancel) -> str | None."""
    cancel = cancel or threading.Event()
    try:
        return exchange(text, source, desktop, cancel, progress, confirm, question, undo)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return dict(durum="error", mesaj="Asistan servisiyle bağlantı kesildi. İşin ne kadarının yapıldığı bilinmiyor. İsteği tekrarlamadım.", sonuc=None)


def exchange(text, source, desktop, cancel, progress, confirm, question, undo=None):
    if cancel.is_set():
        return dict(durum="cancelled", mesaj="Durduruldu.", sonuc=None)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(3)
        sock.connect(str(SOCKET))
        sock.settimeout(SILENCE)
        lock, finished = threading.Lock(), threading.Event()

        def send(value):
            with lock:
                if not finished.is_set():
                    try:
                        sock.sendall(json.dumps(value, ensure_ascii=False).encode() + b"\n")
                    except OSError:
                        if value["op"] == "ask":
                            raise

        def watch():
            while not finished.wait(.1):
                if cancel.is_set():
                    try:
                        send({"op": "dur"})
                    except OSError:
                        pass
                    return

        if cancel.is_set():
            return dict(durum="cancelled", mesaj="Durduruldu.", sonuc=None)
        send({"op": "ask", "text": text, "source": source, "desktop": desktop, **({"geri_id": undo} if undo is not None else {})})
        threading.Thread(target=watch, daemon=True).start()
        try:
            reader = sock.makefile("rb")
            while line := reader.readline(65537):
                if len(line) > 65536 or not line.endswith(b"\n"):
                    raise ConnectionError
                event = json.loads(line)
                if not isinstance(event, dict):
                    raise ConnectionError
                kind = event.pop("t")
                if kind == "ilerleme":
                    step = Step(event["metin"])
                    step.kind, step.worked = event.get("tur") or "", event.get("oldu")
                    progress(step)
                elif kind == "onay":
                    threading.Thread(target=lambda e=event: send({"op": "onay", "id": e["id"], "kabul": confirm(asked(e), e["ayrinti"], cancel) is True}), daemon=True).start()
                elif kind == "soru":
                    threading.Thread(target=lambda e=event: send({"op": "cevap", "id": e["id"], "metin": question(e["metin"], cancel) or "Cevap yok, yapma."}), daemon=True).start()
                elif kind == "son":
                    if event.get("durum") not in ("done", "cancelled", "error") or not isinstance(event.get("mesaj"), str):
                        raise ConnectionError
                    return event
        except TimeoutError:
            return dict(durum="error", mesaj=f"Asistan servisi {SILENCE} saniyedir ses vermiyor; takılmış olabilir. İşin ne kadarının yapıldığı bilinmiyor.", sonuc=None)
        finally:
            finished.set()
    raise ConnectionError


def status():
    """Which part works: servis, beyin, model, masaustu."""
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(3)
            sock.connect(str(SOCKET))
            sock.sendall(b'{"op":"durum"}\n')
            return json.loads(sock.makefile("rb").readline())["asamalar"]
    except (OSError, ValueError, KeyError):
        return dict(servis="cevap vermiyor", beyin="?", model="?", masaustu="?")


if __name__ == "__main__":
    if sys.argv[1:] == ["--durum"]:
        sys.exit(print("\n".join(f"{k}: {v}" for k, v in status().items())))
    def yes(title, detail, _):
        print(f"?? {title}\n{detail}")
        return input("Onay (e/h): ").strip().lower() in ("e", "evet")
    out = ask(" ".join(sys.argv[1:]), progress=lambda s: s and print("  ·", s), confirm=yes, question=lambda t, _: input(f"?? {t}\n> "))
    print(out["sonuc"] or out["mesaj"])
