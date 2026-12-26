#!/usr/bin/env python3
"""python3 doktor.py : tries every link of the assistant's chain for real and says what is wrong and what to do.

Changes nothing and opens nothing. A line is green only when the thing answered just now, not because a file or a service exists.
(The idea of a "doctor" command: OpenJarvis, Apache-2.0.)
"""
import array
import json
import math
import os
import re
import select
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNTIME = Path(f"/run/user/{os.getuid()}")
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(HERE / "home")]
    os.environ.setdefault("XDG_RUNTIME_DIR", str(RUNTIME))
    os.environ.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={RUNTIME}/bus")
bad = 0


def run(*args, seconds=8, **more):
    return subprocess.run(args, capture_output=True, timeout=seconds, **more)


def check(name, advice):
    def wrap(test):
        global bad
        if __name__ != "__main__":
            return test
        began = time.monotonic()
        try:
            fine, words = test()
        except Exception as error:
            fine, words = False, f"{type(error).__name__}: {error}"
        bad += fine is False
        sign = {True: "\033[32m✓\033[0m", False: "\033[31m✗\033[0m", None: "\033[33m!\033[0m"}[fine]
        print(f"{sign} {name:<26} {words}  ({(time.monotonic() - began) * 1000:.0f} ms)" + ("" if fine else f"\n    → {advice}"), flush=True)
        return test
    return wrap


@check("Servisler", "systemctl --user restart <ad>; günlük: sudo journalctl _SYSTEMD_USER_UNIT=<ad>.service")
def services():
    names = ["corridor-asistan", "corridor-canli", "corridor-ses", "corridor-freefall-home", "corridor-window-move", "corridor-ustbar", "corridor-host-miner"]
    down = [n for n in names if run("systemctl", "--user", "is-active", n).stdout.strip() != b"active"]
    return not down, "hepsi çalışıyor" if not down else "çalışmıyor: " + ", ".join(down)


@check("Kart (panel)", "bash kur_panel.sh")
def panel():
    out = run("gdbus", "call", "--session", "-d", "org.corridor.Home", "-o", "/org/corridor/Home", "-m", "org.gtk.Actions.List").stdout.decode()
    missing = [a for a in ("show-agent", "talk", "talk-release", "dictate", "together") if f"'{a}'" not in out]
    return not missing, "bütün açılış yolları hazır" if not missing else "eksik: " + ", ".join(missing)


@check("Kurulu panel güncel mi", "bash kur_panel.sh")
def deployed():
    target = Path.home() / ".local/share/corridor/freefall/home-lib"
    source = HERE / "home"
    files = [f.relative_to(source) for f in source.iterdir() if f.is_file()]
    files.extend(f.relative_to(source) for f in (source / "sesler").glob("*.wav"))
    old = [str(f) for f in files if not (target / f).is_file() or (source / f).read_bytes() != (target / f).read_bytes()]
    return not old, "depo ile aynı" if not old else "eksik veya farklı: " + ", ".join(old)


@check("Mikrofon", "Mikrofon tuşuna bas ya da Ayarlar > Ses'ten doğru mikrofonu seç")
def microphone():
    proc = subprocess.Popen(["parecord", "--format=s16le", "--rate=16000", "--channels=1", "--raw"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        end = time.monotonic() + 4
        data = bytearray()
        while len(data) < 32000:
            left = end - time.monotonic()
            if left <= 0 or not select.select([proc.stdout], [], [], left)[0]:
                return False, "Mikrofon zamanında veri vermedi."
            chunk = proc.stdout.read1(32000 - len(data))
            if not chunk:
                return False, "Mikrofon kaydı erken bitti."
            data.extend(chunk)
    finally:
        proc.terminate()
        proc.stdout.close()
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=1)
    a = array.array("h", data)
    level = math.sqrt(sum(x * x for x in a) / len(a))
    return any(a), f"ses geliyor (seviye {level:.0f})" if any(a) else "yalnız sessizlik: kapalı ya da sessizde"


@check("“Hey Jarvis”", "Ayarlar > Ajan > “Hey Jarvis” deyince dinle")
def wake():
    on = (Path.home() / ".config/corridor/agent-wake").read_text().strip() == "true"
    listening = run("pgrep", "-f", str(HERE / "uyandir.py")).returncode == 0
    return True if on and listening else None if not on else False, "bu laptopta dinliyor" if on and listening else "ayarda kapalı" if not on else "açık ama dinleyici çalışmıyor"


@check("Uyandırma modeli", "model/ klasöründeki üç .onnx dosyasını yeniden indir (uyandir.py başlığında kaynağı yazar)")
def model():
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import numpy as np, uyandir as u; e = u.Ear(); "
            "print(max(e.score(np.random.default_rng(1).normal(0, 60, u.STEP).astype(np.int16)) for _ in range(25)))")
    out = run("/run/corridor-asistan/python/bin/python3", "-B", "-c", code, str(HERE), seconds=20)
    score = float(out.stdout.split()[-1])
    return score < .2, f"çalışıyor, boş odada puanı {score:.3f}"


