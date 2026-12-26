"""python3 -B -m unittest test_gunluk"""
import contextlib
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import gunluk


class Diary(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, ASISTAN_GUNLUK=str(self.dir / "g")))
        self.addCleanup(setattr, gunluk, "who", "")

    def test_silent_until_a_service_turns_it_on(self):
        gunluk.write("istek", metin="x")
        self.assertFalse((self.dir / "g").exists())

    def test_private_and_without_secrets(self):
        gunluk.on("beyin")
        gunluk.write("arac", girdi={"yazi": "şifre: kedi123", "k": "sk-abcdefghijklmnop1234"}, sonuc="kart 4111 1111 1111 1111 " + "a" * 5000)
        path = self.dir / "g" / time.strftime("%Y-%m-%d.jsonl")
        self.assertEqual((path.stat().st_mode & 0o777, path.parent.stat().st_mode & 0o777), (0o600, 0o700))
        text = path.read_text()
        for word in ("kedi123", "abcdefghijklmnop", "4111"):
            self.assertNotIn(word, text)
        self.assertLess(len(text), 2000)
        self.assertEqual(json.loads(text)["kim"], "beyin")

    def test_spoken_and_structured_secrets(self):
        gunluk.on("panel")
        gunluk.write("duydu", metin="Şifrem: Deneme-4567! Parolanız şu Gizem. API anahtarım=DenemeKey",
                      sonuc=json.dumps({"password": 'iki "gizli" kelime', "token": "ornek123", "ad": "Ali"}),
                      girdi=[{"Password": "öz el", "token": {"v": "test123"}, "api_key": "test456", "pin": 1234}])
        row = next(gunluk.rows(time.strftime("%Y-%m-%d")))
        self.assertNotIn("Deneme", row["metin"])
        self.assertNotIn("Gizem", row["metin"])
        for word in ("iki", "kelime", "ornek123"):
            self.assertNotIn(word, row["sonuc"])
        self.assertIn("Ali", row["sonuc"])
        self.assertEqual(list(row["girdi"][0].values()), ["[gizli]"] * 4)

    def test_old_days_go(self):
        (self.dir / "g").mkdir()
        old = self.dir / "g/2020-01-01.jsonl"
        old.write_text("{}")
        os.utime(old, (1, 1))
        gunluk.on("beyin")
        self.assertFalse(old.exists())

    def test_a_full_disk_does_not_stop_anything(self):
        gunluk.on("beyin")
        with patch.object(gunluk.os, "open", side_effect=OSError(28, "disk")):
            gunluk.write("istek", metin="x")

    def test_readable(self):
        gunluk.on("beyin")
        gunluk.write("uyandi", puan=.61)
        gunluk.write("kapandi", neden="sessizlik")
        gunluk.write("istek", metin="Spotify aç", sesli=True)
        gunluk.write("arac", ad="ac", girdi={"ne": "Spotify"}, tamam=False, sonuc="HATA: yok", sn=.2)
        gunluk.write("cevap", metin="Açamadım.", sn=31, hata="olmadı")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            gunluk.show(time.strftime("%Y-%m-%d"))
        for part in ("Spotify aç", "✕ ac", "1 istek, 1 hata, 1 yavaş", "1 boşa uyanma", "puan 0.61"):
            self.assertIn(part, out.getvalue())


if __name__ == "__main__":
    unittest.main()
