"""The diary: what was heard, asked, done, approved and answered, one file for each day, on this computer only.

~/.local/state/corridor/asistan-gunluk/2026-12-25.jsonl, readable by the user alone; commands of the assistant itself cannot see that folder.
Nothing is written until a service calls on(): tests leave no trace. Files go after 30 days.

    python3 gunluk.py [2026-12-25] [--hepsi]     a readable day: each request with its steps, then what went wrong
"""
import json
import os
import re
import sys
import threading
import time
from contextlib import suppress
from pathlib import Path

DAYS, LINE = 30, 1500
who, lock = "", threading.Lock()
# Looks like a key, a password or a card: kept as the fact that there was one.
FIELD = re.compile(r"(?:parola|[şs]ifre|password|passwd|(?:access[-_ ]?|refresh[-_ ]?)?token|api[-_ ]?key|"
                   r"(?:api[-_ ]?)?anahtar|secret|pin)(?:['’]?(?:[ıiuü]?[mn](?:[ıiuü]z)?|s?[ıiuü]))?", re.I)
SECRET = re.compile(r"(?i)\b(?:sk|pk|ghp|gho|xox[abp]|AKIA|eyJ)[-_A-Za-z0-9.]{12,}|"
                    rf"""\b{FIELD.pattern}\b["']?\s*(?:[:=]|is|şu)\s*(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\S+)|"""
                    r"\bBearer\s+\S+|"
                    r"-----BEGIN[^-]+KEY-----.*|\b(?:\d[ -]?){13,19}\b|\bTR\d{2}(?: ?\d{4}){5} ?\d{2}\b")


def folder():
    return Path(os.environ.get("ASISTAN_GUNLUK") or Path.home() / ".local/state/corridor/asistan-gunluk")


def on(name):
    """From here on this process keeps the diary, under this name."""
    global who
    who = name
    with suppress(OSError):
        folder().mkdir(mode=0o700, parents=True, exist_ok=True)
        old = time.time() - DAYS * 86400
        for path in folder().glob("*.jsonl"):
            if path.stat().st_mtime < old:
                path.unlink()


def clean(value, room=LINE):
    if isinstance(value, str):
        value = SECRET.sub("[gizli]", value)
        return value if room is None or len(value) <= room else value[:room] + f"… (+{len(value) - room})"
    if isinstance(value, dict):
        return {str(k): "[gizli]" if FIELD.fullmatch(str(k)) else clean(v, room) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v, room) for v in (value if room is None else value[:60])]
    return value if isinstance(value, (int, float, bool, type(None))) else str(value)[:200]


def write(kind, **fields):
    """Never raises and never waits: a full disk must not stop the assistant."""
    if not who:
        return
    with suppress(OSError, ValueError, TypeError):
        stamp = time.time()
        row = json.dumps({"an": time.strftime("%H:%M:%S", time.localtime(stamp)) + f".{int(stamp * 1000) % 1000:03d}", "kim": who, "tur": kind, **clean(fields)}, ensure_ascii=False)
        with lock:
            fd = os.open(folder() / time.strftime("%Y-%m-%d.jsonl", time.localtime(stamp)), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(fd, row.encode() + b"\n")          # one write: two services share the file
            finally:
                os.close(fd)


def rows(day):
    with open(folder() / f"{day}.jsonl", encoding="utf-8") as f:
        for line in f:
            with suppress(ValueError):
                yield json.loads(line)


def show(day, everything=False):
    short = lambda t, n=150: " ".join(str(t or "").split())[:n]
    asked = failed = 0
    slow, bad, calls, idle, called = [], [], [], [], None
    for r in rows(day):
        kind, at = r["tur"], r["an"][:8]
        if kind == "istek":
            asked += 1
            print(f"\n{at}  {'🎤' if r.get('sesli') else '⌨'} {short(r.get('metin'), 220)}")
        elif kind == "arac":
            print(f"          {'✓' if r.get('tamam') else '✕'} {r.get('ad')} {short(json.dumps(r.get('girdi'), ensure_ascii=False), 120)}  ({r.get('sn')} sn)" + ("" if r.get("tamam") else f"\n              → {short(r.get('sonuc'))}"))
        elif kind == "onay":
            print(f"          ? {short(r.get('soru'))} → {'evet' if r.get('evet') else 'hayır'}{' (sesle)' if r.get('sesli') else ''}")
        elif kind == "cevap":
            print(f"          = {short(r.get('metin'), 220)}  [{r.get('sn')} sn]")
            if r.get("hata"):
                failed += 1
                bad.append(f"{at} {short(r['hata'], 120)}")
            if (r.get("sn") or 0) > 20:
                slow.append(f"{at} {r['sn']} sn")
        elif kind == "uyandi":
            called = (at, r.get("puan"))
        elif kind == "duydu":
            called = None
        elif kind == "kapandi" and called:
            idle.append(f"{called[0]} (puan {called[1]})")
            called = None
        elif kind == "model":
            calls.append(r.get("sn") or 0)
        if everything and kind not in ("istek", "arac", "onay", "cevap"):
            print(f"  {at} · {r['kim']} · {kind} " + short(json.dumps({k: v for k, v in r.items() if k not in ('an', 'kim', 'tur')}, ensure_ascii=False), 200))
    print(f"\n— {day}: {asked} istek, {failed} hata, {len(slow)} yavaş (20 sn üstü), {len(idle)} boşa uyanma" + (f", model ortanca {sorted(calls)[len(calls) // 2]} sn ({len(calls)} çağrı)" if calls else ""))
    for title, items in (("Hatalar", bad), ("Yavaşlar", slow), ("Adını duyup kimse konuşmadan kapananlar", idle)):
        if items:
            print(f"{title}:\n  " + "\n  ".join(items[:30]))


if __name__ == "__main__":
    words = [a for a in sys.argv[1:] if not a.startswith("-")]
    try:
        show(words[0] if words else time.strftime("%Y-%m-%d"), "--hepsi" in sys.argv)
    except FileNotFoundError:
        sys.exit("O gün için kayıt yok. Olan günler: " + ", ".join(sorted(p.stem for p in folder().glob("*.jsonl"))))
