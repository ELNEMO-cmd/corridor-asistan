"""Waits for "Hey Jarvis" on this computer. Runs in /run/corridor-asistan's Python; nothing is stored or sent from here.

stdout, one line each:  R          the microphone is open
                        M / U      only digital silence (muted) / sound again
                        K normal   listening mode changed (normal, sıkı, sağır)
                        W 0.93 normal  its name was called
                        F <base64> 40 ms of sound after that, until a blank line comes in on stdin; then it waits for the name again
Models: openWakeWord (github.com/dscripka/openWakeWord): code Apache-2.0, models CC BY-NC-SA 4.0 (personal use).
"""
import base64
import queue
import select
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

MODELS = Path(__file__).resolve().parent / "model"
STEP, FRAME = 1280, 1280            # samples per decision (80 ms); bytes per line of sound (40 ms)
SURE, LIKELY = .50, .30             # one decision this sure, or two in a row that likely (40 of 40 calls, none wrong in 170 s of Turkish speech)
REST = 1.2                          # seconds after a call in which the same word does not count again


LOUD = 32768 * 10 ** (-45 / 20)  # -45 dBFS
STRICT_SURE, STRICT_LIKELY = .55, .35  # provisional: even normal missed 45 of 120 noisy calls


class Mode:
    def __init__(self):
        self.full = self.speaking = self.playing = False
        self.ignore_until = self.last = float("-inf")
        self.loud = deque(maxlen=20)

    def order(self, line, now):
        line = line.strip()
        if line in ("D 0", "D 1"):
            self.full = line == "D 1"
        elif line in ("S 0", "S 1"):
            self.speaking = line == "S 1"
            self.ignore_until = now + 1
        return not line

    def sound(self, rms, now):
        self.expire(now)
        if self.speaking or now < self.ignore_until or rms <= LOUD:
            return
        self.last = now
        self.loud.append(now)
        # Eight whole 200 ms blocks cover at least 1.5 seconds.
        if len(self.loud) >= 8 and now - self.loud[-8] < 4:
            self.playing = True

    def expire(self, now):
        if now - self.last >= 6:
            self.playing = False

    def current(self, now):
        self.expire(now)
        if not self.playing:
            return "normal"
        return "sağır" if self.full else "sıkı"


def monitor(orders):
    command = ["/usr/bin/parecord", "--device=@DEFAULT_MONITOR@", "--format=s16le", "--rate=8000",
               "--channels=1", "--raw", "--latency-msec=200", "--client-name=Hey Jarvis duyma"]
    while True:
        try:
            with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL) as player:
                while True:
                    data = player.stdout.read(3200)
                    if len(data) != 3200:
                        break
                    samples = np.frombuffer(data, "<i2").astype(np.float32)
                    orders.put((time.monotonic(), float(np.sqrt(np.mean(samples * samples)))))
        except OSError:
            pass
        time.sleep(5)


def detect(ear, samples, mode):
    if mode == "sağır":
        return 0
    return ear.heard(samples, mode)


class Ear:
    def __init__(self, folder=MODELS):
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        options.log_severity_level = 3
        load = lambda name: ort.InferenceSession(str(folder / f"{name}.onnx"), sess_options=options, providers=["CPUExecutionProvider"])
        self.mel, self.embed, self.word = load("melspectrogram"), load("embedding_model"), load("hey_jarvis_v0.1")
        self.reset()

    def reset(self):
        self.raw = np.zeros(STEP + 480, np.float32)
        self.spec = np.ones((76, 32), np.float32)
        self.features = np.zeros((16, 96), np.float32)
        self.last = 0.0
        for _ in range(16):                                 # features of silence, not of nothing
            self.score(np.zeros(STEP, np.int16))
        self.last = 0.0

    def score(self, samples):
        self.raw = np.concatenate([self.raw[STEP:], samples.astype(np.float32)])
        spec = self.mel.run(None, {"input": self.raw[None]})[0].reshape(-1, 32) / 10 + 2
        self.spec = np.concatenate([self.spec, spec])[-76:]
        feature = self.embed.run(None, {"input_1": self.spec[None, :, :, None].astype(np.float32)})[0].reshape(1, 96)
        self.features = np.concatenate([self.features[1:], feature])
        return float(self.word.run(None, {"x.1": self.features[None].astype(np.float32)})[0][0, 0])

    def heard(self, samples, mode="normal"):
        """The score when the name was called now, otherwise 0."""
        value = self.score(samples)
        sure, likely = (STRICT_SURE, STRICT_LIKELY) if mode == "sıkı" else (SURE, LIKELY)
        called = value >= sure or value >= likely and self.last >= likely
        self.last = value
        return value if called else 0


def main():
    ear, orders = Ear(), queue.Queue()

    def listen():
        for line in sys.stdin:
            orders.put((time.monotonic(), line))
        orders.put((time.monotonic(), None))                                    # the panel is gone
    threading.Thread(target=listen, daemon=True).start()
    threading.Thread(target=monitor, args=(orders,), daemon=True).start()
    state, mode = Mode(), "normal"
    say = lambda text: print(text, flush=True)
    mic = subprocess.Popen(["/usr/bin/parecord", "--format=s16le", "--rate=16000", "--channels=1", "--raw", "--latency-msec=40", "--client-name=Hey Jarvis"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
    talking, quiet, muted, rest, began = False, 0, False, 0.0, False
    try:
        while True:
            data = bytearray()
            deadline = time.monotonic() + 2
            while len(data) < STEP * 2:
                left = deadline - time.monotonic()
                if left <= 0 or not select.select([mic.stdout], [], [], left)[0]:
                    return 1
                chunk = mic.stdout.read(STEP * 2 - len(data))
                if not chunk:
                    return 1
                data.extend(chunk)
            if not began:
                began = True
                say("R")
            ended = False
            while not orders.empty():
                when, event = orders.get()
                if event is None:
                    return 0
                if isinstance(event, str):
                    if state.order(event, when):
                        talking, ended = False, True
                        rest = time.monotonic() + .3
                else:
                    state.sound(event, when)
            current = state.current(time.monotonic())
            if current != "sağır" and (ended or mode == "sağır"):
                ear.reset()
            if current != mode:
                mode = current
                say(f"K {mode}")
            if talking:
                for i in range(0, len(data), FRAME):
                    say("F " + base64.b64encode(data[i:i + FRAME]).decode())
                continue
            samples = np.frombuffer(data, np.int16)
            quiet = 0 if samples.any() else quiet + 1
            if quiet == 75 and not muted:                   # six seconds of digital zero, not a quiet room
                muted = True
                say("M")
            elif muted and not quiet:
                muted = False
                say("U")
            value = detect(ear, samples, mode)
            if value and time.monotonic() > rest:
                rest, talking = time.monotonic() + REST, True
                say(f"W {value:.2f} {mode}")
    finally:
        mic.terminate()


if __name__ == "__main__":
    sys.exit(main())
