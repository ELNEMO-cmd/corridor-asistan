#!/usr/bin/env python3
"""Presence: notices when somebody comes back and lets the assistant say hello. Runs in /run/corridor-asistan's Python.

The camera is used only while the user is away (no keyboard or mouse for AWAY seconds) and never stores a picture.
It only answers "is there a face?"; it does not know or guess whose face it is.
Unix socket $XDG_RUNTIME_DIR/corridor-ses.sock: {"op":"soyle","metin":..} {"op":"sus"} {"op":"durum"} {"op":"ayar","selam":bool}
"""
from contextlib import nullcontext
import json
import os
import queue
import socket
import subprocess
import sys
import threading
import time
from contextlib import suppress
from pathlib import Path
from ortak import now, store

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "esp32"), str(HERE)]
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
SOCKET = RUNTIME / "corridor-ses.sock"
CONFIG = HERE / "ev" / "gozcu.json"
FACES = "/run/corridor-asistan/model/yunet.onnx"
DEFAULTS = {"selam": True, "selam_sn": 4 * 3600, "uzak_sn": 600, "bakis_sn": 2.0, "sessiz": [0, 7], "kamera": "esp32"}


def config():
    try:
        return DEFAULTS | json.loads(CONFIG.read_text())
    except (OSError, ValueError, TypeError, RecursionError):
        return dict(DEFAULTS)


def quiet_now(hours, hour):
    start, end = hours
    return start <= hour < end if start <= end else hour >= start or hour < end


def spent(seconds):
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} dakika"
    return f"{minutes // 60} saat" + (f" {minutes % 60} dakika" if minutes % 60 >= 10 else "")


class Presence:
    """Pure state: input and faces go in, "arrived" comes out once per absence.

    Nobody touching the keyboard is not yet an absence: the user may be watching a film. Several looks without
    a face must confirm it first; without them only a very long pause counts."""

    LOOKS, LONG = 5, 2 * 3600

    def __init__(self, away_after):
        self.away_after = away_after
        self.last_input = self.last_face = 0.0
        self.away_since = None
        self.seen = self.empty = 0

    def input(self, now):
        """Keyboard or mouse. Returns the absence in seconds when the user was away."""
        self.last_input = now
        return self.arrive(now)

    def look(self, now):
        """True when the camera should be used now."""
        if self.away_since is None and now - max(self.last_input, self.last_face) >= self.away_after:
            self.away_since = now - self.away_after
            self.seen = self.empty = 0
        return self.away_since is not None

    def face(self, now, found):
        """found: True, False or None (too dark, no camera). Two looks in a row must agree."""
        if found is False:
            self.empty += 1
        self.seen = self.seen + 1 if found else 0
        if self.seen < 2:
            return None
        self.last_face = now
        return self.arrive(now)

    def arrive(self, now):
        gone, self.away_since = self.away_since, None
        sure = self.empty >= self.LOOKS
        self.seen = self.empty = 0
        return now - gone if gone is not None and (sure or now - gone > self.LONG) else None


