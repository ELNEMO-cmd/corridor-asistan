"""Host side, needs root for the guest agent's socket: sudo python3 -I misafir.py < {"komut": ..} or {"ui": ..}. Runs as Zorin's user, never as its root.
{"windows": {..}} goes to windows_ic.ps1, which waits inside Windows as its user."""
import base64
import hashlib
import json
import random
import socket
import sys
import time
from pathlib import Path

SOCKET = "/run/corridor/zorin.qga"
SESSION = ["-u", "kullanici", "-H", "env", "XDG_RUNTIME_DIR=/run/user/1000", "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus",
           "WAYLAND_DISPLAY=wayland-0", "DISPLAY=:0", "XDG_CURRENT_DESKTOP=zorin:GNOME", "XDG_SESSION_TYPE=wayland", "LANG=en_US.UTF-8"]


def windows(order):
    """The agent has one line only and others use it too: come again as long as nothing was handed over."""
    for attempt in range(4):
        if windows_once(order, attempt == 3):
            return
        time.sleep(.5)


def windows_once(order, last):
    """False: could not reach the agent and nothing was begun. Orders and answers are small files; the agent reads and writes them without starting a program each time."""
    script = (Path(__file__).resolve().parent / "windows_ic.ps1").read_bytes()
    folder = "C:\\corridor-asistan\\" + hashlib.sha256(script).hexdigest()[:10]
    handed = False
    link = socket.socket(socket.AF_UNIX); link.settimeout(8)
    try:
        for attempt in range(12):                               # one client at a time; corridord looks in now and then
            try:
                link.connect("/run/corridor/windows.qga")
                break
            except (BlockingIOError, ConnectionRefusedError, TimeoutError):
                if attempt == 11:
                    raise
                time.sleep(.3)
        stream = link.makefile("rwb")

        def ask(what, **arguments):
            stream.write(json.dumps({"execute": what, "arguments": arguments}).encode() + b"\n"); stream.flush()
            return json.loads(stream.readline().lstrip(b"\xff") or b'{"error":{"desc":"kapandi"}}')

        def write(name, data):
            handle = ask("guest-file-open", path=f"{folder}\\{name}", mode="wb").get("return")
            if handle is None:
                return False
            for i in range(0, len(data), 32768):
                ask("guest-file-write", handle=handle, **{"buf-b64": base64.b64encode(data[i:i+32768]).decode()})
            ask("guest-file-close", handle=handle)
            return True

        def read(name):
            handle = ask("guest-file-open", path=f"{folder}\\{name}", mode="rb").get("return")
            if handle is None:
                return None
            data, end = b"", False
            while not end:
                part = ask("guest-file-read", handle=handle, count=65536)["return"]
                data, end = data + base64.b64decode(part["buf-b64"]), part["eof"]
            ask("guest-file-close", handle=handle)
            return data

        def powershell(code, seconds=25):
            pid = ask("guest-exec", path="powershell.exe", arg=["-NoProfile", "-NonInteractive", "-EncodedCommand", base64.b64encode(code.encode("utf-16le")).decode()])["return"]["pid"]
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                status = ask("guest-exec-status", pid=pid)["return"]
                if status.get("exited"):
                    return status.get("exitcode") == 0
                time.sleep(.1)
            return False

        def start():
            users = ask("guest-get-users").get("return") or []
            if not users:
                print("HATA: Windows'ta oturum açılmamış. Girişi kullanıcı yapar.")
                return False
            name = users[0]["user"].replace("'", "''")
            powershell(f"New-Item -ItemType Directory -Force '{folder}' | Out-Null; Remove-Item '{folder}\\hazir','{folder}\\istek-*' -Force -ErrorAction SilentlyContinue")
            write("ic.ps1", script)
            write("baslat.vbs", f'CreateObject("WScript.Shell").Run "powershell.exe -NoProfile -NonInteractive -MTA -ExecutionPolicy Bypass -WindowStyle Hidden -File {folder}\\ic.ps1", 0, True'.encode())
            powershell(f"Stop-ScheduledTask CorridorAsistan -ErrorAction SilentlyContinue; Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | ? CommandLine -like '*corridor-asistan*ic.ps1*' | % {{ Stop-Process -Id $_.ProcessId -Force }};"
                       f"$a = New-ScheduledTaskAction -Execute wscript.exe -Argument '//B {folder}\\baslat.vbs';"
                       f"$p = New-ScheduledTaskPrincipal -UserId '{name}' -LogonType Interactive -RunLevel Limited;"
                       "$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit 0 -MultipleInstances Parallel;"
                       "Register-ScheduledTask CorridorAsistan -Action $a -Principal $p -Settings $s -Force | Out-Null; Start-ScheduledTask CorridorAsistan")
            for i in range(180):
                if i == 50:                                 # the end of the old helper can swallow the first start
                    powershell("Start-ScheduledTask CorridorAsistan")
                if read("hazir") is not None:
                    return True
                time.sleep(.15)
            print("HATA: Windows içindeki yardımcı başlamadı.")
            return False
        token = random.randint(1, 1 << 30)
        reply = ask("guest-sync", id=token)
        while reply.get("return") != token and "error" not in reply:
            reply = json.loads(stream.readline())
        name, seconds = str(token), min(300, max(1, int(order.get("sure") or 60)))
        body = json.dumps({**order, "sure": seconds, "son": True}).encode()
        wait = seconds + 10 if order["eylem"] == "komut" else 60
        if order["eylem"] == "klavye":
            wait = min(540, max(wait, int(order.get("sure") or 60)))
        for attempt in (1, 2):
            if read("hazir") is None and not start():
                return True
            handed = True
            write(f"istek-{name}.json", body)
            end, taken = time.monotonic() + 4, False
            while True:
                if time.monotonic() >= end:
                    if taken:
                        break
                    # Only one rename can win, here or in windows_ic.ps1. Retry only if ours won.
                    path = f"{folder}\\istek-{name}.json"
                    if powershell(f"try {{ [IO.File]::Move('{path}', '{path}.iptal') }} catch {{ exit 1 }}; "
                                  f"Remove-Item '{path}.iptal','{folder}\\hazir' -Force -ErrorAction SilentlyContinue; exit 0"):
                        break
                    taken = True
                    end = time.monotonic() + wait
                answer = read(f"cevap-{name}.txt")
                if answer is not None:
                    ask("guest-exec", path="cmd.exe", arg=["/c", "del", f"{folder}\\cevap-{name}.txt"])
                    print(answer.decode("utf-8-sig", "replace").strip()[:60000])
                    return True
                if not taken and read(f"istek-{name}.json") is None:
                    end, taken = time.monotonic() + wait, True
                time.sleep(.08)
            if taken:                                       # it was begun: never do it a second time
                powershell("Stop-ScheduledTask CorridorAsistan -ErrorAction SilentlyContinue; Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | ? CommandLine -like '*corridor-asistan*ic.ps1*' | % { Stop-Process -Id $_.ProcessId -Force }; "
                           f"Remove-Item '{folder}\\hazir' -Force -ErrorAction SilentlyContinue")
                print("HATA: Windows içindeki işlem cevap vermedi; yapılıp yapılmadığı belli değil. ekran ya da oku ile bak.")
                return True
        print("HATA: Windows içindeki yardımcı cevap vermedi.")
    except (OSError, KeyError, ValueError):
        if not handed and not last:
            return False
        if handed:
            print("HATA: Windows'la bağlantı işin ortasında koptu; yapılıp yapılmadığı belli değil. ekran ya da oku ile bak.")
            return True
        print("HATA: Windows'a ulaşılamıyor; açık mı diye kapi durum ile bak. Yeni açıldıysa biraz bekle.")
    finally:
        link.close()
    return True