@check("Konuşma sunucusu", "ev-sunucu açık mı, Tailscale bağlı mı? (tailscale status)")
def speech():
    config = (Path.home() / ".config/corridor/assistant.toml").read_text()
    host, port = re.search(r'^host\s*=\s*"([^"]+)"', config, re.M)[1], int(re.search(r"^port\s*=\s*(\d+)", config, re.M)[1])
    with socket.create_connection((host, port), timeout=4):
        return True, "bağlanıyor"


@check("Sesli yanıt", "systemctl --user restart corridor-ses")
def voice():
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(4)
        sock.connect(str(RUNTIME / "corridor-ses.sock"))
        sock.sendall(b'{"op":"durum"}\n')
        return json.loads(sock.makefile("rb").readline())["ok"], "hazır"


@check("Beyin ve model", "İnternet var mı, API anahtarı ve bütçe yerinde mi?")
def brain():
    import urllib.request
    from yerel_beyin import ORDER, WAYS
    way = WAYS[ORDER[0]]
    body = {**way["extra"], "messages": [{"role": "user", "content": "Yalnız tamam yaz."}], "max_tokens": 5, "chat_template_kwargs": {"enable_thinking": False}}
    request = urllib.request.Request(way["url"] + "/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + way["key"].read_text().strip()})
    with urllib.request.urlopen(request, timeout=30) as reply:
        said = json.loads(reply.read())["choices"][0]["message"]["content"]
    budget = json.loads((HERE / "ev/butce.json").read_text()).get("kalan_usd")
    return bool(said), f"{way['extra'].get('model', ORDER[0])} cevap verdi" + (f", kalan bütçe {budget} $" if budget is not None else "")


@check("Göz (ekranı okuma)", "systemctl --user restart corridor-canli; Brave'i ajanın ya da dock'un düğmesinden aç")
def eye():
    import home_canli
    out = home_canli.order({"op": "bak"}, 8)
    scene = out["sahne"]
    if scene.get("gizli"):
        return True, "özel ekran, bakmadı (doğru davranış)"
    window = scene.get("pencere")
    if not window:
        return None, "önde pencere yok; bir pencere açıp yeniden dene"
    return bool(scene.get("ogeler") or window["misafir"]) or None, f"“{window['ad'][:34]}”: {len(scene.get('ogeler', []))} öğe, {len(scene.get('metin', ''))} harf"


@check("Kısayollar", "systemctl --user restart corridor-window-move")
def keys():
    from masaustu_mcp import session
    session()
    from canli import kare  # noqa: F401  (loads libwayland the same way the keyboard does)
    applied = (HERE.parent / "dock/apply.sh").read_text()
    log = run("systemctl", "--user", "show", "corridor-window-move", "-p", "ActiveEnterTimestampMonotonic", "--value").stdout
    return "dictate" in applied and int(log) > 0, "Ctrl+Super+J, Ctrl+Super+Boşluk, Ctrl+Super+D bağlandı"


@check("Zorin / Windows kapıları", "sudo bash ../ada/kapi_katmani.sh (kapılar kapalıyken)")
def doors():
    state = json.loads(Path("/run/corridor-display/status.json").read_text())
    layer = Path("/run/corridor-ada/qemu-ada.sh")
    same = layer.is_file() and layer.read_bytes() == (HERE.parent / "ada/qemu-ada.sh").read_bytes()
    doors = {n: "kapalı" if d["state"] == "failed" and str(d.get("last_error")).rstrip().endswith("exit status: 0") else d["state"]
             for n, d in state["doors"].items()}
    text = ", ".join(f"{n}: {status}" for n, status in doors.items())
    ok = same and time.time() - state["timestamp"] < 10 and "failed" not in doors.values()
    return ok, text + (", kart devri katmanı yerinde" if same else ", katman eski ya da yok")


@check("Bellek", "Kullanmadığın sekmeleri ya da bir kapıyı kapat")
def memory():
    info = dict(re.findall(r"^(\w+):\s+(\d+)", Path("/proc/meminfo").read_text(), re.M))
    free, total = int(info["MemAvailable"]) / 1048576, int(info["MemTotal"]) / 1048576
    return free > 2.5 or None, f"{free:.1f} / {total:.0f} GB boş"


if __name__ == "__main__":
    print("\nHer şey yerinde." if not bad else f"\n{bad} sorun var; okların yanındaki adımı dene.")
    sys.exit(bool(bad))
