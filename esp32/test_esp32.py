"""Gerçek port aranmadan çalışır. USB yerine bir PTY çifti kullanılır."""
import asyncio
import fcntl
import json
import os
from pathlib import Path
import pty
import stat
import struct
import tempfile
import termios
import unittest
from unittest.mock import Mock, patch

if __package__:
    from . import esp32 as e
else:
    import esp32 as e


class Protokol(unittest.TestCase):
    def test_bolunme(self):
        ref = bytes.fromhex("a5 5a 4c 09 00 00 00") + b"123456789" + bytes.fromhex("26 39 f4 cb")
        self.assertEqual(e.cerceve(b"L", b"123456789"), ref)
        for i in range(len(ref)+1):
            p = e.Ayristirici()
            self.assertEqual(p.besle(ref[:i]) + p.besle(ref[i:]), [(b"L", b"123456789")])

    def test_bozukluklar(self):
        jpeg = b"\xff\xd8a\xa5\x5aJ\x10\x00\x00\x00\xff\xd9"
        j = e.cerceve(b"J", jpeg)
        d = e.cerceve(b"D", b"{}")
        veri = (b"ROM boot\r\n\xa5" + j[:-1] + bytes([j[-1] ^ 1]) +
                e.cerceve(b"X", b"?") + e.IMZA + b"J" + struct.pack("<I", 999999) +
                e.IMZA + b"J\xff\xff\xff\xff" + d + b"metin" + j[:9] + b"kopuk" + j)
        for adim in (1, 4, 17, len(veri)):
            p = e.Ayristirici()
            self.assertEqual([x for i in range(0, len(veri), adim)
                              for x in p.besle(veri[i:i+adim])], [(b"D", b"{}"), (b"J", jpeg)])
            self.assertLessEqual(len(p.tampon), 1)

    def test_istemci(self):
        with patch.object(e, "_baglanti") as baglan, patch.object(e.select, "select", return_value=([1], [], [])):
            s = baglan.return_value.__enter__.return_value
            s.recv.return_value = e.cerceve(b"D", b'{"ok":true,"kamera":true}')
            self.assertTrue(e.var_mi())
            e.motor_ayar({"tur": "servo", "pin": 14})
            s.sendall.assert_called_with(b'MOTOR AYAR {"tur":"servo","pin":14}\n')
            e.motor(80, 30)
            s.sendall.assert_called_with(b"MOTOR aci 80 30\n")
            e.motor_dur()
            s.sendall.assert_called_with(b"MOTOR dur\n")
            s.recv.return_value = e.cerceve(b"J", b"jpeg")
            self.assertEqual(e.kare(), b"jpeg")
            s.sendall.assert_called_with(b"KARE vga\n")
            gelen = []
            e.akis(5, lambda j: gelen.append(j) or False)
            self.assertEqual(gelen, [b"jpeg"])
            s.recv.return_value = e.hata("sinir")
            with self.assertRaisesRegex(e.Hata, "sinir"):
                e.motor(999, 30)
            with self.assertRaises(ValueError):
                e.kare("vga\nYENIDEN")

    def test_acl(self):
        with patch.object(os, "access", return_value=False), patch.object(e.subprocess, "run",
                side_effect=FileNotFoundError) as run, self.assertRaisesRegex(e.Hata, "Port izni"):
            e.port_ac("sahte")
        self.assertEqual(run.call_args.args[0], ["sudo", "-n", "setfacl", "-m", f"u:{os.getuid()}:rw", "sahte"])

    def test_vid_pid(self):
        with tempfile.TemporaryDirectory(dir=".") as d:
            for n, pid in [(0, "1000"), (1, "1001")]:
                yol = Path(d) / f"ttyACM{n}"
                (yol / "device").mkdir(parents=True)
                (yol / "idVendor").write_text("303A\n")
                (yol / "idProduct").write_text(pid)
            with patch.object(e, "Path", return_value=Path(d)):
                self.assertEqual(e.port_bul(), "/dev/ttyACM1")


