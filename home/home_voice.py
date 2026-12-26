"""Opt-in microphone transport for Home. Only the standard library, no playback."""

import base64
import ipaddress
import json
import math
import os
import queue
import select
import socket
import subprocess
import threading
import time
import wave
from contextlib import contextmanager, suppress
from pathlib import Path

from home_assistant import MAX_RESPONSE, AssistantError, read_token, validate_card

FRAME = 1280
LISTEN_SECONDS = 180
SILENT_FRAMES = 150                 # six seconds of digital zero, not a quiet room
NETWORKS = tuple(
    map(
        ipaddress.ip_network,
        (
            "10.0.0.0/8",
            "172.16.0.0/12",
            "192.168.0.0/16",
            "100.64.0.0/10",
            "fc00::/7",
            "127.0.0.0/8",
            "::1/128",
        ),
    )
)


def now():
    return time.clock_gettime(time.CLOCK_BOOTTIME) if hasattr(time, "CLOCK_BOOTTIME") else time.monotonic()


class More(Exception):
    """The user has not finished: listen on."""


class VoiceError(OSError):
    """Only our own messages may be shown on the panel."""


def check_resume(suspended):
    if now() - time.monotonic() - suspended > 2:
        raise VoiceError("Uyku sırasında ses bağlantısı kesildi.")


