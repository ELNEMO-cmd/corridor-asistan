"""The brain edits the queue. The service delivers it, even with no brain running."""
import fcntl
import html
import json
import os
import re
import subprocess
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import istemci
from ortak import day_month, store

BOOK = "hatirlatmalar.json"
LIMIT = 200


@contextmanager
def queue(folder):
    # store replaces the book's inode. Lock a separate, stable file across both processes.
    with (folder / ".hatirlatma-fis").open("a+b", buffering=0) as receipt:
        fcntl.flock(receipt, fcntl.LOCK_EX)
        path = folder / BOOK
        try:
            book = json.loads(path.read_text())
        except FileNotFoundError:
            book = {"son": 0, "liste": []}
        if not isinstance(book, dict) or type(book.get("son")) is not int or not isinstance(book.get("liste"), list):
            raise ValueError("Hatırlatma listesi bozuk.")
        yield book, receipt


def label(item, now):
    when = datetime.fromtimestamp(item["zaman"])
    days = (when.date() - datetime.fromtimestamp(now).date()).days
    day = {0: "bugün", 1: "yarın"}.get(days, f"{day_month(when)} {when.year}")
    return f"{item['id']}. {day} {when:%H:%M} · {item['metin']}"


def due(args, now):
    if ("zaman" in args) == ("dakika" in args):
        raise ValueError("Zaman ya da dakika ver, ikisini birden verme.")
    if "dakika" in args:
        minutes = args["dakika"]
        if type(minutes) is not int or minutes <= 0:
            raise ValueError("Dakika pozitif tam sayı olmalı.")
        stamp = now + minutes * 60
        datetime.fromtimestamp(stamp)
        return stamp
    value = args["zaman"]
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}", value):
        raise ValueError("Yerel zamanı YYYY-MM-DDTHH:MM biçiminde ver.")
    try:
        when = datetime.fromisoformat(value)
        stamp = when.timestamp()
        if datetime.fromtimestamp(stamp) != when:
            raise ValueError
    except (ValueError, OverflowError, OSError):
        raise ValueError("Bu tarih veya saat geçerli değil.") from None
    if stamp <= now:
        raise ValueError(f"{day_month(when)} {when:%H:%M} geçti. Gelecek bir saat söyle.")
    return stamp


def use(args, folder=Path(".")):
    op = args.get("eylem")
    with queue(folder) as (book, _):
        rows, now = book["liste"], time.time()
        if op == "liste":
            return "\n".join(label(r, now) for r in rows) or "Kayıtlı hatırlatma yok."
        if op == "sil":
            item = next((r for r in rows if type(args.get("id")) is int and r["id"] == args["id"]), None)
            if not item:
                return "HATA: Listede böyle bir hatırlatma yok. Silmek için numarasını ver."
            rows.remove(item)
            reply = "Sildim"
        elif op == "ekle":
            text = args.get("metin")
            if not isinstance(text, str) or not 1 <= len(text.strip()) <= 500 or "\0" in text:
                return "HATA: Hatırlatma metni 1-500 karakter olmalı."
            if len(rows) >= LIMIT:
                return f"HATA: {LIMIT} hatırlatma var. Önce birini sil."
            try:
                stamp = due(args, now)
            except ValueError as error:
                return f"HATA: {error}"
            except (OSError, OverflowError):
                return "HATA: Bu kadar ileri bir tarih veremem."
            book["son"] += 1
            item = dict(id=book["son"], zaman=stamp, metin=" ".join(text.split()))
            rows.append(item)
            rows.sort(key=lambda r: r["zaman"])
            reply = "Hatırlatacağım"
        else:
            return "HATA: ekle, liste ya da sil seç."
        store(folder / BOOK, json.dumps(book, ensure_ascii=False))
        return f"{reply} · {label(item, now)}"


def fire(folder):
    """Deliver one due reminder. Recheck the wall clock on each pass, also after suspend."""
    if not (folder / BOOK).exists():
        return False
    with queue(folder) as (book, receipt):
        rows, now = book["liste"], time.time()
        if not rows or rows[0]["zaman"] > now:
            return False
        item = rows.pop(0)
        text = item["metin"]
        if now - item["zaman"] > 5:
            text += f" (gecikti, saat {datetime.fromtimestamp(item['zaman']):%H:%M} içindi)"
        # notify-send itself holds the lock on stdout and prints its id there even if the parent dies.
        # Without an acknowledgement prefer at-least-once: a lost appointment is worse than a retry.
        key = str(item["id"]).encode()
        receipt.seek(0)
        if not re.fullmatch(key + rb" [1-9][0-9]*\s*", receipt.read()):
            receipt.truncate(0)
            receipt.write(key + b" ")
            env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
            subprocess.run(["/usr/bin/notify-send", "-p", "-a", "Asistan", "-u", "critical", "-t", "0",
                            "-h", f"string:x-dunst-stack-tag:hatirlat-{item['id']}", "--", "Hatırlatma", html.escape(text, quote=False)],
                           stdout=receipt, stderr=subprocess.DEVNULL, env=env, timeout=5, check=True, start_new_session=True)
            os.fsync(receipt.fileno())
        store(folder / BOOK, json.dumps(book, ensure_ascii=False))
    if datetime.fromtimestamp(time.time()).hour >= 7:
        istemci.say("Hatırlatma: " + text)
    return True