class SahteKart:
    def __init__(self):
        self.master, self.slave = pty.openpty()
        self.port = os.ttyname(self.slave)
        self.satirlar = []
        self.akis = 0

    def kapat(self):
        if self.master is not None:
            os.close(self.master)
            os.close(self.slave)
            self.master = None

    def gonder(self, veri):
        for i in range(0, len(veri), 1024):
            os.write(self.master, veri[i:i+1024])

    async def calis(self):
        os.set_blocking(self.master, False)
        tampon = b""
        sira = 0
        while True:
            try:
                tampon += os.read(self.master, 4096)
            except BlockingIOError:
                pass
            while b"\n" in tampon:
                satir, tampon = tampon.split(b"\n", 1)
                self.satirlar.append(satir.decode())
                op, *args = satir.decode().split()
                self.gonder(b"boot\r\n" + e.cerceve(b"L", b"log") +
                            e.cerceve(b"D", b'{"olay":"hareket"}'))
                if op == "KARE":
                    jpeg = b"\xff\xd8" + args[0].encode() + b"x"*80000 + b"\xff\xd9"
                    paket = e.cerceve(b"J", jpeg)
                    for i in range(0, len(paket), 2048):
                        self.gonder(paket[i:i+2048])
                        await asyncio.sleep(.001)
                    continue
                if op == "AKIS":
                    if self.akis and args[0] == "0":
                        self.gonder(e.cerceve(b"J", b"son-akis"))
                    self.akis = int(args[0])
                d = {"komut": op, "ok": True, "kamera": True}
                if op == "MOTOR" and "999" in args:
                    d.update(ok=False, hata="sinir")
                self.gonder(e.cerceve(b"D", json.dumps(d).encode()))
            if self.akis and asyncio.get_running_loop().time() >= sira:
                self.gonder(e.cerceve(b"J", b"gozcu"))
                sira = asyncio.get_running_loop().time() + 1/self.akis
            await asyncio.sleep(.005)


async def bekle(kosul):
    for _ in range(200):
        if kosul():
            return
        await asyncio.sleep(.02)
    raise AssertionError("Beklenen olay gerçekleşmedi")