class Eye:
    def __init__(self, source):
        self.source = source
        self.detector = None

    def frame(self):
        import cv2
        import numpy as np
        if self.source == "esp32":                # its camera has no light and sees the room; the laptop's is the spare
            try:
                import esp32
                frame = cv2.imdecode(np.frombuffer(esp32.kare("vga"), np.uint8), cv2.IMREAD_COLOR)
                if frame is not None:
                    return frame
            except Exception:
                pass
        device = next((f"/dev/{p.name}" for p in sorted(Path("/sys/class/video4linux").glob("video*"))
                       if "IR" not in (p / "name").read_text() and (p / "index").read_text().strip() == "0"), None)
        if not device:
            return None
        camera = cv2.VideoCapture(device, cv2.CAP_V4L2)
        try:
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            picture = None
            for _ in range(6):                    # exposure needs a few frames
                ok, picture = camera.read()
                if not ok:
                    return None
            return picture
        finally:
            camera.release()

    def face(self):
        """True, False, or None when the camera did not answer."""
        try:
            return self.detect(self.frame())
        except Exception:                         # OpenCV can also fail after capture
            self.detector = None
            return None

    def detect(self, picture):
        import cv2
        if picture is None:
            return None
        if picture.mean() < 25:                   # a dark room says nothing about who is there
            return None
        height, width = picture.shape[:2]
        if self.detector is None:
            self.detector = cv2.FaceDetectorYN.create(FACES, "", (width, height), 0.75)
        self.detector.setInputSize((width, height))
        faces = self.detector.detect(picture)[1]
        return faces is not None and any(f[2] >= width * .05 for f in faces)      # not a tiny face on a poster or a screen

    def probe(self):
        """A stalled native camera read must be killable. Only the yes/no answer leaves the child."""
        try:
            result = subprocess.run([sys.executable, "-B", __file__, "--face", self.source],
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=20)
            return {b"1": True, b"0": False}.get(result.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            return None


class SpeechDone(threading.Event):
    played = False

    def __init__(self, epoch):
        super().__init__()
        self.epoch = epoch
        self.cancel = threading.Event()


class SpeechQueue(queue.Queue):
    """Keep recent speech. A displaced panel must not be left waiting for playback."""
    def put(self, item, block=True, timeout=None):
        while True:
            try:
                return super().put(item, False)
            except queue.Full:
                with suppress(queue.Empty):
                    self.get_nowait()[1].set()
                    self.task_done()


class Service:
    def __init__(self):
        self.settings = config()
        self.presence = Presence(self.settings["uzak_sn"])
        self.presence.input(now())
        self.words = SpeechQueue(8)
        self.speech_lock = threading.Lock()
        self.speech_order = self.epoch = 0
        self.speaking = None
        self.voice = None
        self.lock = threading.Lock()

    # speech
    def speak(self):
        from ses import Voice, audible, clean
        try:
            self.voice = Voice()                            # ready before the first answer
        except Exception as error:
            print("ses:", type(error).__name__, error, flush=True)
        while True:
            text, done, heard = self.words.get()
            try:
                with self.speech_lock:
                    if done.epoch != self.epoch or done.cancel.is_set():
                        continue
                    self.speaking = done
                if not clean(text):
                    continue
                device = config().get("cihaz") or ""
                if self.voice is None:
                    self.voice = Voice()
                with audible() if heard and not device else nullcontext():
                    played = not done.cancel.is_set() and self.voice.play(text, device, cancel=done.cancel)
                    if not played:
                        print("Ses oynatılamadı veya durduruldu.", flush=True)
                done.played = played and not done.cancel.is_set()
            except Exception as error:
                self.voice = None
                print("ses:", type(error).__name__, error, flush=True)
            finally:
                with self.speech_lock:
                    self.speaking = None
                    done.set()
                self.words.task_done()

    def say(self, text, wait=False, heard=False, order=0, *, epoch=None):
        with self.speech_lock:
            if epoch is not None and epoch != self.epoch:
                return False
            if order and order < self.speech_order:
                return False
            self.speech_order = order or self.speech_order
            done = SpeechDone(self.epoch)
            self.words.put((text, done, heard))
        if not wait:
            return True
        if not done.wait(120):
            with self.speech_lock:
                done.cancel.set()
                if self.speaking is done and self.voice:
                    self.voice.stop()
            return False
        return done.played and not done.cancel.is_set()

    def hush(self, order=0):
        with self.speech_lock:
            if order and order < self.speech_order:
                return False
            self.speech_order = order or self.speech_order
            self.epoch += 1
            while not self.words.empty():
                try:
                    self.words.get_nowait()[1].set()
                    self.words.task_done()
                except queue.Empty:
                    break
            current = self.speaking
            if current:
                current.cancel.set()
                if self.voice:
                    self.voice.stop()
        return current is None or current.wait(3)

    # presence
    def idle(self):
        """swayidle reports activity without telling which key was pressed."""
        env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
        while True:
            try:
                with subprocess.Popen(["/usr/bin/swayidle", "-w", "timeout", "20", "echo bos", "resume", "echo dolu"],
                                      stdout=subprocess.PIPE, text=True, env=env) as proc:
                    try:
                        for line in proc.stdout:
                            self.changed(line.strip())
                    finally:
                        if proc.poll() is None:
                            proc.kill()
            except (OSError, ValueError):
                pass
            with self.lock:
                self.active = True                # no reliable idle signal: leave the camera off
                self.presence.input(now())
            time.sleep(5)

    def changed(self, word):
        stamp = now()
        with self.lock:
            self.active = word != "bos"
            gone = self.presence.input(stamp if self.active else stamp - 20)
        if self.active and gone:
            self.arrived(gone, "klavyeye dokundu")

    def watch(self):
        eye = Eye(self.settings["kamera"])
        misses = 0
        while True:
            stamp = now()
            with self.lock:
                if getattr(self, "active", True):
                    self.presence.last_input = stamp
                look = self.settings["selam"] and self.presence.look(stamp)
            if not look:
                time.sleep(2)
                continue
            found = eye.probe()
            misses = min(misses + 1, 14) if found is None else 0
            with self.lock:
                gone = self.presence.face(now(), found) if self.presence.away_since is not None else None
            if gone:
                self.arrived(gone, "kamerada göründü")
            time.sleep(min(20, self.settings["bakis_sn"] * (1 + misses)))

    def arrived(self, gone, how):
        print(time.strftime("%H:%M:%S"), "geldi", int(gone), how, flush=True)
        if self.settings["selam"] and gone >= self.settings["selam_sn"]:       # after a quarter of an hour nobody wants to be welcomed
            threading.Thread(target=self.greet, args=(gone, how), daemon=True).start()

    def greet(self, gone, how):
        with self.speech_lock:
            epoch = self.epoch
        text = None
        try:
            import istemci
            hour = time.localtime().tm_hour
            part = "gece" if hour < 5 else "sabah" if hour < 11 else "gündüz" if hour < 17 else "akşam" if hour < 22 else "gece"
            reply = istemci.ask(f"(Gözlem: şu an {part}. Kullanıcı {spent(gone)} sonra geri geldi.) Ona en çok sekiz sözcükle, içten ve sade bir selam ver. "
                                "Yalnız selam: bilgisayardan, pilden, makinelerden, saatten söz etme, soru sorma, öneri yapma, araç kullanma.", source="self")
            text = reply.get("sonuc") if reply.get("durum") == "done" and len(reply.get("sonuc") or "") <= 90 else None
        except (OSError, ValueError, ImportError, KeyError):
            pass
        text = text or ("Günaydın, hoş geldin!" if 5 <= time.localtime().tm_hour < 11 else "Merhaba, hoş geldin!")
        env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
        subprocess.run(["/usr/bin/notify-send", "-a", "Asistan", "-t", "9000", "Asistan", text], env=env, stderr=subprocess.DEVNULL)
        if not quiet_now(self.settings["sessiz"], time.localtime().tm_hour):
            self.say(text, epoch=epoch)

    # requests from the panel and the tools
    def serve(self, conn):
        with conn, suppress(OSError), conn.makefile("rb") as lines:
            conn.settimeout(5)
            while line := lines.readline(65537):
                if len(line) > 65536 or not line.endswith(b"\n"):
                    return
                try:
                    order = json.loads(line)
                    op = order["op"]
                    ok, stamp = True, order.get("sira", 0)
                    if type(stamp) is not int:
                        raise ValueError
                    if op == "soyle":
                        ok = self.say(str(order["metin"])[:3000], order.get("bekle") is True, order.get("duyulsun") is True, stamp)
                    elif op == "sus":
                        ok = self.hush(stamp)
                    elif op == "ayar" and type(order.get("selam")) is bool:
                        with self.lock:
                            settings = dict(self.settings, selam=order["selam"])
                            store(CONFIG, json.dumps(settings, ensure_ascii=False))
                            self.settings = settings
                    voice = self.voice
                    out = {"ok": ok, "selam": self.settings["selam"], "uzakta": self.presence.away_since is not None,
                           "konusuyor": self.speaking is not None or not self.words.empty() or bool(voice and voice.lock.locked())}
                except (OSError, ValueError, KeyError, TypeError, RecursionError):
                    out = {"ok": False}
                try:
                    conn.sendall(json.dumps(out).encode() + b"\n")
                except OSError:
                    return


def main():
    SOCKET.unlink(missing_ok=True)
    os.umask(0o177)
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(SOCKET))
    os.umask(0o077)
    server.listen(8)
    service = Service()
    for job in (service.speak, service.idle, service.watch):
        threading.Thread(target=job, daemon=True).start()
    print("hazır", flush=True)
    while True:
        conn, _ = server.accept()
        threading.Thread(target=service.serve, args=(conn,), daemon=True).start()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--face":
        print({True: "1", False: "0", None: "?"}[Eye(sys.argv[2]).face()])
    else:
        main()
