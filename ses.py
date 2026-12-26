"""Speech, fully local (Piper, Turkish). Runs in /run/corridor-asistan's Python: ses.py "metin" [dosya.wav]"""
from contextlib import contextmanager
import io
import os
import re
import subprocess
import sys
import threading
import wave
from contextlib import suppress
from hizli import ORDINAL

MODEL = "/run/corridor-asistan/model/tr_TR-dfki-medium.onnx"


def clean(text):
    """What should be heard: no links, markdown or paths."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://(?:www\.)?([^/\s]+)\S*", r"\1", text)
    text = re.sub(r"(?<!\w)[~/](?:[\w.@ıİğĞüÜşŞöÖçÇ-]+/)+([\w.@ıİğĞüÜşŞöÖçÇ-]+)", r"\1", text)
    text = re.sub(r"[*`]+|(?<!\w)_+|_+(?!\w)", "", text)
    text = re.sub(r"[#>|]+", " ", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]", "", text)
    return re.sub(r"\s+", " ", numbers(text)).strip()


def numbers(text):
    """20:17 → 20 17, 15.754.053 → 15754053, %80 → yüzde 80, 347.50 → 347 virgül 50: read as a person would."""
    def clock(m):
        if m[3]:
            return f"{int(m[1])} saat {int(m[2])} dakika {int(m[3])} saniye"
        return f"{int(m[1])}" + ("" if m[2] == "00" else f" sıfır {int(m[2])}" if m[2][0] == "0" else f" {m[2]}")
    text = re.sub(r"\b(10|[1-9])\. (?=masaüstü)", lambda m: ORDINAL[int(m[1]) - 1] + " ", text, flags=re.I)
    text = re.sub(r"\b([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?\b", clock, text)
    text = re.sub(r"(?<!\d)%\s?(?=\d)", "yüzde ", text)
    text = re.sub(r"(?<![\d.,])(\d[\d.,]*)\s?%", r"yüzde \1", text)
    text = re.sub(r"₺\s?(\d[\d.,]*\d|\d)", r"\1 lira", text)
    text = re.sub(r"(?<=\d)\s?°\s?C\b|(?<=\d)\s?°", " derece", text)

    def number(m):
        whole = m[0]
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", whole) and not (whole.count(".") == 3 and "," not in whole and all(int(part) <= 255 for part in whole.split("."))):
            whole = whole.replace(".", "")
        return whole.replace(",", " virgül ") if re.fullmatch(r"\d+,\d+", whole) else re.sub(r"^(\d+)\.(\d{1,2})$", r"\1 virgül \2", whole)
    text = re.sub(r"(?<![\w.,])\d+(?:[.,]\d+)+(?![\w]|[.,]\d)", number, text)
    return re.sub(r"(?<=\d)\s?(TL|₺)(?!\w)", " lira", text)


def sentences(text, limit=220):
    """Short pieces, so that the first one can be heard at once."""
    out = []
    for part in re.split(r"(?<=[.!?…:;])\s+", clean(text)):
        while len(part) > limit:
            cut = part.rfind(" ", 0, limit)
            cut = cut if cut > 40 else limit
            out.append(part[:cut])
            part = part[cut:].strip()
        if part:
            out.append(part)
    return out


class Voice:
    def __init__(self, model=MODEL):
        import onnxruntime
        from piper_tts import PiperVoice
        make = onnxruntime.InferenceSession

        def session(*args, sess_options=None, **kwargs):
            options = sess_options or onnxruntime.SessionOptions()
            options.intra_op_num_threads, options.inter_op_num_threads = 4, 1
            return make(*args, sess_options=options, **kwargs)
        onnxruntime.InferenceSession = session
        try:
            self.voice = PiperVoice.load(model)
        finally:
            onnxruntime.InferenceSession = make
        self.lock = threading.Lock()
        self.player = None
        self.quiet = threading.Event()

    def wav(self, text):
        if self.player is not None and not self.finish_player():
            self.quiet.set()
            return b""
        data = io.BytesIO()
        with wave.open(data, "wb") as out:
            self.voice.synthesize_wav(text, out)
        return data.getvalue()

    def finish_player(self):
        """Reap even a player killed on timeout. Check each sentence before starting the next."""
        player, self.player = self.player, None
        if player is None:
            return True
        try:
            try:
                return player.wait(timeout=.5) == 0
            except subprocess.TimeoutExpired:
                player.kill()
                player.wait(timeout=1)
                return False
        finally:
            if player.stdin:
                with suppress(OSError):
                    player.stdin.close()

    def play(self, text, device="", cancel=None):
        try:
            said = self.say(text, device, cancel)
        finally:
            ok = self.finish_player()
        return said and ok

    def say(self, text, device="", cancel=None):
        """Blocks until spoken; stop() cuts it."""
        with self.lock:
            self.quiet.clear()
            if cancel and cancel.is_set():
                return False
            for part in sentences(text):
                data = self.wav(part)
                if self.quiet.is_set():
                    return False
                env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
                self.player = subprocess.Popen(["/usr/bin/paplay", "--client-name=Asistan", *([f"--device={device}"] if device else []), "/dev/stdin"], stdin=subprocess.PIPE,
                                               stderr=subprocess.DEVNULL, env=env)
                if self.quiet.is_set():
                    self.stop()
                    return False
                try:
                    self.player.communicate(data, timeout=60)
                except (subprocess.TimeoutExpired, BrokenPipeError):
                    self.player.kill()
            return not self.quiet.is_set()

    def stop(self):
        self.quiet.set()
        player = self.player
        if player and player.poll() is None:
            with suppress(OSError, subprocess.TimeoutExpired):
                player.terminate()
                try:
                    player.wait(timeout=.5)
                except subprocess.TimeoutExpired:
                    player.kill()
                    player.wait(timeout=1)


SINK = "@DEFAULT_AUDIO_SINK@"


def sound(*args):
    env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
    return subprocess.run(["/usr/bin/wpctl", *args], capture_output=True, text=True, check=True, timeout=4, env=env).stdout


@contextmanager
def audible(limit=.45):
    """An answer to a spoken question must be heard even when the speaker is muted: open it for these words only, not louder than
    limit, and leave it as it was. A change the user makes meanwhile stays."""
    # Resolve once. The default may move to headphones during playback.
    node = re.search(r"\bid (\d+),", sound("inspect", SINK))
    if not node:
        yield
        return
    sink = node[1]
    muted = r"Volume: (\d+(?:\.\d+)?) \[MUTED\]\s*"
    before = re.fullmatch(muted, sound("get-volume", sink))
    if not before:
        yield
        return
    level = min(float(before[1]), limit)
    try:
        if level < float(before[1]):
            sound("set-volume", sink, f"{level:.2f}")
            check = re.fullmatch(muted, sound("get-volume", sink))
            if not check or float(check[1]) != level:
                raise OSError("Ses düzeyi doğrulanamadı.")
        sound("set-mute", sink, "0")
        yield
    finally:
        # Even a timed-out command may have taken effect. Never raise volume before muting.
        try:
            sound("set-mute", sink, "1")
        except (OSError, subprocess.SubprocessError):
            sound("set-mute", sink, "1")
        if level < float(before[1]):
            now = re.fullmatch(muted, sound("get-volume", sink))
            if now and float(now[1]) == level:
                sound("set-volume", sink, before[1])


if __name__ == "__main__":
    voice = Voice()
    if len(sys.argv) > 2:
        open(sys.argv[2], "wb").write(voice.wav(clean(sys.argv[1])))
    else:
        if not voice.play(sys.argv[1]):
            sys.exit(1)