def main():
    order = json.load(sys.stdin)
    if "windows" in order:
        return windows(order["windows"])
    seconds = min(300, max(1, int(order.get("sure") or 60)))
    if "sunucu" in order:                                   # ev-sunucu is reached from inside Zorin, whose user has the key
        argv, data = ["timeout", "-k", "2", str(seconds), "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "kullanici@ev-sunucu", "bash", "-s"], order["sunucu"].encode()
    elif "komut" in order:
        argv, data = ["timeout", "-k", "2", str(seconds), "bash", "-lc", order["komut"]], b""
    else:
        argv, data = ["timeout", "30", "python3", "-I", "-", json.dumps(order["ui"])], (Path(__file__).resolve().parent / "zorin_ic.py").read_bytes()
    link = socket.socket(socket.AF_UNIX); link.settimeout(8)
    try:
        link.connect(SOCKET)
        stream = link.makefile("rwb")

        def ask(what, **arguments):
            stream.write(json.dumps({"execute": what, "arguments": arguments}).encode() + b"\n"); stream.flush()
            while True:
                reply = json.loads(stream.readline().lstrip(b"\xff") or b'{"error":{"desc":"kapandi"}}')
                if "return" in reply or "error" in reply:
                    return reply
        token, reply = random.randint(1, 1 << 30), ask("guest-ping")
        reply = ask("guest-sync", id=token)
        while reply.get("return") != token and "error" not in reply:
            reply = json.loads(stream.readline())
        started = ask("guest-exec", path="/usr/bin/sudo", arg=SESSION + argv, **{"capture-output": True}, **({"input-data": base64.b64encode(data).decode()} if data else {}))
        pid, end = started["return"]["pid"], time.monotonic() + seconds + 35
        while time.monotonic() < end:
            state = ask("guest-exec-status", pid=pid)["return"]
            if state.get("exited"):
                text = "".join(base64.b64decode(state.get(k, "")).decode(errors="replace") for k in ("out-data", "err-data"))
                if "exitcode" not in state:
                    print(f"HATA: Zorin işlemi kesildi (sinyal {state.get('signal', '?')}). Sonucu kontrol et.")
                    return
                code = state["exitcode"]
                if order.get("ham") and not code and not state.get("out-truncated"):       # a piece of a file, as it is
                    print(base64.b64decode(state.get("out-data", "")).decode("ascii"))
                    return
                if state.get("out-truncated") or state.get("err-truncated") or len(text) > 59000:
                    text = text[:59000] + "\n(çıktı kısaltıldı)"
                text = text.strip() or "(çıktı yok)"
                print(text.strip()[:60000] + ("" if not code else f"\nHATA: {seconds} saniyede bitmedi." if code == 124 else f"\nHATA: çıkış kodu {code}"))
                return
            time.sleep(.1)
        print("HATA: Zorin cevap vermedi.")
    except (OSError, KeyError, ValueError):
        print("HATA: Zorin'e ulaşılamıyor; açık mı diye kapi durum ile bak.")


main()