class Servis(unittest.IsolatedAsyncioTestCase):
    def kart_ekle(self):
        k = self.kart = SahteKart()
        self.addCleanup(k.kapat)
        self.kart_gorevi = asyncio.create_task(k.calis())
        self.addAsyncCleanup(self.durdur, self.kart_gorevi)

    async def durdur(self, gorev):
        gorev.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await gorev

    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(tmp.cleanup)
        for p in (patch.dict(os.environ, XDG_RUNTIME_DIR=tmp.name),
                  patch.object(e, "port_bul", side_effect=lambda: self.kart.port)):
            p.start()
            self.addCleanup(p.stop)
        self.kart_ekle()

    async def baslat(self):
        self.araci = e.Araci()
        await self.araci.baglan()
        async def kapat():
            self.araci.kapat()
        self.addAsyncCleanup(kapat)
        self.addAsyncCleanup(self.durdur, asyncio.create_task(self.araci.izle()))

    def istek(self, satir):
        r, w = asyncio.StreamReader(), Mock()
        r.feed_data((satir + "\n").encode())
        w.is_closing.return_value = False
        w.transport.get_write_buffer_size.return_value = 0
        q = asyncio.Queue()
        w.write.side_effect = lambda v: q.put_nowait(e.Ayristirici().besle(v)[0])
        w.drain = asyncio.Queue().join
        gorev = asyncio.create_task(self.araci.istemci(r, w))
        self.addAsyncCleanup(self.bitir, r, gorev)
        return q

    async def bitir(self, r, gorev):
        r.feed_eof()
        await asyncio.wait_for(gorev, 2)

    async def test_kilitte_kopan_istemci_motoru_calistirmaz(self):
        araci = e.Araci()
        r, w = asyncio.StreamReader(), Mock(spec=asyncio.StreamWriter)
        r.feed_data(b"MOTOR aci 80 30\n")
        w.is_closing.return_value = False
        with patch.object(araci, "sor", return_value=(b"D", b"{}")) as sor:
            async with araci.kilit:
                task = asyncio.create_task(araci.istemci(r, w))
                await bekle(lambda: not r._buffer)
                r.feed_eof()
            await task
            sor.assert_not_awaited()
            w.close.assert_called_once()

    async def test_kilit(self):
        with open(e.soket_yolu()+".lock", "a") as kilit:
            fcntl.flock(kilit, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(e.Hata, "zaten"):
                await e.servis()
        await self.baslat()
        with self.assertRaises(BlockingIOError):
            e.port_ac(self.kart.port)

    async def test_soket(self):
        self.sunucu = asyncio.create_task(e.servis())
        await bekle(lambda: self.sunucu.done() or os.path.exists(e.soket_yolu()))
        if self.sunucu.done():
            try:
                await self.sunucu
            except PermissionError as exc:
                if exc.errno == 1:
                    self.skipTest("Bu ortamda bind yasak")
                raise
        self.addAsyncCleanup(self.durdur, self.sunucu)
        self.assertEqual(stat.S_IMODE(os.stat(e.soket_yolu()).st_mode), 0o600)
        self.assertTrue(await asyncio.to_thread(e.var_mi))
        self.assertIn(b"vga", await asyncio.to_thread(e.kare))
        await asyncio.to_thread(e.akis, 2, lambda j: False)
        await bekle(lambda: not self.kart.akis)

    async def test_servis(self):
        await self.baslat()
        self.assertFalse(termios.tcgetattr(self.kart.slave)[2] & termios.HUPCL)
        for satir in ("DURUM", "MOTOR AYAR {}", "MOTOR aci 80 30", "MOTOR dur", "MOTOR aci 999 30"):
            tur, veri = await asyncio.wait_for(self.istek(satir).get(), 2)
            self.assertEqual(tur, b"D")
            self.assertEqual(json.loads(veri)["ok"], "999" not in satir)
            if satir == "DURUM":
                self.assertEqual(json.loads(veri)["son_olay"], {"olay": "hareket"})
            self.assertEqual(self.kart.satirlar[-1], satir)

    async def test_gozcu_ve_kare(self):
        await self.baslat()
        q = self.istek("AKIS 5")
        self.assertEqual(await asyncio.wait_for(q.get(), 2), (b"J", b"gozcu"))
        kare = await asyncio.wait_for(self.istek("KARE xga").get(), 2)
        self.assertEqual(kare, (b"J", b"\xff\xd8xga" + b"x"*80000 + b"\xff\xd9"))
        self.assertEqual(await asyncio.wait_for(q.get(), 2), (b"J", b"gozcu"))
        self.assertEqual(self.kart.satirlar[-3:], ["AKIS 0", "KARE xga", "AKIS 5 qvga"])

    async def test_kopma(self):
        await self.baslat()
        q = self.istek("AKIS 2")
        self.assertEqual(await asyncio.wait_for(q.get(), 2), (b"J", b"gozcu"))
        await self.durdur(self.kart_gorevi)
        self.kart.kapat()
        self.kart_ekle()
        self.assertEqual(await asyncio.wait_for(q.get(), 2), (b"J", b"gozcu"))
        self.assertIn("AKIS 2 qvga", self.kart.satirlar)

    async def test_kart_yokken(self):
        with patch.object(e, "port_bul", return_value=None):
            await self.baslat()
            _, veri = await asyncio.wait_for(self.istek("KARE vga").get(), 2)
            self.assertFalse(json.loads(veri)["ok"])
        await bekle(lambda: self.kart.satirlar)
        _, veri = await asyncio.wait_for(self.istek("DURUM").get(), 2)
        self.assertTrue(json.loads(veri)["kamera"])

    async def test_yarim_motor_komutu_tekrarlanmaz(self):
        await self.baslat()
        with patch.object(e.os, "write", return_value=2):
            _, veri = await asyncio.wait_for(self.istek("MOTOR aci 30 5").get(), 2)
            self.assertFalse(json.loads(veri)["ok"])
        await bekle(lambda: self.kart.satirlar.count("AKIS 0") == 2)
        self.assertEqual(self.kart.satirlar, ["AKIS 0", "AKIS 0"])


if __name__ == "__main__":
    unittest.main()
