"""Yerel beyin ve masaüstü araçlarının ortak işlemleri."""
import os
from pathlib import Path
import re
import select
import tempfile
import time
from urllib.parse import urlsplit


MONTHS = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()


def day_month(date):
    return f"{date.day} {MONTHS[date.month - 1]}"


class Hata(Exception):
    """Modele gösterilebilen hata."""


def now():
    """Elapsed seconds including suspend, independent of wall clock corrections."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) if hasattr(time, "CLOCK_BOOTTIME") else time.monotonic()


def keyboard_timeout(args):
    # Linux needs 4 ms per key plus keymap changes. Keep the budget for slower Windows helpers and UTF-16 pairs.
    text = args.get("metin")
    units = len(text[:16000].encode("utf-16-le", "surrogatepass")) // 2 if isinstance(text, str) else 0
    return max(45, 30 + (units * 16 + 999) // 1000)


def write_line(stream, data, end):
    """A child can be alive without reading even one byte from its pipe."""
    fd = stream.fileno()
    os.set_blocking(fd, False)
    pending = memoryview(data)
    while pending:
        left = end - now()
        if left <= 0:
            raise TimeoutError("Süreç veri almıyor.")
        if select.select([], [fd], [], min(.25, left))[1]:
            try:
                pending = pending[os.write(fd, pending):]
            except BlockingIOError:
                continue


def web_address(text):
    """A checked http(s) address, or an error the model can act on."""
    text = text.strip()
    if re.match(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(?:[/?#]|$)", text, re.I):
        text = "http://" + text
    elif not re.match(r"[a-z][\w+.-]*:", text, re.I) or re.match(r"[\w.-]+\.[\w-]+:\d+", text):
        text = "https://" + text
    try:
        parts = urlsplit(text)
        if (parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None
                or parts.port == 0 or parts.netloc.endswith(":") or "%" in parts.hostname or re.search(r"[\s\\\x00-\x1f]", text)):
            raise ValueError
    except ValueError:
        raise Hata("Geçerli bir https:// ya da http:// adresi ver.") from None
    return text


def store(path, text):
    """Whole or not at all: a crash or a full disk leaves the old file as it was."""
    path = Path(path)
    mode = path.stat().st_mode & 0o777 if path.is_file() else 0o600
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        new = Path(f.name)
        try:
            f.write(text)
            f.flush()
            os.fchmod(f.fileno(), mode)
            os.fsync(f.fileno())
            f.close()
            new.replace(path)
        finally:
            new.unlink(missing_ok=True)
