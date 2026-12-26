"""Fake clock, desktop, voice and model. All service files live in a temporary directory."""
import json
import sys
import tempfile
import threading
import unittest
from contextlib import chdir
from datetime import datetime
from pathlib import Path
from subprocess import run
from unittest.mock import Mock, patch

import asistand
import hatirlatici as h
import hizli
import istemci
import izin
import ses
import yerel_beyin as y


class Reminders(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(chdir(self.home))
        self.now = datetime(2026, 12, 31, 14, 50).timestamp()
        self.enterContext(patch.object(h.time, "time", lambda: self.now))
        self.notify = self.enterContext(patch.object(h.subprocess, "run", side_effect=self.deliver))
        self.voice = self.enterContext(patch.object(istemci, "say"))
        self.enterContext(patch.object(y, "Tools", return_value=Mock(specs=[], start=None)))
        self.enterContext(patch.object(y.Brain, "hands"))
        self.enterContext(patch.object(y, "trace"))

    @staticmethod
    def deliver(command, stdout, **kwargs):
        stdout.write(b"42\n")

    def add(self, text="çay", **args):
        return h.use(dict(eylem="ekle", metin=text, **args))

    def test_sentences(self):
        self.assertEqual(hizli.read("10 dakika sonra çayı hatırlat")[0][:2], ("hatirlat", dict(eylem="ekle", dakika=10, metin="çayı")))
        self.assertEqual(hizli.read("On dakika sonra Ali’yi ara hatırlat.")[0][1]["metin"], "Ali’yi ara")
        self.assertEqual(hizli.read("hatırlatmalarım neler?")[0][1], dict(eylem="liste"))
        for said in ("10 dakika sonra sesi kapat", "10 dakika sonra çayı hatırlat, sesi aç", "10 dakika sonra çayı hatırlatma",
                     "10 dakika sonra çayı hatırlat ve sonra suyu hatırlat", "yerel modele geç ve terminali aç"):
            self.assertIsNone(hizli.read(said), said)

    def test_add_list_delete(self):
        self.assertIn("yarın 15:00", self.add("randevu", zaman="2027-01-01T15:00"))
        self.assertIn("bugün 15:00", self.add(dakika=10))
        self.assertIn("2 Ocak 2027 09:30", self.add("dön", zaman="2027-01-02T09:30"))
        lines = h.use(dict(eylem="liste")).splitlines()
        self.assertTrue(lines[0].startswith("2. bugün"))
        self.assertIn("randevu", lines[1])
        self.assertIn("yarın 15:00", h.use(dict(eylem="sil", id=1)))
        self.assertNotIn("randevu", h.use(dict(eylem="liste")))
        self.assertIn("HATA", h.use(dict(eylem="sil", id=1)))
        self.assertEqual(Path(h.BOOK).stat().st_mode & 0o777, 0o600)

    def test_past_and_bad_input(self):
        for value in ("2026-12-31T14:49", "2026-12-31T14:50", "2026-12-31 16:00", "2027-02-29T10:00", "2027-01-01T01:00Z", 5):
            self.assertIn("HATA", self.add(zaman=value))
        for value in (-1, 0, True, 1.5, None, "1"):
            self.assertIn("HATA", self.add(dakika=value))
        self.assertIn("HATA", self.add("  ", dakika=1))
        self.assertIn("HATA", self.add(dakika=1, zaman="2027-01-01T01:00"))
        self.assertIn("HATA", self.add())
        self.assertFalse(Path(h.BOOK).exists())

    def test_concurrent_edits_and_limit(self):
        workers = [threading.Thread(target=self.add, kwargs=dict(dakika=i)) for i in range(1, 11)]
        for t in workers: t.start()
        for t in workers: t.join()
        self.assertEqual(len(h.use(dict(eylem="liste")).splitlines()), 10)
        for i in range(190):
            self.assertNotIn("HATA", self.add(dakika=1))
        self.assertIn("HATA", self.add(dakika=1))
        self.assertEqual(len(h.use(dict(eylem="liste")).splitlines()), 200)

    def test_busy_without_brain_or_desktop_tools(self):
        service = asistand.Service(None)
        self.add(dakika=10)
        self.assertFalse(h.fire(self.home))
        self.now += 600
        with service.busy, patch.object(asistand, "HOME", self.home), patch.object(asistand.time, "sleep", side_effect=EndWatch):
            with self.assertRaises(EndWatch):
                asistand.reminders()
        self.assertFalse(h.fire(self.home))
        self.notify.assert_called_once()
        command = self.notify.call_args.args[0]
        self.assertIn("critical", command)
        self.assertEqual(command[command.index("-t")+1], "0")
        self.voice.assert_called_once_with("Hatırlatma: çay")

    def test_two_dispatchers_cannot_repeat_a_due_item(self):
        self.add(dakika=1)
        self.now += 60
        workers = [threading.Thread(target=h.fire, args=(self.home,)) for _ in range(2)]
        for t in workers: t.start()
        for t in workers: t.join()
        self.notify.assert_called_once()
        self.voice.assert_called_once()

    def test_clock_in_confirmation_and_late_notice(self):
        reply = self.add(zaman="2027-01-01T14:50")
        self.now = datetime(2027, 1, 1, 15).timestamp()
        self.assertTrue(h.fire(self.home))
        for text in (reply, self.voice.call_args.args[0]):
            with self.subTest(text=text):
                self.assertIn("14 50", ses.clean(text))

    def test_overdue_and_quiet_hours(self):
        self.add(zaman="2027-01-01T00:00")
        self.add("uyan", zaman="2027-01-01T06:59")
        self.add("kalk", zaman="2027-01-01T07:00")
        self.now = datetime(2027, 1, 1).timestamp()
        self.assertTrue(h.fire(self.home))
        self.now += 6 * 3600 + 59 * 60
        self.assertTrue(h.fire(self.home))
        self.voice.assert_not_called()
        self.now += 3600
        self.assertTrue(h.fire(self.home))
        self.assertFalse(h.fire(self.home))
        self.assertIn("gecikti, saat 07:00 içindi", self.notify.call_args.args[0][-1])
        self.voice.assert_called_once_with("Hatırlatma: kalk (gecikti, saat 07:00 içindi)")

    def test_receipt_survives_death_before_queue_save(self):
        self.add(dakika=1)
        self.now += 60
        code = """
import os, sys
from pathlib import Path
from subprocess import run
sys.path.insert(0, sys.argv[1])
import hatirlatici as h
h.time.time = lambda: float(sys.argv[2])
h.subprocess.run = lambda *a, stdout, **k: os.write(stdout.fileno(), b'42')
h.store = lambda *_: os._exit(7)
h.fire(Path('.'))
"""
        child = run([sys.executable, "-B", "-c", code, str(Path(h.__file__).parent), str(self.now)], timeout=4)
        self.assertEqual(child.returncode, 7)
        self.assertTrue(h.fire(self.home))
        self.assertFalse(h.fire(self.home))
        self.notify.assert_not_called()
        self.voice.assert_called_once()

    def test_unacknowledged_failure_retries(self):
        self.add(dakika=1)
        self.now += 60
        self.notify.side_effect = OSError
        with self.assertRaises(OSError):
            h.fire(self.home)
        self.voice.assert_not_called()
        self.notify.side_effect = self.deliver
        self.assertTrue(h.fire(self.home))
        self.assertFalse(h.fire(self.home))
        self.voice.assert_called_once()

    def test_direct_and_model_confirm_actual_time(self):
        for action in ("ekle", "liste"):
            self.assertEqual(izin.karar("mcp__masaustu__hatirlat", {"eylem": action}, {})[0], "izin")
        b = y.Brain(False)
        b.emit, b.think, b.permission = Mock(), Mock(), Mock(side_effect=AssertionError)
        self.assertIn("bugün 15:00", b.run("10 dakika sonra çayı hatırlat"))
        self.assertIn("çayı", b.run("hatırlatmalarım neler"))
        self.assertIn("pozitif", b.run("0 dakika sonra çayı hatırlat"))
        b.think.assert_not_called()
        args = dict(eylem="ekle", metin="Toplantı", zaman="2027-01-01T15:00")
        b.think.side_effect = [("", [dict(id="r", name="hatirlat", arguments=json.dumps(args))]), ("Tamam.", [])]
        self.assertIn("yarın 15:00", b.run("Yarın 3'te toplantıyı hatırlat"))
        self.assertIn("yarın 15:00", b.receipt())
        delete = dict(eylem="sil", id=2)
        b.request = "Hatırlatmamı silme"
        self.assertIn("HATA", b.use("hatirlat", delete)[0])
        self.assertIn("Toplantı", h.use(dict(eylem="liste")))
        b.permission.assert_not_called()
        b.request, b.permission = "Toplantı hatırlatmasını sil", Mock(return_value={"behavior": "allow"})
        self.assertIn("yarın 15:00", b.use("hatirlat", delete)[0])
        b.permission.assert_called_once()


class EndWatch(Exception):
    pass


class Voice(unittest.TestCase):
    @patch.object(istemci.socket, "socket")
    def test_voice_socket_or_absent(self, socket):
        peer = socket.return_value.__enter__.return_value
        istemci.say("çay")
        self.assertTrue(peer.connect.call_args.args[0].endswith("/corridor-ses.sock"))
        self.assertEqual(json.loads(peer.sendall.call_args.args[0]), {"op": "soyle", "metin": "çay"})
        peer.connect.side_effect = FileNotFoundError
        istemci.say("ses yok")
        peer.sendall.assert_called_once()
