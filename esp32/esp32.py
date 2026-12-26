"""ESP32-S3 USB aracısı ve eşzamanlı kullanılabilen yerel istemci."""
import asyncio
import fcntl
import json
import os
from pathlib import Path
import select
import socket
import struct
import subprocess
import sys
import termios
import time
import zlib

IMZA = b"\xa5\x5a"
SINIR = 1024 * 1024
SATIR = 239
BOYUTLAR = ("qvga", "vga", "svga", "xga")


class Hata(RuntimeError):
    pass


def an():
    return time.clock_gettime(time.CLOCK_BOOTTIME) if hasattr(time, "CLOCK_BOOTTIME") else time.monotonic()


def cerceve(tur, veri):
    return IMZA + tur + struct.pack("<I", len(veri)) + veri + struct.pack("<I", zlib.crc32(veri))


class Ayristirici:
    def __init__(self):
        self.tampon = bytearray()

    def besle(self, veri):
        b = self.tampon
        b.extend(veri)
        sonuc = []
        i, eksik = 0, None
        while (i := b.find(IMZA, i)) != -1:
            if len(b) - i < 7:
                if eksik is None:
                    eksik = i
                break
            tur = bytes(b[i+2:i+3])
            n = struct.unpack_from("<I", b, i+3)[0]
            son = i + 7 + n
            if tur in (b"J", b"D", b"L") and n <= SINIR:
                if son + 4 > len(b):
                    # Bozuk bir uzunluk, arkadan gelen sağlam çerçeveyi yutmasın.
                    if eksik is None:
                        eksik = i
                elif zlib.crc32(memoryview(b)[i+7:son]) == struct.unpack_from("<I", b, son)[0]:
                    sonuc.append((tur, bytes(b[i+7:son])))
                    i, eksik = son + 4, None
                    continue
            i += 2
        if eksik is None:
            eksik = len(b) - int(b.endswith(IMZA[:1]))
        del b[:eksik]
        return sonuc


def port_bul():
    for tty in sorted(Path("/sys/class/tty").glob("ttyACM*")):
        usb = tty / "device/.."
        try:
            if tuple((usb / k).read_text().strip().lower() for k in ("idVendor", "idProduct")) == ("303a", "1001"):
                return "/dev/" + tty.name
        except OSError:
            continue


def port_ac(port):
    if not os.access(port, os.R_OK | os.W_OK):
        komut = ["sudo", "-n", "setfacl", "-m", f"u:{os.getuid()}:rw", port]
        try:
            subprocess.run(komut, check=True, timeout=4, capture_output=True)
            if not os.access(port, os.R_OK | os.W_OK):
                raise PermissionError(port)
        except (OSError, subprocess.SubprocessError) as e:
            raise Hata(f"Port izni alınamadı. {' '.join(komut)} ({e})") from e
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        a = termios.tcgetattr(fd)
        # HUPCL, CRTSCTS kapalı. DTR/RTS değiştiren ioctl gönderme.
        a[:6] = [0, 0, termios.CLOCAL | termios.CREAD | termios.CS8,
                 0, termios.B115200, termios.B115200]
        a[6][termios.VMIN], a[6][termios.VTIME] = 1, 0
        termios.tcsetattr(fd, termios.TCSANOW, a)
        termios.tcflush(fd, termios.TCIFLUSH)
        return fd
    except BaseException:
        os.close(fd)
        raise


