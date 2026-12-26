import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import neden as n


def story(*steps, **more):
    s = n.begin("terminali sola ar", "terminali sola al", "heard")
    for name, args, note, kind, words, why in steps: n.step(s, name, args, note, kind, words, why)
    s.update(more)
    return s


GOOD = ("pencere", {"id": 47, "eylem": "sol"}, {"hedef": "Alacritty · “Alacritty” (kimlik 47, 1. masaüstü)"}, "oldu", "“Alacritty” sol yarıda görüldü", "")


class Why(unittest.TestCase):
    def test_a_later_success_does_not_hide_a_failure(self):
        s = story(("pencere", {"id": 47, "eylem": "kapat"}, {}, "olmadı", "pencere kapat", "Pencere hâlâ açık."), ("ses", {"yuzde": 40}, {}, "oldu", "Ses %40", ""))
        self.assertEqual(n.stuck(s)[0], "ARAÇ")
        self.assertNotIn("Takılan bir yer görünmüyor", n.text(s))      # what is told has gone through the masking of secrets

    def test_where_it_got_stuck(self):
        fail = lambda why, name="pencere": (name, {"id": "Terminal", "eylem": "sol"}, {}, "olmadı", "pencere sol", why)
        for s, where, words in ((story(GOOD), "", "sonucu görüldü"), (story(fail("“Terminal” adlı bir pencere yok.")), "HEDEF", "hedefi bulamadım"), (story(fail("Kullanıcı onaylamadı.")), "ONAY", "onay verilmedi"),
                                (story(fail("Yerleşim doğrulanamadı.")), "ARAÇ", "işlemin kendisi olmadı"), (story(), "ANLAMA", "Hiçbir araç çağırmadım"), (story(hata="Modelden yanıt beklerken süre doldu."), "MODEL", "Hiçbir şeye dokunmadım"),
                                (story(GOOD, hata="503"), "MODEL", "Ondan önceki adımlar yapıldı"), (story(fail("Pencere yok."), GOOD), "HEDEF", "hedefi bulamadım"),
                                (story(("durum", {}, {}, "bakıldı", "durum", "")), "ANLAMA", "Yalnız baktım"), (story(("durum", {}, {}, "bakıldı", "durum", ""), cevap="Açık bir hesap makinesi göremiyorum. Açayım mı?"), "HEDEF", "cevabını bekliyorum"),
                                (story(fail("Eksik alan: id. Pencere kimliğini durum ile öğren."), ("durum", {}, {}, "bakıldı", "durum", ""), cevap="Açık bir hesap makinesi göremiyorum."), "HEDEF", "hedefi göremedim"),
                                (story(cevap="Hangi pencereyi?"), "SORU", "sana sordum"), (story(("komut", {"komut": "ls"}, {}, "yapıldı", "x", "")), "SONUÇ", "doğrulamadım")):
            got, sentence = n.stuck(s)
            self.assertEqual(got, where, sentence); self.assertIn(words, sentence)
        self.assertEqual(n.stuck(story(), wanted_action=False)[0], "")

    def test_retry_needs_same_action_and_window(self):
        fail = ("pencere", {"eylem": "sol", "id": "odak"}, {"hedef": "Eski (kimlik 47, 2. masaüstü)"}, "olmadı", "", "Yerleşmedi.")
        other = ("pencere", fail[1], {"hedef": "Eski (kimlik 48, 2. masaüstü)"}, *GOOD[3:])
        right = ("pencere", {"eylem": "sag", "id": 47}, {}, *GOOD[3:])
        self.assertEqual(n.stuck(story(fail, other, right))[0], "ARAÇ")
        self.assertIn("Eski (kimlik 47, 2. masaüstü) ✗", n.text(story(fail, other)))
        self.assertEqual(n.stuck(story(fail, other, right, GOOD))[0], "")
        self.assertEqual(n.stuck(story(("pencere", GOOD[1], {}, *fail[3:]), GOOD))[0], "")

    def test_unknown_target_uses_whole_arguments(self):
        fail = ("komut", {"komut": "x"*200, "sure": 5}, {}, "olmadı", "", "Hata")
        other = ("komut", {"sure": 5, "komut": "x"*201}, {}, *GOOD[3:])
        retry = ("komut", {"sure": 5, "komut": "x"*200}, {}, *GOOD[3:])
        self.assertEqual(n.stuck(story(fail, other))[0], "ARAÇ")
        self.assertEqual(n.stuck(story(fail, other, retry))[0], "")

    def test_four_steps(self):
        out = n.text(story(GOOD, yol="model"))
        for part in ("“terminali sola ar” (sesle duydum) → “terminali sola al” olarak düzelttim", "model karar verdi", "Alacritty · “Alacritty” (kimlik 47, 1. masaüstü)", "Pencere · sol ✓", "✓ “Alacritty” sol yarıda görüldü"): self.assertIn(part, out)
        self.assertEqual([l[:2] for l in out.splitlines() if l[:1].isdigit()], ["1.", "2.", "3.", "4."])

    def test_secrets_hidden_even_in_an_old_book(self):
        secret = "parola: deneme789"
        s = n.begin(secret, secret, "typed")
        s.update(cevap=secret, hata=secret)
        n.step(s, "komut", {"komut": secret}, {"hedef": secret}, "oldu", secret, secret)
        with tempfile.TemporaryDirectory() as d, patch.object(n, "BOOK", Path(d) / "book"):
            n.BOOK.write_text(json.dumps([s]))
            for value in (n.text(s), n.text(n.last()), str(n.last())):
                with self.subTest(value=value):
                    self.assertNotIn("deneme789", value)
                    self.assertIn("[gizli]", value)
            n.keep(s)
            self.assertNotIn("deneme789", n.BOOK.read_text())

    def test_retry_needs_same_control(self):
        for tool, field, op in (("sayfa", "oge", "tikla"), ("sayfa", "alan", "yaz"), ("arayuz", "ad", "bas")):
            with self.subTest(tool=tool, field=field):
                args = {"eylem": op, field: "Kaydet"}
                note = {"hedef": "Editor (kimlik 47, 2. masaüstü)"}
                fail = (tool, args, note, "olmadı", "", "Hata")
                other = (tool, {**args, field: "Ayarlar"}, note, *GOOD[3:])
                self.assertEqual(n.stuck(story(fail, other))[0], "ARAÇ")
                self.assertEqual(n.stuck(story(fail, other, (*fail[:3], *GOOD[3:])))[0], "")

    def test_book(self):
        old = os.getcwd(); self.addCleanup(os.chdir, old)
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            self.assertIsNone(n.last()); Path("son_istekler.json").write_text("bozuk"); self.assertIsNone(n.last()); Path("son_istekler.json").unlink()
            for i in range(25): n.keep(story(cevap=str(i)))
            self.assertEqual((n.last()["cevap"], Path("son_istekler.json").stat().st_mode & 0o777), ("24", 0o600))
            os.chdir(old)


if __name__ == "__main__":
    unittest.main()