@contextmanager
def microphone():
    with subprocess.Popen(
        [
            "parecord",
            "--format=s16le",
            "--rate=16000",
            "--channels=1",
            "--raw",
            "--latency-msec=40",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0,
    ) as proc:

        def read():
            buf = bytearray()
            end = now() + 2
            while len(buf) < FRAME:
                left = end - now()
                if left <= 0 or not select.select([proc.stdout], [], [], left)[0]:
                    raise TimeoutError
                chunk = os.read(proc.stdout.fileno(), FRAME - len(buf))
                if not chunk:
                    raise EOFError
                buf.extend(chunk)
            return bytes(buf)

        try:
            yield read, proc.terminate
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                proc.kill()


class Tap:
    """One open microphone for several sessions in a row. The server closes a session after each sentence; what is said
    while it writes that sentence down is kept here and goes to the next session, so nothing of a long dictation is lost."""

    KEEP = 1500                     # frames of 40 ms: one minute

    def __init__(self, source=microphone):
        self.source, self.frames, self.base = source, [], 0
        self.position = self.mark = self.last = 0
        self.lock = threading.Condition()
        self.error = None
        self.closed = self.ending = False
        self.thread = None

    def record(self):
        try:
            with self.source() as (read, terminate):
                while not self.closed and not self.ending:
                    frame = read()
                    with self.lock:
                        if self.ending:
                            break
                        self.frames.append(frame)
                        if len(self.frames) > self.KEEP:
                            del self.frames[0]
                            self.base += 1
                        self.lock.notify_all()
        except (OSError, EOFError) as error:
            with self.lock:
                self.error = None if self.ending else error
                self.lock.notify_all()

    def read(self):
        with self.lock:
            self.position = max(self.position, self.base)
            if not self.lock.wait_for(lambda: self.closed or self.ending or self.error or self.position < self.base + len(self.frames), 2):
                raise TimeoutError
            if self.ending and self.position >= self.last:      # everything said has been sent; silence lets the server end the sentence
                self.lock.wait(.04)
                return b"\0" * FRAME
            if self.position >= self.base + len(self.frames):
                raise self.error or EOFError
            self.position = max(self.position, self.base)      # the oldest may have been dropped while this one waited
            frame = self.frames[self.position - self.base]
            self.position += 1
            return frame

    def sentence(self):
        """The server has heard the end of a sentence: the next session starts here."""
        with self.lock:
            self.mark = self.position

    def spoke(self):
        """Has somebody gone on speaking since the server called the sentence finished? Loudness against the quietest of what was heard."""
        with self.lock:
            frames, start = list(self.frames), max(0, self.mark - self.base)
        loud = [math.sqrt(sum(x * x for x in memoryview(f).cast("h")) / (len(f) // 2)) for f in frames]
        if len(loud) < 10:
            return False
        floor = sorted(loud)[len(loud) // 5]
        return sum(x > max(220, 3 * floor) for x in loud[start:]) >= 6        # a quarter of a second of voice, not a cough or a key

    def finish(self):
        with self.lock:
            self.ending, self.last = True, self.base + len(self.frames)
            self.lock.notify_all()

    def close(self):
        with self.lock:
            self.closed = True
            self.lock.notify_all()

    @contextmanager
    def __call__(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self.record, daemon=True)
            self.thread.start()
            with self.lock:         # "Dinliyorum" may only be said when sound really arrives
                self.lock.wait_for(lambda: self.frames or self.error, 2)
            if self.error:
                raise self.error if isinstance(self.error, FileNotFoundError) else OSError("mikrofon")
        self.position = self.mark
        yield self.read, lambda: None


@contextmanager
def wave_source(path):
    """Read-only WAV test source, paced like parecord. Never open a device."""
    with wave.open(path if hasattr(path, "read") else str(path), "rb") as wav:
        if wav.getparams()[:3] != (1, 2, 16000) or wav.getcomptype() != "NONE":
            raise ValueError
        deadline = time.monotonic()

        def read():
            nonlocal deadline
            data = wav.readframes(FRAME // 2)
            if not data:
                raise EOFError
            deadline += 0.04
            time.sleep(max(0, deadline - time.monotonic()))
            return data.ljust(FRAME, b"\0")

        yield read, lambda: None


EAR = ("/run/corridor-asistan/python/bin/python3", str(Path.home() / ".local/share/corridor-local/asistan/uyandir.py"))


def local_ear():
    """Can this computer listen for its name by itself? Otherwise the server does it, as before."""
    return all(os.path.isfile(p) for p in EAR) and (Path(EAR[1]).parent / "model/hey_jarvis_v0.1.onnx").is_file()


AROUND, listeners = {"D": 0, "S": 0}, set()


def around(key, value):
    """What the ear cannot know by itself. D: a game, a film or a machine fills the screen; S: the assistant is speaking."""
    value = int(bool(value))
    if AROUND.get(key) != value:
        AROUND[key] = value
        for ear in list(listeners):
            ear.say(f"{key} {value}")


class Ear:
    """uyandir.py: until the name is called no sound leaves this computer; then its frames are the source of one talk."""

    def __init__(self):
        env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
        self.proc = subprocess.Popen([EAR[0], "-B", EAR[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
        self.events, self.frames = queue.Queue(), queue.Queue()
        threading.Thread(target=self.read, daemon=True).start()
        listeners.add(self)
        for key, value in AROUND.items():
            self.say(f"{key} {value}")

    def say(self, line):
        with suppress(OSError, ValueError):
            self.proc.stdin.write(line.encode() + b"\n")
            self.proc.stdin.flush()

    def read(self):
        for line in self.proc.stdout:
            if line[:1] == b"F":
                self.frames.put(base64.b64decode(line[2:]))
            else:
                self.events.put(line.decode().strip())
        self.events.put("")
        self.frames.put(None)

    @contextmanager
    def source(self):
        def read():
            try:
                frame = self.frames.get(timeout=2)
            except queue.Empty:
                raise TimeoutError from None
            if frame is None:
                raise EOFError
            return frame
        yield read, lambda: None

    def again(self):
        """The talk is over: wait for the name."""
        self.say("")
        time.sleep(.1)
        while not self.frames.empty():
            self.frames.get_nowait()

    def close(self):
        listeners.discard(self)
        self.proc.terminate()
        try:
            self.proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()


def receive(sock, pending):
    """One deadline for the whole line, even if a byte keeps arriving."""
    end = now() + 5
    while (i := pending.find(b"\n")) < 0:
        if len(pending) >= MAX_RESPONSE:
            raise ValueError
        chunk = sock.recv(4096)
        if now() >= end:
            raise TimeoutError
        if not chunk:
            raise EOFError
        pending.extend(chunk)
    if i >= MAX_RESPONSE:
        raise ValueError
    data = json.loads(pending[:i].decode())
    del pending[:i + 1]
    if not isinstance(data, dict):
        raise ValueError
    return data


def check(data, state, dictate=False):
    event = data.get("event")
    if data.get("dry_run") is not True:
        raise ValueError
    if event == "ack" and type(data.get("frames")) is int:
        return state
    if event in ("wake", "level") and state == ("idle" if event == "wake" else "listening"):
        level = data.get("level")
        if type(level) in (float, int) and 0 <= level <= 1:
            return "listening"
    if event == "thinking" and state == "listening":
        return "thinking"
    if (event, state) in (("text", "thinking"), ("partial", "listening"), ("dictation", "thinking")):
        text = data.get("text")
        if isinstance(text, str) and 0 < len(text) <= 4000 and text.isprintable():
            if event == "dictation":
                if not dictate:
                    raise ValueError
                return "idle"
            if event == "text" and dictate:
                raise ValueError
            return "text" if event == "text" else state
    if event == "idle" and state in ("listening", "thinking"):
        return "idle"
    if event == "decision" and state == "text":
        card = data.get("card")
        if (
            isinstance(card, dict)
            and card.get("dry_run") is True
            and card.get("status") in ("done", "rejected", "confirm", "unsure")
        ):
            validate_card(card)
            return "idle"
    raise ValueError


class Stream:
    def __init__(self, endpoint, notify, source=microphone, wake=True, dictate=False):
        self.endpoint, self.notify, self.source, self.wake = endpoint, notify, source, wake
        self.dictate = dictate
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        self.sock = self.terminate = None
        self.frames = 0
        self.muted = False

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def disconnect(self):
        with self.lock:
            if self.terminate:
                with suppress(OSError):
                    self.terminate()
            if self.sock:
                with suppress(OSError):
                    self.sock.shutdown(socket.SHUT_RDWR)

    def stop(self):
        self.stopped.set()
        self.disconnect()

    def run(self):
        delay = 1
        while not self.stopped.is_set():
            start = time.monotonic()
            disabled = False
            message = "Ses sunucusuyla bağlantı kesildi."
            try:
                if self.wake and not self.dictate and self.source is microphone and local_ear():
                    self.wait_for_name()
                    return
                if self.patient(self.source) if isinstance(self.source, Tap) and not self.dictate and not self.wake else self.session():
                    return
            except FileNotFoundError:
                disabled, message = True, "Mikrofon açılamadı. parecord bulunamadı."
            except (AssistantError, ValueError, RecursionError):
                disabled, message = True, "Ses bağlantısı doğrulanamadı. Mikrofon ayarlarını kontrol edin."
            except VoiceError as error:
                message = str(error)
            except TimeoutError:
                message = "Ses sunucusu zamanında yanıt vermedi."
            except (OSError, EOFError):
                pass
            finally:
                with self.lock:
                    self.sock = self.terminate = None
            if self.stopped.is_set():
                return
            if disabled or not self.wake or self.dictate:
                self.notify({"event": "disabled", "message": message})
                return
            if time.monotonic() - start > 15:
                delay = 1
            self.notify({"event": "retry", "message": message + " Yeniden bağlanıyorum."})
            self.stopped.wait(delay)
            delay = min(10, delay * 2)

    def wait_for_name(self):
        """Returns when stopped. A talk that fails is told and the waiting goes on; a dead listener raises, run() starts it again."""
        ear = Ear()
        with self.lock:
            self.terminate = ear.proc.terminate
        try:
            while not self.stopped.is_set():
                event = ear.events.get()
                if self.stopped.is_set():
                    return
                if not event:
                    raise VoiceError("Mikrofon dinleyicisi kapandı.")
                if event in "RU":
                    self.notify({"event": "connected"})
                elif event == "M":
                    self.notify({"event": "muted", "message": "Mikrofon sessizde"})
                elif event[0] == "K":
                    self.notify({"event": "mode", "mode": event[2:]})
                elif event[0] == "W":
                    self.notify({"event": "wake", "level": .5, "dry_run": True, "score": event[2:]})        # at once: the server is asked only now
                    tap = Tap(ear.source)
                    try:
                        self.patient(tap, called=True)
                    except (OSError, EOFError, ValueError, AssistantError) as error:
                        if self.stopped.is_set():
                            return
                        self.notify({"event": "retry", "message": str(error) if isinstance(error, VoiceError) else "Seni duydum ama konuşma sunucusuna ulaşamadım."})
                    finally:
                        tap.close()
                        with self.lock:
                            self.sock, self.terminate = None, ear.proc.terminate
                    if self.stopped.is_set():
                        return
                    ear.again()
                    self.notify({"event": "connected"})
        finally:
            ear.close()

    ROUNDS = 6

    def patient(self, tap, called=False):
        """One request, however many pauses it has. The server ends a sentence at the first short silence and then needs two seconds to
        write it down. The microphone stays open meanwhile: who goes on speaking is listened to, and only the whole is acted on."""
        tell, said = self.notify, []
        try:
            for turn in range(self.ROUNDS):
                over = threading.Event()
                thinking = {}

                def settled():
                    if not over.wait(.9) and not tap.spoke():
                        tell(thinking["event"])
                        thinking["told"] = True

                def hear(event):
                    kind = event["event"]
                    if kind == "thinking":
                        tap.sentence()
                        thinking["event"] = event
                        threading.Thread(target=settled, daemon=True).start()       # "Dinliyor" stays while the user may go on
                    elif kind == "text" or kind == "idle" and said and "text" not in thinking:
                        over.set()
                        if kind == "idle" and event.get("reason") in ("cancelled", "error"):
                            return tell(event)
                        if kind == "text":
                            said.append(event["text"].strip())
                        thinking["text"] = True
                        if turn + 1 < self.ROUNDS and tap.spoke():
                            raise More
                        if not thinking.get("told"):
                            tell({"event": "thinking", "dry_run": True})
                        tell({"event": "text", "text": " ".join(said), "dry_run": True})
                        if kind == "idle":
                            tell(event)
                    elif kind == "partial":
                        tell({**event, "text": " ".join([*said, event["text"]])})
                    elif not (turn and kind in ("connected", "wake")):
                        tell(event)
                self.notify = hear
                for attempt in range(12):
                    try:
                        return self.session(once=tap if called or turn else None)
                    except More:
                        tell({"event": "more", "text": " ".join(said)})
                        break
                    except VoiceError as error:             # the last sentence is still being worked on there
                        if not turn or "meşgul" not in str(error) or attempt == 11 or self.stopped.is_set():
                            raise
                        time.sleep(.25)
                    finally:
                        over.set()
                if self.stopped.is_set():
                    return None
        finally:
            self.notify = tell

    def finish(self):
        """Stop recording but keep what was said: the last sentence is still written down."""
        if isinstance(self.source, Tap):
            self.source.finish()

    def session(self, once=None):
        """once: the sound source of a single talk after the name was heard on this computer."""
        ep, wake = self.endpoint, self.wake and once is None
        if not any(ipaddress.ip_address(ep.host) in network for network in NETWORKS):
            raise ValueError
        hello = {
            "op": "audio",
            "v": 1,
            "format": "s16le",
            "rate": 16000,
            "channels": 1,
            "token": read_token(ep.token_file),
        }
        if not wake or self.dictate:
            hello["wake"] = False
        if self.dictate:
            hello["dictate"] = True
        pending = bytearray()
        suspended = now() - time.monotonic()
        with socket.create_connection((ep.host, ep.port), timeout=5) as sock:
            with self.lock:
                if self.stopped.is_set():
                    return
                self.sock = sock
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.sendall((json.dumps(hello) + "\n").encode())
            ready = receive(sock, pending)
            check_resume(suspended)
            if ready.get("error") == "audio_busy":
                raise VoiceError("Ses sunucusu şu anda meşgul.")
            if (
                ready.get("dry_run") is not True
                or type(ready.get("v")) is not int
                or ready
                != {
                    "event": "ready",
                    "status": "idle",
                    "v": 1,
                    "frame_bytes": FRAME,
                    "dry_run": True,
                }
            ):
                raise ValueError
            # Only an authenticated, compatible dry-run session may start capture.
            with self.lock:
                if self.stopped.is_set():
                    return
                capture = (once or self.source)()
                try:
                    read, self.terminate = capture.__enter__()
                except FileNotFoundError:
                    raise
                except OSError:
                    raise VoiceError("Mikrofon açılamadı.") from None
            ended, failure = threading.Event(), []
            try:
                if once is None:
                    self.notify({"event": "connected"})
                sender = threading.Thread(target=self.send, args=(sock, read, ended, failure, suspended, wake), daemon=True)
                sender.start()
                try:
                    state = "idle"
                    deadline = None if wake and not self.dictate else now() + 15
                    while not self.stopped.is_set():
                        if deadline is not None and now() >= deadline:
                            raise VoiceError("Sesli komut için süre doldu.")
                        data = receive(sock, pending)
                        check_resume(suspended)
                        if deadline is not None and now() >= deadline:
                            raise VoiceError("Sesli komut için süre doldu.")
                        previous = state
                        state = check(data, state, self.dictate)
                        if state != previous:
                            if state == "idle":
                                deadline = None if wake and not self.dictate else now() + 15
                            else:
                                deadline = now() + (LISTEN_SECONDS if state == "listening" else 30)
                        if data["event"] != "ack" and not (once and data["event"] == "wake"):
                            self.notify(data)
                            if not wake and state == "idle":
                                return True  # close capture now, even if GTK has not processed the event
                finally:
                    ended.set()
                    self.disconnect()
                    sender.join(timeout=2.5)
            except (OSError, EOFError):
                if failure:
                    raise VoiceError(failure[0]) from None
                raise
            finally:
                capture.__exit__(None, None, None)

    def send(self, sock, read, ended, failure, suspended, wake=None):
        silent = 0
        try:
            while not self.stopped.is_set() and not ended.is_set():
                try:
                    frame = read()
                    if len(frame) != FRAME:
                        raise EOFError
                except (OSError, EOFError):
                    if not ended.is_set():
                        failure.append("Mikrofondan ses alınamıyor. Mikrofon bağlantısını kontrol edin.")
                    break
                if ended.is_set() or self.stopped.is_set():
                    break
                check_resume(suspended)
                silent = silent + 1 if not any(frame) else 0
                if (self.wake if wake is None else wake) and not self.dictate:
                    # A muted microphone is not a broken one. Dropping the line here kept "Hey Jarvis" deaf for up to a
                    # minute after the microphone was switched on again; now it hears from the first sound on.
                    if silent == SILENT_FRAMES:
                        self.muted = True
                        self.notify({"event": "muted", "message": "Mikrofon sessizde"})
                    elif not silent and self.muted:
                        self.muted = False
                        self.notify({"event": "connected"})
                elif silent >= SILENT_FRAMES and not (isinstance(self.source, Tap) and self.source.ending):
                    # A finished Tap supplies silence itself while the server transcribes the last sentence.
                    failure.append("Mikrofondan yalnızca sessizlik geliyor. Mikrofonun açık olduğunu kontrol edin.")
                    break
                sock.sendall(frame)
                self.frames += 1
        except VoiceError as error:
            failure.append(str(error))
        except (OSError, EOFError):
            pass
        finally:
            with suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)