def soket_yolu():
    dizin = os.getenv("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return os.path.join(dizin, "corridor-esp32.sock")


def hata(metin):
    return cerceve(b"D", json.dumps({"ok": False, "hata": str(metin)}).encode())


class Araci:
    """Seri hattı tek olay döngüsü okur. Aynı anda tek yanıt beklenir."""
    def __init__(self):
        self.kilit = asyncio.Lock()
        self.fd = self.bekleyen = None
        self.aboneler = {}
        self.fps = 0
        self.sorun = "ESP32 bağlı değil"

    def ac(self):
        if self.fd is None and (port := port_bul()):
            self.fd = port_ac(port)
            self.parser, self.istek, self.fps = Ayristirici(), None, -1
            self.son_olay = None
            self.sorun = "ESP32 bağlı değil"
            try:
                asyncio.get_running_loop().add_reader(self.fd, self.oku)
            except (OSError, ValueError):
                fd, self.fd = self.fd, None
                os.close(fd)
                raise

    def kapat(self):
        if self.fd is not None:
            asyncio.get_running_loop().remove_reader(self.fd)
            os.close(self.fd)
            self.fd = None
            self.fps = 0
        if self.bekleyen and not self.bekleyen.done():
            self.bekleyen.set_exception(Hata("USB bağlantısı kesildi"))

    def oku(self):
        try:
            veri = os.read(self.fd, 65536)
            if not veri:
                self.kapat()
                return
        except BlockingIOError:
            return
        except OSError:
            self.kapat()
            return
        for tur, govde in self.parser.besle(veri):
            if tur == b"L":
                continue
            if tur == b"D":
                try:
                    d = json.loads(govde)
                except (ValueError, RecursionError):
                    continue
                if not isinstance(d, dict):
                    continue
                if "olay" in d:
                    self.son_olay = d
                    continue
                if d.get("komut") != self.istek:
                    continue
                if self.istek == "DURUM" and self.son_olay:
                    govde = json.dumps(dict(d, son_olay=self.son_olay)).encode()
            elif self.istek != "KARE":
                self.yayinla(govde)
                continue
            if self.bekleyen and not self.bekleyen.done():
                self.bekleyen.set_result((tur, govde))

    def yayinla(self, jpeg):
        simdi = self.son_kare = an()
        paket = cerceve(b"J", jpeg)
        for w, (fps, sira) in self.aboneler.items():
            if simdi >= sira and not w.is_closing() and not w.transport.get_write_buffer_size():
                w.write(paket)
                self.aboneler[w] = fps, simdi + 0.95 / fps

    async def sor(self, satir):
        if self.fd is None:
            raise Hata(self.sorun)
        self.istek = satir.split()[0]
        self.bekleyen = asyncio.get_running_loop().create_future()
        try:
            veri = (satir + "\n").encode("ascii")
            if os.write(self.fd, veri) != len(veri):
                raise Hata("Eksik seri yazma")
            return await asyncio.wait_for(self.bekleyen, 10)
        except (OSError, Hata, asyncio.TimeoutError) as e:
            self.bekleyen.cancel()
            self.kapat()  # Gecikmiş yanıtı başka bir komutla eşleştirme.
            raise Hata(f"USB yanıtı alınamadı ({satir.split()[0]})") from e
        finally:
            self.bekleyen = self.istek = None

    async def akis_ayarla(self, fps):
        if fps == self.fps and (not fps or an() - self.son_kare < 5):
            return
        _, veri = await self.sor(f"AKIS {fps}" + (" qvga" if fps else ""))
        d = json.loads(veri)
        if not isinstance(d, dict):
            raise Hata("Bozuk akış yanıtı")
        if not d.get("ok"):
            raise Hata(d.get("hata", "Akış açılamadı"))
        self.fps = fps
        self.son_kare = an()

    async def baglan(self):
        async with self.kilit:
            self.ac()
            if self.fd is not None:
                await self.akis_ayarla(max((f for f, _ in self.aboneler.values()), default=0))

    async def izle(self):
        while True:
            try:
                await self.baglan()
            except (OSError, Hata, termios.error, ValueError, RecursionError) as e:
                if str(e) != self.sorun:
                    self.sorun = str(e)
                    print(self.sorun, file=sys.stderr)
            await asyncio.sleep(0.3)

    async def istemci(self, r, w):
        try:
            veri = await asyncio.wait_for(r.readline(), 3)
            if not veri.endswith(b"\n"):
                return
            satir = veri.decode("ascii").strip()
            if not satir or len(satir) > SATIR or not satir.isprintable():
                raise Hata("Geçersiz satır")
            op, *args = satir.split()
            async with self.kilit:
                if w.is_closing() or r.at_eof():
                    return
                if op == "AKIS":
                    if len(args) != 1 or not 1 <= int(args[0]) <= 15:
                        raise Hata("Geçersiz fps")
                    self.aboneler[w] = int(args[0]), 0
                    await self.akis_ayarla(max(f for f, _ in self.aboneler.values()))
                elif op in ("KARE", "DURUM", "MOTOR", "ISIK", "HAREKET", "YENIDEN"):
                    # AKIS 0 onayı öncesindeki J'ler gözcüye, sonraki J yalnız isteyene.
                    eski = self.fps
                    if op == "KARE" and eski > 0:
                        await self.akis_ayarla(0)
                    w.write(cerceve(*await self.sor(satir)))
                    if op == "KARE" and eski > 0:
                        await self.akis_ayarla(eski)
                else:
                    raise Hata("Bilinmeyen komut")
            if op == "AKIS":
                await r.read(1)
            else:
                await asyncio.wait_for(w.drain(), 5)
        except (Hata, ValueError, OSError, asyncio.TimeoutError) as e:
            if not w.is_closing():
                w.write(hata(e))
        finally:
            self.aboneler.pop(w, None)
            w.close()


async def servis():
    yol = soket_yolu()
    with open(yol + ".lock", "a") as kilit:
        try:
            fcntl.flock(kilit, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Hata("ESP32 servisi zaten çalışıyor") from None
        araci = Araci()
        try:
            # Aygıt açılırken de çıkabilir. İlk açılışı da yeniden deneyen izle() yapsın.
            sunucu = await asyncio.start_unix_server(araci.istemci, yol, limit=SATIR+2, start_serving=False)
            async with sunucu:
                os.chmod(yol, 0o600)
                await sunucu.start_serving()
                await araci.izle()
        finally:
            araci.kapat()
            if Path(yol).is_socket():
                Path(yol).unlink(missing_ok=True)


def _baglanti():
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(15)
    try:
        s.connect(soket_yolu())
        return s
    except OSError:
        s.close()
        raise


def _iste(satir, geri_cagirim=None):
    if not satir.isascii() or not satir.isprintable() or len(satir) > SATIR:
        raise ValueError("Geçersiz komut")
    parser = Ayristirici()
    with _baglanti() as s:
        s.sendall((satir + "\n").encode("ascii"))
        son = an() + 15
        while True:
            kalan = son - an() if geri_cagirim is None else None
            if kalan is not None and kalan <= 0 or not select.select([s], [], [], kalan)[0]:
                raise Hata("Servis zaman aşımı")
            veri = s.recv(65536)
            if not veri:
                raise Hata("Servis bağlantısı kesildi")
            for tur, veri in parser.besle(veri):
                if tur == b"D":
                    d = json.loads(veri)
                    if not d.get("ok"):
                        raise Hata(d.get("hata", "Kart hatası"))
                    return d
                if tur == b"J":
                    if geri_cagirim is None:
                        return veri
                    if geri_cagirim(veri) is False:
                        return


def kare(boyut="vga") -> bytes:
    if boyut not in BOYUTLAR:
        raise ValueError("Geçersiz boyut")
    return _iste(f"KARE {boyut}")


def durum() -> dict:
    return _iste("DURUM")


def motor(aci, hiz):
    if type(aci) is not int or type(hiz) is not int:
        raise ValueError("Açı ve hız tam sayı olmalı")
    return _iste(f"MOTOR aci {aci} {hiz}")


def motor_ayar(ayar):
    if not isinstance(ayar, dict):
        raise ValueError("Motor ayarı sözlük olmalı")
    return _iste("MOTOR AYAR " + json.dumps(ayar, separators=(",", ":"), allow_nan=False))


def motor_dur():
    return _iste("MOTOR dur")


def akis(fps, geri_cagirim):
    """Geri çağırım False döndürene kadar QVGA kareleri aktar."""
    if type(fps) is not int or not 1 <= fps <= 15 or not callable(geri_cagirim):
        raise ValueError("1–15 fps ve bir geri çağırım gerekli")
    _iste(f"AKIS {fps}", geri_cagirim)


def var_mi():
    try:
        return bool(durum()["kamera"])
    except (OSError, Hata, KeyError, ValueError):
        return False


if __name__ == "__main__":
    if sys.argv[1:] != ["servis"]:
        sys.exit("Kullanım: python3 esp32.py servis")
    try:
        asyncio.run(servis())
    except KeyboardInterrupt:
        pass
    except (OSError, Hata, termios.error) as e:
        sys.exit(str(e))
